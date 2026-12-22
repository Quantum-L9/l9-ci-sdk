"""Public stateless source evaluator (ADR 0026).

``evaluate_source`` evaluates one exact, in-memory document version with the
SDK's existing Semgrep provider and the batch pipeline's own fail-closed
sequence (``l9_ci.pipeline.runner.execute_and_normalize``). It writes the
content into a private temporary tree, never reads or writes the caller's
checkout, and returns ``l9.finding-bundle/v1`` records. An optional
``PackRuleset`` runs as a second, add-only execution (ADR 0026 decision 2a,
the ADR 0021 model).
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from l9_ci.contracts import (
    ProviderFailureType,
    Coverage,
    CoverageStatus,
    EvidenceRecord,
    Finding,
    ProviderFailure,
)
from l9_ci.contracts.subjects import strip_absolute_paths
from l9_ci.identity import RuleIdentityMap
from l9_ci.pipeline.runner import execute_and_normalize
from l9_ci.providers import (
    ProviderExecutionRequest,
    ProviderNormalizationContext,
    ProviderNormalizationResult,
    SemgrepProvider,
)
from l9_ci.rulesets.semgrep import (
    SUPPORTED_LANGUAGES,
    default_identity_map_path,
    profile_names,
    resolve_profile,
    ruleset_dir,
)
from l9_ci.rulesets.semgrep.consumer import (
    MAX_RULE_FILES,
    MAX_RULES,
    ConsumerRulepackError,
    _validate_rule,
    packaged_rule_ids,
)

SOURCE_EVALUATION_PROTOCOL = "l9.source-evaluation"
SOURCE_EVALUATION_SCHEMA_VERSION = "1.1.0"

# The community registry ruleset per language, composed exactly as
# ``l9-ci semgrep run`` composes it for a profile that includes it.
_REGISTRY_CONFIG_BY_LANGUAGE: Mapping[str, str] = {
    "python": "p/python",
    "typescript": "p/typescript",
}

# Document suffix -> SDK ruleset language. Only SUPPORTED_LANGUAGES appear.
_LANGUAGE_BY_SUFFIX: Mapping[str, str] = {
    ".py": "python",
    ".pyi": "python",
    ".ts": "typescript",
    ".tsx": "typescript",
}

_PACK_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
_RULE_FILE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,99}\.ya?ml$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_PROVENANCE_KEYS = frozenset(
    {"corpus_snapshot", "compiler_version", "taxonomy_version"}
)

# Fixed layout inside the private temporary directory. Semgrep runs with the
# tree as its working directory and derives a rule's check ID from the config
# path relative to it, so rule files sit beside the tree and are passed as
# "../<file>": the check ID is then the bare rule ID on every machine.
_TREE = "tree"
# Semgrep writes its settings, log and version cache under HOME (or the XDG
# directories) and a semgrep-mcp directory under TMPDIR, `--version` included.
# Every Semgrep process of one evaluation runs with these pointed inside the
# private tree, so its removal removes everything Semgrep wrote.
_HOME = "home"
_PROCESS_TMP = "process-tmp"
_PROFILE_REPORT = "reports/profile.json"
_PACK_REPORT = "reports/pack.json"


class SourceEvaluationError(ValueError):
    """An invalid argument or pack, refused before anything runs."""


@dataclass(frozen=True, slots=True)
class PackRuleset:
    """The Semgrep rules of the workspace's active defense pack (decision 2a).

    The caller (the LSP adapter) builds it from a pack it has installed and
    verified; the SDK never fetches, installs or trusts a pack by name.
    ``rule_files`` maps a plain file name to its Semgrep rule YAML bytes and
    ``sha256`` gives one digest per file. ``provenance`` carries the pack's
    ``corpus_snapshot``, ``compiler_version`` and ``taxonomy_version``, which
    the SDK records on every pack finding and never interprets.
    """

    pack_id: str
    pack_version: str
    rule_files: Mapping[str, bytes]
    sha256: Mapping[str, str]
    provenance: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "rule_files", dict(self.rule_files))
        object.__setattr__(self, "sha256", dict(self.sha256))
        object.__setattr__(self, "provenance", dict(self.provenance))


@dataclass(frozen=True, slots=True)
class EvaluatedRule:
    """One packaged profile rule that ran over the document (decision 4a)."""

    canonical_rule_id: str
    provider_rule_id: str


@dataclass(frozen=True, slots=True)
class SourceEvaluation:
    """The result of one ``evaluate_source`` call (ADR 0026 decision 4)."""

    path: str
    content_sha256: str
    snapshot_id: str
    ruleset: str
    provider_version: str | None
    evidence: tuple[EvidenceRecord, ...]
    findings: tuple[Finding, ...]
    coverage: Coverage
    failures: tuple[ProviderFailure, ...]
    limitations: tuple[str, ...]
    complete: bool
    protocol: str = SOURCE_EVALUATION_PROTOCOL
    schema_version: str = SOURCE_EVALUATION_SCHEMA_VERSION
    evaluated_rules: tuple[EvaluatedRule, ...] = ()

    def __post_init__(self) -> None:
        for name in (
            "evidence",
            "findings",
            "failures",
            "limitations",
            "evaluated_rules",
        ):
            object.__setattr__(self, name, tuple(getattr(self, name)))
        known = {record.evidence_id for record in self.evidence}
        dangling = sorted(
            f"{finding.finding_id}: {evidence_id}"
            for finding in self.findings
            for evidence_id in finding.evidence_ids
            if evidence_id not in known
        )
        if dangling:
            raise ValueError(
                "finding evidence references do not resolve: " + ", ".join(dangling)
            )
        if self.complete and (
            self.failures or self.coverage.status is not CoverageStatus.COMPLETE
        ):
            raise ValueError(
                "an evaluation with failures or incomplete coverage is incomplete"
            )


def _validate_path(path: str) -> tuple[str, str]:
    if not isinstance(path, str) or not path or "\x00" in path or "\\" in path:
        raise SourceEvaluationError(
            f"path must be a repository-relative POSIX path: {path!r}"
        )
    parts = Path(path).parts
    if path.startswith(("/", "-")) or ".." in parts or "." in path.split("/"):
        raise SourceEvaluationError(
            f"path must be a repository-relative POSIX path: {path!r}"
        )
    language = _LANGUAGE_BY_SUFFIX.get(Path(path).suffix)
    if language is None or language not in SUPPORTED_LANGUAGES:
        raise SourceEvaluationError(
            f"path {path!r} has no supported language; suffixes: "
            + ", ".join(sorted(_LANGUAGE_BY_SUFFIX))
        )
    return Path(path).as_posix(), language


def _profile_config_files(
    ruleset: str, language: str
) -> tuple[tuple[str, ...], tuple[Path, ...]]:
    """Registry configs and packaged rule files for one profile and language."""
    if ruleset not in profile_names():
        raise SourceEvaluationError(
            f"unknown ruleset {ruleset!r}; packaged profiles: {', '.join(profile_names())}"
        )
    profile = resolve_profile(ruleset)
    registry = (
        (_REGISTRY_CONFIG_BY_LANGUAGE[language],)
        if profile.include_registry_ruleset
        else ()
    )
    packaged = (
        tuple(sorted(ruleset_dir(language).glob("*.yml")))
        if profile.include_l9_ruleset
        else ()
    )
    if not registry and not packaged:
        raise SourceEvaluationError(
            f"ruleset {ruleset!r} selects no rules for {language}"
        )
    return registry, packaged


def _canonical_prefix(pack_id: str) -> str:
    return "PACK-" + pack_id.upper().replace("_", "-") + "-"


def _validate_pack(pack: PackRuleset) -> None:
    if not _PACK_ID.fullmatch(pack.pack_id):
        raise SourceEvaluationError(f"pack_id {pack.pack_id!r} is malformed")
    if not isinstance(pack.pack_version, str) or not pack.pack_version.strip():
        raise SourceEvaluationError(
            f"pack {pack.pack_id}: pack_version must be non-empty"
        )
    if set(pack.provenance) != _PROVENANCE_KEYS or not all(
        isinstance(value, str) for value in pack.provenance.values()
    ):
        raise SourceEvaluationError(
            f"pack {pack.pack_id}: provenance must give exactly "
            + ", ".join(sorted(_PROVENANCE_KEYS))
        )
    if not pack.rule_files:
        raise SourceEvaluationError(f"pack {pack.pack_id}: no rule files")
    if len(pack.rule_files) > MAX_RULE_FILES:
        raise SourceEvaluationError(
            f"pack {pack.pack_id}: {len(pack.rule_files)} rule files exceed {MAX_RULE_FILES}"
        )
    if set(pack.sha256) != set(pack.rule_files):
        raise SourceEvaluationError(
            f"pack {pack.pack_id}: sha256 must name exactly the rule files: "
            + ", ".join(sorted(set(pack.sha256) ^ set(pack.rule_files)))
        )
    packaged = packaged_rule_ids()
    prefix = f"{pack.pack_id}."
    canonical_prefix = _canonical_prefix(pack.pack_id)
    rule_count = 0
    seen: set[str] = set()
    for name in sorted(pack.rule_files):
        data = pack.rule_files[name]
        label = f"pack {pack.pack_id}: {name}"
        if not _RULE_FILE_NAME.fullmatch(name):
            raise SourceEvaluationError(
                f"{label}: rule file name is not a plain .yml/.yaml name"
            )
        expected = pack.sha256[name]
        if not isinstance(expected, str) or not _SHA256.fullmatch(expected):
            raise SourceEvaluationError(
                f"{label}: sha256 is not 64 lowercase hex digits"
            )
        if not isinstance(data, bytes) or hashlib.sha256(data).hexdigest() != expected:
            raise SourceEvaluationError(f"{label}: content does not match its sha256")
        try:
            document = yaml.safe_load(data.decode("utf-8"))
        except (UnicodeDecodeError, yaml.YAMLError) as exc:
            raise SourceEvaluationError(
                f"{label}: not readable YAML: {type(exc).__name__}"
            ) from exc
        if not isinstance(document, dict) or set(document) != {"rules"}:
            raise SourceEvaluationError(
                f"{label}: the document must hold only a rules list"
            )
        rules = document["rules"]
        if not isinstance(rules, list) or not rules:
            raise SourceEvaluationError(f"{label}: rules must be a non-empty list")
        for rule in rules:
            try:
                validated = _validate_rule(
                    rule,
                    label=label,
                    prefix=prefix,
                    canonical_prefix=canonical_prefix,
                    packaged=packaged,
                )
            except ConsumerRulepackError as exc:
                raise SourceEvaluationError(str(exc)) from exc
            if validated.rule_id in seen:
                raise SourceEvaluationError(
                    f"{label}: rule {validated.rule_id!r} is duplicated"
                )
            seen.add(validated.rule_id)
            rule_count += 1
    if rule_count > MAX_RULES:
        raise SourceEvaluationError(
            f"pack {pack.pack_id}: {rule_count} rules exceed {MAX_RULES}"
        )


def _with_pack(
    record: Any, pack: PackRuleset, rule_file_digests: Mapping[str, str]
) -> Any:
    attributes = dict(record.attributes)
    attributes["l9_pack"] = {
        "pack_id": pack.pack_id,
        "pack_version": pack.pack_version,
        "rule_file_sha256": dict(sorted(rule_file_digests.items())),
        **dict(sorted(pack.provenance.items())),
    }
    return dataclasses.replace(record, attributes=attributes)


def _private_environment(workspace: Path) -> dict[str, str]:
    home = workspace / _HOME
    process_tmp = workspace / _PROCESS_TMP
    for directory in (home / ".config", home / ".cache", process_tmp):
        directory.mkdir(parents=True, exist_ok=True)
    return {
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(home / ".config"),
        "XDG_CACHE_HOME": str(home / ".cache"),
        "TMPDIR": str(process_tmp),
        "TEMP": str(process_tmp),
        "TMP": str(process_tmp),
        # With a fresh HOME, Semgrep 1.186.0 starts a background update check
        # that holds the output pipe open, so `--version` never returns to a
        # captured caller. An editor evaluation needs no update check.
        "SEMGREP_ENABLE_VERSION_CHECK": "0",
    }


# Process-local reuse of the detected Semgrep version (SDK-VERSION-CACHE). Two
# `semgrep --version` processes per evaluation cost about 2.2 s of a 4.3-4.7 s
# p50. The key is the resolved executable's real path and file identity, so a
# replaced or upgraded binary is probed again. Only a successful version is
# kept: an undetectable version is never cached and fails closed as before.
# Nothing is written to disk and nothing expires by time.
_VERSION_CACHE_LIMIT = 8
_version_cache: dict[tuple[str, int, int, int, int], str] = {}
_version_cache_lock = threading.Lock()


def _executable_identity(executable: str) -> tuple[str, int, int, int, int] | None:
    try:
        real = os.path.realpath(executable)
        status = os.stat(real)
    except OSError:
        return None
    return (real, status.st_dev, status.st_ino, status.st_size, status.st_mtime_ns)


class _PrivateSemgrepProvider(SemgrepProvider):
    """``SemgrepProvider`` whose version probe also stays in the private tree.

    ``execute`` already takes the private environment through
    ``ProviderExecutionRequest.environment``. ``detect_version`` takes none, so
    this override runs the same ``semgrep --version`` probe with it. That keeps
    the provider and the SPI unchanged; the scan itself is still the provider's.
    """

    def __init__(
        self, *, identity_map: RuleIdentityMap, environment: Mapping[str, str]
    ) -> None:
        super().__init__(identity_map=identity_map)
        self._environment = dict(environment)

    def detect_version(self) -> str | None:
        executable = shutil.which("semgrep")
        if executable is None:
            return None
        before = _executable_identity(executable)
        if before is not None:
            with _version_cache_lock:
                cached = _version_cache.get(before)
            if cached is not None:
                return cached
        version = self._probe_version(executable)
        # Keep the version only if the executable did not change while it ran.
        if version is not None and before is not None:
            if _executable_identity(executable) == before:
                with _version_cache_lock:
                    if len(_version_cache) >= _VERSION_CACHE_LIMIT:
                        _version_cache.pop(next(iter(_version_cache)))
                    _version_cache[before] = version
        return version

    def _probe_version(self, executable: str) -> str | None:
        environment = {"PATH": os.environ.get("PATH", ""), **self._environment}
        completed = subprocess.run(
            [executable, "--version"],
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
            env=environment,
        )
        if completed.returncode != 0:
            return None
        version = completed.stdout.strip() or completed.stderr.strip()
        return version or None


def _run(
    provider: SemgrepProvider,
    *,
    workspace: Path,
    path: str,
    report: str,
    arguments: tuple[str, ...],
    snapshot_id: str,
    provider_version: str | None,
    timeout_seconds: int,
    output_size_limit_bytes: int,
    environment: Mapping[str, str],
) -> Any:
    try:
        return execute_and_normalize(
            provider,
            request=ProviderExecutionRequest(
                repository_root=workspace / _TREE,
                output_path=workspace / report,
                timeout_seconds=timeout_seconds,
                output_size_limit_bytes=output_size_limit_bytes,
                arguments=arguments,
                targets=(path,),
                environment=environment,
            ),
            context=ProviderNormalizationContext(
                snapshot_id=snapshot_id,
                repository_root=workspace / _TREE,
                provider_version=provider_version,
                required=True,
            ),
        )
    except Exception as exc:  # provider process boundary: a probe outside the
        # runner's own execution guard (validate_configuration re-runs
        # `semgrep --version`) must become a failure, never escape.
        return _boundary_failure(provider, provider_version, exc)


def _boundary_failure(
    provider: SemgrepProvider, provider_version: str | None, exc: BaseException
) -> ProviderNormalizationResult:
    message = "provider probe raised " + strip_absolute_paths(
        f"{type(exc).__name__}: {exc}"
    )
    failure = ProviderFailure(
        provider_id=provider.metadata.provider_id,
        provider_version=provider_version,
        failure_type=ProviderFailureType.EXECUTION_ERROR,
        message=message,
        required=True,
        fatal=True,
    )
    return ProviderNormalizationResult(
        evidence=(),
        findings=(),
        coverage=Coverage(
            provider_id=provider.metadata.provider_id,
            status=CoverageStatus.FAILED,
            files_considered=0,
            files_analyzed=0,
            limitations=(message,),
        ),
        failures=(failure,),
        limitations=(message,),
    )


def _report_errors(report: Path) -> tuple[str, ...]:
    """Semgrep's own error entries for the run, at any level.

    The provider keeps a warn-level entry (a ``PartialParsing`` of the edited
    file, say) as a limitation with complete coverage, which is right for a
    repository run. For one document it means the edit was not fully analysed,
    so the evaluator reads the entries back and refuses to call it complete.
    """
    try:
        document = json.loads(report.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ()
    errors = document.get("errors") if isinstance(document, dict) else None
    if not isinstance(errors, list):
        return ()
    kinds: list[str] = []
    for error in errors:
        kind = error.get("type") if isinstance(error, dict) else None
        if isinstance(kind, list) and kind and isinstance(kind[0], str):
            kind = kind[0]
        kinds.append(kind if isinstance(kind, str) and kind else "unknown")
    return tuple(kinds)


_LANGUAGE_NAMES: dict[str, frozenset[str]] = {
    "python": frozenset({"python", "python2", "python3", "py"}),
    "typescript": frozenset({"typescript", "ts"}),
}
# A rule Semgrep sets aside for a target because the target lacks text the rule
# needs in order to match. It is a proof of no match, not an unevaluated rule.
_SKIP_REASON_NO_MATCH_POSSIBLE = "irrelevant_rule"


def _packaged_rule_identities(
    packaged_files: tuple[Path, ...], language: str, identity_map: RuleIdentityMap
) -> tuple[EvaluatedRule, ...]:
    """Packaged profile rules that apply to every document of ``language``.

    A rule is listed only when its identity resolves the way a finding's does
    (trusted ``metadata.l9.canonical_rule_id``, then the identity map) and when
    nothing in the rule narrows it to some documents: a rule with a ``paths``
    filter, or one that does not name the language, is left out, because the
    SDK cannot say from its definition that it ran over this document.
    """
    names = _LANGUAGE_NAMES.get(language, frozenset({language}))
    rules: dict[tuple[str, str], EvaluatedRule] = {}
    for source in packaged_files:
        try:
            document = yaml.safe_load(source.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, yaml.YAMLError):
            continue
        entries = document.get("rules") if isinstance(document, dict) else None
        if not isinstance(entries, list):
            continue
        for rule in entries:
            if not isinstance(rule, dict) or "paths" in rule:
                continue
            rule_id = rule.get("id")
            languages = rule.get("languages")
            if not isinstance(rule_id, str) or not rule_id:
                continue
            if not isinstance(languages, list) or not names.intersection(
                str(name) for name in languages
            ):
                continue
            metadata = rule.get("metadata")
            l9_metadata = metadata.get("l9") if isinstance(metadata, dict) else None
            trusted = (
                l9_metadata.get("canonical_rule_id")
                if isinstance(l9_metadata, dict)
                else None
            )
            canonical = (
                trusted.strip()
                if isinstance(trusted, str) and trusted.strip()
                else identity_map.rules.get(rule_id)
            )
            if not canonical:
                continue
            rules[(canonical, rule_id)] = EvaluatedRule(
                canonical_rule_id=canonical, provider_rule_id=rule_id
            )
    return tuple(rules[key] for key in sorted(rules))


def _unapplied_rule_ids(report: Path, path: str) -> frozenset[str] | None:
    """Rule ids Semgrep's report says were not applied to ``path``.

    ``None`` when the report cannot show that ``path`` was scanned at all: it
    is unreadable, does not list ``path`` under ``paths.scanned``, or records
    ``path`` as skipped for every rule.
    """
    try:
        document = json.loads(report.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(document, dict):
        return None
    paths = document.get("paths")
    scanned = paths.get("scanned") if isinstance(paths, dict) else None
    if not isinstance(scanned, list) or path not in scanned:
        return None
    unapplied: set[str] = set()
    for key in ("skipped_rules", "errors"):
        entries = document.get(key)
        for entry in entries if isinstance(entries, list) else ():
            rule_id = entry.get("rule_id") if isinstance(entry, dict) else None
            if isinstance(rule_id, str) and rule_id:
                unapplied.add(rule_id)
    skipped = paths.get("skipped") if isinstance(paths, dict) else None
    for entry in skipped if isinstance(skipped, list) else ():
        if not isinstance(entry, dict) or entry.get("path") != path:
            continue
        rule_id = entry.get("rule_id")
        if not isinstance(rule_id, str) or not rule_id:
            return None
        if entry.get("reason") != _SKIP_REASON_NO_MATCH_POSSIBLE:
            unapplied.add(rule_id)
    return frozenset(unapplied)


def _evaluated_rules(
    candidates: tuple[EvaluatedRule, ...], report: Path, path: str
) -> tuple[EvaluatedRule, ...]:
    """The candidates the run applied to ``path``; none when that is unproven."""
    unapplied = _unapplied_rule_ids(report, path)
    if unapplied is None:
        return ()
    return tuple(
        rule
        for rule in candidates
        if not any(
            reported == rule.provider_rule_id
            or reported.endswith("." + rule.provider_rule_id)
            for reported in unapplied
        )
    )


def _complete(result: Any, report: Path, label: str) -> tuple[bool, tuple[str, ...]]:
    errors = _report_errors(report)
    complete = (
        not result.failures
        and result.coverage.status is CoverageStatus.COMPLETE
        and not errors
    )
    notes = (
        (
            f"{label}: Semgrep reported {len(errors)} error(s) "
            f"({', '.join(sorted(set(errors)))}); the edit was not fully analysed",
        )
        if errors
        else ()
    )
    return complete, notes


def evaluate_source(
    path: str,
    content: str,
    ruleset: str,
    *,
    pack: PackRuleset | None = None,
    timeout_seconds: int = 30,
    output_size_limit_bytes: int = 10_000_000,
) -> SourceEvaluation:
    """Evaluate one exact in-memory document version (ADR 0026).

    Raises ``SourceEvaluationError`` for an invalid argument or pack before
    anything runs. A scanner-side failure never raises: it is returned as an
    incomplete evaluation carrying the provider's ``ProviderFailure``.
    """
    normalized_path, language = _validate_path(path)
    if not isinstance(content, str):
        raise SourceEvaluationError("content must be a str")
    if timeout_seconds <= 0 or output_size_limit_bytes <= 0:
        raise SourceEvaluationError(
            "timeout_seconds and output_size_limit_bytes must be positive: "
            f"{timeout_seconds}, {output_size_limit_bytes}"
        )
    registry, packaged_files = _profile_config_files(ruleset, language)
    if pack is not None:
        _validate_pack(pack)

    encoded = content.encode("utf-8")
    content_sha256 = hashlib.sha256(encoded).hexdigest()
    snapshot_id = (
        "sha256:"
        + hashlib.sha256(
            normalized_path.encode("utf-8") + b"\x00" + encoded
        ).hexdigest()
    )
    identity_map = RuleIdentityMap.load(default_identity_map_path())

    with tempfile.TemporaryDirectory(prefix="l9-source-evaluation-") as directory:
        workspace = Path(directory)
        environment = _private_environment(workspace)
        provider = _PrivateSemgrepProvider(
            identity_map=identity_map, environment=environment
        )
        try:
            provider_version = provider.detect_version()
        except Exception:  # a hung or unlaunchable `semgrep --version`: the
            # runner then reports the undetectable version as a configuration
            # failure.
            provider_version = None
        document = workspace / _TREE / normalized_path
        document.parent.mkdir(parents=True)
        document.write_bytes(encoded)

        profile_arguments: list[str] = []
        for config in registry:
            profile_arguments.extend(("--config", config))
        for index, source in enumerate(packaged_files):
            name = f"profile-{index:02d}-{source.name}"
            shutil.copyfile(source, workspace / name)
            profile_arguments.extend(("--config", f"../{name}"))
        profile = _run(
            provider,
            workspace=workspace,
            path=normalized_path,
            report=_PROFILE_REPORT,
            arguments=tuple(profile_arguments),
            snapshot_id=snapshot_id,
            provider_version=provider_version,
            timeout_seconds=timeout_seconds,
            output_size_limit_bytes=output_size_limit_bytes,
            environment=environment,
        )
        evidence = list(profile.evidence)
        findings = list(profile.findings)
        failures = list(profile.failures)
        limitations = list(profile.limitations)
        complete, notes = _complete(
            profile, workspace / _PROFILE_REPORT, f"profile {ruleset}"
        )
        limitations.extend(notes)
        # Listed only for a complete profile run: after a failure, a timeout
        # or a Semgrep error nothing is claimed to have been evaluated.
        evaluated_rules = (
            _evaluated_rules(
                _packaged_rule_identities(packaged_files, language, identity_map),
                workspace / _PROFILE_REPORT,
                normalized_path,
            )
            if complete
            else ()
        )

        if pack is not None:
            pack_arguments: list[str] = []
            for name in sorted(pack.rule_files):
                written = f"pack-{name}"
                (workspace / written).write_bytes(pack.rule_files[name])
                pack_arguments.extend(("--config", f"../{written}"))
            pack_result = _run(
                provider,
                workspace=workspace,
                path=normalized_path,
                report=_PACK_REPORT,
                arguments=tuple(pack_arguments),
                snapshot_id=snapshot_id,
                provider_version=provider_version,
                timeout_seconds=timeout_seconds,
                output_size_limit_bytes=output_size_limit_bytes,
                environment=environment,
            )
            evidence.extend(
                _with_pack(record, pack, pack.sha256) for record in pack_result.evidence
            )
            findings.extend(
                _with_pack(record, pack, pack.sha256) for record in pack_result.findings
            )
            failures.extend(pack_result.failures)
            limitations.extend(pack_result.limitations)
            pack_complete, notes = _complete(
                pack_result,
                workspace / _PACK_REPORT,
                f"pack {pack.pack_id}@{pack.pack_version}",
            )
            limitations.extend(notes)
            if not pack_complete:
                complete = False
                limitations.append(
                    f"pack {pack.pack_id}@{pack.pack_version}: execution incomplete "
                    f"(coverage {pack_result.coverage.status.value}, "
                    f"{len(pack_result.failures)} failure(s)); profile findings kept"
                )

    if not complete and not limitations:
        limitations.append(
            f"evaluation of {normalized_path} with {ruleset} is incomplete: "
            + f"{profile.coverage.provider_id} coverage {profile.coverage.status.value}"
        )
    return SourceEvaluation(
        path=normalized_path,
        content_sha256=content_sha256,
        snapshot_id=snapshot_id,
        ruleset=ruleset,
        provider_version=provider_version,
        evidence=tuple(evidence),
        findings=tuple(findings),
        coverage=profile.coverage,
        failures=tuple(failures),
        limitations=tuple(dict.fromkeys(limitations)),
        complete=complete,
        evaluated_rules=evaluated_rules,
    )

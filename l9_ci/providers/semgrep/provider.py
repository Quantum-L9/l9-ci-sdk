"""Semgrep JSON provider adapter."""

from __future__ import annotations
import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any, Mapping, Sequence
from l9_ci.contracts import (
    Confidence,
    Coverage,
    CoverageStatus,
    EvidenceRecord,
    Finding,
    ProviderFailure,
    ProviderFailureType,
    Severity,
    SourceLocation,
)
from l9_ci.contracts.subjects import (
    strip_absolute_paths,
    subject_reason,
    text_tail,
)
from l9_ci.identity import RuleIdentityMap, resolve_rule_identity
from l9_ci.providers import (
    NetworkRequirement,
    ProviderExecutionRequest,
    ProviderExecutionResult,
    ProviderMetadata,
    ProviderNormalizationContext,
    ProviderNormalizationResult,
    ProviderState,
)
from l9_ci.providers.spi import END_OF_OPTIONS

from .identities import (
    build_evidence_id,
    build_finding_fingerprint,
    build_finding_id,
)
from .report import validate_semgrep_report
from .versioning import require_supported_semgrep_version

_SEVERITY_MAP: dict[str, Severity] = {
    "ERROR": Severity.HIGH,
    "WARNING": Severity.MEDIUM,
    "INFO": Severity.INFORMATIONAL,
    "INVENTORY": Severity.INFORMATIONAL,
    "EXPERIMENT": Severity.UNKNOWN,
    "CRITICAL": Severity.CRITICAL,
    "HIGH": Severity.HIGH,
    "MEDIUM": Severity.MEDIUM,
    "LOW": Severity.LOW,
}

# Semgrep prefixes the check_id of a rule loaded from a local config with the
# config's location (the ``--config`` path, dotted). For the SDK-packaged
# ruleset that prefix is the SDK's own checkout/install location, so the same
# rule reports a different check_id at every absolute path. The packaged
# ruleset path is the one stable suffix that must survive: strip everything
# before it so the id is identical across checkouts. Any other check_id (a
# registry rule, a consumer rule, or a bare rule id) has no marker and is
# returned unchanged.
_PACKAGED_RULESET_ID_MARKER = "l9_ci.rulesets.semgrep."


def _normalize_provider_rule_id(check_id: str) -> str:
    """Return ``check_id`` with a location-dependent config-path prefix removed.

    ``l9-ci semgrep run`` passes the packaged ruleset directory as an absolute
    ``--config`` path, so Semgrep renders the rule id as
    ``<checkout>...l9_ci.rulesets.semgrep.<language>.<rule>``. Keep only the
    stable ``l9_ci.rulesets.semgrep.`` suffix; a check_id without that marker
    is returned unchanged.
    """
    index = check_id.rfind(_PACKAGED_RULESET_ID_MARKER)
    if index == -1:
        return check_id
    return check_id[index:]


class SemgrepProvider:
    """Semgrep Community Edition JSON adapter."""

    def __init__(
        self,
        *,
        identity_map: RuleIdentityMap | None = None,
    ) -> None:
        self._identity_map = identity_map

    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            provider_id="semgrep",
            display_name="Semgrep",
            adapter_version="1.0.0",
            state=ProviderState.EXPERIMENTAL,
            supported_report_formats=("semgrep-json",),
            execution_support=True,
            import_support=True,
            network_requirement=NetworkRequirement.OPTIONAL,
            default_required=False,
        )

    def detect(self, repository_root: Path) -> bool:
        del repository_root
        return shutil.which("semgrep") is not None

    def detect_version(self) -> str | None:
        executable = shutil.which("semgrep")
        if executable is None:
            return None
        completed = subprocess.run(
            [executable, "--version"],
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )
        if completed.returncode != 0:
            return None
        version = completed.stdout.strip() or completed.stderr.strip()
        return version or None

    def validate_configuration(
        self,
        repository_root: Path,
    ) -> Sequence[str]:
        errors: list[str] = []
        if not repository_root.exists():
            errors.append(
                "repository root does not exist: "
                + strip_absolute_paths(str(repository_root))
            )
        elif not repository_root.is_dir():
            errors.append(
                "repository root is not a directory: "
                + strip_absolute_paths(str(repository_root))
            )
        version = self.detect_version()
        if version is not None:
            try:
                require_supported_semgrep_version(version)
            except ValueError as exc:
                errors.append(str(exc))
        return tuple(errors)

    def build_execution_plan(
        self,
        request: ProviderExecutionRequest,
    ) -> Sequence[str]:
        # ``execute()`` runs this command with cwd=repository_root, so the
        # scan target must stay relative ("."). Passing the resolved
        # absolute repository_root here makes semgrep echo absolute paths
        # in its JSON output, which then fails downstream repository-
        # relative path normalization (l9_ci.contracts.source).
        executable = shutil.which("semgrep") or "semgrep"
        return (
            executable,
            "scan",
            "--json-output",
            str(request.output_path),
            *request.arguments,
            # Every target follows the end-of-options marker, so a target
            # name taken from the repository under analysis is always a path
            # to Semgrep, never an option, whatever it starts with. Explicit
            # file targets (a required run's declared scope) are never
            # filtered by .semgrepignore; "." is expanded through it.
            END_OF_OPTIONS,
            *(request.targets or (".",)),
        )

    def execute(
        self,
        request: ProviderExecutionRequest,
    ) -> ProviderExecutionResult:
        request.output_path.parent.mkdir(parents=True, exist_ok=True)
        command = list(self.build_execution_plan(request))
        environment = {
            key: value
            for key, value in os.environ.items()
            if key in {"PATH", "HOME", "TMPDIR", "TEMP", "TMP"}
        }
        environment.update(request.environment)
        try:
            # `command` is the argv list built by build_execution_plan:
            #   - the resolved semgrep executable, "scan" and --json-output;
            #   - the caller's options (SDK-built --config, --exclude, budget
            #     and nosem flags, plus any --extra-config the CLI caller
            #     passed);
            #   - END_OF_OPTIONS, then the scan targets.
            # Targets may come from the repository under analysis (tracked
            # file names). ProviderExecutionRequest refuses NUL, an absolute
            # or parent-relative target, a leading "-" and a stray "--" in
            # the options; the declared scope rewrites "-x" to "./-x"; and
            # the end-of-options marker keeps any target from being read as
            # an option. It runs as a list with no shell, and the
            # environment is reduced to a fixed allowlist above. Required
            # central runs disable inline suppressions, so none is used here
            # (the waiver for the Django `request`-parameter heuristic that
            # matches this method is a central decision).
            completed = subprocess.run(
                command,
                cwd=request.repository_root,
                env=environment,
                capture_output=True,
                text=True,
                timeout=request.timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            return ProviderExecutionResult(
                exit_code=-1,
                report_path=(
                    request.output_path if request.output_path.exists() else None
                ),
                # text=True guarantees str, but TimeoutExpired types these as
                # bytes | str | None; narrow to str for the result contract.
                stdout=exc.stdout if isinstance(exc.stdout, str) else "",
                stderr=exc.stderr if isinstance(exc.stderr, str) else "",
                timed_out=True,
            )
        except OSError as exc:
            # Missing/unlaunchable executable must surface as a structured
            # execution failure (fail-closed), not an unhandled exception
            # escaping the bounded runner (DWA-002).
            return ProviderExecutionResult(
                exit_code=-1,
                report_path=None,
                stdout="",
                stderr=f"failed to launch semgrep: {exc}",
            )
        stdout = completed.stdout
        stderr = completed.stderr
        output_size = len(stdout.encode()) + len(stderr.encode())
        if request.output_path.exists():
            output_size += request.output_path.stat().st_size
        if output_size > request.output_size_limit_bytes:
            return ProviderExecutionResult(
                exit_code=completed.returncode,
                report_path=(
                    request.output_path if request.output_path.exists() else None
                ),
                stdout=stdout[:4096],
                stderr=stderr[:4096],
                output_limit_exceeded=True,
            )
        return ProviderExecutionResult(
            exit_code=completed.returncode,
            report_path=(request.output_path if request.output_path.exists() else None),
            stdout=stdout,
            stderr=stderr,
        )

    def execution_failure(
        self,
        result: ProviderExecutionResult,
        *,
        required: bool,
        provider_version: str | None,
    ) -> ProviderFailure | None:
        if result.timed_out:
            return ProviderFailure(
                provider_id="semgrep",
                provider_version=provider_version,
                failure_type=ProviderFailureType.TIMEOUT,
                message=f"Semgrep execution timed out: {text_tail(result.stderr)}",
                required=required,
                fatal=required,
            )
        if result.output_limit_exceeded:
            return ProviderFailure(
                provider_id="semgrep",
                provider_version=provider_version,
                failure_type=ProviderFailureType.OUTPUT_LIMIT_EXCEEDED,
                message=(
                    "Semgrep output exceeded the configured limit "
                    f"(exit {result.exit_code}): {text_tail(result.stderr)}"
                ),
                required=required,
                fatal=required,
                exit_code=result.exit_code,
            )
        if result.report_path is None:
            return ProviderFailure(
                provider_id="semgrep",
                provider_version=provider_version,
                failure_type=ProviderFailureType.REPORT_MISSING,
                message=(
                    f"Semgrep did not produce a report (exit {result.exit_code}): "
                    f"{text_tail(result.stderr)}"
                ),
                required=required,
                fatal=required,
                exit_code=result.exit_code,
            )
        if result.exit_code not in {0, 1}:
            return ProviderFailure(
                provider_id="semgrep",
                provider_version=provider_version,
                failure_type=ProviderFailureType.EXECUTION_ERROR,
                message=(
                    f"Semgrep exited unsuccessfully with code {result.exit_code}: "
                    f"{text_tail(result.stderr)}"
                ),
                required=required,
                fatal=required,
                exit_code=result.exit_code,
            )
        return None

    def import_report(
        self,
        report_path: Path,
    ) -> Mapping[str, Any]:
        try:
            payload = json.loads(report_path.read_text(encoding="utf-8"))
        except FileNotFoundError as exc:
            raise ValueError(f"Semgrep report not found: …/{report_path.name}") from exc
        except json.JSONDecodeError as exc:
            raise ValueError(
                f"Semgrep report is not valid JSON: …/{report_path.name}: {exc.msg}"
            ) from exc
        if not isinstance(payload, Mapping):
            raise ValueError(
                f"Semgrep report root must be an object: …/{report_path.name} holds "
                f"{type(payload).__name__}"
            )
        return payload

    def validate_report_shape(
        self,
        report: Mapping[str, Any],
    ) -> Sequence[str]:
        return validate_semgrep_report(report).errors

    def normalize(
        self,
        report: Mapping[str, Any],
        context: ProviderNormalizationContext,
    ) -> ProviderNormalizationResult:
        validation = validate_semgrep_report(report)
        if not validation.valid:
            failure = ProviderFailure(
                provider_id="semgrep",
                provider_version=context.provider_version,
                failure_type=ProviderFailureType.REPORT_MALFORMED,
                message=subject_reason(
                    "Semgrep report failed structural validation", validation.errors
                ),
                required=context.required,
                fatal=context.required,
                diagnostics={"errors": list(validation.errors)},
            )
            return ProviderNormalizationResult(
                evidence=(),
                findings=(),
                coverage=Coverage(
                    provider_id="semgrep",
                    status=CoverageStatus.FAILED,
                    files_considered=0,
                    files_analyzed=0,
                    limitations=validation.errors,
                ),
                failures=(failure,),
                limitations=validation.errors,
            )
        evidence_records: list[EvidenceRecord] = []
        findings: list[Finding] = []
        limitations: list[str] = []
        failures: list[ProviderFailure] = []
        results = report.get("results", [])
        for result in results:
            assert isinstance(result, Mapping)
            provider_rule_id = _normalize_provider_rule_id(str(result["check_id"]))
            extra = result["extra"]
            assert isinstance(extra, Mapping)
            message = str(extra["message"])
            provider_fingerprint = _optional_string(
                extra.get("fingerprint") or result.get("fingerprint")
            )
            location = _source_location(result)
            metadata = extra.get("metadata", {})
            if not isinstance(metadata, Mapping):
                metadata = {}
            trusted_canonical_rule_id = _trusted_canonical_rule_id(metadata)
            identity = resolve_rule_identity(
                provider_id="semgrep",
                provider_rule_id=provider_rule_id,
                trusted_canonical_rule_id=trusted_canonical_rule_id,
                identity_map=self._identity_map,
            )
            severity, severity_limitation = _normalize_severity(extra.get("severity"))
            finding_limitations: list[str] = []
            if severity_limitation:
                finding_limitations.append(severity_limitation)
                limitations.append(severity_limitation)
            if not identity.resolved:
                unresolved_message = (
                    f"canonical rule identity unresolved for {provider_rule_id}"
                )
                finding_limitations.append(unresolved_message)
                limitations.append(unresolved_message)
            evidence_id = build_evidence_id(
                snapshot_id=context.snapshot_id,
                provider_rule_id=provider_rule_id,
                location=location,
                provider_fingerprint=provider_fingerprint,
                message=message,
            )
            fingerprint = build_finding_fingerprint(
                provider_rule_id=provider_rule_id,
                location=location,
                provider_fingerprint=provider_fingerprint,
                message=message,
            )
            finding_id = build_finding_id(
                snapshot_id=context.snapshot_id,
                fingerprint=fingerprint,
            )
            safe_metadata = _safe_metadata(metadata)
            evidence_records.append(
                EvidenceRecord(
                    evidence_id=evidence_id,
                    snapshot_id=context.snapshot_id,
                    provider_id="semgrep",
                    provider_version=context.provider_version,
                    provider_rule_id=provider_rule_id,
                    canonical_rule_id=identity.canonical_rule_id,
                    evidence_type="static-analysis-match",
                    message=message,
                    severity=severity,
                    confidence=Confidence.UNKNOWN,
                    locations=(location,),
                    provider_fingerprint=provider_fingerprint,
                    identifiers={
                        "semgrep_check_id": provider_rule_id,
                    },
                    attributes={
                        "provider_severity": extra.get("severity"),
                        "metadata": safe_metadata,
                        "identity_resolution_status": identity.status.value,
                        "identity_mapping_version": identity.mapping_version,
                    },
                    limitations=tuple(finding_limitations),
                )
            )
            findings.append(
                Finding(
                    finding_id=finding_id,
                    snapshot_id=context.snapshot_id,
                    provider_id="semgrep",
                    provider_rule_id=provider_rule_id,
                    canonical_rule_id=identity.canonical_rule_id,
                    category=_category(metadata),
                    message=message,
                    evidence_ids=(evidence_id,),
                    locations=(location,),
                    fingerprint=fingerprint,
                    severity=severity,
                    confidence=Confidence.UNKNOWN,
                    attributes={
                        "semgrep_check_id": provider_rule_id,
                        "identity_resolution_status": identity.status.value,
                    },
                    limitations=tuple(finding_limitations),
                )
            )
        # TOTAL identity loss: the run produced findings, identity resolution
        # was configured (an identity map is loaded), and none of them bound to
        # a canonical identity. The run then cannot attribute a single finding,
        # so coverage is PARTIAL and a required run's gate is INCOMPLETE, never
        # PASS. A mix of resolved and unresolved findings is not identity loss:
        # the resolved findings still anchor the run, and suite fixtures rely on
        # that mix staying COMPLETE.
        total_identity_loss = (
            self._identity_map is not None
            and bool(findings)
            and not any(finding.canonical_rule_id is not None for finding in findings)
        )
        if total_identity_loss:
            limitations.append(
                "total identity loss: none of the "
                f"{len(findings)} finding(s) could be bound to a canonical "
                "rule identity"
            )
        # Rule/file pairs Semgrep started but did not finish (a timeout, out of
        # memory, stack overflow). Semgrep reports them at level=warn, and they
        # stay non-fatal, but that rule never evaluated that file: coverage is
        # not complete, so a required provider's gate cannot pass on it.
        incomplete_pairs: set[tuple[str, str, str]] = set()
        report_errors = report.get("errors", [])
        if isinstance(report_errors, Sequence) and not isinstance(
            report_errors,
            str | bytes,
        ):
            for index, report_error in enumerate(report_errors):
                message = _semgrep_error_message(report_error, index)
                limitations.append(message)
                pair = _incomplete_analysis_pair(report_error)
                if pair is not None:
                    incomplete_pairs.add(pair)
                if not _semgrep_error_is_fatal(report_error):
                    continue
                failures.append(
                    ProviderFailure(
                        provider_id="semgrep",
                        provider_version=context.provider_version,
                        failure_type=ProviderFailureType.EXECUTION_ERROR,
                        message=message,
                        required=context.required,
                        fatal=context.required,
                        diagnostics={
                            "report_error_index": index,
                            "semgrep_level": _semgrep_error_level(report_error),
                        },
                    )
                )
        (
            considered_paths,
            analyzed_paths,
            coverage_limitations,
            coverage_verified,
        ) = _coverage_paths(
            report,
            findings,
        )
        limitations.extend(coverage_limitations)
        # A declared target of a language this run analysed, which Semgrep did
        # not scan, was never analyzed: it counts as considered, not analyzed,
        # and coverage cannot be COMPLETE without it. A required central run
        # declares every tracked file, so targets of other languages (README,
        # LICENSE, JSON in a Python run) are not reconciled; a declared target
        # is reconciled when its suffix belongs to any language the run was
        # asked to analyse (context.languages; when unknown, every language
        # claiming a scanned file), so a suffix two languages share (.js) is
        # never hidden behind the other one.
        run_languages = set(context.languages) or {
            language for path in analyzed_paths for language in _path_languages(path)
        }
        run_suffixes = {
            suffix
            for language in run_languages
            for suffix in _LANGUAGE_SUFFIXES.get(language, ())
        }
        declared_targets = {
            path
            for path in (
                SourceLocation(target).normalized_path
                for target in context.declared_targets
            )
            if _matches_suffix(path, run_suffixes)
        }
        unscanned_targets = sorted(declared_targets - analyzed_paths)
        considered_paths = set(considered_paths) | declared_targets
        if unscanned_targets:
            limitations.append(
                subject_reason(
                    f"{len(unscanned_targets)} of {len(declared_targets)} declared "
                    f"target(s) in the run's languages ({', '.join(sorted(run_languages))}) "
                    "were not scanned by Semgrep and have no coverage",
                    unscanned_targets,
                )
            )
        incomplete_paths = {path for _, path, _ in incomplete_pairs}
        for rule_id, path, error_type in sorted(incomplete_pairs):
            limitations.append(
                f"incomplete analysis: rule {rule_id} did not finish on {path} "
                f"({error_type})"
            )
        analyzed_paths = set(analyzed_paths) - incomplete_paths
        # Coverage is COMPLETE when the report exposed a verified scanned
        # inventory, no fatal report error occurred and every rule finished
        # on every file, and every declared target was scanned. Other
        # warn-level entries stay limitations (honour
        # semgrep level=warn). A rule/file pair that did not finish makes the
        # file not fully analyzed and coverage PARTIAL, so a required
        # provider's gate is INCOMPLETE, never a pass. A zero-finding report
        # with no verified paths.scanned must not present as COMPLETE either.
        if (
            failures
            or not coverage_verified
            or incomplete_pairs
            or unscanned_targets
            or total_identity_loss
        ):
            coverage_status = CoverageStatus.PARTIAL
        else:
            coverage_status = CoverageStatus.COMPLETE
        coverage = Coverage(
            provider_id="semgrep",
            status=coverage_status,
            files_considered=len(considered_paths),
            files_analyzed=len(analyzed_paths),
            limitations=tuple(sorted(set(limitations))),
        )
        return ProviderNormalizationResult(
            evidence=tuple(
                sorted(
                    evidence_records,
                    key=lambda item: item.evidence_id,
                )
            ),
            findings=tuple(
                sorted(
                    findings,
                    key=lambda item: item.finding_id,
                )
            ),
            coverage=coverage,
            failures=tuple(failures),
            limitations=tuple(sorted(set(limitations))),
        )


# File suffixes Semgrep analyzes for each rule language; the same table as
# l9_ci.rulesets.semgrep.consumer._LANGUAGE_SUFFIXES (providers may not import
# rulesets, so tests/providers/semgrep/test_declared_target_coverage.py keeps
# the two equal). ``dockerfile`` is matched by file name.
_LANGUAGE_SUFFIXES: Mapping[str, tuple[str, ...]] = {
    "python": (".py", ".pyi"),
    "javascript": (".js", ".jsx", ".mjs", ".cjs"),
    "typescript": (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"),
    "go": (".go",),
    "java": (".java",),
    "yaml": (".yml", ".yaml"),
    "json": (".json",),
    "bash": (".sh", ".bash"),
    "dockerfile": ("dockerfile",),
}


def _matches_suffix(path: str, suffixes: set[str] | tuple[str, ...]) -> bool:
    """Whether Semgrep's suffix table maps ``path`` through one of ``suffixes``.

    A dotted entry is a file suffix; a bare one (``dockerfile``) a file name.
    """
    name = path.rsplit("/", 1)[-1].lower()
    return any(
        name.endswith(suffix) if suffix.startswith(".") else name == suffix
        for suffix in suffixes
    )


def _path_languages(path: str) -> set[str]:
    """Every language whose Semgrep suffixes map ``path`` (``.js`` is both
    javascript and typescript). A file Semgrep maps to no language (a README,
    LICENSE, ``.pyfixture``) has none and is out of every run's language.
    """
    return {
        language
        for language, suffixes in _LANGUAGE_SUFFIXES.items()
        if _matches_suffix(path, suffixes)
    }


def _coverage_paths(
    report: Mapping[str, Any],
    findings: Sequence[Finding],
) -> tuple[set[str], set[str], tuple[str, ...], bool]:
    """Return (considered, analyzed, limitations, verified).

    ``verified`` is True only when the report exposed a non-empty
    ``paths.scanned`` inventory. Coverage derived from finding locations, a
    ``paths`` object with no ``scanned`` key, or an empty scanned list is
    unverified and must not be represented as COMPLETE.
    """
    limitations: list[str] = []
    report_paths = report.get("paths")
    if isinstance(report_paths, Mapping):
        scanned_raw = report_paths.get("scanned", [])
        skipped_raw = report_paths.get("skipped", [])
        scanned: set[str] = set()
        skipped: set[str] = set()
        if isinstance(scanned_raw, Sequence) and not isinstance(
            scanned_raw, str | bytes
        ):
            for path in scanned_raw:
                if isinstance(path, str):
                    scanned.add(SourceLocation(path).normalized_path)
        if isinstance(skipped_raw, Sequence) and not isinstance(
            skipped_raw, str | bytes
        ):
            for item in skipped_raw:
                if isinstance(item, str):
                    skipped.add(SourceLocation(item).normalized_path)
                elif isinstance(item, Mapping):
                    path = item.get("path")
                    if isinstance(path, str):
                        skipped.add(SourceLocation(path).normalized_path)
        if not scanned:
            limitations.append(
                "Semgrep report paths did not include a verified, non-empty "
                "scanned inventory; coverage cannot be confirmed complete: "
                f"paths.scanned was a {type(scanned_raw).__name__} with no usable "
                f"path, paths.skipped named {len(skipped)}"
            )
            return scanned | skipped, scanned, tuple(limitations), False
        return scanned | skipped, scanned, tuple(limitations), True
    finding_paths = {
        location.normalized_path
        for finding in findings
        for location in finding.locations
    }
    limitations.append(
        "Semgrep report did not expose verified paths.scanned coverage; "
        "coverage was derived from finding paths only: "
        f"{len(finding_paths)} finding path(s)"
    )
    return finding_paths, finding_paths, tuple(limitations), False


def _source_location(result: Mapping[str, Any]) -> SourceLocation:
    start = result["start"]
    end = result["end"]
    assert isinstance(start, Mapping)
    assert isinstance(end, Mapping)
    return SourceLocation(
        normalized_path=str(result["path"]),
        start_line=int(start["line"]),
        start_column=int(start["col"]),
        end_line=int(end["line"]),
        end_column=int(end["col"]),
    )


def _normalize_severity(
    raw: Any,
) -> tuple[Severity, str | None]:
    if not isinstance(raw, str) or not raw.strip():
        return Severity.UNKNOWN, "Semgrep severity was missing"
    normalized = _SEVERITY_MAP.get(raw.upper())
    if normalized is None:
        return (
            Severity.UNKNOWN,
            f"Unmapped Semgrep severity: {raw}",
        )
    return normalized, None


def _trusted_canonical_rule_id(
    metadata: Mapping[str, Any],
) -> str | None:
    l9_metadata = metadata.get("l9")
    if not isinstance(l9_metadata, Mapping):
        return None
    candidate = l9_metadata.get("canonical_rule_id")
    if isinstance(candidate, str) and candidate.strip():
        return candidate.strip()
    return None


def _safe_metadata(
    metadata: Mapping[str, Any],
) -> dict[str, Any]:
    allowed_keys = {
        "category",
        "confidence",
        "cwe",
        "impact",
        "likelihood",
        "owasp",
        "references",
        "technology",
        "vulnerability_class",
    }
    return {key: metadata[key] for key in sorted(allowed_keys) if key in metadata}


def _category(metadata: Mapping[str, Any]) -> str:
    category = metadata.get("category")
    if isinstance(category, str) and category.strip():
        return category.strip().lower().replace(" ", "-")
    vulnerability_class = metadata.get("vulnerability_class")
    if isinstance(vulnerability_class, Sequence) and not isinstance(
        vulnerability_class,
        str | bytes,
    ):
        first = next(
            (
                item
                for item in vulnerability_class
                if isinstance(item, str) and item.strip()
            ),
            None,
        )
        if first:
            return first.strip().lower().replace(" ", "-")
    return "static-analysis"


def _semgrep_error_level(error: Any) -> str | None:
    if isinstance(error, Mapping):
        level = error.get("level")
        if isinstance(level, str) and level.strip():
            return level.strip().lower()
    return None


# Semgrep error types that mean a rule started on a file and did not finish.
# Semgrep renders all of them at level=warn (semgrep Core_error.ml
# severity_of_error); the JSON entry names the rule (`rule_id`) and the file
# (`path`). Other warn-level types (parse errors, too many matches) are kept
# as limitations without changing coverage.
_INCOMPLETE_ANALYSIS_ERROR_TYPES = frozenset(
    {"Timeout", "FixpointTimeout", "OutOfMemory", "StackOverflow"}
)


def _incomplete_analysis_pair(error: Any) -> tuple[str, str, str] | None:
    """Return (rule_id, path, type) for a rule that did not finish on a file."""
    if not isinstance(error, Mapping):
        return None
    error_type = error.get("type")
    if not isinstance(error_type, str) or error_type not in (
        _INCOMPLETE_ANALYSIS_ERROR_TYPES
    ):
        return None
    rule_id = _optional_string(error.get("rule_id")) or "<unknown rule>"
    path = _optional_string(error.get("path")) or "<unknown path>"
    return rule_id, path, error_type


def _semgrep_error_is_fatal(error: Any) -> bool:
    """Honour semgrep's own `level`. Missing/unrecognised → fail closed."""
    level = _semgrep_error_level(error)
    return level != "warn"


def _semgrep_error_message(error: Any, index: int) -> str:
    if isinstance(error, Mapping):
        message = error.get("message")
        if isinstance(message, str) and message.strip():
            return f"Semgrep report error: {message.strip()}"
        error_type = error.get("type")
        if isinstance(error_type, str) and error_type.strip():
            return f"Semgrep report error: {error_type.strip()}"
    return f"Semgrep report contained error entry {index}"


def _optional_string(value: Any) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None

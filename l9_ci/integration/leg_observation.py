"""Project Core's nightly leg evidence into three observations.

The input is Core's `l9.core-leg-evidence/v1` (Quantum-L9/l9-ci-core
`docs/leg-evidence.md`): the exit code of each lint command of the
repository's own `check` phase, and what is known about its Gate SDK
dependency. Core owns that contract; the SDK validates against a
content-identical copy (`schemas/external`).

Like the other projectors these take no status. Each status is derived from the
measured facts, and only a demonstrated result becomes `passed` or `failed`:

- `l9.lint`: every lint command exited 0, or one reported findings. A type
  check is never lint: it is listed in the evidence and read by nothing here.
- `l9.transport-packet`: the repository's tests that use the Gate SDK ran and
  passed against the version its lock names, or one of them failed.
- `l9.gate-sdk-alignment`: the locked Gate SDK is the current release, or not.

`skipped` with the marker `NOT_APPLICABLE_MARKERS` names means the check does
not apply to the repository. Only two facts allow it: no manifest declares the
SDK, or (alignment only) the repository is the SDK. An unreadable manifest is
`error`, never not-applicable. Everything else unproven is `error`, which
Assurance reads as indeterminate.
"""

from __future__ import annotations

import hashlib
import json
from importlib.resources import files
from pathlib import Path
from typing import Any, Callable, Mapping

from jsonschema import Draft202012Validator

from l9_ci.integration.observation import build_observation

LEG_EVIDENCE_SCHEMA = "l9.core-leg-evidence/v1"
LEG_EVIDENCE_MEDIA_TYPE = "application/vnd.l9.core-leg-evidence+json"
_SCHEMA_FILE = "core-leg-evidence.v1.schema.json"

#: Exit codes that mean "the tool ran and reported findings". Any other
#: non-zero code is a tool or configuration error, never a lint failure.
_FINDINGS_EXIT = {"ruff": 1, "biome": 1, "eslint": 1, "prettier": 1}

#: `extensions[check id]` on a `skipped` observation whose check does not apply
#: to the repository, by the fact that proves it. Assurance reads not-applicable
#: from this explicit marker only, never from a missing observation.
NOT_APPLICABLE_MARKERS: Mapping[str, Mapping[str, str]] = {
    "none": {"applicability": "not_applicable", "basis": "no_gate_sdk_dependency"},
    "defines": {"applicability": "not_applicable", "basis": "defines_gate_sdk"},
}

Derived = tuple[str, str, Mapping[str, str] | None]


def validate_core_leg_evidence(evidence: Mapping[str, Any]) -> None:
    """Raise ValueError unless ``evidence`` conforms to Core's v1 contract."""
    if evidence.get("schema") != LEG_EVIDENCE_SCHEMA:
        raise ValueError(
            f"unsupported leg evidence schema {evidence.get('schema')!r}; "
            f"this projector reads {LEG_EVIDENCE_SCHEMA} only"
        )
    text = (
        files("l9_ci")
        .joinpath("schemas", "external", _SCHEMA_FILE)
        .read_text(encoding="utf-8")
    )
    errors = sorted(
        Draft202012Validator(json.loads(text)).iter_errors(dict(evidence)),
        key=lambda error: list(error.absolute_path),
    )
    if errors:
        rendered = "\n".join(
            f"- {'/'.join(str(p) for p in e.absolute_path) or '<root>'}: {e.message}"
            for e in errors
        )
        raise ValueError(f"core leg evidence validation failed:\n{rendered}")


def leg_lint_status(evidence: Mapping[str, Any]) -> Derived:
    """The `l9.lint` status the measured lint commands demonstrate, and why."""
    lint = evidence["lint"]
    if lint["status"] != "known":
        return "error", f"lint was not measured: {lint['reason']}", None
    commands = lint["commands"]
    if not commands:
        return "error", "the check phase runs no lint command", None
    broken = [
        c for c in commands if c["exit"] not in (0, _FINDINGS_EXIT.get(c["tool"]))
    ]
    if broken:
        first = broken[0]
        return "error", f"{first['tool']} did not finish (exit {first['exit']})", None
    failing = [c for c in commands if c["exit"] != 0]
    if failing:
        if lint["workspace_changed"] is not False:
            return (
                "error",
                f"{failing[0]['tool']} reported findings in a workspace that "
                "differs from the tested revision",
                None,
            )
        return "failed", f"{len(failing)} lint command(s) reported findings", None
    return "passed", f"{len(commands)} lint command(s) reported no finding", None


def _same(one: Mapping[str, Any], other: Mapping[str, Any]) -> bool | None:
    """Whether both name one Gate SDK build; None when that cannot be told.

    Every coordinate both sides know must agree: a lock that names the current
    version at another commit is not the release.
    """
    known = [k for k in ("version", "commit") if None not in (one[k], other[k])]
    return all(one[k] == other[k] for k in known) if known else None


def _dependency(evidence: Mapping[str, Any]) -> Derived | None:
    """The status the dependency alone decides, or None when the SDK is used."""
    dependency = evidence["gate_sdk"]["dependency"]
    if dependency["status"] == "none":
        return (
            "skipped",
            "no manifest declares the Gate SDK",
            NOT_APPLICABLE_MARKERS["none"],
        )
    if dependency["status"] == "unreadable":
        return "error", f"a manifest is unreadable: {dependency['reason']}", None
    return None


def leg_transport_packet_status(evidence: Mapping[str, Any]) -> Derived:
    """The `l9.transport-packet` status the packet tests demonstrate, and why."""
    decided = _dependency(evidence)
    if decided is not None:
        return decided
    sdk = evidence["gate_sdk"]
    tests = sdk["packet_tests"]
    if tests["status"] != "known":
        return "error", f"the packet tests were not measured: {tests['reason']}", None
    if tests["failed"]:
        return "failed", f"{tests['failed']} packet test(s) failed", None
    if tests["executed"] == 0:
        return "error", "no test that uses the Gate SDK was executed", None
    if sdk["dependency"]["status"] == "declared":
        if sdk["installed"]["version"] is None:
            return "error", "the Gate SDK version under test is unknown", None
        # No lock (`None`) leaves the installed version as the one that counts.
        if _same(sdk["locked"], sdk["installed"]) is False:
            return (
                "error",
                "the tests ran against a Gate SDK the lock does not name",
                None,
            )
    return "passed", f"{tests['executed']} packet test(s) executed, none failed", None


def leg_gate_sdk_alignment_status(evidence: Mapping[str, Any]) -> Derived:
    """The `l9.gate-sdk-alignment` status the two versions demonstrate, and why."""
    decided = _dependency(evidence)
    if decided is not None:
        return decided
    sdk = evidence["gate_sdk"]
    if sdk["dependency"]["status"] == "defines":
        return (
            "skipped",
            "the repository is the Gate SDK",
            NOT_APPLICABLE_MARKERS["defines"],
        )
    locked, release = sdk["locked"], sdk["release"]
    same = _same(locked, release)
    if same is None:
        unknown = locked if locked["reason"] else release
        return "error", f"the versions cannot be compared: {unknown['reason']}", None
    named = locked["version"] or locked["commit"]
    if not same:
        return "failed", f"Gate SDK {named} is locked, not {release['version']}", None
    return "passed", f"Gate SDK {release['version']} is locked and current", None


LEG_CHECKS: Mapping[str, Callable[[Mapping[str, Any]], Derived]] = {
    "l9.lint": leg_lint_status,
    "l9.transport-packet": leg_transport_packet_status,
    "l9.gate-sdk-alignment": leg_gate_sdk_alignment_status,
}


def project_leg_observation(
    evidence_path: Path,
    *,
    check_id: str,
    repository: str,
    revision: str,
    configuration_digest: str,
    run_id: str,
    attempt: int,
    started_at: str,
    completed_at: str,
    mode: str | None = None,
    source_path: str | None = None,
) -> dict[str, Any]:
    """Build the ``check_id`` observation from a Core leg evidence file."""
    derive = LEG_CHECKS.get(check_id)
    if derive is None:
        raise ValueError(f"leg evidence does not support check {check_id!r}")
    raw = Path(evidence_path).read_bytes()
    evidence = json.loads(raw)
    if not isinstance(evidence, dict):
        raise ValueError("core leg evidence must be a JSON object")
    validate_core_leg_evidence(evidence)
    if revision.strip().lower() != evidence["revision"]:
        raise ValueError("revision does not match the evidence's revision")
    if repository != evidence["repository"]:
        raise ValueError("repository does not match the evidence's repository")
    if str(run_id) != evidence["run_id"] or attempt != evidence["run_attempt"]:
        raise ValueError("run id or attempt does not match the evidence's run")

    status, _reason, marker = derive(evidence)
    artifact: dict[str, Any] = {
        "name": "core-leg-evidence",
        "digest": {"algorithm": "sha256", "value": hashlib.sha256(raw).hexdigest()},
        "mediaType": LEG_EVIDENCE_MEDIA_TYPE,
    }
    if source_path:
        source = Path(source_path)
        if source.is_absolute() or ".." in source.parts:
            raise ValueError("source_path must be repository-relative")
        artifact["path"] = source.as_posix()

    from l9_ci import __version__

    return build_observation(
        producer_version=__version__,
        repository=repository,
        revision=evidence["revision"],
        check_id=check_id,
        configuration_digest=configuration_digest,
        run_id=evidence["run_id"],
        attempt=evidence["run_attempt"],
        status=status,
        started_at=started_at,
        completed_at=completed_at,
        artifacts=(artifact,),
        mode=mode,
        extensions=None if marker is None else {check_id: dict(marker)},
    )

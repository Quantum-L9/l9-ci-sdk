"""Project a Core Analyze receipt into the `l9.tests` observation.

The input is Core's `l9.core-analyze-receipt/v4`, the one machine-readable
record of what the required check's test phase did at a revision
(Quantum-L9/l9-ci-core `docs/analyze-receipt.md`). Core owns that contract;
the SDK validates against a content-identical copy (`schemas/external`) and reads
it, never extends it.

Like the other projectors, this takes no status. The status is derived from
the receipt, and only demonstrated results become `passed` or `failed`:

- `passed`: Core's verdict is `pass`, every receipt obligation is satisfied,
  collection is complete, and the measured test phase's counts are known with
  at least one test executed and no failure or error. The verdict alone is
  never enough: the receipt's own facts must agree with it.
- `skipped`: the same, but the phase executed no test (a scope of `none`).
  A run that executed nothing has not shown that tests pass. This includes
  Core's authoritative empty selection (Core #575/#588): verdict `pass`, the
  scope tool selected no test, the test phase recorded `not_run` with known
  zero counts and complete scoped collection with nothing expected.
- `failed`: the test phase itself failed (its status is `fail`, or its known
  counts carry a failure or error). This is a demonstrated test failure.
- `error`: everything else -- `incomplete`, `unknown` and `cancelled`
  verdicts, a job that failed outside the test phase, an omission-gate
  failure with no failing test, or a `pass` verdict that the receipt's own
  facts do not support. Assurance reads `error` as indeterminate, never pass.

A receipt that does not validate, names another repository, run or revision
than the caller's, or whose requested and tested revisions differ, raises:
there is no single subject an honest observation could be bound to.

Limitation: the receipt carries no timestamps, so `startedAt`/`completedAt`
are supplied by the caller, as for every other projector.
"""

from __future__ import annotations

import hashlib
import json
from importlib.resources import files
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, Mapping

from jsonschema import Draft202012Validator

from l9_ci.integration.observation import build_observation

RECEIPT_SCHEMA = "l9.core-analyze-receipt/v4"
RECEIPT_MEDIA_TYPE = "application/vnd.l9.core-analyze-receipt+json"
_RECEIPT_SCHEMA_FILE = "core-analyze-receipt.v4.schema.json"
_OBLIGATIONS = (
    "revision_bound",
    "scope_recorded",
    "expected_derived",
    "collection_complete",
    "tests_passed",
)


def validate_core_analyze_receipt(receipt: Mapping[str, Any]) -> None:
    """Raise ValueError unless ``receipt`` conforms to Core's v4 contract."""
    if receipt.get("schema") != RECEIPT_SCHEMA:
        raise ValueError(
            f"unsupported receipt schema {receipt.get('schema')!r}; "
            f"this projector reads {RECEIPT_SCHEMA} only"
        )
    schema_text = (
        files("l9_ci")
        .joinpath("schemas", "external", _RECEIPT_SCHEMA_FILE)
        .read_text(encoding="utf-8")
    )
    validator = Draft202012Validator(json.loads(schema_text))
    errors = sorted(
        validator.iter_errors(dict(receipt)),
        key=lambda error: list(error.absolute_path),
    )
    if errors:
        rendered = "\n".join(
            f"- {'/'.join(str(p) for p in e.absolute_path) or '<root>'}: {e.message}"
            for e in errors
        )
        raise ValueError(f"core analyze receipt validation failed:\n{rendered}")


def _measured_phase(receipt: Mapping[str, Any]) -> Mapping[str, Any] | None:
    # Core's `measured_phase`: the phase completeness names (a declared test
    # phase), else the final phase.
    phases = receipt["phases"]
    if not phases:
        return None
    named = receipt["completeness"]["phase"]
    if named is None:
        return phases[-1]
    return next((p for p in phases if p["phase"] == named), None)


_ZERO_COUNT_KEYS = ("collected", "executed", "passed", "failed", "errored")

#: The producer marker an authoritative empty selection carries (CICV-Q5):
#: `extensions["l9.tests"]`. Assurance satisfies `L9.CI.TESTS` from this
#: explicit marker only, never from a missing or empty list, and reports it
#: under its own reason code so "nothing ran" never reads as "tests passed".
EMPTY_SELECTION_EXTENSION = "l9.tests"
EMPTY_SELECTION_MARKER: Mapping[str, Any] = {
    "selection": "authoritative_empty",
    "executed": 0,
}
_AUTHORITATIVE_EMPTY_REASON = (
    "authoritative empty selection: no test was selected and none ran"
)


def _authoritative_empty_selection(
    receipt: Mapping[str, Any],
    measured: Mapping[str, Any],
    final: Mapping[str, Any],
) -> bool:
    """Core's authoritative empty selection (Core #575/#588, receipt v4).

    The scope tool authoritatively selected no test, the runner skipped the
    test phase and recorded it truthfully as `not_run`, and the receipt
    carries known zero counts and complete scoped collection with nothing
    expected (Core `docs/analyze-receipt.md`, "An authoritative empty
    selection"). Every fact must agree; anything else is not this case. The
    caller has already required verdict `pass`, satisfied obligations, a
    successful job, complete collection and known counts.
    """
    suite = receipt["selected_suite"]
    completeness = receipt["completeness"]
    counts = measured["counts"]
    return (
        suite["action"] == "none"
        and suite["selection"] == "authoritative"
        and completeness["status"] == "complete_scoped"
        and completeness["scope"] == "none"
        and completeness["expected"] == 0
        and measured is final
        and measured["status"] == "not_run"
        and all(counts[key] == 0 for key in _ZERO_COUNT_KEYS)
    )


def receipt_tests_status(receipt: Mapping[str, Any]) -> tuple[str, str]:
    """The `l9.tests` execution status a validated receipt demonstrates, and why."""
    verdict = receipt["verdict"]
    if verdict["result"] == "cancelled":
        return "error", "the Analyze job was cancelled"
    measured = _measured_phase(receipt)
    if measured is None:
        return "error", "the receipt records no measured test phase"
    final = receipt["phases"][-1]
    counts = measured["counts"]
    failures = (counts["failed"] or 0) + (counts["errored"] or 0)
    if measured["status"] == "fail" or final["status"] == "fail" or failures:
        return "failed", f"the test phase {measured['phase']!r} failed"

    if verdict["result"] != "pass":
        return (
            "error",
            f"Core verdict is {verdict['result']!r}, not a demonstrated result",
        )
    obligations = {row["id"]: row["status"] for row in receipt["obligations"]}
    unmet = [name for name in _OBLIGATIONS if obligations.get(name) != "satisfied"]
    if unmet:
        return "error", f"verdict pass with unsatisfied obligations: {', '.join(unmet)}"
    if verdict["job_status"] != "success":
        return "error", f"verdict pass with job status {verdict['job_status']!r}"
    if receipt["completeness"]["complete"] is not True:
        return "error", "verdict pass without complete collection"
    if counts["status"] != "known":
        return "error", f"the test phase {measured['phase']!r} has unknown counts"
    if _authoritative_empty_selection(receipt, measured, final):
        return "skipped", _AUTHORITATIVE_EMPTY_REASON
    if measured["status"] != "pass" or final["status"] != "pass":
        return "error", "verdict pass but a test phase did not pass"
    if counts["executed"] == 0:
        return "skipped", f"the test phase {measured['phase']!r} executed no test"
    return "passed", f"{counts['executed']} test(s) executed with no failure or error"


def _attachment_artifacts(
    receipt: Mapping[str, Any], base: Path | None
) -> list[dict[str, Any]]:
    attachments: list[tuple[str, Mapping[str, Any]]] = []
    for key in ("phases", "test_scope", "expected_tests"):
        item = receipt["raw_report"][key]
        if item is not None:
            attachments.append((key, item))
    measured = _measured_phase(receipt)
    if measured is not None and measured["raw_report"] is not None:
        attachments.append(("sessions", measured["raw_report"]))
    artifacts = []
    for key, item in attachments:
        # The vendored schema admits any string here. A rooted or escaping
        # name would leak a host path into the exported observation once joined
        # to `base` (an absolute right operand discards the left), so refuse it.
        name = item["file"]
        if (
            not name
            or PurePosixPath(name).is_absolute()
            or PureWindowsPath(name).is_absolute()
            or PureWindowsPath(name).drive
            or ".." in PurePosixPath(name.replace("\\", "/")).parts
        ):
            raise ValueError(
                f"receipt attachment {key!r} names a non-relative file {name!r}"
            )
        artifact: dict[str, Any] = {
            "name": f"core-analyze-report-{key.replace('_', '-')}",
            "digest": {"algorithm": "sha256", "value": item["sha256"]},
        }
        if base is not None:
            artifact["path"] = (base / item["file"]).as_posix()
        artifacts.append(artifact)
    return artifacts


def project_tests_observation(
    receipt_path: Path,
    *,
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
    """Build one `l9.tests` observation from a Core Analyze receipt file."""
    raw = Path(receipt_path).read_bytes()
    receipt = json.loads(raw)
    if not isinstance(receipt, dict):
        raise ValueError("core analyze receipt must be a JSON object")
    validate_core_analyze_receipt(receipt)

    tested = receipt["tested_revision"]
    if tested is None:
        raise ValueError("the receipt records no tested revision")
    if receipt["requested_revision"] != tested:
        raise ValueError(
            "the receipt's requested and tested revisions differ; "
            "it does not bind one subject"
        )
    if revision.strip().lower() != tested:
        raise ValueError("revision does not match the receipt's tested_revision")
    if repository != receipt["repository"]:
        raise ValueError("repository does not match the receipt's repository")
    if str(run_id) != str(receipt["run_id"]) or attempt != receipt["run_attempt"]:
        raise ValueError("run id or attempt does not match the receipt's run")

    status, reason = receipt_tests_status(receipt)
    extensions = (
        {EMPTY_SELECTION_EXTENSION: dict(EMPTY_SELECTION_MARKER)}
        if status == "skipped" and reason == _AUTHORITATIVE_EMPTY_REASON
        else None
    )

    receipt_artifact: dict[str, Any] = {
        "name": "core-analyze-receipt",
        "digest": {"algorithm": "sha256", "value": hashlib.sha256(raw).hexdigest()},
        "mediaType": RECEIPT_MEDIA_TYPE,
    }
    base: Path | None = None
    if source_path:
        source = Path(source_path)
        if source.is_absolute() or ".." in source.parts:
            raise ValueError("source_path must be repository-relative")
        receipt_artifact["path"] = source.as_posix()
        base = source.parent

    from l9_ci import __version__

    return build_observation(
        producer_version=__version__,
        repository=repository,
        revision=tested,
        check_id="l9.tests",
        configuration_digest=configuration_digest,
        run_id=str(receipt["run_id"]),
        attempt=receipt["run_attempt"],
        status=status,
        started_at=started_at,
        completed_at=completed_at,
        artifacts=(receipt_artifact, *_attachment_artifacts(receipt, base)),
        mode=mode,
        extensions=extensions,
    )

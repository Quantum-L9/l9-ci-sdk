"""`l9.tests` is projected from Core's Analyze receipt, never asserted.

The three fixtures under tests/fixtures/core_analyze_receipt are genuine
`l9.core-analyze-receipt/v4` receipts, byte-identical to the uploaded Actions
artifacts named in PROVENANCE.json. Every negative case below is DERIVED from
one of them by in-memory mutation; the derived receipt is first shown to still
satisfy Core's schema, so each case tests the projector's semantics rather
than the schema.
"""

from __future__ import annotations

import copy
import hashlib
import inspect
import json
import sys
from pathlib import Path
from typing import Any

import pytest

import l9_ci.__main__ as main_module
from l9_ci.integration import (
    project_tests_observation,
    receipt_tests_status,
    validate_core_analyze_receipt,
    validate_observation,
)

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "core_analyze_receipt"
PASS = FIXTURES / "pass.github-49161992063-1.json"
FAIL = FIXTURES / "fail.cursor-governance-49136809789-1.json"
INCOMPLETE = FIXTURES / "incomplete.l9-ci-sdk-49185204241-1.json"
# A pull-request Analyze run (Core a96f998d, after Core #588) whose scope tool
# authoritatively selected no test: verdict pass, test phase `not_run`.
EMPTY = FIXTURES / "empty.cursor-governance-49626344945-1.json"
DIGEST = "c" * 64
TIMES = dict(started_at="2026-12-13T19:00:00Z", completed_at="2026-12-13T19:10:00Z")


def _load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_bytes())


def _kwargs(receipt: dict[str, Any], **override: Any) -> dict[str, Any]:
    values: dict[str, Any] = dict(
        repository=receipt["repository"],
        revision=receipt["tested_revision"],
        configuration_digest=DIGEST,
        run_id=str(receipt["run_id"]),
        attempt=receipt["run_attempt"],
        **TIMES,
    )
    values.update(override)
    return values


def _project(path: Path, **override: Any) -> dict[str, Any]:
    return project_tests_observation(path, **_kwargs(_load(path), **override))


def _write(tmp_path: Path, receipt: dict[str, Any]) -> Path:
    path = tmp_path / "receipt.json"
    path.write_text(json.dumps(receipt), encoding="utf-8")
    return path


def _derived_status(receipt: dict[str, Any]) -> str:
    validate_core_analyze_receipt(receipt)  # still a valid v4 receipt
    return receipt_tests_status(receipt)[0]


def _unknown_counts() -> dict[str, Any]:
    return {
        "status": "unknown",
        "reason": "the phase did not run",
        "sessions": None,
        "partial": None,
        **{
            key: None
            for key in (
                "collected",
                "executed",
                "passed",
                "failed",
                "errored",
                "skipped",
                "deselected",
            )
        },
    }


def test_fixtures_are_the_recorded_genuine_bytes() -> None:
    provenance = json.loads((FIXTURES / "PROVENANCE.json").read_text("utf-8"))
    for item in provenance["fixtures"]:
        data = (FIXTURES / item["file"]).read_bytes()
        assert hashlib.sha256(data).hexdigest() == item["sha256"]
        validate_core_analyze_receipt(json.loads(data))


def test_vendored_schema_has_the_recorded_core_content() -> None:
    root = Path(__file__).resolve().parents[2] / "l9_ci" / "schemas" / "external"
    provenance = json.loads((root / "PROVENANCE.json").read_text("utf-8"))
    for item in provenance["schemas"]:
        content = json.loads((root / item["file"]).read_bytes())
        canonical = json.dumps(
            content, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode("utf-8")
        assert hashlib.sha256(canonical).hexdigest() == item["canonical_sha256"]


def test_genuine_pass_receipt_projects_passed_and_binds_its_subject() -> None:
    payload = _project(PASS, source_path="receipt/l9-core-analyze-receipt.json")
    validate_observation(payload)
    assert payload["check"]["id"] == "l9.tests"
    assert payload["execution"]["status"] == "passed"
    assert payload["execution"]["runId"] == "49161992063"
    assert payload["subject"]["repository"] == {
        "host": "github.com",
        "owner": "Quantum-L9",
        "name": ".github",
    }
    assert payload["subject"]["revision"]["commit"] == (
        "56e0bb2570e32f45c9df3828348212e1e48f4dcd"
    )
    receipt_artifact = payload["artifacts"][0]
    assert receipt_artifact["name"] == "core-analyze-receipt"
    assert receipt_artifact["digest"]["value"] == (
        hashlib.sha256(PASS.read_bytes()).hexdigest()
    )
    assert receipt_artifact["path"] == "receipt/l9-core-analyze-receipt.json"
    names = {item["name"] for item in payload["artifacts"]}
    assert "core-analyze-report-sessions" in names  # the measured validate phase
    assert payload["summary"]["findingCount"] == 0


def test_projection_is_deterministic() -> None:
    assert _project(PASS) == _project(PASS)


def test_genuine_fail_receipt_projects_failed() -> None:
    payload = _project(FAIL)
    assert payload["execution"]["status"] == "failed"


def test_genuine_incomplete_receipt_never_projects_passed() -> None:
    # Green job, 1025 tests passed, but no declared test roots: Core says
    # incomplete, and so must the observation.
    payload = _project(INCOMPLETE)
    assert payload["execution"]["status"] == "error"


def test_cancelled_is_error() -> None:
    receipt = _load(PASS)
    receipt["verdict"]["result"] = "cancelled"
    receipt["verdict"]["job_status"] = "cancelled"
    assert _derived_status(receipt) == "error"


@pytest.mark.parametrize("result", ["incomplete", "unknown"])
def test_incomplete_and_unknown_verdicts_are_error(result: str) -> None:
    receipt = _load(PASS)
    receipt["verdict"]["result"] = result
    assert _derived_status(receipt) == "error"


def test_pass_verdict_contradicted_by_obligations_is_rejected() -> None:
    # Core's own schema forbids a pass verdict with an unsatisfied obligation,
    # so such a receipt never reaches the status mapping.
    receipt = _load(PASS)
    receipt["obligations"][3]["status"] = "unknown"  # collection_complete
    with pytest.raises(ValueError, match="validation failed"):
        validate_core_analyze_receipt(receipt)


def test_pass_verdict_with_unknown_counts_is_error() -> None:
    receipt = _load(PASS)
    receipt["phases"][1]["counts"] = _unknown_counts()  # the measured phase
    assert _derived_status(receipt) == "error"


def test_pass_verdict_that_executed_nothing_is_skipped() -> None:
    receipt = _load(PASS)
    counts = receipt["phases"][1]["counts"]
    for key in ("collected", "executed", "passed"):
        counts[key] = 0
    assert _derived_status(receipt) == "skipped"


def test_genuine_authoritative_empty_selection_projects_skipped() -> None:
    # Core #588: an authoritative empty selection is receipt v4's pass with
    # nothing run. Nothing ran, so it is not `passed`; the receipt's facts all
    # agree, so it is not `error` either.
    receipt = _load(EMPTY)
    assert receipt["selected_suite"]["action"] == "none"
    assert receipt["phases"][-1]["status"] == "not_run"
    status, reason = receipt_tests_status(receipt)
    assert status == "skipped"
    assert "authoritative empty selection" in reason
    payload = _project(EMPTY)
    validate_observation(payload)
    assert payload["execution"]["status"] == "skipped"
    assert payload["subject"]["revision"]["commit"] == (
        "f66c3b9eccbc657b968e5587fd30a14bf72a2914"
    )
    # CICV-Q5: the explicit producer marker Assurance satisfies L9.CI.TESTS from.
    assert payload["extensions"] == {
        "l9.tests": {"selection": "authoritative_empty", "executed": 0}
    }


@pytest.mark.parametrize(
    "fixture", [PASS, FAIL, INCOMPLETE], ids=["pass", "fail", "incomplete"]
)
def test_only_an_authoritative_empty_selection_carries_the_marker(
    fixture: Path,
) -> None:
    payload = _project(fixture)
    assert "extensions" not in payload


def test_a_skip_that_is_not_an_authoritative_empty_selection_has_no_marker(
    tmp_path: Path,
) -> None:
    # Derived from PASS: a pass verdict whose measured phase executed nothing,
    # but whose scope is not Core's authoritative empty selection.
    receipt = _load(PASS)
    counts = receipt["phases"][1]["counts"]
    for key in ("collected", "executed", "passed"):
        counts[key] = 0
    assert _derived_status(receipt) == "skipped"
    payload = project_tests_observation(_write(tmp_path, receipt), **_kwargs(receipt))
    assert payload["execution"]["status"] == "skipped"
    assert "extensions" not in payload


def test_empty_selection_the_selector_did_not_decide_is_error() -> None:
    # Derived from EMPTY: the same `none` without an authoritative selection.
    receipt = _load(EMPTY)
    receipt["selected_suite"]["selection"] = None
    assert _derived_status(receipt) == "error"


def test_empty_selection_with_a_test_executed_is_not_skipped() -> None:
    # Derived from EMPTY: a `not_run` phase that nonetheless reports a test.
    receipt = _load(EMPTY)
    counts = receipt["phases"][-1]["counts"]
    for key in ("collected", "executed", "passed"):
        counts[key] = 1
    assert _derived_status(receipt) == "error"


def test_empty_selection_with_a_failed_job_is_never_skipped() -> None:
    # Derived from EMPTY: the job failed, so the verdict is no longer pass.
    receipt = _load(EMPTY)
    receipt["verdict"].update(result="fail", job_status="failure")
    receipt["obligations"][4]["status"] = "unsatisfied"
    assert _derived_status(receipt) == "error"


def test_job_failure_outside_the_test_phase_is_error_not_failed() -> None:
    receipt = _load(PASS)
    receipt["phases"][0]["status"] = "fail"  # setup
    for phase in receipt["phases"][1:]:
        phase["status"] = "not_run"
        phase["counts"] = _unknown_counts()
        phase["raw_report"] = None
    receipt["verdict"].update(result="fail", job_status="failure")
    receipt["obligations"][4]["status"] = "unsatisfied"
    assert _derived_status(receipt) == "error"


def test_omission_gate_without_a_failing_test_is_error_not_failed() -> None:
    receipt = _load(PASS)
    receipt["verdict"].update(result="fail", omission_gate="fails")
    receipt["selected_suite"].update(action="scoped", selection="authoritative")
    receipt["completeness"].update(
        status="omitted", complete=False, scope="scoped", missing=3, collected=294
    )
    receipt["obligations"][3]["status"] = "unsatisfied"
    assert _derived_status(receipt) == "error"


def test_failure_counts_alone_project_failed() -> None:
    receipt = _load(PASS)
    receipt["phases"][1]["counts"]["errored"] = 1
    assert _derived_status(receipt) == "failed"


@pytest.mark.parametrize(
    "override",
    [
        {"revision": "f" * 40},
        {"repository": "Quantum-L9/other"},
        {"run_id": "1"},
        {"attempt": 2},
    ],
)
def test_a_different_subject_or_run_raises(override: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        _project(PASS, **override)


def test_requested_and_tested_revision_disagreeing_raises(tmp_path: Path) -> None:
    receipt = _load(PASS)
    receipt["requested_revision"] = "e" * 40
    with pytest.raises(ValueError, match="requested and tested"):
        project_tests_observation(_write(tmp_path, receipt), **_kwargs(_load(PASS)))


def test_missing_tested_revision_raises(tmp_path: Path) -> None:
    receipt = _load(PASS)
    receipt["tested_revision"] = None
    with pytest.raises(ValueError, match="no tested revision"):
        project_tests_observation(_write(tmp_path, receipt), **_kwargs(_load(PASS)))


@pytest.mark.parametrize(
    "mutate",
    [
        lambda r: r.pop("verdict"),
        lambda r: r["verdict"].update(result="green"),
        lambda r: r.update(schema="l9.core-analyze-receipt/v3"),
        lambda r: r.update(extra=True),
    ],
)
def test_malformed_or_unsupported_receipts_raise(tmp_path: Path, mutate: Any) -> None:
    receipt = copy.deepcopy(_load(PASS))
    mutate(receipt)
    with pytest.raises(ValueError):
        project_tests_observation(_write(tmp_path, receipt), **_kwargs(_load(PASS)))


def test_no_parameter_can_assert_a_status() -> None:
    parameters = inspect.signature(project_tests_observation).parameters
    assert "status" not in parameters


def test_cli_project_tests(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    receipt = _load(FAIL)
    output = tmp_path / "out" / "tests.json"
    argv = [
        "observation",
        "project-tests",
        "--input",
        str(FAIL),
        "--repository",
        receipt["repository"],
        "--revision",
        receipt["tested_revision"],
        "--configuration-digest",
        DIGEST,
        "--run-id",
        str(receipt["run_id"]),
        "--attempt",
        "1",
        "--started-at",
        TIMES["started_at"],
        "--completed-at",
        TIMES["completed_at"],
        "--output",
        str(output),
    ]
    monkeypatch.setattr(sys, "argv", ["l9-ci", *argv])
    assert main_module.main() == 0
    payload = json.loads(output.read_text("utf-8"))
    validate_observation(payload)
    assert payload["execution"]["status"] == "failed"

    rejected = tmp_path / "rejected.json"
    argv[argv.index("--revision") + 1] = "f" * 40
    argv[argv.index("--output") + 1] = str(rejected)
    monkeypatch.setattr(sys, "argv", ["l9-ci", *argv])
    assert main_module.main() != 0
    assert not rejected.exists()


@pytest.mark.parametrize(
    "name",
    [
        "/home/runner/private/phases.json",
        "../phases.json",
        "a/../../x",
        "C:\\x\\phases.json",
        "",
    ],
)
def test_attachment_names_that_could_leak_a_host_path_raise(
    tmp_path: Path, name: str
) -> None:
    # Codex review on #190: an absolute attachment name joined to the
    # receipt's directory would replace it and export the runner's path.
    receipt = _load(PASS)
    receipt["raw_report"]["phases"]["file"] = name
    validate_core_analyze_receipt(receipt)  # Core's schema admits it
    with pytest.raises(ValueError, match="non-relative file"):
        project_tests_observation(
            _write(tmp_path, receipt),
            **_kwargs(_load(PASS)),
            source_path="receipt/l9-core-analyze-receipt.json",
        )

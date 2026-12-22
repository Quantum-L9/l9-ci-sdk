"""The leg observations are derived from Core's leg evidence, never asserted.

`gate-sdk-51031810112-1.json` is what Core's `tools/leg_evidence.py` wrote for
Gate_SDK at the revision its nightly tested (PROVENANCE.json). Every other case
is derived from it by in-memory mutation and first shown to satisfy Core's
schema, so each case tests the projector and not the schema.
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
    LEG_CHECKS,
    SUPPORTED_OBSERVATION_CHECKS,
    project_leg_observation,
    validate_core_leg_evidence,
    validate_observation,
)

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "core_leg_evidence"
GENUINE = FIXTURES / "gate-sdk-51031810112-1.json"
LINT, PACKET, ALIGNMENT = "l9.lint", "l9.transport-packet", "l9.gate-sdk-alignment"
VERSION = {"version": "1.3.4", "commit": "5" * 40, "reason": None}
UNKNOWN = {"version": None, "commit": None, "reason": "not read"}


def _genuine() -> dict[str, Any]:
    return json.loads(GENUINE.read_bytes())


def _consumer(**sdk: Any) -> dict[str, Any]:
    """The genuine evidence as a repository that declares and locks the SDK."""
    evidence = _genuine()
    declared = [{"path": "pyproject.toml", "requirement": "constellation-node-sdk"}]
    evidence["gate_sdk"].update(
        dependency={"status": "declared", "reason": None, "declared_in": declared},
        locked=dict(VERSION),
        installed=dict(VERSION),
        release=dict(VERSION),
    )
    for key, value in sdk.items():
        evidence["gate_sdk"][key] = {**evidence["gate_sdk"][key], **value}
    return evidence


def _status(check: str, evidence: dict[str, Any]) -> str:
    validate_core_leg_evidence(evidence)
    return LEG_CHECKS[check](evidence)[0]


def _project(path: Path, check: str, **override: Any) -> dict[str, Any]:
    evidence = json.loads(path.read_bytes())
    values: dict[str, Any] = dict(
        check_id=check,
        repository=evidence["repository"],
        revision=evidence["revision"],
        configuration_digest="c" * 64,
        run_id=evidence["run_id"],
        attempt=evidence["run_attempt"],
        started_at="2026-12-22T19:00:00Z",
        completed_at="2026-12-22T19:10:00Z",
    )
    return project_leg_observation(path, **{**values, **override})


def test_the_genuine_evidence_projects_each_check() -> None:
    raw = GENUINE.read_bytes()
    provenance = json.loads((FIXTURES / "PROVENANCE.json").read_text("utf-8"))
    assert hashlib.sha256(raw).hexdigest() == provenance["sha256"]
    seen = {}
    for check in LEG_CHECKS:
        observation = _project(GENUINE, check, mode="shadow")
        validate_observation(observation)
        seen[check] = observation["execution"]["status"]
        [artifact] = observation["artifacts"]
        assert artifact["digest"]["value"] == provenance["sha256"]
    # Gate_SDK passes its own packet tests and is not judged against itself.
    assert seen == {LINT: "passed", PACKET: "passed", ALIGNMENT: "skipped"}


def test_no_projector_takes_a_status() -> None:
    assert "status" not in inspect.signature(project_leg_observation).parameters
    assert set(LEG_CHECKS) <= SUPPORTED_OBSERVATION_CHECKS


@pytest.mark.parametrize(
    ("exits", "changed", "status"),
    [
        ([0, 0], False, "passed"),
        ([0, 0], True, "passed"),
        ([1, 0], False, "failed"),
        ([1, 0], True, "error"),
        ([1, 0], None, "error"),
        ([2, 0], False, "error"),
        ([1, 2], False, "error"),
        ([None, 0], False, "error"),
        ([], False, "error"),
    ],
)
def test_lint_status(
    exits: list[int | None], changed: bool | None, status: str
) -> None:
    evidence = _genuine()
    command = evidence["lint"]["commands"][0]
    evidence["lint"]["commands"] = [{**command, "exit": code} for code in exits]
    evidence["lint"]["workspace_changed"] = changed
    assert _status(LINT, evidence) == status


def test_unmeasured_lint_is_an_error_even_with_commands() -> None:
    evidence = _genuine()
    evidence["lint"].update(status="unknown", reason="make -n check exited 2")
    assert _status(LINT, evidence) == "error"


@pytest.mark.parametrize(
    ("sdk", "packet", "alignment"),
    [
        ({}, "passed", "passed"),
        ({"packet_tests": {"failed": 1}}, "failed", "passed"),
        ({"packet_tests": {"executed": 0}}, "error", "passed"),
        ({"packet_tests": {"status": "unknown"}}, "error", "passed"),
        # An old version is not a broken packet: only alignment fails.
        ({"locked": {"version": "1.3.3"}, "installed": {"version": "1.3.3"}}, "passed", "failed"),
        ({"locked": {"commit": "6" * 40}, "installed": {"commit": "6" * 40}}, "passed", "failed"),
        # A pin by commit alone is compared by commit.
        ({"locked": {"version": None}}, "passed", "passed"),
        ({"locked": {"version": None, "commit": "6" * 40}}, "error", "failed"),
        # The tests ran against something the lock does not name.
        ({"installed": {"version": "1.3.3"}}, "error", "passed"),
        ({"installed": UNKNOWN}, "error", "passed"),
        # A moving reference without a lock.
        ({"locked": UNKNOWN}, "passed", "error"),
        ({"release": UNKNOWN}, "passed", "error"),
    ],
)  # fmt: skip
def test_gate_sdk_statuses(sdk: dict[str, Any], packet: str, alignment: str) -> None:
    evidence = _consumer(**sdk)
    assert (_status(PACKET, evidence), _status(ALIGNMENT, evidence)) == (
        packet,
        alignment,
    )


def test_only_a_proven_absence_is_not_applicable(tmp_path: Path) -> None:
    path = tmp_path / "leg-evidence.json"
    for status, expected in (("none", "skipped"), ("unreadable", "error")):
        path.write_text(
            json.dumps(_consumer(dependency={"status": status, "reason": "x"}))
        )
        for check in (PACKET, ALIGNMENT):
            observation = _project(path, check)
            assert observation["execution"]["status"] == expected
            marker = {
                "applicability": "not_applicable",
                "basis": "no_gate_sdk_dependency",
            }
            assert observation.get("extensions") == (
                {check: marker} if status == "none" else None
            )
    assert _project(GENUINE, ALIGNMENT)["extensions"] == {
        ALIGNMENT: {"applicability": "not_applicable", "basis": "defines_gate_sdk"}
    }


@pytest.mark.parametrize(
    "override",
    [
        {"revision": "b" * 40},
        {"repository": "Quantum-L9/other"},
        {"run_id": "8"},
        {"attempt": 2},
        {"check_id": "l9.tests"},
        {"source_path": "/etc/x"},
    ],
)
def test_evidence_about_something_else_is_refused(override: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        _project(GENUINE, LINT, **override)


def test_evidence_outside_the_contract_is_refused() -> None:
    for change in (
        {"schema": "l9.core-leg-evidence/v2"},
        {"extra": 1},
        {"revision": "x"},
    ):
        evidence = copy.deepcopy(_genuine()) | change
        with pytest.raises(ValueError):
            validate_core_leg_evidence(evidence)


def test_the_command_projects_and_refuses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    evidence, output = _genuine(), tmp_path / "lint.observation.json"
    argv = ["l9-ci", "observation", "project-leg", "--check-id", LINT,
            "--input", str(GENUINE), "--repository", evidence["repository"],
            "--revision", evidence["revision"], "--configuration-digest", "c" * 64,
            "--run-id", evidence["run_id"], "--attempt", "1",
            "--started-at", "2026-12-22T19:00:00Z",
            "--completed-at", "2026-12-22T19:10:00Z", "--output", str(output)]  # fmt: skip
    monkeypatch.setattr(sys, "argv", argv)
    assert main_module.main() == 0
    assert json.loads(output.read_text("utf-8"))["check"]["id"] == LINT
    monkeypatch.setattr(sys, "argv", [*argv, "--revision", "b" * 40])
    assert main_module.main() != 0

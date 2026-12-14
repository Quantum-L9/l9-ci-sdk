"""Witnesses for central finding waivers (``l9.finding-waivers/v1``).

CTO decision 2026-11-21: a waiver names one finding by rule ID, path and
fingerprint, carries an owner, a reason and an expiry, stops applying on its
own once expired, and cannot be supplied by the repository under analysis.
"""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import date
from importlib.resources import files
from pathlib import Path
from typing import Any

import pytest
import yaml
from jsonschema import Draft202012Validator

import l9_ci.__main__ as l9_main
from l9_ci.artifacts import load_and_validate_bundle
from l9_ci.gates import GateStatus, evaluate_gate
from l9_ci.pipeline import SemgrepPipelineRequest, run_semgrep_pipeline
from l9_ci.policy import FindingWaiverError, FindingWaiverLedger
from l9_ci.integration import project_mandatory_findings_observation
from l9_ci.integration.observation import validate_observation
from l9_ci.policy.waivers import FindingDisposition, apply_waivers, source_sha256

FIXTURES = Path("tests/fixtures/semgrep")
REPORT = FIXTURES / "report-sdk-provider-subprocess-injection.json"
POLICY = FIXTURES / "core-semgrep-policy-v4.json"
REPOSITORY = "Quantum-L9/l9-ci-sdk"
RULE = (
    "python.django.security.injection.command.subprocess-injection.subprocess-injection"
)
PATH = "l9_ci/providers/semgrep/provider.py"
FINGERPRINT = "f65ae3b056b2c34fdec05fa7b48591263a961da1b449dc86bd31491a14329b40"
# SHA-256 of provider.py lines 153-161 (the subprocess.run(...) call) at the
# revision the report fixture was recorded against. The waived source is frozen
# in WAIVED_SOURCE (provider.py as of 9af1a20) so these witnesses do not depend
# on the live provider.py, which later changes move.
SOURCE = "fa9045c80efeb3d4f6ff6a47d0c3414bbaa02ddbc456adc2c6bd619330f1b11a"
WAIVED_SOURCE = FIXTURES / "waived-provider-source.pyfixture"


def _waived_tree(directory: Path, text: str | None = None) -> Path:
    """A repository root holding the waived provider.py at its recorded revision."""
    target = directory / PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    source = WAIVED_SOURCE.read_text(encoding="utf-8") if text is None else text
    target.write_text(source, encoding="utf-8")
    return directory


def _entry(**overrides: Any) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "id": "SDK-PROVIDER-SUBPROCESS-REQUEST-NAME",
        "owner": "L1/SDK",
        "reason": "taint source is the Django `request`-name heuristic",
        "created": "2026-11-21",
        "expires": "2027-02-21",
        "scope": {
            "repository": REPOSITORY,
            "provider_id": "semgrep",
            "provider_rule_id": RULE,
            "path": PATH,
        },
        "fingerprint": FINGERPRINT,
        "source_sha256": SOURCE,
    }
    entry.update(overrides)
    return entry


def _ledger(directory: Path, *entries: dict[str, Any]) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "waivers.yaml"
    path.write_text(
        yaml.safe_dump({"schema": "l9.finding-waivers/v1", "waivers": list(entries)}),
        encoding="utf-8",
    )
    return path


def _run(
    tmp_path: Path,
    *,
    ledger: Path | None,
    on: str = "2026-11-21",
    repository: str | None = REPOSITORY,
    policy: Path | None = POLICY,
    root: Path | None = None,
):  # type: ignore[no-untyped-def]
    output = tmp_path / "out" / "bundle.json"
    run_semgrep_pipeline(
        SemgrepPipelineRequest(
            report_path=REPORT,
            repository_root=(root or _waived_tree(tmp_path / "repo")).resolve(),
            snapshot_id="snapshot-1",
            SDK_version="2.0.0-test",
            output_path=output,
            provider_version="1.171.0",
            policy_path=policy,
            required=True,
            generated_at="2026-11-21T00:00:00Z",
            waivers_path=ledger,
            repository=repository,
            waiver_date=date.fromisoformat(on),
        )
    )
    return load_and_validate_bundle(output)


def test_the_frozen_source_is_the_waived_span() -> None:
    """The frozen provider.py still hashes to the digest the ledger entry names."""
    lines = WAIVED_SOURCE.read_text(encoding="utf-8").splitlines()
    span = "\n".join(lines[152:161])
    assert "subprocess.run(" in span
    assert hashlib.sha256(span.encode("utf-8")).hexdigest() == SOURCE


def test_the_fixture_reproduces_the_central_finding() -> None:
    """The fixture's finding is the one Core reported on SDK #135 (run 44843278484)."""
    bundle_finding = json.loads(REPORT.read_text("utf-8"))["results"]
    assert [item["check_id"] for item in bundle_finding] == [RULE]


def test_without_a_ledger_the_finding_blocks(tmp_path: Path) -> None:
    bundle = _run(tmp_path, ledger=None)
    (finding,) = bundle.findings
    assert finding.fingerprint == FINGERPRINT
    assert evaluate_gate(bundle).status is GateStatus.FAIL


def test_an_active_exact_waiver_makes_the_finding_advisory(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path / "central", _entry())
    bundle = _run(tmp_path, ledger=ledger)
    (classification,) = bundle.classifications
    assert classification.mode.value == "advisory"
    assert classification.waiver_id == "SDK-PROVIDER-SUBPROCESS-REQUEST-NAME"
    # What the policy said is kept: the default blocking resolution.
    assert classification.used_default is True
    assert classification.resolution_status.value == "defaulted"
    assert evaluate_gate(bundle).status is GateStatus.PASS


def test_the_expiry_day_still_applies(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path / "central", _entry())
    bundle = _run(tmp_path, ledger=ledger, on="2027-02-21")
    assert evaluate_gate(bundle).status is GateStatus.PASS


def test_an_expired_waiver_stops_applying_automatically(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path / "central", _entry())
    bundle = _run(tmp_path, ledger=ledger, on="2027-02-22")
    (classification,) = bundle.classifications
    assert classification.mode.value == "blocking"
    assert classification.waiver_id is None
    assert evaluate_gate(bundle).status is GateStatus.FAIL
    assert any("expired on 2027-02-21" in item for item in bundle.limitations)


def test_a_waiver_not_yet_in_force_does_not_apply(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path / "central", _entry(created="2026-12-01"))
    bundle = _run(tmp_path, ledger=ledger, on="2026-11-21")
    assert evaluate_gate(bundle).status is GateStatus.FAIL
    assert any("not in force until" in item for item in bundle.limitations)


@pytest.mark.parametrize(
    "overrides",
    [
        {"fingerprint": "0" * 64},  # the code changed: a new finding
        {"scope": {**_entry()["scope"], "path": "l9_ci/other.py"}},
        {"scope": {**_entry()["scope"], "provider_rule_id": "other.rule"}},
        {"scope": {**_entry()["scope"], "repository": "Quantum-L9/Other"}},
    ],
)
def test_a_waiver_matches_only_its_exact_finding(
    tmp_path: Path, overrides: dict[str, Any]
) -> None:
    ledger = _ledger(tmp_path / "central", _entry(**overrides))
    bundle = _run(tmp_path, ledger=ledger)
    assert evaluate_gate(bundle).status is GateStatus.FAIL


def test_an_in_place_code_change_stops_the_waiver(tmp_path: Path) -> None:
    """Codex review on #138: same span, different code, the waiver must not hold.

    The provider fingerprint carries no source content (Semgrep OSS reports
    "requires login"), so only ``source_sha256`` notices this change.
    """
    source = WAIVED_SOURCE.read_text(encoding="utf-8").splitlines()
    edited = list(source)
    edited[154] = edited[154].replace("cwd=", "cwd =")  # line 155, inside 153-161
    assert edited[154] != source[154]
    root = _waived_tree(tmp_path / "edited", "\n".join(edited) + "\n")
    ledger = _ledger(tmp_path / "central", _entry())
    bundle = _run(tmp_path, ledger=ledger, root=root)
    (finding,) = bundle.findings
    assert finding.fingerprint == FINGERPRINT  # the fingerprint did not move
    assert evaluate_gate(bundle).status is GateStatus.FAIL
    assert any("matched no finding" in item for item in bundle.limitations)


def test_an_unmatched_waiver_is_reported(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path / "central", _entry(fingerprint="0" * 64))
    bundle = _run(tmp_path, ledger=ledger)
    assert any("matched no finding" in item for item in bundle.limitations)


def test_a_consumer_cannot_supply_its_own_ledger(tmp_path: Path) -> None:
    """Known-bad: a ledger inside the repository under analysis is refused."""
    inside = Path(".").resolve() / ".l9" / "runtime" / "waiver-witness"
    ledger = _ledger(inside, _entry())
    try:
        with pytest.raises(ValueError, match="outside the repository"):
            _run(tmp_path, ledger=ledger, root=Path("."))
    finally:
        ledger.unlink()
        inside.rmdir()


def test_a_ledger_needs_a_policy_and_a_repository(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path / "central", _entry())
    with pytest.raises(ValueError, match="requires a finding policy"):
        _run(tmp_path, ledger=ledger, policy=None)
    with pytest.raises(ValueError, match="repository identity"):
        _run(tmp_path, ledger=ledger, repository=None)


@pytest.mark.parametrize(
    ("entry", "message"),
    [
        ({k: v for k, v in _entry().items() if k != "owner"}, "must carry exactly"),
        (
            {k: v for k, v in _entry().items() if k != "fingerprint"},
            "must carry exactly",
        ),
        ({k: v for k, v in _entry().items() if k != "expires"}, "must carry exactly"),
        (
            {k: v for k, v in _entry().items() if k != "source_sha256"},
            "must carry exactly",
        ),
        (_entry(source_sha256="abc"), "source_sha256 must be 64 lowercase hex"),
        (_entry(fingerprint="xyz"), "64 lowercase hex"),
        (_entry(expires="2026-01-01"), "expires is before created"),
        (_entry(expires="soon"), "ISO date"),
        (_entry(reason="  "), "reason must be a non-empty"),
        (_entry(scope={**_entry()["scope"], "path": "../x.py"}), "repository-relative"),
        (_entry(scope={**_entry()["scope"], "repository": "nope"}), "<owner>/<name>"),
        (_entry(extra=1), "unknown"),
    ],
)
def test_a_malformed_entry_refuses_the_whole_ledger(
    tmp_path: Path, entry: dict[str, Any], message: str
) -> None:
    ledger = _ledger(tmp_path / "central", entry)
    with pytest.raises(FindingWaiverError, match=message):
        FindingWaiverLedger.load(ledger)


def test_duplicate_ids_are_refused(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path / "central", _entry(), _entry())
    with pytest.raises(FindingWaiverError, match="unique"):
        FindingWaiverLedger.load(ledger)


def test_the_first_entry_validates_against_the_schema() -> None:
    schema = files("l9_ci").joinpath("schemas", "v1", "finding-waivers.schema.json")
    validator = Draft202012Validator(json.loads(schema.read_text(encoding="utf-8")))
    document = {"schema": "l9.finding-waivers/v1", "waivers": [_entry()]}
    assert sorted(validator.iter_errors(document), key=str) == []
    assert FindingWaiverLedger.from_dict(document).waivers[0].owner == "L1/SDK"


# --- Ledger dispositions (CICV WP4a-2, operator ruling; CICV-M47) -------------
#
# A ledger entry may record a reviewed disposition for its one finding, and only
# with the evidence that disposition requires. These witnesses drive
# ``apply_waivers`` directly over the recorded finding, so each one shows what
# the ledger alone projects.

REVISION = "7a980c93" + "0" * 32
EVIDENCE: dict[str, dict[str, str]] = {
    "resolved": {
        "kind": "resolution",
        "resolved_in": REVISION,
        "reference": "Quantum-L9/l9-ci-sdk#999",
    },
    "not-applicable": {
        "kind": "not_applicable",
        "rationale": "argv is a fixed list; no shell is involved",
        "reference": "docs/campaigns/ci-convergence-2026-12-13/lanes/CICV-B-SDK.md",
    },
    "accepted": {
        "kind": "residual_risk",
        "residual_risk": "a malformed rule name reaches semgrep argv only",
        "reviewed_by": "L1/SDK",
        "reviewed_on": "2026-12-14",
        "review_reference": "Quantum-L9/l9-ci-sdk#998",
    },
}


def _apply(tmp_path: Path, *entries: dict[str, Any], on: str = "2026-12-14"):  # type: ignore[no-untyped-def]
    root = _waived_tree(tmp_path / "repo")
    bundle = _run(tmp_path, ledger=None, root=root)
    ledger = FindingWaiverLedger.load(_ledger(tmp_path / "central", *entries))
    return apply_waivers(
        bundle.findings,
        bundle.classifications,
        ledger,
        repository=REPOSITORY,
        on=date.fromisoformat(on),
        source_digest=lambda finding: source_sha256(root, finding),
    )


def _disposed(disposition: str, **overrides: Any) -> dict[str, Any]:
    return _entry(
        disposition=disposition, evidence=dict(EVIDENCE[disposition]), **overrides
    )


@pytest.mark.parametrize("disposition", ["resolved", "not-applicable", "accepted"])
def test_each_disposition_is_projected_with_its_evidence(
    tmp_path: Path, disposition: str
) -> None:
    application = _apply(tmp_path, _disposed(disposition))
    (record,) = application.dispositions
    assert isinstance(record, FindingDisposition)
    assert record.disposition == disposition
    assert record.waiver_id == "SDK-PROVIDER-SUBPROCESS-REQUEST-NAME"
    assert dict(record.evidence) == EVIDENCE[disposition]
    (finding_id,) = [item.finding_id for item in application.classifications]
    assert record.finding_id == finding_id


def test_accepted_carries_reviewed_residual_risk(tmp_path: Path) -> None:
    (record,) = _apply(tmp_path, _disposed("accepted")).dispositions
    assert record.evidence["kind"] == "residual_risk"
    assert record.evidence["residual_risk"]
    assert record.evidence["reviewed_by"] == "L1/SDK"
    assert record.evidence["reviewed_on"] == "2026-12-14"


def test_a_finding_with_no_disposition_stays_open(tmp_path: Path) -> None:
    application = _apply(tmp_path, _entry())
    assert application.dispositions == ()
    (classification,) = application.classifications
    assert classification.waiver_id == "SDK-PROVIDER-SUBPROCESS-REQUEST-NAME"


def test_an_expired_disposition_records_nothing(tmp_path: Path) -> None:
    application = _apply(tmp_path, _disposed("accepted"), on="2027-02-22")
    assert application.dispositions == ()


@pytest.mark.parametrize("disposition", ["resolved", "not-applicable", "accepted"])
def test_a_disposition_without_evidence_fails_closed(
    tmp_path: Path, disposition: str
) -> None:
    ledger = _ledger(tmp_path / "central", _entry(disposition=disposition))
    with pytest.raises(FindingWaiverError, match="together"):
        FindingWaiverLedger.load(ledger)


def test_evidence_without_a_disposition_fails_closed(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path / "central", _entry(evidence=EVIDENCE["resolved"]))
    with pytest.raises(FindingWaiverError, match="together"):
        FindingWaiverLedger.load(ledger)


@pytest.mark.parametrize("disposition", ["resolved", "not-applicable", "accepted"])
def test_missing_evidence_fields_fail_closed(tmp_path: Path, disposition: str) -> None:
    for field in sorted(set(EVIDENCE[disposition]) - {"kind"}):
        evidence = {k: v for k, v in EVIDENCE[disposition].items() if k != field}
        ledger = _ledger(
            tmp_path / f"central-{field}",
            _entry(disposition=disposition, evidence=evidence),
        )
        with pytest.raises(FindingWaiverError, match="evidence must carry exactly"):
            FindingWaiverLedger.load(ledger)


@pytest.mark.parametrize(
    ("disposition", "field", "value", "message"),
    [
        ("resolved", "resolved_in", "", "non-empty"),
        ("resolved", "resolved_in", "main", "40-hex"),
        ("not-applicable", "rationale", "  ", "non-empty"),
        ("accepted", "residual_risk", "", "non-empty"),
        ("accepted", "reviewed_by", "", "non-empty"),
        ("accepted", "reviewed_on", "yesterday", "ISO date"),
        ("accepted", "kind", "resolution", "kind must be"),
    ],
)
def test_malformed_evidence_fails_closed(
    tmp_path: Path, disposition: str, field: str, value: str, message: str
) -> None:
    evidence = {**EVIDENCE[disposition], field: value}
    ledger = _ledger(
        tmp_path / "central", _entry(disposition=disposition, evidence=evidence)
    )
    with pytest.raises(FindingWaiverError, match=message):
        FindingWaiverLedger.load(ledger)


def test_accepted_without_residual_risk_evidence_fails_closed(tmp_path: Path) -> None:
    """Accepted cannot ride on another disposition's evidence."""
    ledger = _ledger(
        tmp_path / "central",
        _entry(disposition="accepted", evidence=EVIDENCE["resolved"]),
    )
    with pytest.raises(FindingWaiverError, match="evidence must carry exactly"):
        FindingWaiverLedger.load(ledger)


@pytest.mark.parametrize(
    "disposition",
    ["open", "suppressed", "wontfix", "", None, ["resolved"], {"resolved": 1}, 1],
)
def test_an_unknown_disposition_fails_closed(tmp_path: Path, disposition: Any) -> None:
    ledger = _ledger(
        tmp_path / "central",
        _entry(disposition=disposition, evidence=EVIDENCE["resolved"]),
    )
    with pytest.raises(FindingWaiverError, match="disposition must be one of"):
        FindingWaiverLedger.load(ledger)


def test_a_resolved_finding_cannot_become_accepted(tmp_path: Path) -> None:
    resolved = _disposed("resolved", id="SDK-RESOLVED")
    accepted = _disposed("accepted", id="SDK-ACCEPTED")
    with pytest.raises(FindingWaiverError, match="conflicting dispositions"):
        _apply(tmp_path, resolved, accepted)


def test_disposition_entries_validate_against_the_schema() -> None:
    schema = files("l9_ci").joinpath("schemas", "v1", "finding-waivers.schema.json")
    validator = Draft202012Validator(json.loads(schema.read_text(encoding="utf-8")))
    for disposition in EVIDENCE:
        document = {
            "schema": "l9.finding-waivers/v1",
            "waivers": [_disposed(disposition)],
        }
        assert sorted(validator.iter_errors(document), key=str) == []


@pytest.mark.parametrize(
    "entry",
    [
        _entry(disposition="accepted"),
        _entry(evidence=EVIDENCE["accepted"]),
        _entry(disposition="accepted", evidence=EVIDENCE["resolved"]),
        _entry(disposition="suppressed", evidence=EVIDENCE["resolved"]),
        _entry(disposition="resolved", evidence={**EVIDENCE["resolved"], "extra": "x"}),
    ],
)
def test_the_schema_refuses_what_the_loader_refuses(entry: dict[str, Any]) -> None:
    schema = files("l9_ci").joinpath("schemas", "v1", "finding-waivers.schema.json")
    validator = Draft202012Validator(json.loads(schema.read_text(encoding="utf-8")))
    document = {"schema": "l9.finding-waivers/v1", "waivers": [entry]}
    assert list(validator.iter_errors(document)) != []
    with pytest.raises(FindingWaiverError):
        FindingWaiverLedger.from_dict(document)


# --- Projection into l9.mandatory-findings (CICV-M49, master MC-A34) ----------
#
# Only existing l9.observation/v1 fields carry a reviewed disposition: the
# finding's `disposition` takes an existing status and the evidence rides in the
# opaque `metadata`. These witnesses drive the real CLI over a scanned bundle.

SNAPSHOT_REVISION = "9af1a20" + "0" * 33


def _scanned_bundle(tmp_path: Path) -> tuple[Path, Path]:
    """A revision-bound bundle of the recorded finding, and its source root."""
    root = _waived_tree(tmp_path / "repo").resolve()
    output = tmp_path / "out" / "bundle.json"
    run_semgrep_pipeline(
        SemgrepPipelineRequest(
            report_path=REPORT,
            repository_root=root,
            snapshot_id="snapshot-1",
            SDK_version="2.0.0-test",
            output_path=output,
            provider_version="1.171.0",
            policy_path=POLICY,
            required=True,
            generated_at="2026-11-21T00:00:00Z",
            revision=SNAPSHOT_REVISION,
        )
    )
    return output, root


def _project(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *extra: str,
) -> tuple[int, dict[str, Any] | None]:
    bundle, _ = _scanned_bundle(tmp_path)
    output = tmp_path / "observation.json"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "l9-ci",
            "observation",
            "project-mandatory-findings",
            "--input",
            str(bundle),
            "--repository",
            REPOSITORY,
            "--configuration-digest",
            "a" * 64,
            "--run-id",
            "1",
            "--attempt",
            "1",
            "--started-at",
            "2026-12-14T00:00:00Z",
            "--completed-at",
            "2026-12-14T00:00:01Z",
            "--output",
            str(output),
            "--format",
            "json",
            *extra,
        ],
    )
    code = l9_main.main()
    payload = (
        json.loads(output.read_text(encoding="utf-8")) if output.is_file() else None
    )
    return code, payload


def _with_ledger(tmp_path: Path, *entries: dict[str, Any]) -> tuple[str, ...]:
    ledger = _ledger(tmp_path / "central", *entries)
    return (
        "--waivers",
        str(ledger),
        "--repository-root",
        str((tmp_path / "repo").resolve()),
        "--waiver-date",
        "2026-12-14",
    )


@pytest.mark.parametrize("disposition", ["resolved", "not-applicable", "accepted"])
def test_the_observation_carries_each_disposition_with_its_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, disposition: str
) -> None:
    code, payload = _project(
        tmp_path, monkeypatch, *_with_ledger(tmp_path, _disposed(disposition))
    )
    assert code == 0 and payload is not None
    validate_observation(payload)
    (finding,) = payload["findings"]
    assert finding["disposition"] == disposition
    assert finding["metadata"]["ledgerDisposition"] == {
        "disposition": disposition,
        "waiverId": "SDK-PROVIDER-SUBPROCESS-REQUEST-NAME",
        "evidence": EVIDENCE[disposition],
    }


def test_without_a_ledger_the_observation_stays_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    code, payload = _project(tmp_path, monkeypatch)
    assert code == 0 and payload is not None
    (finding,) = payload["findings"]
    assert finding["disposition"] == "open"
    assert "ledgerDisposition" not in finding["metadata"]


def test_a_ledger_entry_without_a_disposition_stays_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    code, payload = _project(tmp_path, monkeypatch, *_with_ledger(tmp_path, _entry()))
    assert code == 0 and payload is not None
    (finding,) = payload["findings"]
    assert finding["disposition"] == "open"


def test_an_expired_disposition_projects_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    args = list(_with_ledger(tmp_path, _disposed("accepted")))
    args[-1] = "2027-02-22"
    code, payload = _project(tmp_path, monkeypatch, *args)
    assert code == 0 and payload is not None
    assert payload["findings"][0]["disposition"] == "open"


@pytest.mark.parametrize(
    "entries",
    [
        (_entry(disposition="accepted"),),
        (_entry(disposition="accepted", evidence=EVIDENCE["resolved"]),),
        (_entry(disposition="wontfix", evidence=EVIDENCE["resolved"]),),
        (
            _disposed("resolved", id="SDK-RESOLVED"),
            _disposed("accepted", id="SDK-ACCEPTED"),
        ),
    ],
    ids=["missing-evidence", "accepted-without-residual-risk", "unknown", "conflict"],
)
def test_a_bad_ledger_writes_no_observation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    entries: tuple[dict[str, Any], ...],
) -> None:
    code, payload = _project(tmp_path, monkeypatch, *_with_ledger(tmp_path, *entries))
    assert code != 0
    assert payload is None


def test_a_ledger_inside_the_repository_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = (tmp_path / "repo").resolve()
    inside = _ledger(root / ".l9", _disposed("accepted"))
    code, payload = _project(
        tmp_path,
        monkeypatch,
        "--waivers",
        str(inside),
        "--repository-root",
        str(root),
    )
    assert code != 0 and payload is None


@pytest.mark.parametrize(
    "extra",
    [("--repository-root", "."), ("--waiver-date", "2026-12-14")],
    ids=["root-without-ledger", "date-without-ledger"],
)
def test_ledger_options_require_the_ledger(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, extra: tuple[str, ...]
) -> None:
    code, payload = _project(tmp_path, monkeypatch, *extra)
    assert code != 0 and payload is None


def test_a_ledger_requires_the_repository_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ledger = _ledger(tmp_path / "central", _disposed("accepted"))
    code, payload = _project(tmp_path, monkeypatch, "--waivers", str(ledger))
    assert code != 0 and payload is None


# The projector itself fails closed whatever its caller hands it.


def _bundle_finding_id(tmp_path: Path) -> tuple[Any, str]:
    bundle_path, _ = _scanned_bundle(tmp_path)
    bundle = load_and_validate_bundle(bundle_path)
    return bundle, bundle.findings[0].finding_id


def _projected(bundle: Any, dispositions: dict[str, Any]) -> dict[str, Any]:
    return project_mandatory_findings_observation(
        bundle,
        repository=REPOSITORY,
        configuration_digest="a" * 64,
        run_id="1",
        attempt=1,
        started_at="2026-12-14T00:00:00Z",
        completed_at="2026-12-14T00:00:01Z",
        dispositions=dispositions,
    )


@pytest.mark.parametrize(
    ("entry", "message"),
    [
        (
            {
                "disposition": "suppressed",
                "waiverId": "W",
                "evidence": EVIDENCE["resolved"],
            },
            "must be one of",
        ),
        ({"disposition": "open", "waiverId": "W", "evidence": {}}, "must be one of"),
        (
            {
                "disposition": "accepted",
                "waiverId": "W",
                "evidence": EVIDENCE["not-applicable"],
            },
            "requires residual_risk",
        ),
        ({"disposition": "resolved", "waiverId": "W"}, "must carry exactly"),
        (
            {
                "disposition": "resolved",
                "waiverId": "",
                "evidence": EVIDENCE["resolved"],
            },
            "waiverId",
        ),
    ],
)
def test_the_projector_refuses_a_malformed_disposition(
    tmp_path: Path, entry: dict[str, Any], message: str
) -> None:
    bundle, finding_id = _bundle_finding_id(tmp_path)
    with pytest.raises(ValueError, match=message):
        _projected(bundle, {finding_id: entry})


def test_the_projector_refuses_a_disposition_for_an_unknown_finding(
    tmp_path: Path,
) -> None:
    bundle, _ = _bundle_finding_id(tmp_path)
    entry = {
        "disposition": "resolved",
        "waiverId": "W",
        "evidence": EVIDENCE["resolved"],
    }
    with pytest.raises(ValueError, match="does not hold"):
        _projected(bundle, {"not-a-finding": entry})


def test_a_disposition_is_recorded_for_an_unclassified_finding(tmp_path: Path) -> None:
    """Codex P2 on #200: a bundle without a policy has no classifications.

    Its reviewed dispositions must still be recorded, matched against every
    finding rather than only the classified ones.
    """
    root = _waived_tree(tmp_path / "repo")
    bundle = _run(tmp_path, ledger=None, root=root)
    ledger = FindingWaiverLedger.load(
        _ledger(tmp_path / "central", _disposed("accepted"))
    )
    application = apply_waivers(
        bundle.findings,
        (),
        ledger,
        repository=REPOSITORY,
        on=date.fromisoformat("2026-12-14"),
        source_digest=lambda finding: source_sha256(root, finding),
    )
    assert application.classifications == ()
    (record,) = application.dispositions
    assert record.disposition == "accepted"
    assert record.finding_id == bundle.findings[0].finding_id
    assert not any("matched no finding" in item for item in application.limitations)


def test_conflicting_dispositions_are_refused_for_an_unclassified_finding(
    tmp_path: Path,
) -> None:
    root = _waived_tree(tmp_path / "repo")
    bundle = _run(tmp_path, ledger=None, root=root)
    ledger = FindingWaiverLedger.load(
        _ledger(
            tmp_path / "central",
            _disposed("resolved", id="SDK-RESOLVED"),
            _disposed("accepted", id="SDK-ACCEPTED"),
        )
    )
    with pytest.raises(FindingWaiverError, match="conflicting dispositions"):
        apply_waivers(
            bundle.findings,
            (),
            ledger,
            repository=REPOSITORY,
            on=date.fromisoformat("2026-12-14"),
            source_digest=lambda finding: source_sha256(root, finding),
        )


@pytest.mark.parametrize(
    ("disposition", "evidence", "message"),
    [
        ("accepted", {"kind": "residual_risk"}, "exactly the evidence fields"),
        (
            "resolved",
            {"kind": "resolution", "reference": "x"},
            "exactly the evidence fields",
        ),
        (
            "resolved",
            {**EVIDENCE["resolved"], "extra": "x"},
            "exactly the evidence fields",
        ),
        ("resolved", {**EVIDENCE["resolved"], "resolved_in": "main"}, "40-hex"),
        (
            "not-applicable",
            {**EVIDENCE["not-applicable"], "rationale": " "},
            "non-empty",
        ),
        ("accepted", {**EVIDENCE["accepted"], "residual_risk": ""}, "non-empty"),
        ("accepted", {**EVIDENCE["accepted"], "reviewed_by": 7}, "non-empty"),
        ("accepted", {**EVIDENCE["accepted"], "reviewed_on": "2026-13-40"}, "ISO date"),
        ("accepted", {**EVIDENCE["accepted"], "reviewed_on": "yesterday"}, "ISO date"),
    ],
    ids=[
        "accepted-kind-only",
        "resolved-without-revision",
        "extra-field",
        "bad-revision",
        "blank-rationale",
        "blank-residual-risk",
        "non-string-reviewer",
        "impossible-date",
        "not-a-date",
    ],
)
def test_the_projector_validates_the_complete_evidence(
    tmp_path: Path, disposition: str, evidence: dict[str, Any], message: str
) -> None:
    """Codex P2 on #200: the public projector bypasses the ledger loader.

    It must refuse the same incomplete or malformed evidence the loader does,
    before any finding's disposition changes.
    """
    bundle, finding_id = _bundle_finding_id(tmp_path)
    entry = {"disposition": disposition, "waiverId": "W", "evidence": evidence}
    with pytest.raises(ValueError, match=message):
        _projected(bundle, {finding_id: entry})


def test_the_projector_mirrors_the_ledger_dispositions() -> None:
    """integration may not import policy, so it mirrors the table; keep them equal."""
    from l9_ci.integration.observation import _LEDGER_EVIDENCE
    from l9_ci.policy import LEDGER_DISPOSITIONS

    assert dict(_LEDGER_EVIDENCE) == dict(LEDGER_DISPOSITIONS)

import json
from pathlib import Path
import pytest
from l9_ci.contracts import (
    CoverageStatus,
    FindingBundle,
    ProviderRun,
    Severity,
    SnapshotDescriptor,
)
from l9_ci.gates import GateStatus, evaluate_gate
from l9_ci.identity import RuleIdentityMap
from l9_ci.providers import (
    ProviderExecutionRequest,
    ProviderNormalizationContext,
)
from l9_ci.providers.semgrep import SemgrepProvider
from l9_ci.rulesets.semgrep import ruleset_dir
from tests.semgrep_requirement import requires_semgrep

FIXTURE = Path("tests/fixtures/semgrep/results.json")
FIXTURE_ROOT = Path("tests/fixtures/semgrep")


def _normalize(fixture_name: str, *, required: bool):
    provider = SemgrepProvider()
    report = json.loads((FIXTURE_ROOT / fixture_name).read_text(encoding="utf-8"))
    return provider.normalize(
        report,
        ProviderNormalizationContext(
            snapshot_id="snapshot-1",
            repository_root=Path(".").resolve(),
            provider_version="1.100.0",
            required=required,
        ),
    )


def _normalize_payload(report: dict, *, identity_map: RuleIdentityMap | None = None):
    provider = SemgrepProvider(identity_map=identity_map)
    return provider.normalize(
        report,
        ProviderNormalizationContext(
            snapshot_id="snapshot-1",
            repository_root=Path(".").resolve(),
            provider_version="fixture-version",
            required=False,
        ),
    )


def _prefixed_l9_payload(root: str) -> dict:
    """One recorded L9 routing result whose check_id carries ``root`` as the
    absolute config-path prefix Semgrep renders for the packaged ruleset."""
    report = json.loads(
        (FIXTURE_ROOT / "report-declared-target-not-scanned.json").read_text(
            encoding="utf-8"
        )
    )
    result = report["results"][0]
    return {
        **report,
        "results": [
            {
                **result,
                "check_id": (
                    f"{root}.l9_ci.rulesets.semgrep.python."
                    "l9.routing.requests-direct-node-dispatch"
                ),
            }
        ],
    }


def _gate_status_for_required(normalization) -> GateStatus:
    bundle = FindingBundle(
        SDK_version="1.0.0",
        generated_at="2026-07-17T00:00:00Z",
        snapshot=SnapshotDescriptor("snapshot-1", "."),
        providers=(ProviderRun("semgrep", "1.0.0", "1.100.0", "import", True),),
        evidence=normalization.evidence,
        findings=normalization.findings,
        classifications=(),
        provider_failures=normalization.failures,
        coverage=(normalization.coverage,),
    )
    return evaluate_gate(bundle).status


def test_provider_preserves_native_rule_ids() -> None:
    provider = SemgrepProvider()
    report = json.loads(FIXTURE.read_text(encoding="utf-8"))
    result = provider.normalize(
        report,
        ProviderNormalizationContext(
            snapshot_id="snapshot-1",
            repository_root=Path(".").resolve(),
            provider_version="fixture-version",
            required=False,
        ),
    )
    assert {finding.provider_rule_id for finding in result.findings} == {
        "python.lang.security.audit.exec-used.exec-used",
        "python.lang.correctness.useless-comparison.useless-comparison",
    }


def test_provider_does_not_invent_canonical_identity() -> None:
    provider = SemgrepProvider()
    report = json.loads(FIXTURE.read_text(encoding="utf-8"))
    result = provider.normalize(
        report,
        ProviderNormalizationContext(
            snapshot_id="snapshot-1",
            repository_root=Path(".").resolve(),
            provider_version="fixture-version",
            required=False,
        ),
    )
    assert all(finding.canonical_rule_id is None for finding in result.findings)
    assert all(
        "unresolved" in finding.attributes["identity_resolution_status"]
        for finding in result.findings
    )


def test_provider_rule_id_is_path_independent() -> None:
    first = _normalize_payload(_prefixed_l9_payload("home.runner.checkout-a"))
    second = _normalize_payload(_prefixed_l9_payload("home.runner.checkout-b"))
    expected = {
        "l9_ci.rulesets.semgrep.python.l9.routing.requests-direct-node-dispatch"
    }
    assert {finding.provider_rule_id for finding in first.findings} == expected
    assert {finding.provider_rule_id for finding in second.findings} == expected


def test_provider_rule_id_without_path_prefix_is_unchanged() -> None:
    registry = _normalize_payload(json.loads(FIXTURE.read_text(encoding="utf-8")))
    assert {finding.provider_rule_id for finding in registry.findings} == {
        "python.lang.security.audit.exec-used.exec-used",
        "python.lang.correctness.useless-comparison.useless-comparison",
    }
    l9_report = json.loads(
        (FIXTURE_ROOT / "report-declared-target-not-scanned.json").read_text(
            encoding="utf-8"
        )
    )
    l9 = _normalize_payload({**l9_report, "results": [l9_report["results"][0]]})
    assert {finding.provider_rule_id for finding in l9.findings} == {
        "l9.routing.requests-direct-node-dispatch"
    }


def test_provider_rule_id_prefix_preserves_canonical_identity() -> None:
    result = _normalize_payload(_prefixed_l9_payload("home.runner.checkout-a"))
    (finding,) = result.findings
    assert finding.canonical_rule_id == "AST-ROUTING-001"
    assert finding.attributes["identity_resolution_status"] == "trusted_metadata"


def test_provider_rule_id_identity_map_resolution_is_unchanged() -> None:
    identity_map = RuleIdentityMap(
        provider_id="semgrep",
        version="1.0.0",
        rules={
            "python.lang.security.audit.exec-used.exec-used": "L9-PYTHON-EXEC-EVAL-USE",
        },
    )
    result = _normalize_payload(
        json.loads(FIXTURE.read_text(encoding="utf-8")),
        identity_map=identity_map,
    )
    by_id = {finding.provider_rule_id: finding for finding in result.findings}
    resolved = by_id["python.lang.security.audit.exec-used.exec-used"]
    assert resolved.canonical_rule_id == "L9-PYTHON-EXEC-EVAL-USE"
    assert resolved.attributes["identity_resolution_status"] == "explicit_mapping"


def test_provider_normalizes_severity() -> None:
    provider = SemgrepProvider()
    report = json.loads(FIXTURE.read_text(encoding="utf-8"))
    result = provider.normalize(
        report,
        ProviderNormalizationContext(
            snapshot_id="snapshot-1",
            repository_root=Path(".").resolve(),
            provider_version="fixture-version",
            required=False,
        ),
    )
    severities = {
        finding.provider_rule_id: finding.severity for finding in result.findings
    }
    assert severities["python.lang.security.audit.exec-used.exec-used"] is Severity.HIGH
    assert (
        severities["python.lang.correctness.useless-comparison.useless-comparison"]
        is Severity.MEDIUM
    )


def test_provider_reports_complete_coverage_without_errors() -> None:
    provider = SemgrepProvider()
    report = json.loads(FIXTURE.read_text(encoding="utf-8"))
    result = provider.normalize(
        report,
        ProviderNormalizationContext(
            snapshot_id="snapshot-1",
            repository_root=Path(".").resolve(),
            provider_version="fixture-version",
            required=False,
        ),
    )
    assert result.coverage.status is CoverageStatus.COMPLETE
    assert result.coverage.files_considered == 1
    assert result.coverage.files_analyzed == 1
    assert result.failures == ()


# --- AUD-004 / QA-002: unverified or zero-result coverage must not be COMPLETE


@pytest.mark.parametrize(
    "fixture_name",
    [
        "zero-findings-no-paths.json",
        "zero-findings-empty-scanned.json",
        "skipped-only.json",
    ],
)
def test_zero_result_without_verified_scan_is_partial(fixture_name: str) -> None:
    result = _normalize(fixture_name, required=False)
    assert result.coverage.status is CoverageStatus.PARTIAL
    assert result.coverage.files_analyzed == 0
    assert result.coverage.limitations  # provenance is recorded


def test_skipped_only_counts_skipped_as_considered_not_analyzed() -> None:
    result = _normalize("skipped-only.json", required=False)
    assert result.coverage.files_considered == 2
    assert result.coverage.files_analyzed == 0


def test_report_errors_produce_partial_and_failure() -> None:
    result = _normalize("report-errors.json", required=False)
    assert result.coverage.status is CoverageStatus.PARTIAL
    assert result.failures != ()


@pytest.mark.parametrize(
    "fixture_name",
    [
        "zero-findings-no-paths.json",
        "zero-findings-empty-scanned.json",
        "skipped-only.json",
        "report-errors.json",
    ],
)
def test_required_provider_zero_result_gates_incomplete(fixture_name: str) -> None:
    # End-to-end: an unverified/zero-result report from a REQUIRED provider must
    # drive the gate to INCOMPLETE, never PASS.
    normalization = _normalize(fixture_name, required=True)
    assert _gate_status_for_required(normalization) is GateStatus.INCOMPLETE


@pytest.mark.parametrize(
    "fixture_name",
    [
        "report-error-warn.json",
        # Real Semgrep 1.171.0 report; see report-timeout-captured.provenance.yaml.
        "report-timeout-captured.json",
    ],
)
def test_required_rule_timeout_gates_incomplete_not_pass(fixture_name: str) -> None:
    """B5: a timed-out rule/file pair is incomplete coverage, never a pass.

    Cursor-Governance run 44819081765 reported 5 rule timeouts on 4 files as
    a complete pass with no incomplete provider.
    """
    normalization = _normalize(fixture_name, required=True)
    assert normalization.failures == ()
    assert normalization.coverage.status is CoverageStatus.PARTIAL
    assert _gate_status_for_required(normalization) is GateStatus.INCOMPLETE


def test_cursor_governance_canary_timeouts_are_incomplete_not_complete() -> None:
    """Canary run 44840215113 (CTO REMEDIATE, B5): its bundle said "complete".

    Two p/python taint rules timed out on one Cursor-Governance file. SDK
    dc783c64, which that run provisioned, reported coverage "complete" and
    a passing gate. From #131 on, the same report is partial, the file is not
    counted as analyzed, both pairs are named, and the required gate is
    incomplete.
    """
    normalization = _normalize(
        "report-timeout-canary-cg-44840215113.json", required=True
    )
    coverage = normalization.coverage
    assert normalization.failures == ()
    assert coverage.status is CoverageStatus.PARTIAL
    assert (coverage.files_considered, coverage.files_analyzed) == (3, 2)
    pairs = [item for item in coverage.limitations if item.startswith("incomplete")]
    template = (
        "incomplete analysis: rule python.lang.security.audit.{0}.{0} did not "
        "finish on environment/program-execution/scripts/run_campaign.py (Timeout)"
    )
    assert pairs == [
        template.format("dangerous-subprocess-use-tainted-env-args"),
        template.format("dangerous-system-call-tainted-env-args"),
    ]
    assert _gate_status_for_required(normalization) is GateStatus.INCOMPLETE


def test_required_non_timeout_warn_with_scanned_paths_gates_pass() -> None:
    normalization = _normalize("report-error-warn-parse.json", required=True)
    assert normalization.failures == ()
    assert normalization.coverage.status is CoverageStatus.COMPLETE
    assert _gate_status_for_required(normalization) is GateStatus.PASS


def test_required_error_level_with_scanned_paths_gates_incomplete() -> None:
    normalization = _normalize("report-error-error.json", required=True)
    assert normalization.failures != ()
    assert _gate_status_for_required(normalization) is GateStatus.INCOMPLETE


def test_build_execution_plan_uses_relative_scan_target() -> None:
    """The scan target must stay relative ("."), not the resolved absolute
    repository_root: execute() runs the command with cwd=repository_root,
    so an absolute target makes semgrep echo absolute paths in its JSON
    output, which l9_ci.contracts.source.normalize_repository_path then
    rejects as not repository-relative.
    """
    provider = SemgrepProvider()
    request = ProviderExecutionRequest(
        repository_root=Path("/tmp/some/absolute/repo/root"),
        output_path=Path("out.json"),
        timeout_seconds=60,
        output_size_limit_bytes=1_000_000,
        arguments=("--config", "p/python"),
    )
    plan = provider.build_execution_plan(request)
    assert str(request.repository_root) not in plan
    assert plan[-1] == "."


@requires_semgrep
def test_execute_reports_relative_paths_for_real_semgrep_run(tmp_path: Path) -> None:
    """Regression test for the exact CI failure this fix addresses: a real
    semgrep invocation through execute()/build_execution_plan() must report
    finding paths relative to the scanned repository, not absolute paths.
    """
    target_repo = tmp_path / "repo"
    target_repo.mkdir()
    (target_repo / "bad.py").write_text(
        "import subprocess\nsubprocess.run('echo hi', shell=True)\n",
        encoding="utf-8",
    )
    output_path = tmp_path / "raw.json"
    provider = SemgrepProvider()
    # Use the packaged L9 ruleset (no network access required) instead of
    # a community registry ref, so this test is deterministic and offline.
    request = ProviderExecutionRequest(
        repository_root=target_repo.resolve(),
        output_path=output_path,
        timeout_seconds=60,
        output_size_limit_bytes=10_000_000,
        arguments=("--config", str(ruleset_dir("python"))),
    )
    result = provider.execute(request)
    assert result.report_path is not None
    report = json.loads(result.report_path.read_text(encoding="utf-8"))
    paths = [finding["path"] for finding in report.get("results", [])]
    assert paths, "expected semgrep to report at least one finding"
    for path in paths:
        assert not Path(path).is_absolute(), f"expected relative path, got {path!r}"

    normalization_result = provider.normalize(
        report,
        ProviderNormalizationContext(
            snapshot_id="snapshot-1",
            repository_root=target_repo.resolve(),
            provider_version="fixture-version",
            required=False,
        ),
    )
    assert normalization_result.findings
    for finding in normalization_result.findings:
        for location in finding.locations:
            assert not Path(location.normalized_path).is_absolute()

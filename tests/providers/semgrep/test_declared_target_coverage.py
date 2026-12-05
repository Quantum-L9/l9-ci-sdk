"""A declared target Semgrep did not scan is missing evidence, never COMPLETE.

Semgrep 1.186.0 drops an explicit target whose suffix it does not recognise
(here ``.pyfixture``): the file is absent from ``paths.scanned``, with no error
and no ``paths.skipped`` entry. Normalization used to reconcile coverage only
against the report, so seven declared targets with six scanned still reported
coverage COMPLETE, 6 of 6, and a required run could PASS on evidence it never
produced (CI-CONSTELLATION v4 T-PROBE receipt, residual R1).

The fixture is that run, captured: see
report-declared-target-not-scanned.provenance.yaml.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import yaml

from l9_ci.contracts import (
    CoverageStatus,
    FindingBundle,
    ProviderRun,
    SnapshotDescriptor,
)
from l9_ci.gates import GateStatus, evaluate_gate
from l9_ci.pipeline import execute_and_normalize
from l9_ci.providers import (
    ProviderExecutionRequest,
    ProviderNormalizationContext,
)
from l9_ci.providers.semgrep import SemgrepProvider
from l9_ci.rulesets.semgrep import ruleset_dir
from tests.semgrep_requirement import requires_semgrep

FIXTURE_ROOT = Path("tests/fixtures/semgrep")
FIXTURE = FIXTURE_ROOT / "report-declared-target-not-scanned.json"
PROVENANCE = FIXTURE_ROOT / "report-declared-target-not-scanned.provenance.yaml"
UNSCANNED = "fixtures/l9-routing.pyfixture"
SCANNED = (
    "fixtures/l9-routing.py",
    "fixtures/routing_pyfixture_copy.py",
    "heldout/decoy_marker.py",
    "heldout/gate_client_ok.py",
    "heldout/ingress_ok.py",
    "heldout/unrelated.py",
)
DECLARED = (
    "fixtures/l9-routing.py",
    UNSCANNED,
    *SCANNED[1:],
)


def _report() -> dict[str, Any]:
    report: dict[str, Any] = json.loads(FIXTURE.read_text(encoding="utf-8"))
    return report


def _normalize(declared: tuple[str, ...], *, required: bool = True):
    return SemgrepProvider().normalize(
        _report(),
        ProviderNormalizationContext(
            snapshot_id="snapshot-1",
            repository_root=Path(".").resolve(),
            provider_version="1.186.0",
            required=required,
            declared_targets=declared,
        ),
    )


def _gate_status(normalization) -> GateStatus:
    # Coverage alone: the captured findings are unclassified here, and a
    # bundle with unclassified findings is INVALID before coverage is read.
    bundle = FindingBundle(
        SDK_version="1.0.0",
        generated_at="2026-12-04T00:00:00Z",
        snapshot=SnapshotDescriptor("snapshot-1", "."),
        providers=(ProviderRun("semgrep", "1.0.0", "1.186.0", "execute", True),),
        evidence=(),
        findings=(),
        classifications=(),
        provider_failures=normalization.failures,
        coverage=(normalization.coverage,),
    )
    return evaluate_gate(bundle).status


def test_the_fixture_is_the_captured_run() -> None:
    provenance = yaml.safe_load(PROVENANCE.read_text(encoding="utf-8"))
    digest = hashlib.sha256(FIXTURE.read_bytes()).hexdigest()
    assert provenance["output_checksum"] == f"sha256:{digest}"
    assert provenance["Semgrep_version"] == _report()["version"] == "1.186.0"
    command = provenance["command"]
    assert tuple(command[command.index("--") + 1 :]) == DECLARED
    paths = _report()["paths"]
    assert sorted(paths["scanned"]) == sorted(SCANNED)
    assert UNSCANNED not in paths["scanned"]
    assert "skipped" not in paths
    assert _report()["errors"] == []


def test_a_declared_target_that_was_not_scanned_makes_coverage_partial() -> None:
    result = _normalize(DECLARED)

    assert result.coverage.status is CoverageStatus.PARTIAL
    assert result.coverage.files_considered == 7
    assert result.coverage.files_analyzed == 6
    named = [item for item in result.coverage.limitations if UNSCANNED in item]
    assert len(named) == 1
    assert "1 of 7 declared target(s) in the run's languages (python)" in named[0]


def test_a_required_run_with_an_unscanned_target_does_not_pass() -> None:
    assert _gate_status(_normalize(DECLARED)) is GateStatus.INCOMPLETE


def test_every_declared_target_scanned_stays_complete() -> None:
    result = _normalize(SCANNED)

    assert result.coverage.status is CoverageStatus.COMPLETE
    assert result.coverage.files_considered == 6
    assert result.coverage.files_analyzed == 6
    assert _gate_status(result) is GateStatus.PASS


def test_a_default_scope_run_names_no_targets_and_is_unchanged() -> None:
    # Empty targets mean Semgrep's own scan root: no file was declared, so the
    # report's inventory is all there is to reconcile against.
    result = _normalize(())

    assert result.coverage.status is CoverageStatus.COMPLETE
    assert result.coverage.files_considered == 6


def test_findings_and_identity_do_not_depend_on_the_declared_scope() -> None:
    with_scope = _normalize(DECLARED)
    without_scope = _normalize(())

    def identities(result) -> list[tuple[str, str | None, str]]:
        return sorted(
            (
                finding.provider_rule_id,
                finding.canonical_rule_id,
                finding.attributes["identity_resolution_status"],
            )
            for finding in result.findings
        )

    assert len(with_scope.findings) == 49
    assert identities(with_scope) == identities(without_scope)
    assert {finding.finding_id for finding in with_scope.findings} == {
        finding.finding_id for finding in without_scope.findings
    }


class _ReplayProvider(SemgrepProvider):
    """Replays the captured report through the bounded runner."""

    def __init__(self, report_path: Path) -> None:
        super().__init__()
        self._report_path = report_path
        self.contexts: list[ProviderNormalizationContext] = []

    def detect(self, repository_root: Path) -> bool:
        return True

    def validate_configuration(self, repository_root: Path) -> Sequence[str]:
        return ()

    def execute(self, request):
        from l9_ci.providers import ProviderExecutionResult

        return ProviderExecutionResult(
            exit_code=0, report_path=self._report_path, stdout="", stderr=""
        )

    def normalize(self, report: Mapping[str, Any], context):
        self.contexts.append(context)
        return super().normalize(report, context)


def _request(root: Path, targets: tuple[str, ...]) -> ProviderExecutionRequest:
    return ProviderExecutionRequest(
        repository_root=root,
        output_path=root / "report.json",
        timeout_seconds=60,
        output_size_limit_bytes=50_000_000,
        targets=targets,
    )


def _context(root: Path) -> ProviderNormalizationContext:
    return ProviderNormalizationContext(
        snapshot_id="snapshot-1",
        repository_root=root,
        provider_version="1.186.0",
        required=True,
    )


def test_the_runner_reconciles_the_executed_targets(tmp_path: Path) -> None:
    provider = _ReplayProvider(FIXTURE.resolve())

    result = execute_and_normalize(
        provider, request=_request(tmp_path, DECLARED), context=_context(tmp_path)
    )

    (context,) = provider.contexts
    assert context.declared_targets == DECLARED
    assert result.coverage.status is CoverageStatus.PARTIAL
    assert any(UNSCANNED in item for item in result.coverage.limitations)


@requires_semgrep
def test_semgrep_drops_an_unrecognised_suffix_and_coverage_says_so(
    tmp_path: Path,
) -> None:
    source = Path("tests/fixtures/semgrep/rules/python/l9-routing.pyfixture")
    (tmp_path / "routing.pyfixture").write_bytes(source.read_bytes())
    (tmp_path / "routing.py").write_bytes(source.read_bytes())
    rules = ruleset_dir("python") / "l9-routing.yml"
    request = ProviderExecutionRequest(
        repository_root=tmp_path,
        output_path=tmp_path / "out" / "report.json",
        timeout_seconds=300,
        output_size_limit_bytes=50_000_000,
        arguments=("--metrics=off", "--disable-nosem", "--config", str(rules)),
        targets=("routing.py", "routing.pyfixture"),
    )
    provider = SemgrepProvider()
    context = ProviderNormalizationContext(
        snapshot_id="snapshot-1",
        repository_root=tmp_path,
        provider_version=provider.detect_version(),
        required=True,
    )

    result = execute_and_normalize(provider, request=request, context=context)

    assert result.findings, "the .py copy is scanned and its positives found"
    assert result.coverage.status is CoverageStatus.PARTIAL
    assert result.coverage.files_considered == 2
    assert result.coverage.files_analyzed == 1
    assert any("routing.pyfixture" in item for item in result.coverage.limitations)


# Audit #160 (SDK-R1-COVERAGE, auditor-2). A required central run declares
# every tracked file in scope (l9_ci/rulesets/semgrep/scope.py), and a
# language run legitimately does not scan files no rule of that language can
# analyse: Semgrep 1.186.0 leaves README.md, LICENSE and data.json out of
# paths.scanned with no error and no paths.skipped entry, exactly as it does the
# .pyfixture. Reconciling every declared target against paths.scanned
# therefore turns COMPLETE coverage into PARTIAL, and a required provider's
# gate INCOMPLETE, on any repository that tracks a file the run's language does
# not cover. Measured on this repository at 6156ce9c with Semgrep 1.186.0
# (`l9-ci semgrep run --language python --required --no-registry-config
# --derive-snapshot`): main 231 of 231 complete; c712b15e 231 of 482 partial,
# "251 of 482 declared target(s) were not scanned" (.md, .yml, CODEOWNERS...).
NOT_APPLICABLE = ("README.md", "LICENSE", "config/settings.json")


def test_audit_out_of_language_targets_keep_coverage_complete() -> None:
    result = _normalize((*SCANNED, *NOT_APPLICABLE))

    assert result.coverage.status is CoverageStatus.COMPLETE, (
        result.coverage.limitations
    )
    assert not [
        item for item in result.coverage.limitations if "declared target" in item
    ]
    assert _gate_status(result) is not GateStatus.INCOMPLETE


def test_the_provider_language_table_matches_the_consumer_rulepack_table() -> None:
    # Providers may not import rulesets, so the provider keeps its own copy of
    # Semgrep's language-suffix table; the two must not drift.
    from l9_ci.providers.semgrep import provider
    from l9_ci.rulesets.semgrep import consumer

    assert dict(provider._LANGUAGE_SUFFIXES) == dict(consumer._LANGUAGE_SUFFIXES)

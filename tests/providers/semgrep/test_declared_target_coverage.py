"""A declared in-language target Semgrep did not scan is missing evidence.

Coverage is reconciled against the run's declared targets, but only those whose
suffix Semgrep maps to a language the run analysed: a required central run
declares every tracked file (l9_ci/rulesets/semgrep/scope.py), and a README, a
LICENSE or a ``.pyfixture`` is out of a Python run's language, neither
considered nor missing. A declared ``.py`` target that is absent from
``paths.scanned`` was never analyzed, so coverage is PARTIAL with a limitation
naming it, and a required run's gate is INCOMPLETE, never PASS.

The fixture is a real Semgrep 1.186.0 run with seven declared targets and six
scanned (the seventh, ``fixtures/l9-routing.pyfixture``, is the T-PROBE R1
case; see report-declared-target-not-scanned.provenance.yaml). The in-language
regression removes one declared ``.py`` target from that report's
``paths.scanned``: Semgrep does not drop a ``.py`` target on its own, so the
case is built from the captured report rather than captured.
"""

from __future__ import annotations

import copy
import hashlib
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import yaml

from l9_ci.artifacts import load_and_validate_bundle
from l9_ci.contracts import (
    CoverageStatus,
    FindingBundle,
    ProviderRun,
    SnapshotDescriptor,
)
from l9_ci.gates import GateStatus, evaluate_gate
from l9_ci.identity import RuleIdentityMap
from l9_ci.pipeline import (
    SemgrepPipelineRequest,
    execute_and_normalize,
    run_semgrep_pipeline,
)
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
PYFIXTURE = "fixtures/l9-routing.pyfixture"
CORE_POLICY = FIXTURE_ROOT / "core-semgrep-policy-v4.json"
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
    PYFIXTURE,
    *SCANNED[1:],
)
# The in-language regression: a declared .py target absent from paths.scanned.
DROPPED = "heldout/unrelated.py"


def _report(*, drop: str | None = None) -> dict[str, Any]:
    report: dict[str, Any] = json.loads(FIXTURE.read_text(encoding="utf-8"))
    if drop is not None:
        report = copy.deepcopy(report)
        report["paths"]["scanned"] = [
            path for path in report["paths"]["scanned"] if path != drop
        ]
    return report


def _normalize(
    declared: tuple[str, ...], *, required: bool = True, drop: str | None = None
):
    return SemgrepProvider().normalize(
        _report(drop=drop),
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


# Identity resolution is configured (a map is loaded) but maps nothing here: a
# finding without trusted metadata cannot bind to a canonical identity, so a
# report whose findings are all like that is TOTAL identity loss.
_EMPTY_IDENTITY_MAP = RuleIdentityMap.from_dict(
    {
        "schema": "l9.identity-map/v1",
        "metadata": {"provider_id": "semgrep", "version": "1.0.0"},
        "rules": {},
    }
)

# A check_id kept resolved in the mixed identity report.
_KEPT_RULE = "l9.routing.requests-direct-node-dispatch"


def _without_canonical_identity(
    report: dict[str, Any], *, keep: frozenset[str] = frozenset()
) -> dict[str, Any]:
    """The recorded report with trusted canonical identity removed.

    ``keep`` names check_ids whose trusted ``metadata.l9.canonical_rule_id``
    stays, so the returned report mixes resolved and unresolved findings.
    """
    report = copy.deepcopy(report)
    for result in report["results"]:
        if result["check_id"] in keep:
            continue
        metadata = result["extra"].get("metadata")
        l9 = metadata.get("l9") if isinstance(metadata, dict) else None
        if isinstance(l9, dict):
            l9.pop("canonical_rule_id", None)
    return report


def _normalize_with_identity(report: dict[str, Any]):
    return SemgrepProvider(identity_map=_EMPTY_IDENTITY_MAP).normalize(
        report,
        ProviderNormalizationContext(
            snapshot_id="snapshot-1",
            repository_root=Path(".").resolve(),
            provider_version="1.186.0",
            required=True,
            declared_targets=SCANNED,
        ),
    )


def test_the_fixture_is_the_captured_run() -> None:
    provenance = yaml.safe_load(PROVENANCE.read_text(encoding="utf-8"))
    digest = hashlib.sha256(FIXTURE.read_bytes()).hexdigest()
    assert provenance["output_checksum"] == f"sha256:{digest}"
    assert provenance["Semgrep_version"] == _report()["version"] == "1.186.0"
    command = provenance["command"]
    assert tuple(command[command.index("--") + 1 :]) == DECLARED
    paths = _report()["paths"]
    assert sorted(paths["scanned"]) == sorted(SCANNED)
    assert PYFIXTURE not in paths["scanned"]
    assert "skipped" not in paths
    assert _report()["errors"] == []


def test_a_declared_python_target_that_was_not_scanned_makes_coverage_partial() -> None:
    result = _normalize(SCANNED, drop=DROPPED)

    assert result.coverage.status is CoverageStatus.PARTIAL
    assert result.coverage.files_considered == 6
    assert result.coverage.files_analyzed == 5
    named = [item for item in result.coverage.limitations if DROPPED in item]
    assert len(named) == 1
    assert "1 of 6 declared target(s) in the run's languages (python)" in named[0]


def test_a_required_run_with_an_unscanned_python_target_does_not_pass() -> None:
    assert _gate_status(_normalize(SCANNED, drop=DROPPED)) is GateStatus.INCOMPLETE


def test_a_declared_pyfixture_is_out_of_language_and_coverage_stays_complete() -> None:
    # Semgrep maps no language to .pyfixture, so a Python run does not
    # analyse it and coverage does not wait for it (T-PROBE R1, reclassified).
    result = _normalize(DECLARED)

    assert result.coverage.status is CoverageStatus.COMPLETE
    assert result.coverage.files_considered == 6
    assert result.coverage.files_analyzed == 6
    assert not [item for item in result.coverage.limitations if PYFIXTURE in item]
    assert _gate_status(result) is GateStatus.PASS


def test_every_declared_target_scanned_stays_complete() -> None:
    result = _normalize(SCANNED)

    assert result.coverage.status is CoverageStatus.COMPLETE
    assert result.coverage.files_considered == 6
    assert result.coverage.files_analyzed == 6
    assert _gate_status(result) is GateStatus.PASS


def test_every_finding_unresolved_is_total_identity_loss_and_partial() -> None:
    # (a) TOTAL identity loss: the run produced findings and none bound to a
    # canonical identity. Coverage is PARTIAL and the record names the reason.
    result = _normalize_with_identity(_without_canonical_identity(_report()))

    assert result.findings
    assert all(finding.canonical_rule_id is None for finding in result.findings)
    assert result.coverage.status is CoverageStatus.PARTIAL
    named = [
        item for item in result.coverage.limitations if "total identity loss" in item
    ]
    assert len(named) == 1
    assert f"none of the {len(result.findings)} finding(s)" in named[0]
    assert _gate_status(result) is GateStatus.INCOMPLETE


def test_a_mix_of_resolved_and_unresolved_findings_stays_complete() -> None:
    # (c) Some unresolved findings alongside resolved ones is NOT identity
    # loss: every declared target is scanned, so coverage stays COMPLETE.
    result = _normalize_with_identity(
        _without_canonical_identity(_report(), keep=frozenset({_KEPT_RULE}))
    )

    resolved = {f.canonical_rule_id for f in result.findings if f.canonical_rule_id}
    unresolved = [f for f in result.findings if f.canonical_rule_id is None]
    assert resolved and unresolved, "the report must mix resolved and unresolved"
    assert result.coverage.status is CoverageStatus.COMPLETE
    assert not [
        item for item in result.coverage.limitations if "total identity loss" in item
    ]
    assert _gate_status(result) is GateStatus.PASS


def test_fully_resolved_and_fully_scanned_stays_complete() -> None:
    # (d) Every finding resolved, every target scanned: coverage is COMPLETE
    # even with identity resolution configured.
    result = _normalize_with_identity(_report())

    assert result.findings
    assert all(finding.canonical_rule_id is not None for finding in result.findings)
    assert result.coverage.status is CoverageStatus.COMPLETE
    assert result.coverage.files_analyzed == len(SCANNED)
    assert _gate_status(result) is GateStatus.PASS


def test_required_run_without_identity_map_binds_trusted_identity() -> None:
    # No map loaded: trusted ``metadata.l9`` still binds every finding, so a
    # required run of the captured report has no identity loss.
    result = _normalize(SCANNED)

    assert len(result.findings) == 49
    assert all(finding.canonical_rule_id is not None for finding in result.findings)
    assert result.coverage.status is CoverageStatus.COMPLETE


def test_required_run_without_identity_map_never_passes_on_unbound_findings(
    tmp_path: Path,
) -> None:
    # The audit probe of #166: a required run with no identity map whose 49
    # findings all lack a canonical identity. A coverage-only gate (findings
    # withheld) reads PASS there, but the gate a required run actually reaches
    # evaluates the findings too: under the Core policy every one of the 49 is
    # still classified by its provider rule and accounted for, so the run can
    # never pass on findings it could not attribute.
    report_path = tmp_path / "report.json"
    report_path.write_text(
        json.dumps(_without_canonical_identity(_report())), encoding="utf-8"
    )
    output = tmp_path / "out" / "bundle.json"
    run_semgrep_pipeline(
        SemgrepPipelineRequest(
            report_path=report_path,
            repository_root=Path(".").resolve(),
            snapshot_id="snapshot-1",
            SDK_version="1.0.0",
            output_path=output,
            provider_version="1.186.0",
            policy_path=CORE_POLICY,
            required=True,
            generated_at="2026-12-09T00:00:00Z",
        )
    )
    bundle = load_and_validate_bundle(output)
    gate = evaluate_gate(bundle)

    assert len(bundle.findings) == 49
    assert all(finding.canonical_rule_id is None for finding in bundle.findings)
    assert gate.status is not GateStatus.PASS
    accounted = set(gate.blocking_finding_ids) | set(gate.unresolved_finding_ids)
    assert gate.status is GateStatus.INCOMPLETE or accounted == {
        finding.finding_id for finding in bundle.findings
    }


def test_a_default_scope_run_names_no_targets_and_is_unchanged() -> None:
    # Empty targets mean Semgrep's own scan root: no file was declared, so the
    # report's inventory is all there is to reconcile against.
    result = _normalize((), drop=DROPPED)

    assert result.coverage.status is CoverageStatus.COMPLETE
    assert result.coverage.files_considered == 5


def test_findings_and_identity_do_not_depend_on_the_declared_scope() -> None:
    with_scope = _normalize(SCANNED, drop=DROPPED)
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
    """Replays a report through the bounded runner."""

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
    report_path = tmp_path / "dropped.json"
    report_path.write_text(json.dumps(_report(drop=DROPPED)), encoding="utf-8")
    provider = _ReplayProvider(report_path)

    result = execute_and_normalize(
        provider, request=_request(tmp_path, DECLARED), context=_context(tmp_path)
    )

    (context,) = provider.contexts
    assert context.declared_targets == DECLARED
    assert result.coverage.status is CoverageStatus.PARTIAL
    assert any(DROPPED in item for item in result.coverage.limitations)
    assert not any(PYFIXTURE in item for item in result.coverage.limitations)


@requires_semgrep
def test_semgrep_leaves_an_unmapped_suffix_out_and_coverage_stays_complete(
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
    assert result.coverage.status is CoverageStatus.COMPLETE
    assert result.coverage.files_considered == 1
    assert result.coverage.files_analyzed == 1
    assert not [
        item for item in result.coverage.limitations if "declared target" in item
    ]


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


# Audit #160 recheck at d0e410da (auditor-2). The run's languages are derived
# from the files Semgrep did scan, and each path maps to one language (first
# match), although `.js` is listed for both javascript and typescript. The
# packaged TypeScript rules declare languages [typescript, javascript], so a
# TypeScript run analyses `.js`. When every declared `.js` target is dropped
# while `.ts` files are scanned, the run's languages read {typescript}, `.js`
# maps to javascript, and the dropped in-language targets are never
# reconciled: coverage reports COMPLETE. The run's languages must come from
# what the run was asked to analyse, not from what it happened to scan.
def test_audit_dropped_js_in_a_typescript_run_is_not_complete() -> None:
    report = _report()
    report["paths"] = {"scanned": ["src/app.ts"]}
    report["results"] = []
    result = SemgrepProvider().normalize(
        report,
        ProviderNormalizationContext(
            snapshot_id="snapshot-1",
            repository_root=Path(".").resolve(),
            provider_version="1.186.0",
            required=True,
            declared_targets=("src/app.ts", "src/legacy.js"),
        ),
    )

    assert result.coverage.status is CoverageStatus.PARTIAL, result.coverage
    assert any("src/legacy.js" in item for item in result.coverage.limitations)


def _normalize_languages(
    scanned: list[str], declared: tuple[str, ...], languages: tuple[str, ...]
):
    report = _report()
    report["paths"] = {"scanned": scanned}
    report["results"] = []
    return SemgrepProvider().normalize(
        report,
        ProviderNormalizationContext(
            snapshot_id="snapshot-1",
            repository_root=Path(".").resolve(),
            provider_version="1.186.0",
            required=True,
            declared_targets=declared,
            languages=languages,
        ),
    )


def test_the_requested_languages_decide_which_targets_are_reconciled() -> None:
    # A TypeScript run (its rules declare typescript and javascript): every
    # .js/.ts target counts, the README and JSON do not.
    result = _normalize_languages(
        ["src/app.ts"],
        ("src/app.ts", "src/legacy.js", "src/view.tsx", "README.md", "data.json"),
        ("javascript", "typescript"),
    )

    assert result.coverage.status is CoverageStatus.PARTIAL
    assert result.coverage.files_considered == 3
    named = [i for i in result.coverage.limitations if "declared target" in i]
    assert len(named) == 1
    assert "src/legacy.js" in named[0] and "src/view.tsx" in named[0]
    assert "README.md" not in named[0] and "data.json" not in named[0]


def test_a_requested_language_with_nothing_scanned_is_not_self_confirmed() -> None:
    # Every declared .py target dropped while another file was scanned: the
    # requested language still makes them count.
    result = _normalize_languages(
        ["notes/setup.sh"], ("app/main.py", "notes/setup.sh"), ("python",)
    )

    assert result.coverage.status is CoverageStatus.PARTIAL
    assert any("app/main.py" in i for i in result.coverage.limitations)


def test_the_pipeline_reads_the_run_languages_from_its_rules() -> None:
    from l9_ci.pipeline.semgrep import SemgrepPipelineRequest, _run_languages

    def languages(language: str) -> tuple[str, ...]:
        return _run_languages(
            SemgrepPipelineRequest(
                report_path=Path("report.json"),
                repository_root=Path("."),
                SDK_version="2.0.0",
                output_path=Path("bundle.json"),
                execution_arguments=("--config", str(ruleset_dir(language))),
                languages=(language,),
            )
        )

    assert languages("python") == ("python",)
    assert languages("typescript") == ("javascript", "typescript")


def test_a_registry_config_adds_only_the_requested_language() -> None:
    from l9_ci.pipeline.semgrep import SemgrepPipelineRequest, _run_languages

    request = SemgrepPipelineRequest(
        report_path=Path("report.json"),
        repository_root=Path("."),
        SDK_version="2.0.0",
        output_path=Path("bundle.json"),
        execution_arguments=("--config", "p/python"),
        languages=("python",),
    )

    assert _run_languages(request) == ("python",)

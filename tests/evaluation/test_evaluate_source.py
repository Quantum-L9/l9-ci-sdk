"""Witnesses for l9_ci.evaluation (ADR 0026; campaign cases B01, B02).

Every evaluation here runs the real Semgrep executable at the pinned version
through the SDK's own provider and fail-closed sequence. No result is mocked.
The missing-Semgrep witness empties PATH, so the real detection path reports
the failure.
"""

from __future__ import annotations

import ast
import hashlib
import json
import os
import tempfile
from pathlib import Path

import pytest
import yaml

import l9_ci
from l9_ci.contracts import CoverageStatus, ProviderFailureType
from l9_ci.evaluation import source as source_module
from l9_ci.identity import RuleIdentityMap
from l9_ci.rulesets.semgrep import ruleset_dir
from l9_ci.evaluation import (
    SOURCE_EVALUATION_PROTOCOL,
    SOURCE_EVALUATION_SCHEMA_VERSION,
    EvaluatedRule,
    PackRuleset,
    SourceEvaluation,
    SourceEvaluationError,
    evaluate_source,
)
from tests.semgrep_requirement import requires_semgrep

KNOWN_BAD = "import os\n\nvalue = eval(os.environ['X'])\n"
KNOWN_GOOD = "import os\n\nvalue = int(os.environ['X'])\n"
PACKAGED_RULE = "l9.baseline.python.exec-eval-use"
PACKAGED_CANONICAL = "L9-PYTHON-EXEC-EVAL-USE"

PACK_RULE = b"""rules:
  - id: acme.no-print-call
    languages: [python]
    severity: WARNING
    message: print() is not allowed in this pack's scope.
    paths:
      include: ["*.py"]
    metadata:
      l9:
        canonical_rule_id: PACK-ACME-NO-PRINT-CALL
    pattern: print(...)
"""


def _pack(files: dict[str, bytes], **overrides: object) -> PackRuleset:
    arguments: dict[str, object] = {
        "pack_id": "acme",
        "pack_version": "1.4.0",
        "rule_files": files,
        "sha256": {
            name: hashlib.sha256(data).hexdigest() for name, data in files.items()
        },
        "provenance": {
            "corpus_snapshot": "corpus-2026-12-01",
            "compiler_version": "0.3.0",
            "taxonomy_version": "2",
        },
    }
    arguments.update(overrides)
    return PackRuleset(**arguments)  # type: ignore[arg-type]


@pytest.fixture
def private_tmp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point the system temporary directory at an empty, observed folder."""
    base = tmp_path / "system-tmp"
    base.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(base))
    return base


# --- B01: an exact in-memory edit, the real provider, no mocked result.


@requires_semgrep
def test_b01_known_bad_edit_reports_the_packaged_rule(private_tmp: Path) -> None:
    result = evaluate_source("pkg/service.py", KNOWN_BAD, "l9-baseline")

    assert result.complete is True
    assert result.failures == ()
    assert result.coverage.status is CoverageStatus.COMPLETE
    hits = [f for f in result.findings if f.canonical_rule_id == PACKAGED_CANONICAL]
    assert len(hits) == 1
    finding = hits[0]
    # The check ID is the bare rule ID on every machine: no temporary path.
    assert finding.provider_rule_id == PACKAGED_RULE
    assert [(loc.normalized_path, loc.start_line) for loc in finding.locations] == [
        ("pkg/service.py", 3)
    ]
    known = {record.evidence_id for record in result.evidence}
    assert finding.evidence_ids and set(finding.evidence_ids) <= known
    assert result.content_sha256 == hashlib.sha256(KNOWN_BAD.encode()).hexdigest()
    assert result.protocol == SOURCE_EVALUATION_PROTOCOL
    assert result.schema_version == SOURCE_EVALUATION_SCHEMA_VERSION


@requires_semgrep
def test_b01_known_good_edit_is_complete_and_clean(private_tmp: Path) -> None:
    result = evaluate_source("pkg/service.py", KNOWN_GOOD, "l9-baseline")

    assert result.complete is True
    assert result.findings == ()
    assert result.failures == ()


@requires_semgrep
def test_b01_the_same_edit_yields_the_same_identities(private_tmp: Path) -> None:
    first = evaluate_source("pkg/service.py", KNOWN_BAD, "l9-baseline")
    second = evaluate_source("pkg/service.py", KNOWN_BAD, "l9-baseline")

    assert first.snapshot_id == second.snapshot_id
    assert [f.finding_id for f in first.findings] == [
        f.finding_id for f in second.findings
    ]
    assert [e.evidence_id for e in first.evidence] == [
        e.evidence_id for e in second.evidence
    ]


def test_b01_missing_semgrep_is_incomplete_not_clean(
    private_tmp: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    empty = tmp_path / "empty-path"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))

    result = evaluate_source("pkg/service.py", KNOWN_BAD, "l9-baseline")

    assert result.complete is False
    assert result.findings == ()
    assert [f.failure_type for f in result.failures] == [
        ProviderFailureType.NOT_INSTALLED
    ]
    assert result.limitations


def test_b01_the_evaluator_reuses_the_existing_provider_and_sequence() -> None:
    """No second scanner: the module runs Semgrep only through the SDK provider."""
    source = Path(l9_ci.evaluation.__file__).with_name("source.py").read_text("utf-8")
    tree = ast.parse(source)
    imported = {
        node.module
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module
    } | {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    }
    assert "l9_ci.pipeline.runner" in imported
    assert "l9_ci.providers" in imported
    assert "execute_and_normalize(" in source
    # The one process the module starts itself is the version probe, run with
    # the private environment; every scan goes through the provider.
    runs = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "subprocess"
    ]
    assert len(runs) == 1
    argv = runs[0].args[0]
    assert isinstance(argv, ast.List)
    assert [ast.unparse(element) for element in argv.elts] == [
        "executable",
        "'--version'",
    ]


# --- B02: versioned, exact public surface; argument failures are explicit.


def test_b02_exports_are_exact() -> None:
    assert l9_ci.evaluation.__all__ == [
        "EvaluatedRule",
        "PackRuleset",
        "SOURCE_EVALUATION_PROTOCOL",
        "SOURCE_EVALUATION_SCHEMA_VERSION",
        "SourceEvaluation",
        "SourceEvaluationError",
        "evaluate_source",
    ]
    assert SOURCE_EVALUATION_PROTOCOL == "l9.source-evaluation"
    assert SOURCE_EVALUATION_SCHEMA_VERSION == "1.1.0"
    assert l9_ci.__version__ == "2.5.0"


@pytest.mark.parametrize(
    ("path", "ruleset", "kwargs"),
    [
        ("/abs/service.py", "l9-baseline", {}),
        ("../service.py", "l9-baseline", {}),
        ("pkg/./service.py", "l9-baseline", {}),
        ("-service.py", "l9-baseline", {}),
        ("pkg\\service.py", "l9-baseline", {}),
        ("pkg/service.rb", "l9-baseline", {}),
        ("pkg/service.py", "p/python", {}),
        ("pkg/service.py", "l9-unknown", {}),
        ("pkg/service.py", "l9-baseline", {"timeout_seconds": 0}),
        ("pkg/service.py", "l9-baseline", {"output_size_limit_bytes": -1}),
    ],
)
def test_b02_invalid_arguments_raise_before_anything_runs(
    path: str, ruleset: str, kwargs: dict[str, int], private_tmp: Path
) -> None:
    with pytest.raises(SourceEvaluationError):
        evaluate_source(path, KNOWN_BAD, ruleset, **kwargs)
    assert list(private_tmp.iterdir()) == []


def test_b02_a_result_with_dangling_evidence_references_is_refused() -> None:
    from l9_ci.contracts import Coverage, Finding, SourceLocation

    finding = Finding(
        finding_id="fn_x",
        snapshot_id="sha256:" + "0" * 64,
        provider_id="semgrep",
        provider_rule_id=PACKAGED_RULE,
        category="security",
        message="m",
        evidence_ids=("ev_missing",),
        locations=(SourceLocation("pkg/service.py", 1),),
        fingerprint="f",
    )
    coverage = Coverage("semgrep", CoverageStatus.COMPLETE, 1, 1, ())
    with pytest.raises(ValueError, match="do not resolve"):
        SourceEvaluation(
            path="pkg/service.py",
            content_sha256="0" * 64,
            snapshot_id="sha256:" + "0" * 64,
            ruleset="l9-baseline",
            provider_version=None,
            evidence=(),
            findings=(finding,),
            coverage=coverage,
            failures=(),
            limitations=(),
            complete=True,
        )


# --- Decision 2a: the pack is add-only, digest-bound and validated first.


@requires_semgrep
def test_pack_rules_add_findings_with_pack_provenance(private_tmp: Path) -> None:
    content = KNOWN_BAD + "print(value)\n"
    result = evaluate_source(
        "pkg/service.py", content, "l9-baseline", pack=_pack({"rules.yml": PACK_RULE})
    )

    assert result.complete is True
    by_rule = {f.canonical_rule_id: f for f in result.findings}
    # The packaged baseline still runs; the pack only adds.
    assert PACKAGED_CANONICAL in by_rule
    pack_finding = by_rule["PACK-ACME-NO-PRINT-CALL"]
    assert pack_finding.provider_rule_id == "acme.no-print-call"
    provenance = pack_finding.attributes["l9_pack"]
    assert provenance["pack_id"] == "acme"
    assert provenance["pack_version"] == "1.4.0"
    assert provenance["corpus_snapshot"] == "corpus-2026-12-01"
    assert provenance["rule_file_sha256"] == {
        "rules.yml": hashlib.sha256(PACK_RULE).hexdigest()
    }
    assert "l9_pack" not in by_rule[PACKAGED_CANONICAL].attributes
    known = {record.evidence_id for record in result.evidence}
    assert set(pack_finding.evidence_ids) <= known


@requires_semgrep
def test_a_failing_pack_keeps_profile_findings_and_is_incomplete(
    private_tmp: Path,
) -> None:
    broken = PACK_RULE.replace(b"pattern: print(...)", b"pattern: print((")
    result = evaluate_source(
        "pkg/service.py", KNOWN_BAD, "l9-baseline", pack=_pack({"rules.yml": broken})
    )

    assert result.complete is False
    assert any(f.canonical_rule_id == PACKAGED_CANONICAL for f in result.findings)
    assert any("pack acme@1.4.0" in limitation for limitation in result.limitations)


@pytest.mark.parametrize(
    ("files", "overrides", "match"),
    [
        (
            {
                "rules.yml": PACK_RULE.replace(
                    b"acme.no-print-call", PACKAGED_RULE.encode()
                )
            },
            {},
            "not namespaced|redefines",
        ),
        (
            {"rules.yml": PACK_RULE.replace(b"acme.no-print-call", b"other.no-print")},
            {},
            "not namespaced",
        ),
        (
            {"rules.yml": PACK_RULE.replace(b"PACK-ACME-", b"L9-")},
            {},
            "canonical_rule_id",
        ),
        (
            {"rules.yml": PACK_RULE + b"    include: [p/python]\n"},
            {},
            "allow-list",
        ),
        ({"rules.yml": PACK_RULE}, {"sha256": {"rules.yml": "0" * 64}}, "sha256"),
        ({"../rules.yml": PACK_RULE}, {}, "plain"),
        ({"rules.yml": b"rules: []\n"}, {}, "non-empty"),
        ({"rules.yml": PACK_RULE}, {"pack_id": "Acme/x"}, "malformed"),
        ({"rules.yml": PACK_RULE}, {"provenance": {}}, "provenance"),
    ],
)
def test_an_invalid_pack_is_refused_before_anything_runs(
    files: dict[str, bytes], overrides: dict[str, object], match: str, private_tmp: Path
) -> None:
    with pytest.raises(SourceEvaluationError, match=match):
        evaluate_source(
            "pkg/service.py", KNOWN_BAD, "l9-baseline", pack=_pack(files, **overrides)
        )
    assert list(private_tmp.iterdir()) == []


# --- Temp-tree hygiene: nothing outside the private tree, nothing left behind.


@requires_semgrep
def test_the_private_tree_is_removed_and_the_cwd_untouched(
    private_tmp: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    checkout = tmp_path / "checkout"
    (checkout / "pkg").mkdir(parents=True)
    saved = checkout / "pkg" / "service.py"
    saved.write_text(KNOWN_GOOD, encoding="utf-8")
    monkeypatch.chdir(checkout)
    before = {p: p.read_bytes() for p in checkout.rglob("*") if p.is_file()}

    result = evaluate_source(
        "pkg/service.py", KNOWN_BAD, "l9-baseline", pack=_pack({"rules.yml": PACK_RULE})
    )

    # The unsaved edit was evaluated, not the saved file.
    assert any(f.canonical_rule_id == PACKAGED_CANONICAL for f in result.findings)
    assert {p: p.read_bytes() for p in checkout.rglob("*") if p.is_file()} == before
    assert list(private_tmp.iterdir()) == []


def test_the_private_tree_is_removed_after_a_failed_run(
    private_tmp: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    empty = tmp_path / "empty-path"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
    evaluate_source("pkg/service.py", KNOWN_BAD, "l9-baseline")
    assert list(private_tmp.iterdir()) == []
    assert os.environ["PATH"] == str(empty)


# --- Review findings on #161: a partial parse and a failing version probe are
# incomplete evaluations, never a clean result or an escaped exception.


@requires_semgrep
def test_a_partially_parsed_edit_is_incomplete(private_tmp: Path) -> None:
    # Semgrep 1.186.0 reports `x = = 1` as a warn-level PartialParsing error
    # while still listing the file as scanned.
    result = evaluate_source("pkg/service.py", "x = = 1\n", "l9-baseline")

    assert result.complete is False
    assert any("PartialParsing" in limitation for limitation in result.limitations)


def _raise_timeout(*_args: object, **_kwargs: object) -> None:
    import subprocess

    raise subprocess.TimeoutExpired(cmd=["semgrep", "--version"], timeout=10)


@requires_semgrep
def test_a_hung_version_probe_is_an_incomplete_evaluation(
    private_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from l9_ci.evaluation.source import _PrivateSemgrepProvider as SemgrepProvider

    monkeypatch.setattr(SemgrepProvider, "detect_version", _raise_timeout)

    result = evaluate_source("pkg/service.py", KNOWN_BAD, "l9-baseline")

    assert result.complete is False
    assert result.findings == ()
    assert [f.failure_type for f in result.failures] == [
        ProviderFailureType.CONFIGURATION_ERROR
    ]
    assert list(private_tmp.iterdir()) == []


@requires_semgrep
def test_a_probe_failing_inside_the_run_is_an_incomplete_evaluation(
    private_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from l9_ci.evaluation.source import _PrivateSemgrepProvider as SemgrepProvider

    real = SemgrepProvider.detect_version
    calls = {"count": 0}

    def first_call_only(self: SemgrepProvider) -> str | None:
        calls["count"] += 1
        if calls["count"] == 1:
            return real(self)
        _raise_timeout()
        return None

    monkeypatch.setattr(SemgrepProvider, "detect_version", first_call_only)

    result = evaluate_source("pkg/service.py", KNOWN_BAD, "l9-baseline")

    assert result.complete is False
    assert [f.failure_type for f in result.failures] == [
        ProviderFailureType.EXECUTION_ERROR
    ]
    assert "TimeoutExpired" in result.failures[0].message
    assert list(private_tmp.iterdir()) == []


# --- Auditor findings (CI-CONSTELLATION v4, lane SDK-EVAL-IMPL, PR #161) ----
# Added by the independent auditor. The builder must not edit, move or delete
# the class below; fix the evaluator instead.


class TestAuditorFindings:
    @requires_semgrep
    def test_nothing_is_written_to_home_or_the_process_temp_dir(
        self, private_tmp: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """ADR 0026: evaluate_source never writes outside its private tree.

        The Semgrep subprocess inherits HOME and TMPDIR, and Semgrep writes
        ~/.semgrep/settings.yml, ~/.semgrep/semgrep.log,
        ~/.cache/semgrep_version and a semgrep-mcp directory under TMPDIR.
        Each of those is a write outside the private temporary tree.
        """
        home = tmp_path / "observed-home"
        process_tmp = tmp_path / "observed-process-tmp"
        home.mkdir()
        process_tmp.mkdir()
        monkeypatch.setenv("HOME", str(home))
        monkeypatch.setenv("TMPDIR", str(process_tmp))
        monkeypatch.delenv("XDG_CACHE_HOME", raising=False)
        monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)

        result = evaluate_source("pkg/service.py", KNOWN_BAD, "l9-baseline")

        assert any(f.canonical_rule_id == PACKAGED_CANONICAL for f in result.findings)
        written = sorted(
            path.relative_to(tmp_path).as_posix()
            for root in (home, process_tmp)
            for path in root.rglob("*")
        )
        assert written == []
        assert list(private_tmp.iterdir()) == []


# --- Evaluated rules (ADR 0026 decision 4a; l9-ci-sdk issue #213): a caller
# can tell "this rule ran and found nothing" from "this rule never ran".

BROAD_EXCEPT = EvaluatedRule(
    canonical_rule_id="L9-PYTHON-BROAD-EXCEPT",
    provider_rule_id="l9.baseline.python.broad-except",
)
EXEC_EVAL = EvaluatedRule(
    canonical_rule_id=PACKAGED_CANONICAL, provider_rule_id=PACKAGED_RULE
)


@requires_semgrep
def test_a_clean_edit_names_the_packaged_rules_that_ran(private_tmp: Path) -> None:
    result = evaluate_source("pkg/service.py", KNOWN_GOOD, "l9-baseline")

    assert result.complete is True
    assert result.findings == ()
    assert BROAD_EXCEPT in result.evaluated_rules
    assert EXEC_EVAL in result.evaluated_rules
    assert list(result.evaluated_rules) == sorted(
        result.evaluated_rules,
        key=lambda rule: (rule.canonical_rule_id, rule.provider_rule_id),
    )


@requires_semgrep
def test_a_finding_carries_the_identity_its_rule_is_listed_under(
    private_tmp: Path,
) -> None:
    result = evaluate_source("pkg/service.py", KNOWN_BAD, "l9-baseline")

    listed = {
        (rule.canonical_rule_id, rule.provider_rule_id)
        for rule in result.evaluated_rules
    }
    reported = {
        (finding.canonical_rule_id, finding.provider_rule_id)
        for finding in result.findings
    }
    assert (PACKAGED_CANONICAL, PACKAGED_RULE) in reported
    assert reported <= listed


@requires_semgrep
def test_a_rule_the_profile_does_not_run_on_the_document_is_not_listed(
    private_tmp: Path,
) -> None:
    result = evaluate_source(
        "pkg/service.py",
        KNOWN_GOOD,
        "l9-baseline",
        pack=_pack({"rules.yml": PACK_RULE}),
    )

    assert result.complete is True
    canonical = {rule.canonical_rule_id for rule in result.evaluated_rules}
    # Only packaged profile rules are listed: not the pack's own rule, and no
    # rule packaged for another language.
    assert "PACK-ACME-NO-PRINT-CALL" not in canonical
    provider = {rule.provider_rule_id for rule in result.evaluated_rules}
    assert provider and provider <= _packaged_ids("python")
    assert not provider & (_packaged_ids("typescript") - _packaged_ids("python"))


def _packaged_ids(language: str) -> set[str]:
    return {
        rule["id"]
        for source in sorted(ruleset_dir(language).glob("*.yml"))
        for rule in yaml.safe_load(source.read_text(encoding="utf-8"))["rules"]
    }


def test_a_failed_run_lists_no_evaluated_rule(
    private_tmp: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    empty = tmp_path / "empty-path"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))

    result = evaluate_source("pkg/service.py", KNOWN_GOOD, "l9-baseline")

    assert result.complete is False
    assert result.evaluated_rules == ()


def _report(tmp_path: Path, **document: object) -> Path:
    report = tmp_path / "report.json"
    report.write_text(json.dumps(document), encoding="utf-8")
    return report


CANDIDATES = (BROAD_EXCEPT, EXEC_EVAL)
SCANNED = {"scanned": ["pkg/service.py"]}


def test_a_rule_semgrep_skipped_is_not_listed(tmp_path: Path) -> None:
    report = _report(
        tmp_path,
        paths=SCANNED,
        errors=[],
        skipped_rules=[{"rule_id": "tmp.x." + BROAD_EXCEPT.provider_rule_id}],
    )

    assert source_module._evaluated_rules(CANDIDATES, report, "pkg/service.py") == (
        EXEC_EVAL,
    )


def test_a_rule_named_by_a_semgrep_error_is_not_listed(tmp_path: Path) -> None:
    report = _report(
        tmp_path,
        paths=SCANNED,
        errors=[{"type": "Timeout", "rule_id": EXEC_EVAL.provider_rule_id}],
        skipped_rules=[],
    )

    assert source_module._evaluated_rules(CANDIDATES, report, "pkg/service.py") == (
        BROAD_EXCEPT,
    )


def test_a_rule_skipped_for_the_document_is_not_listed(tmp_path: Path) -> None:
    skipped = {"path": "pkg/service.py", "rule_id": BROAD_EXCEPT.provider_rule_id}
    report = _report(
        tmp_path,
        paths={**SCANNED, "skipped": [{**skipped, "reason": "too_many_matches"}]},
    )
    assert source_module._evaluated_rules(CANDIDATES, report, "pkg/service.py") == (
        EXEC_EVAL,
    )

    # A rule set aside because the document cannot match it did evaluate it.
    report = _report(
        tmp_path,
        paths={**SCANNED, "skipped": [{**skipped, "reason": "irrelevant_rule"}]},
    )
    assert (
        source_module._evaluated_rules(CANDIDATES, report, "pkg/service.py")
        == CANDIDATES
    )


@pytest.mark.parametrize(
    "document",
    [
        {"paths": {"scanned": []}},
        {"paths": {"scanned": ["pkg/other.py"]}},
        {"paths": {**SCANNED, "skipped": [{"path": "pkg/service.py"}]}},
        {"results": []},
    ],
)
def test_no_rule_is_listed_when_the_report_does_not_show_the_document_scanned(
    tmp_path: Path, document: dict[str, object]
) -> None:
    report = _report(tmp_path, **document)

    assert source_module._evaluated_rules(CANDIDATES, report, "pkg/service.py") == ()


def test_no_rule_is_listed_for_an_unreadable_report(tmp_path: Path) -> None:
    missing = tmp_path / "absent.json"
    assert source_module._evaluated_rules(CANDIDATES, missing, "pkg/service.py") == ()
    garbled = tmp_path / "garbled.json"
    garbled.write_text("{not json", encoding="utf-8")
    assert source_module._evaluated_rules(CANDIDATES, garbled, "pkg/service.py") == ()


def test_a_rule_narrowed_to_some_documents_is_not_a_candidate(tmp_path: Path) -> None:
    rules = tmp_path / "rules.yml"
    rules.write_text(
        """rules:
  - id: l9.sample.python.everywhere
    languages: [python]
    metadata: {l9: {canonical_rule_id: L9-SAMPLE-EVERYWHERE}}
    pattern: a
  - id: l9.sample.python.mapped
    languages: [python]
    pattern: b
  - id: l9.sample.python.unmapped
    languages: [python]
    pattern: c
  - id: l9.sample.python.narrowed
    languages: [python]
    paths: {include: ["src/*.py"]}
    metadata: {l9: {canonical_rule_id: L9-SAMPLE-NARROWED}}
    pattern: d
  - id: l9.sample.typescript.other
    languages: [typescript]
    metadata: {l9: {canonical_rule_id: L9-SAMPLE-OTHER-LANGUAGE}}
    pattern: e
""",
        encoding="utf-8",
    )
    identity_map = RuleIdentityMap(
        provider_id="semgrep",
        version="1.0.0",
        rules={"l9.sample.python.mapped": "L9-SAMPLE-MAPPED"},
    )

    assert source_module._packaged_rule_identities(
        (rules,), "python", identity_map
    ) == (
        EvaluatedRule("L9-SAMPLE-EVERYWHERE", "l9.sample.python.everywhere"),
        EvaluatedRule("L9-SAMPLE-MAPPED", "l9.sample.python.mapped"),
    )

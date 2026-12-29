"""Guardrails over this repo's GitHub Actions wiring (ported from PR #16).

Organization L9 analysis of this repository is executed by the GitHub
organization required-workflow ruleset from ``Quantum-L9/l9-ci-core`` ``main``
``.github/workflows/org-ci.yml`` (ADR-0016). Nothing in this tree selects a
Core or SDK revision, so these tests keep the remaining repository-owned
workflows honest and make sure the consumer-owned Core wiring the migration
removed cannot quietly regrow:

* no workflow references ``Quantum-L9/l9-ci-core``, ``L9_CORE_REF``, or
  ``L9_SDK_REF``, and no ``l9-analysis*`` / ``l9-nightly`` caller returns
  (any of these re-creates a consumer-owned Core revision);
* every external action reference is pinned to an immutable commit SHA
  (covers ci.yml too, so the AUD-008 pinning cannot regress);
* external references come only from an explicit vendor allow-list (no rogue
  third-party org); this repository's own reusable workflows are called by
  local ``./`` path, never by an SDK SHA;
* least-privilege permissions (``contents: read``; write scopes stay
  explicitly bounded per workflow);
* governance files parse as JSON.

Workflow discovery is extension-complete: GitHub runs both ``*.yml`` and
``*.yaml`` under ``.github/workflows``, so a guard that globbed only ``*.yml``
could be evaded by a ``.yaml`` caller. Discovery and ``uses:`` parsing reuse
``lint/check_action_pins.py`` (the yaml-governance action-pin checker) so the
two do not drift into subtly different grammars.

Originally proposed as a standalone workflow + unittest module in PR #16;
folded into the canonical architecture suite so the invariants run under the
same self-validation gate (ci.yml) as every other architecture test, instead
of adding a second, separately-maintained checker.
"""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path
from typing import Any, Iterator

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = REPO_ROOT / ".github" / "workflows"
GOVERNANCE = REPO_ROOT / ".github" / "governance"

WORKFLOW_EXTENSIONS = (".yml", ".yaml")


def _load_action_pins_module():  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location(
        "l9_lint_check_action_pins", REPO_ROOT / "lint" / "check_action_pins.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_ACTION_PINS = _load_action_pins_module()
# Canonical `uses:` grammar shared with the action-pin checker: optional list
# dash, optional quotes, ref up to whitespace/quote/comment.
_USES = _ACTION_PINS.USES
_LOCAL_PREFIXES: tuple[str, ...] = tuple(_ACTION_PINS.LOCAL_PREFIXES)
_SHA_PIN = re.compile(r"@[0-9a-fA-F]{40}$")
_WRITE_SCOPE = re.compile(
    r"(?m)^\s+(actions|checks|contents|deployments|discussions|"
    r"id-token|issues|packages|pages|pull-requests|"
    r"repository-projects|security-events|statuses):\s+write"
)

# Consumer-owned organization CI ownership markers. Any of these in a workflow
# means this repository is again selecting a Core or SDK revision for
# organization CI, which the org ruleset owns (ADR-0016).
_ORG_CI_OWNERSHIP_MARKERS = (
    "Quantum-L9/l9-ci-core",
    "L9_CORE_REF",
    "L9_SDK_REF",
)
# Stems of the removed Core callers. Behaviour, not the filename, decides
# ownership, but a returning caller under its old name is the likeliest shape.
_REMOVED_CALLER_STEMS = re.compile(r"^(l9-analysis.*|l9-nightly)$")


def workflow_files(root: Path) -> list[Path]:
    """Every workflow GitHub would run under ``root``: ``*.yml`` and ``*.yaml``."""
    return sorted(
        path
        for path in root.iterdir()
        if path.is_file() and path.suffix in WORKFLOW_EXTENSIONS
    )


ALL_WORKFLOWS = workflow_files(WORKFLOWS)


def _uses_refs(path: Path) -> Iterator[tuple[int, str]]:
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        match = _USES.match(line)
        if not match:
            continue
        yield number, match.group(1)


def _is_local(ref: str) -> bool:
    return ref.startswith(_LOCAL_PREFIXES)


def test_workflow_discovery_is_extension_complete(tmp_path: Path) -> None:
    (tmp_path / "a.yml").write_text("name: a\n", encoding="utf-8")
    (tmp_path / "b.yaml").write_text("name: b\n", encoding="utf-8")
    (tmp_path / "notes.md").write_text("ignored\n", encoding="utf-8")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "c.yml").write_text("name: c\n", encoding="utf-8")
    assert [path.name for path in workflow_files(tmp_path)] == ["a.yml", "b.yaml"]


def test_uses_grammar_matches_step_and_job_forms() -> None:
    # Step form (list item), job form (mapping value), quoted, and commented.
    cases = {
        "      - uses: actions/checkout@0123456789abcdef0123456789abcdef01234567  # v4": (
            "actions/checkout@0123456789abcdef0123456789abcdef01234567"
        ),
        "    uses: ./.github/workflows/l9-biome-scan.yml": (
            "./.github/workflows/l9-biome-scan.yml"
        ),
        "  - uses: 'pypa/gh-action-pypi-publish@0123456789abcdef0123456789abcdef01234567'": (
            "pypa/gh-action-pypi-publish@0123456789abcdef0123456789abcdef01234567"
        ),
    }
    for line, expected in cases.items():
        match = _USES.match(line)
        assert match is not None, line
        assert match.group(1) == expected
    assert _USES.match("      # uses: not/a-ref@v1") is None


def test_workflows_exist() -> None:
    assert ALL_WORKFLOWS, "expected repository-owned workflows under .github/workflows"


def test_no_core_caller_workflow_returns() -> None:
    returned = sorted(
        path.name for path in ALL_WORKFLOWS if _REMOVED_CALLER_STEMS.match(path.stem)
    )
    assert returned == [], (
        f"Core caller workflows must not return (org ruleset runs Core main "
        f"org-ci.yml directly; ADR-0016): {returned}"
    )


@pytest.mark.parametrize(
    "workflow", ALL_WORKFLOWS, ids=[path.name for path in ALL_WORKFLOWS]
)
def test_no_consumer_owned_core_or_sdk_revision(workflow: Path) -> None:
    # Prose in comments may name Core (provenance notes); only executable
    # lines can select a revision, so comment lines are excluded.
    text = "\n".join(
        line
        for line in workflow.read_text(encoding="utf-8").splitlines()
        if not line.lstrip().startswith("#")
    )
    offenders = [marker for marker in _ORG_CI_OWNERSHIP_MARKERS if marker in text]
    assert offenders == [], (
        f"{workflow.name} selects a Core/SDK revision for organization CI "
        f"({offenders}); the GitHub org ruleset owns that (ADR-0016)"
    )
    sdk_pins = [
        f"{number}:{ref}"
        for number, ref in _uses_refs(workflow)
        if ref.startswith("Quantum-L9/l9-ci-sdk/")
    ]
    assert sdk_pins == [], (
        f"{workflow.name} pins this repository's own reusable workflow by SDK "
        f"SHA; dogfood callers use a local ./ path: {sdk_pins}"
    )


def test_every_action_reference_is_sha_pinned() -> None:
    # Applies to ALL workflows (including ci.yml): a mutable tag anywhere is a
    # supply-chain hole (AUD-008).
    offenders = [
        f"{workflow.name}:{number}:{ref}"
        for workflow in ALL_WORKFLOWS
        for number, ref in _uses_refs(workflow)
        if not _is_local(ref) and not _SHA_PIN.search(ref)
    ]
    assert offenders == [], f"unpinned refs (need @<40-hex sha>): {offenders}"


# Known action vendors used by this repo (still SHA-pinned).
_ALLOWED_EXTERNAL_ACTION_PREFIXES = (
    "actions/",
    "pypa/gh-action-pypi-publish@",
)

# Workflows with intentional elevated write scopes beyond checks:write.
_ALLOWED_WRITE_SCOPES = {
    "l9-self-ci.yml": {"pull-requests"},  # marker comment
    "publish.yml": {"id-token", "actions"},  # OIDC publish + download-artifact
}

# Governance companions that are real YAML (not JSON-as-YAML).
_REAL_YAML_GOVERNANCE = frozenset({"rule-modes.selfci.yaml", "l9-ci-shared-spec.yaml"})


def test_external_references_are_allowlisted_vendors() -> None:
    offenders = [
        f"{workflow.name}:{number}:{ref}"
        for workflow in ALL_WORKFLOWS
        for number, ref in _uses_refs(workflow)
        if not _is_local(ref)
        and not any(
            ref.startswith(prefix) for prefix in _ALLOWED_EXTERNAL_ACTION_PREFIXES
        )
    ]
    assert offenders == [], f"non-allowlisted external refs: {offenders}"


@pytest.mark.parametrize(
    "workflow", ALL_WORKFLOWS, ids=[path.name for path in ALL_WORKFLOWS]
)
def test_least_privilege_permissions(workflow: Path) -> None:
    text = workflow.read_text(encoding="utf-8")
    assert re.search(r"(?m)^\s*contents:\s+(read|write)\s*$", text), (
        f"{workflow.name} must declare contents: read|write"
    )
    scopes = set(_WRITE_SCOPE.findall(text))
    allowed = {"checks"} | _ALLOWED_WRITE_SCOPES.get(workflow.name, set())
    forbidden = scopes - allowed
    assert forbidden == set(), (
        f"{workflow.name} requests forbidden write scopes: {sorted(forbidden)}"
    )


def _load_workflow(name: str) -> dict[object, Any]:
    document = yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))
    assert isinstance(document, dict)
    return document


def test_a_pull_request_head_runs_self_validation_once() -> None:
    # `push: ["**"]` beside `pull_request` ran the whole job twice per PR head.
    workflow = _load_workflow("ci.yml")
    triggers = workflow.get("on", workflow.get(True))
    assert isinstance(triggers, dict)
    assert triggers["push"] == {"branches": ["main"]}
    assert "pull_request" in triggers
    assert triggers["pull_request"] is None, "a filter would leave some PRs unrun"


def test_ruff_and_mypy_run_only_in_the_required_job() -> None:
    # The required check runs them over the whole tree; an advisory copy in
    # l9-self-ci.yml repeated them and could never change a verdict. On a pull
    # request into the default branch Core's required check runs them instead
    # (test_only_the_core_owned_static_checks_skip_on_a_default_branch_pr).
    validate = _load_workflow("ci.yml")["jobs"]["validate"]
    assert validate["name"] == "Lint, type-check, test, coverage"
    commands = {step.get("run") for step in validate["steps"]}
    assert {
        "python -m ruff check .",
        "python -m ruff format --check .",
        "python -m mypy l9_ci",
    } <= commands
    self_ci = _load_workflow("l9-self-ci.yml")["jobs"]
    repeated = [
        f"{job_id}: {line.strip()}"
        for job_id, job in self_ci.items()
        for step in job["steps"]
        for line in str(step.get("run", "")).splitlines()
        if re.match(r"\s*(python3? -m )?(ruff|mypy)\s", line)
    ]
    assert repeated == [], f"l9-self-ci.yml repeats ci.yml static checks: {repeated}"


# ci.yml steps Core's required check also runs on a pull request into the
# default branch (`make check`, Repo.mk repo-check). Only these may carry the
# condition below; every other gate runs on every pull request.
CORE_OWNED_ON_DEFAULT_BRANCH_PR = {
    "ruff_check": "python -m ruff check .",
    "ruff_format": "python -m ruff format --check .",
    "mypy": "python -m mypy l9_ci",
}
NOT_A_DEFAULT_BRANCH_PR = (
    "github.event_name != 'pull_request' || "
    "github.base_ref != github.event.repository.default_branch"
)
IS_A_DEFAULT_BRANCH_PR = (
    "${{ github.event_name == 'pull_request' && "
    "github.base_ref == github.event.repository.default_branch }}"
)


def test_only_the_core_owned_static_checks_skip_on_a_default_branch_pr() -> None:
    validate = _load_workflow("ci.yml")["jobs"]["validate"]
    assert "if" not in validate, "the required job must report on every event"
    steps = {step["id"]: step for step in validate["steps"] if "id" in step}
    for step_id, command in CORE_OWNED_ON_DEFAULT_BRANCH_PR.items():
        assert steps[step_id]["run"] == command
        assert steps[step_id]["if"] == NOT_A_DEFAULT_BRANCH_PR, step_id
    # The same commands are what Core runs: Repo.mk repo-check.
    recipe = re.search(
        r"^repo-check:.*\n((?:\t.+\n)+)",
        (REPO_ROOT / "Repo.mk").read_text(encoding="utf-8"),
        re.M,
    )
    assert recipe, "repo-check recipe not found in Repo.mk"
    assert [
        line.strip().replace("$(PYTHON)", "python")
        for line in recipe.group(1).splitlines()
    ] == list(CORE_OWNED_ON_DEFAULT_BRANCH_PR.values())
    # No other step may depend on the pull request's base, and the only other
    # conditions are the two event selections of the pytest steps.
    event_only = {
        "pytest_cov": (
            "github.event_name != 'schedule' && "
            "github.event_name != 'workflow_dispatch'"
        ),
        "pytest_cov_full": (
            "github.event_name == 'schedule' || "
            "github.event_name == 'workflow_dispatch'"
        ),
    }
    for step in validate["steps"]:
        step_id = step.get("id")
        if step_id in CORE_OWNED_ON_DEFAULT_BRANCH_PR:
            continue
        condition = step.get("if")
        if step_id in event_only:
            assert condition == event_only[step_id], step_id
        elif step_id is None:
            assert condition in (None, "always()"), step
        else:
            assert condition is None, f"{step_id} must run on every event"
    # The pull-request pytest step carries the coverage floor Core does not.
    assert "--cov-fail-under=83" in steps["pytest_cov"]["run"]


def test_a_skipped_gate_is_never_reported_as_passed() -> None:
    validate = _load_workflow("ci.yml")["jobs"]["validate"]
    evaluate = validate["steps"][-1]
    assert evaluate["if"] == "always()"
    assert evaluate["env"]["CORE_OWNS_STATIC"] == IS_A_DEFAULT_BRANCH_PR
    run = evaluate["run"]
    # Pass only on success; a skip needs a declared reason, else it fails.
    assert 'if [ "$outcome" = "success" ]; then' in run
    assert '[ "$outcome" = "skipped" ] && [ -n "$not_run_reason" ]' in run
    for name, env in (
        ("ruff check", "R_RUFF_CHECK"),
        ("ruff format check", "R_RUFF_FORMAT"),
        ("mypy", "R_MYPY"),
    ):
        assert f'check "{name}" "${env}" "$core_static"' in run
    for name, env in (
        ("compileall", "R_COMPILEALL"),
        ("semgrep rule fixtures", "R_SEMGREP_FIXTURES"),
        ("gitleaks fixture tests", "R_GITLEAKS_FIXTURES"),
        ("critical gate evaluator 100% branch coverage", "R_GATE_EVAL_COV"),
        ("generate commit-bound validation evidence", "R_GEN_EVIDENCE"),
        ("tracked manifest must be current", "R_MANIFEST"),
    ):
        assert f'check "{name}" "${env}"\n' in run, name
    evidence = next(s for s in validate["steps"] if s.get("id") == "gen_evidence")
    assert evidence["env"] == {"L9_STATIC_CHECKS_RUN_BY_CORE": IS_A_DEFAULT_BRANCH_PR}


def test_validation_evidence_does_not_claim_commands_core_ran() -> None:
    spec = importlib.util.spec_from_file_location(
        "l9_generate_validation_report",
        REPO_ROOT / "scripts" / "generate_validation_report.py",
    )
    assert spec is not None
    assert spec.loader is not None
    report = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(report)
    static = list(CORE_OWNED_ON_DEFAULT_BRANCH_PR.values())
    assert report.CORE_OWNED_STATIC_COMMANDS == static
    for environ in ({}, {report.STATIC_CHECKS_RUN_BY_CORE_ENV: "false"}):
        here = report.gate_command_evidence(environ)
        assert here["gate_commands"] == report.GATE_COMMANDS
        assert here["gate_commands_run_by_core"] == []
    core = report.gate_command_evidence({report.STATIC_CHECKS_RUN_BY_CORE_ENV: "true"})
    assert core["gate_commands_run_by_core"] == static
    assert not set(static) & set(core["gate_commands"])
    assert sorted(core["gate_commands"] + static) == sorted(report.GATE_COMMANDS)


def test_only_a_pull_request_run_is_cancelled_by_a_newer_one() -> None:
    concurrency = _load_workflow("ci.yml")["concurrency"]
    assert concurrency == {
        "group": (
            "${{ github.workflow }}-"
            "${{ github.event.pull_request.number || github.run_id }}"
        ),
        "cancel-in-progress": "${{ github.event_name == 'pull_request' }}",
    }


def test_governance_files_are_valid_json() -> None:
    files = sorted(GOVERNANCE.glob("*.yaml"))
    assert files, "no .github/governance/*.yaml files found"
    for path in files:
        if path.name in _REAL_YAML_GOVERNANCE:
            continue
        try:
            json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as error:
            pytest.fail(f"{path.name} is not valid JSON: {error}")

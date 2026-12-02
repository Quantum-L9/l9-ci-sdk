"""Every collected test file runs on a pull request (SDK-PR-COVERAGE).

The pull-request pytest step of .github/workflows/ci.yml runs
``make repo-test-fast``, which runs ``pytest -q $(PYTEST_FAST_PATHS)`` plus any
other arguments its Repo.mk recipe carries. This guard asks pytest itself what
that selection collects (so path and ``-m``/``-k`` selection are both honoured)
and fails on any test file collected under ``testpaths`` that it does not
select. Tests that run the real Semgrep binary skip in that step; the guard
also proves they are all reachable by the Semgrep step's ``-m semgrep`` run.

Local guard only: Core lane CORE-PR-COVERAGE-GUARD supersedes it with an
organization-wide guard, and this file is deleted then
(docs/ci/SDK-PR-COVERAGE.md).
"""

from __future__ import annotations

import re
import shlex
import subprocess
import sys
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
REPO_MK = REPO_ROOT / "Repo.mk"
CI_YML = REPO_ROOT / ".github" / "workflows" / "ci.yml"
SEMGREP_HELPER = REPO_ROOT / "tests" / "semgrep_requirement.py"

# A collected test file deliberately left off the pull-request selection, with
# the reason. Empty: every file runs on a PR. An entry needs a named reason.
UNSELECTED_ON_PR: dict[str, str] = {}


def _make_variable(name: str) -> list[str]:
    match = re.search(
        rf"^{name}\s*:=\s*(.+)$", REPO_MK.read_text(encoding="utf-8"), re.M
    )
    assert match, f"{name} not found in Repo.mk"
    return match.group(1).split()


def _recipe_selection_args() -> list[str]:
    """Selection arguments the repo-test-fast recipe adds besides the paths."""
    text = REPO_MK.read_text(encoding="utf-8")
    match = re.search(r"^repo-test-fast:.*\n((?:\t.*\n)+)", text, re.M)
    assert match, "repo-test-fast recipe not found in Repo.mk"
    recipe = " ".join(line.strip() for line in match.group(1).splitlines())
    tokens = shlex.split(recipe)
    assert "$(PYTEST_FAST_PATHS)" in tokens, recipe
    after = tokens[tokens.index("pytest") + 1 :]
    return [
        t for t in after if t not in {"$(PYTEST_FAST_PATHS)", "$(PYTEST_ARGS)", "-q"}
    ]


def _collected_files(*args: str) -> set[str]:
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "--collect-only",
            "-q",
            "-p",
            "no:cacheprovider",
            *args,
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    # 0: collected; 5: nothing collected (a valid, empty selection).
    assert result.returncode in (0, 5), result.stdout + result.stderr
    return {
        line.split("::", 1)[0] for line in result.stdout.splitlines() if "::" in line
    }


def test_every_collected_test_file_is_selected_on_pull_requests() -> None:
    every = _collected_files()
    assert every, "pytest collected nothing under testpaths"
    selected = _collected_files(
        *_make_variable("PYTEST_FAST_PATHS"), *_recipe_selection_args()
    )

    for path, reason in UNSELECTED_ON_PR.items():
        assert reason.strip(), f"{path}: an exception needs a named reason"
    unselected = sorted(every - selected - set(UNSELECTED_ON_PR))
    assert unselected == [], (
        "collected test files the pull-request selection (Repo.mk "
        f"PYTEST_FAST_PATHS) does not run: {unselected}"
    )
    stale = sorted(set(UNSELECTED_ON_PR) - (every - selected))
    assert stale == [], (
        f"UNSELECTED_ON_PR names files that are selected or gone: {stale}"
    )


def _ci_step(step_id: str) -> dict[str, object]:
    workflow = yaml.safe_load(CI_YML.read_text(encoding="utf-8"))
    for job in workflow["jobs"].values():
        for step in job.get("steps", []):
            if step.get("id") == step_id:
                return dict(step)
    raise AssertionError(f"ci.yml has no step with id {step_id}")


def test_pull_request_pytest_step_runs_the_repo_mk_selection() -> None:
    step = _ci_step("pytest_cov")
    run = str(step["run"])
    assert "make --no-print-directory repo-test-fast" in run, run
    # No second, hand-maintained list of test folders beside Repo.mk.
    assert not re.search(r"\btests/\w", run), run


def test_validation_report_records_the_ci_pull_request_command() -> None:
    """VALIDATION_REPORT.json records the command CI runs, not a third list."""
    sys.path.insert(0, str(REPO_ROOT / "scripts"))
    try:
        import generate_validation_report as report
    finally:
        sys.path.remove(str(REPO_ROOT / "scripts"))
    run = " ".join(str(_ci_step("pytest_cov")["run"]).split())
    assert run in report.GATE_COMMANDS, (run, report.GATE_COMMANDS)


def test_semgrep_step_runs_every_semgrep_marked_test() -> None:
    """The Semgrep step selects ``-m semgrep`` over the same bounded list.

    A bare ``tests`` root would read as a whole-suite run to Core's static
    expense judge, which does not evaluate markers; the shared list is both
    bounded and, by the test above, complete.
    """
    run = str(_ci_step("semgrep_rule_fixtures")["run"])
    assert "L9_REQUIRE_SEMGREP=1" in run
    assert "make --no-print-directory repo-test-semgrep" in run, run
    match = re.search(
        r"^repo-test-semgrep:.*\n\t(.+)$", REPO_MK.read_text(encoding="utf-8"), re.M
    )
    assert match, "repo-test-semgrep recipe not found in Repo.mk"
    tokens = shlex.split(match.group(1))
    assert tokens[tokens.index("-m", tokens.index("pytest")) + 1] == "semgrep"
    assert "$(PYTEST_FAST_PATHS)" in tokens
    assert not any(t.startswith("tests") for t in tokens), tokens


def test_semgrep_executable_is_only_checked_through_the_shared_helper() -> None:
    """A test that looks for Semgrep any other way escapes ``-m semgrep``."""
    offenders = []
    for path in sorted((REPO_ROOT / "tests").rglob("*.py")):
        if path == SEMGREP_HELPER:
            continue
        text = path.read_text(encoding="utf-8")
        if re.search(r"""which\(\s*["']semgrep["']\s*\)""", text):
            offenders.append(str(path.relative_to(REPO_ROOT)))
    assert offenders == [], (
        "check for Semgrep with tests.semgrep_requirement.requires_semgrep: "
        f"{offenders}"
    )

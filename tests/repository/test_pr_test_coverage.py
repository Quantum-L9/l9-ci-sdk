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

import fnmatch
import os
import re
import shlex
import subprocess
import sys
import tomllib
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


def _own_selection_env() -> dict[str, str]:
    """The environment without options an outer runner added to this run.

    Core's required check narrows a pull request's tests by setting
    ``PYTEST_ADDOPTS`` to ``--ignore`` every file the change cannot affect
    (l9-ci-core ``docs/pr-test-scope.md``). A nested pytest inherits it, so the
    collection below would report that run's narrowing as files Repo.mk does
    not select. This guard measures the repository's own selection.
    """
    return {k: v for k, v in os.environ.items() if k != "PYTEST_ADDOPTS"}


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
        env=_own_selection_env(),
        capture_output=True,
        text=True,
        check=False,
    )
    # 0: collected; 5: nothing collected (a valid, empty selection).
    assert result.returncode in (0, 5), result.stdout + result.stderr
    return {
        line.split("::", 1)[0] for line in result.stdout.splitlines() if "::" in line
    }


def _test_files_on_disk() -> set[str]:
    """Every test module under ``testpaths``, read from disk, not collected.

    Collection cannot be the baseline: ``addopts`` (a marker, keyword or
    ``--deselect``) and a conftest (``collect_ignore``, ``pytest_ignore_collect``
    or a ``pytest_collection_modifyitems`` deselect) remove a file from every
    collection alike, so it would run on no pull request while this guard
    passed. The files are matched by the configured ``python_files`` patterns
    and the walk skips the configured ``norecursedirs``, the two settings
    pytest itself uses to find test modules.
    """
    pyproject = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text("utf-8"))
    options = pyproject["tool"]["pytest"]["ini_options"]
    patterns = options.get("python_files", ["test_*.py", "*_test.py"])
    skipped = options.get("norecursedirs", [])
    files: set[str] = set()
    for testpath in options.get("testpaths", ["."]):
        for directory, subdirectories, names in os.walk(REPO_ROOT / testpath):
            subdirectories[:] = sorted(
                name
                for name in subdirectories
                if not any(fnmatch.fnmatch(name, glob) for glob in skipped)
            )
            for name in names:
                if any(fnmatch.fnmatch(name, glob) for glob in patterns):
                    path = Path(directory, name).relative_to(REPO_ROOT)
                    files.add(path.as_posix())
    return files


def test_every_collected_test_file_is_selected_on_pull_requests() -> None:
    # The baseline is every test module on disk (_test_files_on_disk), and the
    # selection is what CI's own command collects, with its addopts and
    # conftests, because CI runs with them. A file the selection does not
    # collect, for any reason, runs on no pull request and fails here.
    every = _test_files_on_disk()
    assert every, "no test module found under testpaths"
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


# --- Audit of PR #154 (SDK-PR-COVERAGE): the guard's baseline must be every
# test file, not what the configuration already selects. Both collections run
# under the repository's pytest configuration, so a marker, keyword or
# --deselect in `addopts` removes a file from the baseline and the selection
# alike: the file then runs on no pull request (nor anywhere) while the guard
# passes. Reproduced on a copy of this tree. Auditor-authored; the builder
# fixes the guard, not this test.


def _copy_of_this_tree(destination: Path) -> Path:
    import shutil

    shutil.copytree(
        REPO_ROOT,
        destination,
        ignore=shutil.ignore_patterns(
            ".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache"
        ),
    )
    return destination


def test_audit_a_file_hidden_by_addopts_fails_the_guard(tmp_path: Path) -> None:
    hidden = {
        "marker": ('-m "not auditprobe"', "pytestmark = pytest.mark.auditprobe\n"),
        "keyword": ('-k "not auditprobe"', ""),
        "deselect": ("--deselect tests/yaml/test_auditprobe.py::test_auditprobe", ""),
    }
    for label, (addopts, mark) in hidden.items():
        tree = _copy_of_this_tree(tmp_path / label)
        pyproject = tree / "pyproject.toml"
        text = pyproject.read_text(encoding="utf-8")
        assert "[tool.pytest.ini_options]\n" in text
        pyproject.write_text(
            text.replace(
                "[tool.pytest.ini_options]\n",
                f"[tool.pytest.ini_options]\naddopts = '{addopts}'\n",
                1,
            ).replace(
                "markers = [\n", 'markers = [\n    "auditprobe: audit probe",\n', 1
            ),
            encoding="utf-8",
        )
        (tree / "tests" / "yaml" / "test_auditprobe.py").write_text(
            f"import pytest\n\n{mark}\n\ndef test_auditprobe():\n    assert True\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "-q",
                "-p",
                "no:cacheprovider",
                "tests/repository/test_pr_test_coverage.py"
                "::test_every_collected_test_file_is_selected_on_pull_requests",
            ],
            cwd=tree,
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode != 0, (
            f"{label}: tests/yaml/test_auditprobe.py runs on no pull request, "
            "yet the guard passed:\n" + result.stdout[-2000:]
        )


# --- Audit of PR #154, round 2: clearing addopts is not enough. A conftest's
# `pytest_collection_modifyitems` that deselects a file, or its
# `collect_ignore`, still removes the file from the baseline and the
# selection alike, so it runs on no pull request while the guard passes.
# Reproduced on a copy of this tree. The baseline must be the test files on
# disk, not what collection keeps. Auditor-authored; the builder fixes the
# guard, not this test.

_HIDING_CONFTESTS = {
    "deselect hook": (
        "def pytest_collection_modifyitems(config, items):\n"
        '    hidden = [i for i in items if i.path.name == "test_auditprobe.py"]\n'
        "    if hidden:\n"
        "        config.hook.pytest_deselected(items=hidden)\n"
        "        items[:] = [i for i in items if i not in hidden]\n"
    ),
    "collect_ignore": 'collect_ignore = ["test_auditprobe.py"]\n',
}


def test_audit_a_file_hidden_by_a_conftest_fails_the_guard(tmp_path: Path) -> None:
    for label, conftest in _HIDING_CONFTESTS.items():
        tree = _copy_of_this_tree(tmp_path / label.replace(" ", "-"))
        folder = tree / "tests" / "yaml"
        existing = folder / "conftest.py"
        before = existing.read_text(encoding="utf-8") if existing.exists() else ""
        existing.write_text(before + "\n\n" + conftest, encoding="utf-8")
        (folder / "test_auditprobe.py").write_text(
            "def test_auditprobe():\n    assert True\n", encoding="utf-8"
        )
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "-q",
                "-p",
                "no:cacheprovider",
                "tests/repository/test_pr_test_coverage.py"
                "::test_every_collected_test_file_is_selected_on_pull_requests",
            ],
            cwd=tree,
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode != 0, (
            f"{label}: tests/yaml/test_auditprobe.py runs on no pull request, "
            "yet the guard passed:\n" + result.stdout[-2000:]
        )

# SDK-PR-COVERAGE — every collected test file runs on a pull request

Lane `SDK-PR-COVERAGE` (master ruling 2026-12-02). Base: `origin/main` `e9407b71`.

## Contract

- Every test file pytest collects under `testpaths` (`tests`) is selected by
  `Repo.mk` `PYTEST_FAST_PATHS` on a pull-request run: 90 of 90 (89 before
  this change, plus the guard below).
- `tests/commands` and `tests/rulesets` run in `make test-fast`. All 21 of their
  files passed on the first run here (no defect found). This change adds no
  skip, xfail or deselect marker anywhere.
- `PYTEST_FAST_PATHS` is the only list. The ci.yml pull-request pytest step runs
  `make --no-print-directory repo-test-fast`, the same leaf Core's `test-fast`
  phase runs. `scripts/generate_validation_report.py` records that command,
  and no longer holds a third copy of the folder list.
- A test that runs the real Semgrep binary is decorated with
  `tests.semgrep_requirement.requires_semgrep`. The decorator marks the test
  `semgrep` and skips it where no `semgrep` is on PATH. With
  `L9_REQUIRE_SEMGREP=1`, a missing binary fails the test instead of skipping
  it. The ci.yml `semgrep rule fixtures` step runs `make repo-test-semgrep`
  (`pytest -m semgrep $(PYTEST_FAST_PATHS)`)
  with the pinned Semgrep, so it selects these tests by marker, not by a hand
  list of 5 files.
- The named Semgrep step stays. The pull-request pytest step has no Semgrep
  binary, so the `semgrep`-marked tests skip in test-fast and would run on no
  PR without this step.

### Defect found: Semgrep tests that ran on no PR

The old step ran 5 files by name. Seven tests needed Semgrep, were outside
those 5 files, and so ran on no PR. Adding their folders to test-fast alone
would not fix them, because they skip there:

| Test file | Semgrep tests that ran on no PR |
|---|---|
| `tests/rulesets/test_rulepack_composition.py` | 2 |
| `tests/rulesets/test_semgrep_rule_fixtures.py` | 1 |
| `tests/rulesets/test_semgrep_target_suffixes.py` | 3 (one parametrized ×2) |
| `tests/providers/semgrep/test_provider.py` | 1 (a runtime `pytest.skip`) |

The three `tests/rulesets` files also ignored `L9_REQUIRE_SEMGREP`, so they
skipped even where the binary was required. All of these now use the shared
decorator and run in the Semgrep step.

### 2026-12-29: static checks on a pull request into `main` are Core's

On a pull request into the default branch, the ci.yml job
`Lint, type-check, test, coverage` no longer runs `ruff check`,
`ruff format --check` and `mypy l9_ci`. Organization ruleset 30479387 requires
Core's `org-ci.yml` and its check `Analyze (central Core)` on `main`, and that
check runs `make check` (`Repo.mk` `repo-check`): the same three commands with
the same pinned ruff and mypy. The job still runs and reports on every pull
request, lists the three as "not run here" with that reason, and never counts
them as passed; a step skipped with no declared reason fails it. They run here
unchanged on a push to `main`, nightly, on dispatch and on a pull request into
any other base. If the ruleset stops requiring Core on `main`, they return
here: remove the three `if:` lines. The pull-request pytest step did not move.
It carries the branch-coverage floor (`--cov-fail-under=83`), and Core's
`test-fast` runs the same selection without coverage (`requirements-ci.txt`
has no `pytest-cov`). `tests/architecture/test_l9_wiring.py` pins the
condition and the steps that may carry it.

## Guard

`tests/repository/test_pr_test_coverage.py` sits in a fast path, so it runs on
every PR. Its checks:

1. Its baseline is every test module on disk under `testpaths`, matched by the
   configured `python_files` patterns, with the configured `norecursedirs`
   skipped. It is not what pytest collects: `addopts` (a marker, keyword or
   `--deselect`) and a conftest (`collect_ignore`, or a
   `pytest_collection_modifyitems` deselect) would remove a file from every
   collection alike, so the file would run on no pull request while the guard
   passed. The two audits of #154 hold one witness for each of these cases.
   The selection is `pytest --collect-only` on `PYTEST_FAST_PATHS` plus any
   selection arguments the `repo-test-fast` recipe carries, under the real
   configuration. pytest itself therefore applies the paths, any `-m`/`-k`
   expression, `addopts` and conftests. The test fails on any test module on
   disk that the selection does not collect. Exceptions go in
   `UNSELECTED_ON_PR`, with a named reason. The list is empty.
2. The ci.yml PR pytest step runs `repo-test-fast` and lists no `tests/...`
   folders of its own.
3. `VALIDATION_REPORT.json` records that same command.
4. The Semgrep step runs `make repo-test-semgrep` (`-m semgrep` over
   `PYTEST_FAST_PATHS`, never a bare `tests` root, which Core's static
   expense judge reads as a whole-suite run) under `L9_REQUIRE_SEMGREP=1`.
5. No test outside the shared helper calls `shutil.which("semgrep")`. A test
   that did would escape `-m semgrep`.

When this guard was pointed at the old list, it failed and named every file in
`tests/commands` and `tests/rulesets`.

**This is a local guard only.** Core lane `CORE-PR-COVERAGE-GUARD` will replace
it with an organization-wide guard. Delete this guard then.

## Before / after (per pull request)

Measured locally on 2026-12-02 (Python 3.13, the same toolchain for both).
The "before" run is `origin/main` `e9407b71`; the "after" run is this branch.
CI runs Python 3.12. Expect different absolute times there; the deltas are the
useful figures.

| ci.yml `validate` job step | Before: tests executed | Before: wall | After: tests executed | After: wall |
|---|---|---|---|---|
| pytest + branch coverage (PR selection) | 635 passed, 1 skipped | 13.0 s | 905 passed, 31 skipped (`semgrep`) | 40.8 s |
| semgrep rule fixtures: pytest part | 44 (5 named files) | 139.6 s | 31 (`-m semgrep`) | 151.5 s |
| **Total** | **679** | **152.6 s** | **936** | **192.3 s** |

| Measure | Before | After |
|---|---|---|
| Collected test files run on some PR | 73 of 89 | 90 of 90 |
| Collected tests that never run on a PR | 252 | 0 |
| Added wall-clock time, ci.yml `validate` job (one runner) | — | about +40 s, about +0.66 runner-minutes |
| Core `make test-fast` (no coverage) | 635 tests, 7.5 s | 905 tests, 26.5 s (about +19 s, +0.32 runner-minutes) |
| Total added runner time per PR | — | about +1.0 runner-minute |
| Coverage of the PR selection (`l9_ci`, branch) | 76.7 % locally (floor 77) | 84.1 % (floor raised to 83) |

The 252 tests that never ran on a PR are the 245 non-Semgrep tests in the 16
named files, plus the 7 Semgrep tests in the defect table above.

`make test` (the whole suite) and the nightly/dispatch run are unchanged.

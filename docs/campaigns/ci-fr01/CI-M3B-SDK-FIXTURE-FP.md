# CI-M3B — Semgrep fixture gitleaks false positives (CI-FR01, lane B18 rebuild of B16)

Brief-SHA256: 0231e35f97045d8b9102e523475812429f3a7a35cf6406e65df2e0de4816cde7

Repository: Quantum-L9/l9-ci-sdk. Issue: Quantum-L9/l9-ci-core#427 part 2.
Operator decision CI1 = B: "Proceed with the central Core correction. Preserve byte-exact archives
and eliminate verified scanner false positives without weakening security coverage." Gitleaks stays
allowlist-free.

## Problem

Core's gitleaks preset (`l9-ci-core` `presets/security/.gitleaks.toml`, rule
`l9-api-key-assignment`, literal class `[a-zA-Z0-9_\-]{20,}`) flags two Semgrep rule-test fixture
values in `tests/fixtures/semgrep/rules/python/l9-baseline-security.py`:

- line 93: an `API_KEY = "…"` assignment;
- line 99: a `client(api_key="…")` call;

each with the 23-character placeholder `Example0` × 3 less its final `0` (not quoted here, so this spec
does not itself match the rule).

Both are `# ruleid: l9.baseline.python.hardcoded-credential` positives — synthetic documentation
values, never credentials — introduced in commit `ff0320592c804dcf3bcc714ab50be1e45542cae7` (#140),
which is reachable from `main`.

## Change

1. **Fixture (HEAD).** The two values become `+`-separated documentation placeholders
   (CTO ANSWER M-CI-069): `API_KEY = "Docs+Example+Key+0001"` and
   `client(api_key="Docs+Example+Key+0002")`. Each stays a single quoted literal, so the Semgrep
   rule still matches it; `+` is outside gitleaks' literal class, so the preset no longer matches.
   Concatenation was rejected: the rule matches one quoted literal only, so it would remove both
   positives.
2. **History.** Commit `ff032059` is immutable and stays reachable, so its two findings are recorded
   by exact fingerprint in `.gitleaksignore`, citing the auditor's written verdict
   (https://github.com/Quantum-L9/l9-ci-core/issues/427#issuecomment-7539510570, "GITLEAKS
   FALSE-POSITIVE VERDICT: CONCUR", which names both fingerprints):
   - `ff0320592c804dcf3bcc714ab50be1e45542cae7:tests/fixtures/semgrep/rules/python/l9-baseline-security.py:l9-api-key-assignment:93`
   - `ff0320592c804dcf3bcc714ab50be1e45542cae7:tests/fixtures/semgrep/rules/python/l9-baseline-security.py:l9-api-key-assignment:99`
3. **Regression test (CTO DIRECTIVE, master M-CI-025).** `tests/rulesets/test_gitleaks_fixture_fingerprints.py`
   proves the exemption is no wider than the two fingerprints:
   - `.gitleaksignore` holds exactly the two reviewed fingerprints;
   - the mirror of Core's preset carries no allowlist;
   - the fixture as committed scans clean under Core's preset;
   - a real-shaped secret (assembled at run time, never committed) newly committed to the fixture,
     on a new line and on line 93 itself (same path, rule and line as a reviewed fingerprint,
     different commit), fails the scan with the repository's `.gitleaksignore` in force.
   The scans run in a temporary git repository. `.l9/core-gitleaks.toml` is a verbatim,
   non-authoritative mirror of Core's `presets/security/.gitleaks.toml` (Core `main` @
   `003b9c13e94810101f8279967ac6285538b75021`, sha256
   `34b839c639937b5ac2ccb38470eebbc806745e20db05d2d0eefcf498d4098f14`), pinned by `MIRROR_SOURCE` the
   same way `.l9/core-toolchain-lock.json` is. Tests that run the binary use
   `tests/gitleaks_requirement.py` (`requires_gitleaks`, marker `gitleaks`, modelled on
   `requires_semgrep`): they skip without gitleaks on PATH unless `L9_REQUIRE_GITLEAKS=1`.
4. **CI enforcement (CTO ANSWER B18 Q2).** A test that skips in CI is a false green, so
   `.github/workflows/ci.yml` gains the gate step `gitleaks fixture tests` (id
   `gitleaks_fixture_tests`, wired into "Evaluate all gates"). It reads `GITLEAKS_VERSION` (8.24.3)
   from `l9-self-ci.yml`, downloads the linux x64 archive over HTTPS only, verifies it with
   `sha256sum -c` against Core's binary lock
   (`l9-ci-core .github/actions/install-consumer-ci/locks/gitleaks-8.24.3.json`, sha256
   `9991e0b2903da4c8f6122b5c3186448b927a5da4deef1fe45271c3793f4ee29c`, equal to upstream
   `gitleaks_8.24.3_checksums.txt`), and runs
   `L9_REQUIRE_GITLEAKS=1 python -m pytest -q -p no:cacheprovider -m gitleaks tests/rulesets`. A
   missing binary fails, and pytest exits 5 if no test carries the marker. A first version selected
   `-m gitleaks tests`; Core's PR test-expense guard (`tools/pr_expense_guard.py`, check "Analyze
   (central Core)") judged that an unbounded `FULL_PYTEST`. A `Repo.mk` target was then refused by
   the ADR-0052 footprint check as outside this PR's file scope, so the step names the bounded
   directory itself, and `test_every_gitleaks_marked_test_is_inside_the_ci_selection` fails on any
   `requires_gitleaks` test outside `tests/rulesets`.
   `test_ci_runs_every_gitleaks_marked_test_with_the_binary_required` guards the step, its checksum
   and its evaluator wiring.
5. `MANIFEST.md` regenerated with the repository generator.

No rule or path allowlist is added anywhere; Core's preset is not edited.

## Evidence

Full (non-shallow) history of this branch's HEAD (`--log-opts=HEAD`, so other local refs are not
scanned), Core preset copied byte-for-byte from `l9-ci-core`
`main` @ `003b9c13e94810101f8279967ac6285538b75021`, gitleaks 8.24.3.

Before `.gitleaksignore` (fixture already rewritten at HEAD):

```text
$ gitleaks detect --source . --config .l9/core-gitleaks.toml --no-banner --redact --log-opts=HEAD --report-format json --report-path gl.json
INF 193 commits scanned.
WRN leaks found: 2
ff0320592c804dcf3bcc714ab50be1e45542cae7:tests/fixtures/semgrep/rules/python/l9-baseline-security.py:l9-api-key-assignment:93
ff0320592c804dcf3bcc714ab50be1e45542cae7:tests/fixtures/semgrep/rules/python/l9-baseline-security.py:l9-api-key-assignment:99
```

With `.gitleaksignore`:

```text
$ gitleaks detect --source . --config .l9/core-gitleaks.toml --no-banner --redact --log-opts=HEAD
INF 194 commits scanned.
INF no leaks found
```

Fixture tests keep their meaning and pass:

```text
$ semgrep --test --metrics=off --config l9_ci/rulesets/semgrep/python tests/fixtures/semgrep/rules/python
17/17: ✓ All tests passed
$ PYTHONPATH=. uv run --frozen pytest -q tests/rulesets
225 passed
```

Regression test (gitleaks 8.24.3 on PATH):

```text
$ PYTHONPATH=. python -m pytest -q tests/rulesets/test_gitleaks_fixture_fingerprints.py
8 passed
```

Without gitleaks on PATH: `5 passed, 3 skipped`; with `L9_REQUIRE_GITLEAKS=1` and no gitleaks:
`3 failed, 5 passed` (a missing binary is a failure, not a skip).

CI step, run locally by extracting its `run:` block from `ci.yml` (fresh `RUNNER_TEMP`, no gitleaks
on PATH beforehand):

```text
gitleaks.tar.gz: OK
3 passed, 230 deselected
```

Core's expense guard at the CI revision (`a1d6b109`), judged as a push from `main`:

```text
$ GH_EVENT=push GUARD_BEFORE=ca78c6de… GUARD_WORKSPACE=. python3 pr_expense_guard.py
BOUNDED_FAST
selected_suite=bounded:5
BOUNDED tests/rulesets
```

Guard mutation: removing `L9_REQUIRE_GITLEAKS=1` from the step fails
`test_ci_runs_every_gitleaks_marked_test_with_the_binary_required`.

Mutation check: with lines 93/99 put back to their old placeholder values, the test fails
(`test_fixture_as_committed_scans_clean` and both `test_new_secret_in_fixture_still_fails_core_gitleaks`
cases: `3 failed, 5 passed`).

## Decisions

- Exact content recovered read-only from the archived B16 session
  `session_0144YsS4Yj8mJJj794XXbQjL` (lost commit `e8443220`): same placeholders, same commit message.
- CTO ANSWER B18 Q1: this PR supersedes Quantum-L9/l9-ci-sdk#172, whose commit range carried a
  first draft of this spec that quoted the old fixture values verbatim and so matched
  `l9-api-key-assignment`. That range could not go green without a force-push or extra ignore
  entries, so the lane was republished from `main` on a branch that never contained that commit.
- The `Brief-SHA256` is computed over the B18 builder brief text as received (from `Brief-Kind:
  builder` through the PUBLISH section).

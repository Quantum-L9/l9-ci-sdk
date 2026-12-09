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
4. `MANIFEST.md` regenerated with the repository generator.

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
6 passed
```

Without gitleaks on PATH: `3 passed, 3 skipped`; with `L9_REQUIRE_GITLEAKS=1` and no gitleaks:
`3 failed, 3 passed` (a missing binary is a failure, not a skip).

Mutation check: with lines 93/99 put back to their old placeholder values, the test fails
(`test_fixture_as_committed_scans_clean` and both `test_new_secret_in_fixture_still_fails_core_gitleaks`
cases: `3 failed, 3 passed`).

## Decisions

- Exact content recovered read-only from the archived B16 session
  `session_0144YsS4Yj8mJJj794XXbQjL` (lost commit `e8443220`): same placeholders, same commit message.
- The `Brief-SHA256` is computed over the B18 builder brief text as received (from `Brief-Kind:
  builder` through the PUBLISH section).

# SDK-R6-PRECISION — AST-ROUTING-003 must not fire on a URL inside a prose string literal

Campaign CI-CONSTELLATION-OPERATIONAL-CONVERGENCE v4 (A3), operator decision
FW-D19 ("route R6 independently"). Base: `main` @ `342f80b547eb228b394cb70464d34ac0897ec2bc`.

## Finding

R6 (T-PROBE D23 repeat, 2026-12-09): rule `l9.routing.hardcoded-peer-node-url`
(canonical id AST-ROUTING-003,
[`l9_ci/rulesets/semgrep/python/l9-routing.yml`](../../../../l9_ci/rulesets/semgrep/python/l9-routing.yml))
matched its URL regex anywhere in the file text, so it reported a URL quoted
inside prose — e.g. `"requests.post('http://peer:8000/v1/execute') bypasses Gate"`
used as message or description text, or a docstring — where it configures and
routes nothing.

## Acceptance

1. A known-bad fixture demonstrating the false positive is red before the rule
   change and green (`# ok:`) after.
2. No recall loss: every existing `# ruleid:` positive for AST-ROUTING-001..004
   in `tests/fixtures/semgrep/rules/python/l9-routing.py` and
   `l9-routing.pyfixture` still fires; new `# ruleid:` lines prove a URL literal
   as a module constant, dict value, keyword argument, call argument and HTTP
   call argument is still reported.
3. Narrowed by code shape, never by path or filename; same rule id; no new rule
   ids; the rule YAML comment explains the narrowing and cites R6.
4. `semgrep --test` and `pytest -q tests/rulesets/test_semgrep_rule_fixtures.py`
   pass with 0 skipped under pinned semgrep 1.186.0 (separate venv);
   `make repo-test-fast` and `make repo-check` pass.
5. All PR CI checks green on the final head.

## Design decision

Added one exclusion to the regex branch of AST-ROUTING-003:

```yaml
- pattern-not-inside: '"=~/^(?!\s*(?:http://[a-z0-9-]+:8000|https://[a-z0-9-]+\.internal)[^\s\x22\x27()]*\s*$)/"'
```

A plain string literal is **URL-valued** when its whole content is one URL
(optional surrounding whitespace; path, query and comma-joined peer lists
included). Any other plain literal that contains the URL — text before the
scheme, or whitespace, a quote or a parenthesis after it — is **prose** and is
excluded. This is whole-literal anchoring, chosen over `pattern-not` on
concatenation/format text because it decides on the literal itself, which is
where the false positive lives, and leaves every expression shape around the
literal (assignment, dict, keyword, call, HTTP call, `+` concatenation) on the
reporting side.

Trade-off:

| Shape | Before | After |
|---|---|---|
| URL-valued literal anywhere (constant, dict, kwarg, call arg, HTTP call arg, `+` operand) | reported | reported |
| comma-joined peer list `"http://a:8000,http://b:8000"` | reported | reported |
| f-string `f"http://node:8000/{path}"` | reported | reported (not a plain literal) |
| prose plain literal / docstring quoting a peer URL | reported (R6 FP) | **not reported** |
| prose f-string quoting a peer URL | reported | reported (recall kept over precision) |
| URL in a `#` comment | reported | reported (not a string literal; out of R6 scope) |

Residual recall risk: a URL-valued literal written with an embedded quote or
parenthesis after the URL is treated as prose. No such shape configures a
client in the fleet fixtures; it is recorded here, not hidden.

## Evidence

Semgrep 1.186.0 (`L9_SEMGREP_VERSION`, `.github/workflows/l9-self-ci.yml:395`)
installed in a venv separate from `requirements-ci.txt`.

Before the rule change (fixtures added, rule unchanged):

```
$ semgrep --test --config l9_ci/rulesets/semgrep/python tests/fixtures/semgrep/rules/python
16/17: 1 unit tests did not pass:
  ✖ l9.routing.hardcoded-peer-node-url
  missed lines: [], incorrect lines: [289, 283, 285, 294]
exit 1
```

Lines 283 (docstring), 285 (`RuntimeError` message), 289 (module description
constant) and 294 (log message) are the prose false positives.

After the rule change:

```
$ semgrep --test --config l9_ci/rulesets/semgrep/python tests/fixtures/semgrep/rules/python
exit 0   (17/17)
$ .venv/bin/python -m pytest -q tests/rulesets/test_semgrep_rule_fixtures.py -rs
6 passed (0 skipped), exit 0
$ make repo-check        exit 0 (ruff check, ruff format --check, mypy l9_ci)
$ make repo-test-fast    1019 passed, exit 0
$ make repo-validate     exit 0
```

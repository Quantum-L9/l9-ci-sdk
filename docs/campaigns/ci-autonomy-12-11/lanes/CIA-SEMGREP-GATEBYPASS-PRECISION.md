# CIA-SEMGREP-GATEBYPASS-PRECISION: spec

Campaign `ci-autonomy-12-11`, lane `CIA-SEMGREP-GATEBYPASS-PRECISION` (master M-ASN-CI-100, priority (a): blocks the State/Gate C1 route).

## SPEC

- l9_ci/rulesets/semgrep/python/l9-routing.yml: the rule matches only HTTP CLIENT calls to an /execute path (requests, httpx sync and async clients, urllib, aiohttp session posts and equivalents) and never a server route declaration (FastAPI/Starlette/APIRouter decorators such as @app.post / @router.post / add_api_route).
- Fixtures in tests/fixtures/semgrep/rules/python/l9-routing.py: a client post to /execute is flagged (`# ruleid:`); a route decorator `@app.post("/v1/execute")` and a router declaration are not (`# ok:`). test_semgrep_rule_fixtures passes.
- No repository-specific exclusion, no path ignore, no mode or advisory downgrade: precision only. Keep the rule id and metadata shape (test_packaged_rule_metadata_shape, test_semgrep_routing_identity_pin green).
- Use Context7 for the semgrep pattern syntax (pattern-not-inside on decorators) before you write it.

## Finding: the rule on main already meets the SPEC; the failing release ran an old SDK

Constellation.Gate release run 48889878705 (job 150353400513, "Enforce SDK
gate verdict") provisioned **l9-ci-sdk `bc678190582694f6efee08b6b7ea39be7e09bd5c`**
(`v1.0.0-82-gbc67819`) through l9-ci-core `def55c54`, and ran Semgrep 1.171.0.
That SDK predates every precision fix to AST-ROUTING-004: #107 (`6d70e82`, the
ingress/route-decorator exclusion), #108, #149, #153 and #169 are not ancestors
of `bc678190`; all of them are in **`v2.1.0` (`2b5e8bd81ca849080450f207ce465b5f2cfb3e7b`)**.

Reproduced with Semgrep 1.171.0 on Constellation.Gate `1f96144` (the release
head), `constellation-gate/src`, routing rules only:

| SDK rule file | Findings |
|---|---|
| `bc678190` | `gateclient-bypass-execute src/constellation_gate/api/main.py:125` |
| `v2.1.0` (`2b5e8bd8`) | none |
| `main` (`4b4812aa`) | none |

So the rule text needs no change: it is a taint rule whose sinks are client
`.post/.put/.patch/.request/.send/.stream` calls, with the receiving-side
decorator excluded by `pattern-not-inside: @$CLIENT.$METHOD(...) def ...`.
Changing it would be a change with nothing to fix. What moves the Gate release
is the SDK pin Core provisions (see the PR body).

## What this PR adds

Regression fixtures for the exact shapes that failed, so the precision cannot
silently regress:

- Gate's ingress as written: `@app.post("/v1/execute")` on a handler declared
  inside an app factory, whose body awaits `service.execute(body)` inside a
  `with` block (`# ok:`).
- An `APIRouter` declaration `@router.post("/v1/execute")` and
  `router.add_api_route("/execute", ...)` (`# ok:`).
- A client `.post("/v1/execute", ...)` made from inside a factory-declared
  handler, which stays a finding (`# ruleid:`).

Evidence the fixtures bite: run against the `bc678190` rule with Semgrep
1.171.0, `semgrep --test` fails and reports the new `# ok:` lines (Gate's
factory decorator, the router decorator and `router.add_api_route`) as
incorrect findings. Against this branch, `semgrep --test` passes with Semgrep
1.186.0 (the SDK's pin) and 1.171.0 (the version the Gate release ran).

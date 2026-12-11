# R-SDK-158 — broad-except misses bound, tuple, BaseException and finally forms

Campaign: rem-ci-meta-topo (CI x META x TOPOLOGY continuous remediation)
Lane: R-SDK (Quantum-L9/l9-ci-sdk)
Finding: l9-ci-sdk#158 (V4 finding NF24)
Brief-SHA256: de96286d588609f5d9148aae6c4ab6c32c81915282ab8faafc02ef969a69f2b7

## Defect evidence

`l9.baseline.python.broad-except` (canonical `L9-PYTHON-BROAD-EXCEPT`,
`l9_ci/rulesets/semgrep/python/l9-baseline-security.yml`) matched only two
forms: `try: ... except: ...` and `try: ... except Exception: ...`.

Base `2e996d4` with Semgrep 1.186.0 runs the new annotated fixture. Of 13
broad handlers, the rule reports two: lines 153 (`except:`) and 158
(`except Exception:`). It misses the following forms:

- `except Exception as exc:`
- `except BaseException:` and `except BaseException as err:`
- `except (Exception, KeyError):` and `except (KeyError, Exception) as exc:`
- `except builtins.Exception:`
- a broad handler after a narrow one
- any broad handler in a try that also has `else:` or `finally:`, including
  plain `except Exception:` and bare `except:`

## Root cause

Semgrep matches a try statement's `else`/`finally` clauses only when the
pattern spells them out. The two literal patterns named no clause tail, no
binding, no tuple and no `BaseException`.

## Decision applied (CTO ANSWER R-9)

The SDK's rule-change contract treats detection widening under an unchanged
`id` and `canonical_rule_id` as a precision change, not an identity change.
The relevant ADRs are ADR-0003, ADR-0015 ("Consequences"), ADR-0018 and
ADR-0019, which record "Detection widens …". This is not a new rule version.
The rule is widened in place: the same `id`, `canonical_rule_id`, severity
`INFO`, `mode: shadow` and message.

## Fix

- The bare-`except` patterns gain `else` and `finally` tails.
- Every typed handler (`except $EXC`, `except $EXC as $NAME`, and the tuple
  forms `(..., $EXC, ...)`) is listed with each clause tail.
- Each typed handler is constrained by
  `metavariable-regex: (?<![\w.])(?:builtins\.)?(?:Base)?Exception(?!\w)`,
  nested under `patterns` as ADR-0015 requires.
- `ExceptionGroup`, `MyException` and narrow tuples stay unflagged.
- The finding stays anchored on the try statement. The two forms flagged
  before keep their location and fingerprint.

## Regression test

The test is `tests/rulesets/test_semgrep_rule_fixtures.py::test_packaged_python_rules_pass_their_fixtures`:

- `l9.baseline.python.broad-except` is added to the set of rules that must be
  exercised.
- `tests/fixtures/semgrep/rules/python/l9-baseline-security.pyfixture` gains
  13 `ruleid` and 6 `ok` cases. They go in `.pyfixture`, not `.py`, for the
  same reason as the credential cases already there, following the
  `l9-file-permissions.pyfixture` precedent: the deliberate broad and empty
  handlers would otherwise be reported by CodeQL (`py/catch-base-exception`,
  `py/empty-except`) as product code. `semgrep --test` pairs the file with
  the rule file by stem.
- At base, the test fails: 2 of 13 lines are reported.
- At head, all 6 tests in the file pass. The `semgrep rule fixtures` CI gate
  runs the same check.

## Paths

- `l9_ci/rulesets/semgrep/python/l9-baseline-security.yml`
- `tests/fixtures/semgrep/rules/python/l9-baseline-security.pyfixture`
- `tests/rulesets/test_semgrep_rule_fixtures.py`
- this spec
- `MANIFEST.md` (regenerated)

## Consumer impact (expected new findings; affects ratchets)

Consumers inherit the change by upgrading the SDK (ADR-0009). They will see
more `L9-PYTHON-BROAD-EXCEPT` findings. Raw scan counts with Semgrep 1.186.0
and the rule file alone, base rule vs widened rule:

| Tree | Base | Widened |
|---|---|---|
| l9-ci-sdk `2e996d4` | 1 | 20 |
| Cursor-Governance `c589e83` | 0 | 260 |

The new SDK findings are in eight `l9_ci/` modules: `commands/artifacts.py`,
`commands/gates.py`, `commands/integration.py`, `commands/observations.py`,
`commands/providers.py`, `commands/semgrep.py`, `evaluation/source.py` and
`pipeline/runner.py`.

The rule is `mode: shadow`, and the org Semgrep policy v4 classifies
`hygiene.python.broad-except` as advisory, so required CI does not block on
it. Any consumer ratchet or baseline keyed on this rule's count will step up
when it adopts this SDK revision. The Core nightly-sink run 47301120016 named
CEG, Cursor-Governance and EIE. Each owner needs to re-baseline that ratchet,
not suppress it.

## Acceptance criteria

1. The regression test fails at base `2e996d4` and passes at the head.
2. No existing test, assertion, fixture case or coverage is removed, skipped
   or weakened.
3. Only the paths listed above change.
4. Every required and non-required check on the PR head is green.
5. Downstream consumers are named above, with the expected count changes.

# SDK-157 — Semgrep required coverage: unresolved identities make coverage PARTIAL

## The change

`SemgrepProvider.normalize` (`l9_ci/providers/semgrep/provider.py`) now treats a
required run whose findings cannot be bound to a canonical rule identity as
incompletely resolved evidence.

Before this change, the COMPLETE/PARTIAL decision considered only fatal report
errors, the verified scanned inventory, unfinished rule/file pairs, and
unscanned declared targets. A required run in which every finding had
`canonical_rule_id is None` still resolved to `CoverageStatus.COMPLETE`, so a
required provider's gate could PASS without its findings having been bound to a
canonical identity.

The change adds, immediately before the coverage decision:

- `unresolved_identity_findings` — the findings whose `canonical_rule_id is None`;
- `unresolved_identity = context.required and bool(unresolved_identity_findings)`
  — only a **required** run is affected; an optional/advisory run keeps such
  findings visible (INV-004) without changing coverage;
- when unresolved, a `subject_reason` limitation —
  `"{N} finding(s) could not be bound to a canonical identity"` — naming the
  sorted set of unresolved `provider_rule_id`s;
- the COMPLETE condition now also requires `not unresolved_identity`, so the
  coverage status is PARTIAL and a required provider's gate is INCOMPLETE,
  never PASS.

Files changed (commit `fbd924b`, "pec: provider output"):

- `l9_ci/providers/semgrep/provider.py`
- `tests/providers/semgrep/test_declared_target_coverage.py`

## Failing-first tests and their pre-fix failure

The regression test was written first, against the pre-fix provider:

`test_a_required_run_with_only_unresolved_identities_is_partial`
(`tests/providers/semgrep/test_declared_target_coverage.py`).

The test's fixture is the real Semgrep 1.186.0 run
(`tests/fixtures/semgrep/report-declared-target-not-scanned.json`). The helper
`_report(..., unresolved=True)` strips the trusted `metadata.l9` identity every
finding carries, so each finding resolves through no identity map and stays
unresolved. The test then asserts, for a required run over the six scanned
declared targets:

- `len(result.findings) == 49`, and every finding has `canonical_rule_id is None`;
- `result.coverage.status is CoverageStatus.PARTIAL`;
- exactly one coverage limitation matches
  `"could not be bound to a canonical identity"`, and it names
  `"49 finding(s)"` and the rule `l9.routing.gateclient-bypass-execute`;
- `_gate_status(result) is GateStatus.INCOMPLETE`.

Pre-fix failure: without the unresolved-identity condition, the same required
run reported `CoverageStatus.COMPLETE` (there were no report errors, the
inventory was verified, no rule/file pair was unfinished, and no declared
target was unscanned), added no identity limitation, and the gate evaluated
PASS. The new test therefore failed at its first coverage assertion — expected
`PARTIAL`, observed `COMPLETE` — and the identity-limitation and
INCOMPLETE-gate assertions would also have failed (zero limitations named;
gate PASS). After the change, coverage is PARTIAL with the limitation naming
the 49 unresolved findings and their rule, and the required gate is INCOMPLETE.

## Hosted receipt

CI on the PR head is UNKNOWN until it runs.

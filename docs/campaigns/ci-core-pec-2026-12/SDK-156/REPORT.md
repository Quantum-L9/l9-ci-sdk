# SDK-156 — Path-independent Semgrep provider rule IDs

## The change

`l9-ci semgrep run` passes the SDK-packaged ruleset directory to Semgrep as an
absolute `--config` path. Semgrep prefixes the `check_id` of a rule loaded from
a local config with the dotted config location, so the same packaged rule
reported a different `check_id` at every checkout:

```
<checkout-root>.l9_ci.rulesets.semgrep.python.l9.routing.requests-direct-node-dispatch
```

The Semgrep provider previously derived `provider_rule_id` directly from
`check_id` (`provider_rule_id = str(result["check_id"])`), so that
checkout-dependent string flowed into `provider_rule_id`, the finding and
evidence fingerprints, and therefore the derived finding and evidence IDs,
breaking determinism and repository-relative identity across checkouts.

The change (commit `e386c19`, "pec: identities output") adds a normalization
step in `l9_ci/providers/semgrep/provider.py`:

- `_PACKAGED_RULESET_ID_MARKER = "l9_ci.rulesets.semgrep."` identifies the
  stable suffix of the SDK-packaged ruleset id.
- `_normalize_provider_rule_id(check_id)` keeps only the substring from that
  marker onward when it is present, and returns the id unchanged otherwise
  (registry rules, consumer rules, and bare rule ids carry no marker).
- The normalize loop now sets
  `provider_rule_id = _normalize_provider_rule_id(str(result["check_id"]))`.

Canonical identity resolution is unchanged: trusted
`metadata.l9.canonical_rule_id` still takes priority, and the explicit
identity map still resolves registry ids by their unchanged
`provider_rule_id`.

## Failing-first tests and their pre-fix failure

Four tests were added in `tests/providers/semgrep/test_provider.py`, together
with helpers `_normalize_payload` and `_prefixed_l9_payload` that build a
payload whose packaged-ruleset `check_id` carries an absolute config-path
prefix.

- `test_provider_rule_id_is_path_independent` (the failing-first test):
  normalizes the same packaged-ruleset result under `home.runner.checkout-a`
  and `home.runner.checkout-b` and asserts both yield the single stable id
  `l9_ci.rulesets.semgrep.python.l9.routing.requests-direct-node-dispatch`.
  Pre-fix failure: without normalization the two runs produced
  `home.runner.checkout-a.l9_ci.rulesets.semgrep.python.l9.routing.requests-direct-node-dispatch`
  and
  `home.runner.checkout-b.l9_ci.rulesets.semgrep.python.l9.routing.requests-direct-node-dispatch`,
  so both assertions failed — neither matched the expected id, and the two
  ids differed from each other.
- `test_provider_rule_id_without_path_prefix_is_unchanged` (regression guard):
  registry ids and bare L9 ids that carry no marker pass through unchanged.
- `test_provider_rule_id_prefix_preserves_canonical_identity` (regression
  guard): a prefixed packaged-ruleset id still resolves to `AST-ROUTING-001`
  with `identity_resolution_status == "trusted_metadata"`.
- `test_provider_rule_id_identity_map_resolution_is_unchanged` (regression
  guard): explicit identity-map resolution is unaffected.

## Hosted receipt

CI on the PR head is UNKNOWN until it runs.

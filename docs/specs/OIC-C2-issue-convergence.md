# OIC-C2: carry every open l9-ci-sdk issue to a disposition

Campaign: ORG-ISSUE-CONVERGENCE-01, lane OIC-C2, ledger item L-1, dispatch [OIC-S6].
Base: `main` `1623f44ecb7670f01fcedb507ba9095ab4dc1ea8`. Skill: `l9-issue-remediation` 1.9.0,
Converge.

Brief-SHA256: f9f9915882104c0ee43d678a5ca1e887a177f788907b65284d83a73d9ddb2c85

The digest is over the brief as the lane received it, from its `Brief-Kind:` line to the last line
of `## DECISIONS`, with one final newline.

## Requirements

- Every issue open at the start has one disposition with its evidence.
- An issue is closed only after its defect is confirmed gone at the default-branch tip. An issue
  whose fix is on this pull request stays open until the merge.
- Each code change has a test that fails on the base and passes on the head.
- No test, check or gate is weakened. No tracker is closed.

## Dispositions

| Issue | Disposition | Why |
|---|---|---|
| #155 L9 CTO lane registry | STANDING TRACKER | Label `l9-cto-registry` |
| #156 `provider_rule_id` embeds the config path | FIXED, on this pull request; open until the merge | #165 covered the packaged ruleset only |
| #157 coverage reads complete | FIXED, on this pull request; open until the merge | #160 and #170 fixed the behavior; the contract page still described the old one |
| #158 broad-except recall | ALREADY SATISFIED; open until the merge | #178, see below |
| #187 Nightly findings | STANDING TRACKER | Its ten counted findings are routed below |

| Finding of #187 | Disposition | Why |
|---|---|---|
| 1872 to 1879, `tests/fixtures/semgrep/rules/python/l9-logging.py` | FIXED, on this pull request | Deliberate positives of the logging rules, analysed as product code |
| 1870, `.github/scripts/render_ci_summary.py` | Disproved; a code-scanning dismissal is owed | The value is `int(...)` of a finding count |
| 1871, `.github/scripts/evaluate_ci_gate.py` | Disproved; a code-scanning dismissal is owed | The same count |

## #156: the config path of an external ruleset

On the base, a scan with `--config <folder outside the repository>/a.yml` reports
`tmp.<run folder>.extra.acme.no-danger`. The path reaches the fingerprint, and the limitations of a
rule that did not finish. #165 recognises only IDs that contain `l9_ci.rulesets.semgrep.`.

The runner now hands the executed arguments to normalization
(`ProviderNormalizationContext.execution_arguments`). The provider maps each rule ID that a config
outside the repository declares to an ID relative to that config. It maps whole IDs, so a registry
rule that starts with the same words is untouched. IDs of packaged rules, registry rules and rules
inside the repository do not change.

Consumers: Core at `c01a9f39` passes no `--extra-config` and no `--product-config`, and its
policies hold no path-bearing ID, so its policy keys are unaffected.

Tests: `tests/providers/semgrep/test_external_config_rule_id.py`. The real-Semgrep test fails on
the base because two checkouts report two IDs. The others need the new field.

## #157: what complete coverage means

| Claim of the issue | At the base |
|---|---|
| Total identity loss reads complete | Partial when an identity map is loaded, which every `l9-ci semgrep` command does (#170) |
| An unscanned requested target reads complete | Partial for a target in the run's languages (#160) |

Two narrowings are recorded decisions, and this lane does not reopen them. The library API without
an identity map stays complete (CTO ANSWER M-CI-015, `docs/campaigns/ci-fr01/SDK-166.md` section 3).
The issue's `.pyfixture` target is outside a Python run's languages (#160 audit). What was left is
`docs/architecture/semgrep-provider.md`: it said coverage counts only the paths that findings name.
It now states the contract, both narrowings included.

## #158: the wider broad-except rule

At the base, with Semgrep 1.186.0, the rule reports `except Exception as exc`,
`except BaseException` and `except (Exception, KeyError)`, and stays quiet on
`except ValueError` and on a string decoy. The version question the issue left open is
decided: widened in place (CTO ANSWER R-9,
`docs/campaigns/rem-ci-meta-topo/lanes/R-SDK-158.md`).

The skill's close tool refuses #178 as evidence. That pull request names the issue only as
`l9-ci-sdk#158`, and the tool accepts `#158` or `Quantum-L9/l9-ci-sdk#158`. This pull
request names it in full, so the issue closes after the merge.

## Findings 1872 to 1879

`l9-logging.py` becomes `l9-logging.pyfixture`, byte for byte, as `l9-file-permissions` and the
broad-except cases (#178) already are. `semgrep --test` still runs every case against the rules.
This moves one scan input; it does not change the `tests/` scan scope (MC-A222).

`test_deliberate_leak_fixtures_are_outside_python_extension_scanners[l9-logging]` fails on the base.

## Not done here

- Alerts 1870 and 1871 need a dismissal as false positives in the Security tab. This session cannot
  read or write code-scanning alerts (HTTP 403).
- `docs/adr/0019` still names `l9-logging.py`. Another campaign holds `docs/adr/**`.

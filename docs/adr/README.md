<!-- L9_META
l9_schema: 1
repo: l9-ci-sdk
path: docs/adr/README.md
layer: docs
owner: platform
status: active
version: 1.0.0
updated: 2026-10-15
/L9_META -->
# Architecture Decision Record Index

| ADR | Decision | Status |
|---|---|---|
| [0001](0001-canonical-evidence-and-findings.md) | Canonical evidence and findings | Accepted |
| [0002](0002-policy-independent-normalization.md) | Policy-independent normalization | Accepted |
| [0003](0003-explicit-rule-identity.md) | Explicit rule identity | Accepted |
| [0004](0004-versioned-artifact-protocol.md) | Versioned artifact protocol | Accepted |
| [0005](0005-provider-spi.md) | Provider SPI | Accepted |
| [0006](0006-gate-evaluation.md) | Gate evaluation | Accepted |
| [0007](0007-repository-snapshot-identity.md) | Repository snapshot identity | Accepted |
| [0008](0008-agent-payload-is-a-projection.md) | Agent payload is a projection | Accepted |
| [0011](0011-biome-static-checks.md) | Biome static checks | Superseded by [0017](0017-sdk-cedes-org-tool-version-selection.md) |
| [0015](0015-packaged-rule-precision.md) | A packaged rule must constrain what it claims to match | Accepted; routing and logging clauses amended by [0018](0018-rule-precision-by-code-position-and-dispatch.md); structural-coverage clause superseded by [0019](0019-rule-precision-saas-and-usage-counts.md) |
| [0016](0016-organization-managed-l9-ci.md) | Organization L9 CI is centrally required; the SDK owns no Core or SDK revision | Accepted; Biome-reusable clause amended by [0017](0017-sdk-cedes-org-tool-version-selection.md) |
| [0017](0017-sdk-cedes-org-tool-version-selection.md) | The SDK cedes organization tool-version selection to Core | Accepted |
| [0018](0018-rule-precision-by-code-position-and-dispatch.md) | Logging and routing rules match code positions and outbound dispatch | Accepted; logging clause amended by [0019](0019-rule-precision-saas-and-usage-counts.md) |
| [0019](0019-rule-precision-saas-and-usage-counts.md) | Rules distinguish L9 destinations, usage counts, constant SQL and real handlers | Accepted |
| [0020](0020-all-applicable-capabilities-and-lossless-provider-evidence.md) | All-applicable capability detection, monotonic rules and lossless provider facts | Proposed |
| [0021](0021-scoped-consumer-rulepack-binding.md) | Consumer-declared Semgrep rulepacks run as a separate, path-scoped, add-only execution | Accepted (CTO, 2026-11-20) |
| [0022](0022-registry-rule-supersession-at-covered-sites.md) | A packaged L9 rule supersedes a registry rule only at the sites it covers | Accepted |
| [0023](0023-findings-classified-against-a-baseline-commit.md) | Findings are classified new or pre-existing against a baseline commit | Accepted |
| [0024](0024-registry-rule-precision-for-declared-non-security-use.md) | A registry finding is withheld where the code declares a non-security use | Accepted |
| [0025](0025-every-reason-names-its-subjects.md) | Every failure reason names its subjects | Accepted |
| [0026](0026-public-source-evaluator.md) | A public, stateless source evaluator over the existing Semgrep provider | Accepted (SDK owner, 2026-12-04, campaign decision D10) |

## Ledger rules

Create a new ADR when architecture semantics, ownership boundaries, public
contracts, identity inputs, artifact major versions, or irreversible operational
choices change. Do not rewrite accepted history. Supersede it with a linked ADR.

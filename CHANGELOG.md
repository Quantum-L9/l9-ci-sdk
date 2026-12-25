# Changelog

All notable changes to the `l9-ci` SDK. Versions follow SemVer. The version
authority is `[project].version` in `pyproject.toml`. Each released version has
a dated `## X.Y.Z - YYYY-MM-DD` section. Core's release engine
(`Quantum-L9/l9-ci-core` `tools/l9_release`, declared in `.l9/release.json`)
takes the GitHub Release notes from that section.

## Unreleased

### Fixed

- **A Semgrep rule ID no longer carries the path of an external config (#156).**
  #165 fixed this for the packaged ruleset only. A rule from a `--config` outside
  the repository (`--extra-config`, a rulepack written by `semgrep compose
  --materialize`) now reports its own `id`, the same on every machine, in
  findings, fingerprints and limitations. A policy, waiver or baseline that
  recorded the old path-bearing ID must use the rule's own ID.
  `ProviderNormalizationContext` gains the optional `execution_arguments`.

## 2.6.0 - 2026-12-24

A minor release. One additive CLI command, three additive exports and one new
observation check name; no existing API, CLI behaviour, artifact or rule
changes.

### Added

- **`observation project-leg` projects a nightly leg's lint and Gate SDK
  evidence.** From Core's `l9.core-leg-evidence/v1` it derives `l9.lint`,
  `l9.transport-packet` and the new check `l9.gate-sdk-alignment`. No status is
  asserted. A repository that does not depend on the Gate SDK gets a `skipped`
  observation with an explicit not-applicable marker, so a missing observation
  never reads as "does not apply". `l9_ci.integration` exports `LEG_CHECKS`,
  `project_leg_observation` and `validate_core_leg_evidence`.

### Changed

- **This repository's own CI runs ruff, mypy and self-validation once per pull
  request (#215).** `ci.yml`'s required job checks the whole tree with ruff and
  runs on pushes to `main` only; the advisory `lint` and `typecheck` jobs of
  `l9-self-ci.yml` are gone. Nothing in the released package changes.

## 2.5.0 - 2026-12-22

A minor release. One additive public field; no existing API, CLI behaviour,
artifact or rule changes.

### Added

- **`evaluate_source` names the packaged rules that ran (#213, ADR 0026
  Amendment 1).** `SourceEvaluation.evaluated_rules` is a tuple of
  `EvaluatedRule(canonical_rule_id, provider_rule_id)`, exported from
  `l9_ci.evaluation`, and `SOURCE_EVALUATION_SCHEMA_VERSION` is `1.1.0`. A
  consumer can now tell "this rule ran and found nothing" from "this rule never
  ran" without reading a private module. A rule is listed only for a complete
  profile run over a document Semgrep reports as scanned, when the rule applies
  to every document of the language and Semgrep's report does not name it as
  skipped or errored. Registry rules and the caller's own pack rules are not
  listed. The field defaults to `()`, so a consumer of `1.0.0` is unaffected.

### Fixed

- **`.l9/compatibility.yaml` declares the finding-bundle schema version the
  writer emits.** It said `1.1.0` while `FINDING_BUNDLE_SCHEMA_VERSION` has
  been `1.2.0` since ADR 0023. `docs/COMPATIBILITY_MATRIX.md` is corrected the
  same way. No artifact changes.

## 2.4.0 - 2026-12-16

### Added

- **The `l9.tests` observation of an authoritative empty selection carries an
  explicit producer marker (CICV-Q5, MC-A280).** `observation project-tests`
  sets `extensions["l9.tests"] = {"selection": "authoritative_empty",
  "executed": 0}` only when it projects Core's authoritative empty selection
  as `skipped`. Every other observation, including any other `skipped`,
  carries no `extensions`. Assurance satisfies `L9.CI.TESTS` from this marker
  alone (l9-assurance D-012), under its own reason code, so "nothing ran"
  never reads as "tests passed".
- `build_observation` takes an optional `extensions` mapping, which fills the
  protocol's existing namespaced `extensions` object. It is omitted when
  empty and is bound into `observationId`. No schema change: `l9.observation/v1`
  already defines `extensions`.

### Changed

- **Runtime pin `PyYAML` 6.0.3 -> 6.0.4 (#188).** `requirements.txt` is
  therefore not byte-identical to 2.3.0: a consumer that admits this release
  by `requirements_sha256` (Core `.l9/sdk-compatibility.yaml`) records the new
  digest and regenerates its runtime lock. `types-pyyaml` in the `ci` extra
  moved to 6.0.12.20261206 (#189).

### Fixed

- **`observation project-tests` projects Core's authoritative empty selection
  as `skipped`, not `error` (CICV WP4, MC-A255).** Core #588 records an
  authoritative empty selection as receipt v4's `pass` with nothing run: the
  scope tool selected no test, the test phase is `not_run` with known zero
  counts, and collection is complete and scoped with nothing expected. The
  projector read the `not_run` phase as "a test phase did not pass" and
  emitted `error`. That contradicted its own contract, which says a run that
  executed nothing is `skipped`. Only a receipt whose facts all agree takes
  this path. A `none` the selector did not decide, a reported test, or a
  failed job stays `error`. Witnessed by a genuine pull-request receipt
  (Quantum-L9/Cursor-Governance run 49626344945, Core `a96f998d`). No schema,
  CLI or status change.

## 2.3.0 - 2026-12-15

A minor release. It adds one CLI command, CLI options, a schema and public
functions. All changes are additive: no existing API, CLI behaviour, schema,
artifact or rule text changes, and existing ledgers and callers are unaffected.
`l9.finding-waivers/v1` and `l9.observation/v1` keep their identifiers; no
observation field or status is added.

### Added

- **`l9-ci manifest verify` checks a manifest with the repository's own
  declared generator (#197, CICV WP4b, ADR 0009 Amendment 1).** It reads
  `.l9/repository-manifest.json` (`l9.repository-manifest-generator/v1`),
  runs that generator (the SDK's own rendering, or the repository's command in
  a scratch copy) and requires a byte-for-byte match with the committed
  manifest. No repository is converted to the SDK's format. Exit 0 is a
  match, 1 a stale or absent manifest, 2 no evidence: a missing or invalid
  declaration, or a generator that fails, times out or writes nothing, fails
  closed. A manifest path through a symlink is refused. `manifest check` and
  `manifest generate` are unchanged.
- **The `l9.repository-manifest-generator/v1` schema is published (#199)** at
  `l9_ci/schemas/v1/repository-manifest-generator.schema.json`; tests keep it
  and the loader in agreement.
- **Reviewed ledger dispositions (#198, #200, CICV WP4a-2, operator ruling via
  CICV-M47).** A `l9.finding-waivers/v1` entry may record `disposition`
  (`resolved`, `not-applicable` or `accepted`) together with the evidence it
  requires; `accepted` only with reviewed `residual_risk` evidence. A
  malformed pair, an unknown disposition or conflicting dispositions for one
  finding refuse the ledger. `apply_waivers` returns `FindingDisposition`
  records for every matching finding, classified or not.
  `observation project-mandatory-findings --waivers LEDGER --repository-root
  DIR [--waiver-date]` projects them using existing `l9.observation/v1` fields
  only (`disposition`, and `metadata.ledgerDisposition` for the evidence); a
  finding without one stays `open`. Public API: `FindingDisposition`,
  `LEDGER_DISPOSITIONS` (`l9_ci.policy`). Additive: existing ledgers and
  callers are unchanged.
- **`observation project-repository-metadata --declared-generator` (#202,
  CICV-M61 B-1).** Opt-in: the committed manifest is judged by the
  repository's own declared generator (`--declaration`, default
  `.l9/repository-manifest.json`) through `verify_repository_manifest`, so a
  repository with its own manifest format is never converted. Existing
  statuses only: `passed` on a byte-for-byte match, `failed` when stale or
  absent from the revision, `error` when there is no evidence (missing,
  invalid or unversioned declaration, failing generator). The declaration and
  manifest must be files tracked at the observed HEAD. The default comparison
  is unchanged.

## 2.2.0 - 2026-12-14

A minor release. It adds one CLI command and its public functions. No
existing API, CLI, schema, artifact or rule text changes.

### Added

- **`l9-ci observation project-tests` projects `l9.tests` from Core's Analyze
  receipt (#191, CICV-B1).** The command reads one `l9.core-analyze-receipt/v4`
  and emits a revision-bound `l9.tests` observation. The receipt is validated
  against a content-identical copy of Core's schema, carried in
  `l9_ci/schemas/external/` with its provenance.
  - The status is derived from the receipt, never supplied by the caller.
  - `passed` only when Core's `pass` verdict agrees with the receipt's own
    facts:
    - every obligation is satisfied;
    - collection is complete;
    - the counts are known;
    - at least one test executed;
    - none failed or errored.
  - `failed` only when the test phase itself failed.
  - `skipped` when no test executed.
  - `error` for every other receipt: incomplete, unknown or cancelled runs,
    and job failures outside the test phase.
  - The command refuses and writes no observation when:
    - the repository, revision, run or attempt differs from the receipt;
    - the receipt's requested and tested revisions differ;
    - an attachment name is not relative;
    - the receipt is invalid.
  - Public API: `project_tests_observation`, `receipt_tests_status`,
    `validate_core_analyze_receipt` (`l9_ci.integration`).
  - Limitation: the receipt carries no timestamps, so `startedAt` and
    `completedAt` come from the caller, as they do for every projector.

## 2.1.1 - 2026-12-12

A patch release. No API, CLI, schema, artifact or rule-text change.

### Tests

- **`l9.routing.gateclient-bypass-execute` (AST-ROUTING-004) precision is pinned
  by fixtures (#185).** The rule flags HTTP client calls to an `/execute` path
  (`requests`, `httpx` and other client `.post/.put/.patch/.request/.send/.stream`
  calls) and never a server route declaration (`@app.post("/v1/execute")`,
  `@router.post(...)`, `add_api_route`), including one declared inside an app
  factory. That behaviour already shipped in 2.1.0 (#107 and later precision
  fixes); #185 adds regression fixtures for the exact shape that failed
  Constellation.Gate 1.2.1's release, where Core ran an SDK from before #107
  (`bc678190`) and flagged Gate's own ingress route.

## 2.1.0 - 2026-12-11

`2.0.0` was declared on `main` but never tagged or published. `2.1.0` is the
first release after `v1.0.0`, so this section covers both the 2.0.0 major and
the 2.1.0 minor. The full qualified notes, with every first-parent change up to
the qualified candidate `342f80b`, are in
`docs/campaigns/ci-constellation-v4/SDK-REL-2/RELEASE_NOTES_v2.1.0.md`.

### Breaking changes

- **Observation-first v2.** The SDK builds and validates `l9.observation/v1`
  documents (`l9_ci.integration.build_observation`, `validate_observation`,
  `project_mandatory_findings_observation`; CLI
  `l9-ci observation build|project-mandatory-findings`). Every observation
  carries `producer.version == l9_ci.__version__`, and Assurance admits SDK
  observations only for producer versions `>=2.0.0 <3.0.0`.
- **Version source of truth.** `pyproject.toml` declares the version
  statically. `tests/architecture/test_version_alignment.py` enforces that it
  equals `l9_ci.__version__` and `.l9/integration-contract.yaml`.
- **Stricter Semgrep gate semantics.** Required central runs ignore
  `nosem`/`nosemgrep` and scan a declared scope (#128). Tests are in required
  scope (#134). Unfinished rule or file analysis counts as incomplete coverage
  (#131), and so does a declared target that Semgrep did not scan (#160).
  Findings are classified against a baseline commit, and an unresolved
  baseline fails closed (#144).
- **Additive schema fields.** `gate-result.schema.json` gains `reason_details`
  (#147) and `finding-classification.schema.json` gains `baseline_status`
  (#144). Both schemas set `additionalProperties: false`, so validate 2.1.0
  output against the schemas shipped in the 2.1.0 wheel.

### Added

- `l9_ci.evaluation`: a public stateless source evaluator (ADR 0026, #161).
  It reuses the detected Semgrep version within one process (#162).
- The manifest declares its exclusions, and the repository-metadata projector
  honours them (#163).
- `l9_ci.signal`: every failure reason names its subjects. Adds an SDK snippet
  renderer (ADR 0025, #147).
- `l9_ci.capabilities`: a capability inventory and Semgrep target planning
  (#125, #130, #135).
- A central finding-waiver ledger, `l9.finding-waivers/v1` (#138). Scoped
  consumer rulepack binding (ADR 0021, #132, #136). Baseline classification
  (ADR 0023, #144).
- Packaged Semgrep execution with versioned ruleset profiles (#56).
  Deterministic canonical-bundle to SARIF projection (#57).

### Fixed

- Rule precision with no loss of true positives: #107, #108, #109, #140,
  #141, #145, #149, #150, #152, #153, #169, #178.
- Semgrep provider hardening and coverage accounting: #83, #91, #131, #134,
  #137, #139, #142, #165, #170.
- Gitleaks fixture false positives cleared without an allowlist (#173).

### Dependencies and packaging

- Runtime dependencies are declared as patch-compatible ranges:
  `jsonschema~=4.26.0`, `referencing~=0.37.0`, `pyyaml~=6.0.3` (#180). Names
  are PEP 503-normalized (#177).
- Build backend `hatchling>=1.33.0` (#116).

### Known limitations

- The Semgrep provider lifecycle remains `experimental`
  (`.l9/release-policy.yaml`).
- `ObservationV2` is a `candidate`, not `shadow`. Its open blockers are listed
  in `.l9/release-policy.yaml`, and this release does not claim them.

## 1.0.0 - 2026-07-31

First published release (annotated tag `v1.0.0`; PyPI `l9-ci` 1.0.0).

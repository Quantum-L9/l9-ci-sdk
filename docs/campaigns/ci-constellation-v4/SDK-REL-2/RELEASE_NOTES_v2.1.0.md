<!-- L9_META
l9_schema: 1
origin: l9-ci-sdk
layer: [docs, release]
tags: [L9_CI, release, v2.1.0]
owner: platform
status: active
/L9_META -->

# l9-ci 2.1.0 — release notes

**Proposed tag:** `v2.1.0` (not created; tagging is an operator action)
**Package:** `l9-ci` `2.1.0`
**Release candidate:** `342f80b547eb228b394cb70464d34ac0897ec2bc`
**Previous release:** `v1.0.0` (`f546f122d33601ea5a4b2592e3482c5c39eddd82`, PyPI 2026-07-31)
**Range covered:** `v1.0.0..342f80b` — 110 first-parent changes on `main`
(158 commits in total), listed in full in the appendix.

`2.0.0` was declared on `main` (`e7cb084`, 2026-08-26) but never tagged or
published. `2.1.0` (declared in `a187568`, #161) is the first release after
`v1.0.0`, so these notes cover both the 2.0.0 major and the 2.1.0 minor.

## Breaking changes

1. **Major version boundary: observation-first v2** (`e7cb084` and the
   2026-08-26 series, `b4858bc`..`ab54261`). The SDK now builds and validates
   `l9.observation/v1` documents (`l9_ci.integration.build_observation`,
   `validate_observation`, `project_mandatory_findings_observation`; CLI
   `l9-ci observation build|project-mandatory-findings`), and every
   observation carries `producer.version == l9_ci.__version__`. Assurance admits
   SDK observations only for producer versions in `>=2.0.0 <3.0.0`
   (`l9-assurance` `src/l9_assurance/protocol/release-zero/registry/producers.yaml:8-9`),
   so a consumer still pinned to `1.0.0` cannot produce admissible observations.
   Consumers must move their SDK pin to `2.1.0` (or the exact RC revision).
2. **Version source of truth changed.** In `1.0.0`, `l9_ci/__init__.py`
   described itself as the single source the build derived from. From 2.x,
   `pyproject.toml` declares the version statically and
   `tests/architecture/test_version_alignment.py` enforces exact equality with
   `l9_ci.__version__` and `.l9/integration-contract.yaml`.
3. **Stricter Semgrep gate semantics — a run that passed on 1.0.0 can fail on
   2.1.0.** Required central runs ignore `nosem`/`nosemgrep` and scan a declared
   scope (#128); tests are in required scope (#134); unfinished rule/file
   analysis is incomplete coverage (#131); a declared target that Semgrep did
   not scan is not `COMPLETE` coverage (#160); findings are classified against a
   baseline commit and an unresolved baseline (`unknown`) fails closed (#144,
   ADR 0023). These are intended fail-closed corrections, not regressions.
4. **Additive schema fields that strict readers of the 1.0.0 schemas reject.**
   `gate-result.schema.json` gains `reason_details` (schema_version `1.1.0`,
   ADR 0025, #147) and `finding-classification.schema.json` gains
   `baseline_status` (#144). Both schemas set `additionalProperties: false`, so a
   reader validating 2.1.0 output against its own copy of the 1.0.0 schemas will
   reject it; validate against the schemas shipped in the 2.1.0 wheel.

No package module, schema file or CLI command present in `1.0.0` was removed
(`git diff --diff-filter=DR f546f12 342f80b -- l9_ci` is empty).

## New in 2.1.0 (since 2.0.0)

- `l9_ci.evaluation`: public stateless source evaluator for one in-memory
  document version (ADR 0026, #159 proposed, #161 implemented); process-local
  reuse of the detected Semgrep version (#162).
- Manifest declares its exclusions and the repository-metadata projector honours
  them (#163).
- Semgrep coverage: a declared target Semgrep did not scan is not `COMPLETE`
  (#160).

## New in 2.0.0 (since 1.0.0)

- Observation boundary (above); repository-metadata and SDK-validation
  observations are derived from repository state rather than asserted
  (`2d325a2`, `50bb7ca`); summary counts that cannot be represented are refused
  (#90).
- `l9_ci.signal`: every failure reason names its subjects; SDK snippet renderer
  (L9-SIGNAL-001, ADR 0025, #147).
- `l9_ci.capabilities`: capability inventory and Semgrep target planning
  (#125, #130, #135); JavaScript served through the TypeScript Semgrep pack.
- Central finding-waiver ledger `l9.finding-waivers/v1` (#138); scoped consumer
  rulepack binding (ADR 0021, #132, #136); registry-rule supersession at covered
  sites (ADR 0022, #143); baseline classification (ADR 0023, #144).
- Packaged Semgrep execution with versioned ruleset profiles (#56);
  deterministic canonical-bundle → SARIF projection (#57).
- New packaged schemas: `capability-inventory`, `coverage`, `finding-waivers`,
  `observation`, `rulepack-composition`, `sarif-log`,
  `semgrep-consumer-rulepack-evidence`, `semgrep-scan-scope`.

## Fixes

Rule precision without true-positive loss: #107, #108, #109, #140, #141, #145,
#149, #150, #152, #153; Semgrep provider hardening and coverage accounting:
#83, #91, #131, #134, #137, #139, #142; identity errors name provider rules
(#85); observation error handling catches only validation failures (`0f7cbe9`).

## CI, toolchain and packaging

Organization-managed L9 CI (#95, ADR 0016); SDK cedes org tool-version
selection and mirrors Core's toolchain lock (#105, #129, #146, Semgrep
1.186.0); make-v2 with bounded test-fast (#148); manifest reconcile detects
drift and never pushes (#126); build backend `hatchling>=1.33.0` (#116);
`pypa/gh-action-pypi-publish` bump (#106); PyPI API-token publish path (#49).
Runtime dependency pins unchanged from 1.0.0: `jsonschema==4.26.0`,
`referencing==0.37.0`, `PyYAML==6.0.3`.

## Known limitations

- Semgrep provider lifecycle remains `experimental` (`.l9/release-policy.yaml`).
- `ObservationV2` is a `candidate`, not `shadow`; its open blockers are the real
  Core-to-SDK-v2 canary, a complete six-observation execution, and Assurance
  production producer-trust activation (`.l9/release-policy.yaml`). This release
  does not claim them.
- Transitive runtime dependencies (`attrs`, `jsonschema-specifications`,
  `rpds-py`, `typing_extensions`) are not pinned by the SDK; the SBOM records
  the versions resolved at qualification time only.

## Appendix — every first-parent change, `v1.0.0..342f80b`

| Commit | Date | Subject |
|---|---|---|
| `342f80b` | 2026-12-07 | feat(manifest): the manifest declares its exclusions; the metadata projector honours them (#163) |
| `3595cfa` | 2026-12-05 | perf(evaluation): process-local reuse of the detected Semgrep version (#162) |
| `e6db9e7` | 2026-12-05 | fix(semgrep): a declared target Semgrep did not scan is not COMPLETE coverage (#160) |
| `a187568` | 2026-12-05 | feat(evaluation): public stateless source evaluator (ADR 0026) (#161) |
| `6faf06a` | 2026-12-04 | docs(adr): propose ADR 0026 — public stateless source evaluator (Proposed) (#159) |
| `6156ce9` | 2026-12-04 | Merge pull request #154 from Quantum-L9/agent/claude-code/sdk-pr-coverage |
| `e9407b7` | 2026-12-01 | fix(rulesets): AST-ROUTING-004 proves helper-built TestClient; AST-ROUTING-003 skips an assert comparand (TESTS-SDK-ROUTING-2) (#153) |
| `e460ae5` | 2026-12-01 | fix(rulesets): GitHub Actions secret/var references are not credentials (hardcoded-credential; republish of #151) (#152) |
| `79963fb` | 2026-12-01 | test(rulesets): L8b — restore the three deferred raw-dict ok: cases (closes the M5 exception) (#150) |
| `7de738e` | 2026-12-01 | fix(rulesets): L8a — narrow four routing/transport rules by code shape for in-process test clients (#149) |
| `5514fd9` | 2026-11-22 | chore(deps): update hatchling requirement from >=1.32.0 to >=1.33.0 (#116) |
| `b9c29f4` | 2026-11-22 | chore(deps): bump types-jsonschema (#115) |
| `c8a5e43` | 2026-11-22 | ci: adopt make-v2 with a bounded test-fast; whole-suite coverage runs nightly (#148) |
| `38bf71c` | 2026-11-21 | feat(signal): every failure reason names its subjects; SDK snippet renderer (L9-SIGNAL-001, ADR 0025) (#147) |
| `a9752a7` | 2026-11-21 | chore(toolchain): pin Semgrep 1.186.0, mirroring Core's lock (X3 alignment) (#146) |
| `d4398a4` | 2026-11-21 | fix(semgrep): honour usedforsecurity=False for the registry SHA-1 rule (ADR 0024) (#145) |
| `4a88739` | 2026-11-21 | feat(semgrep): classify findings new or pre-existing against a baseline commit (CENTRAL-DIFF, ADR 0023) (#144) |
| `ad7727e` | 2026-11-21 | fix(semgrep): harden the provider argv; drop the inert nosemgrep (CTO REMEDIATE, P0) (#139) |
| `6e02821` | 2026-11-21 | feat(policy): central finding-waiver ledger l9.finding-waivers/v1 (CTO decision) (#138) |
| `d4bbdbd` | 2026-11-21 | feat(semgrep): scoped consumer rulepack binding (ADR 0021 Accepted, B3) (#136) |
| `4147199` | 2026-11-21 | fix(semgrep): report a shell=True site once; the L9 rule supersedes the registry duplicate (#143) |
| `1d63203` | 2026-11-21 | docs(capabilities): record the inventory's required-scope choice (#130 Codex gap) (#135) |
| `d655c80` | 2026-11-21 | fix(semgrep): tests in required scope; scope evidence in the finding bundle (B1+B2) (#134) |
| `47ae3ac` | 2026-11-21 | fix(semgrep): declare archived code (**/_archived/**) out of required scope, with its reason (#142) |
| `ff03205` | 2026-11-21 | fix(semgrep): hardcoded-credential requires a secret-shaped value, not a name (#140) |
| `2796d7a` | 2026-11-20 | fix(semgrep): Django rules apply only where Django is detected (#141) |
| `0fa99e8` | 2026-11-21 | test(semgrep): witness the Cursor-Governance canary timeouts as incomplete coverage (B5 REMEDIATE) (#137) |
| `fbe14fe` | 2026-11-20 | Merge pull request #133 from Quantum-L9/agent/claude-code/ci-ul-timeout-budget |
| `9862d7f` | 2026-11-20 | docs(adr): propose 0021, scoped consumer rulepack binding (canary B3) (#132) |
| `9af1a20` | 2026-11-20 | fix(semgrep): count unfinished rule/file analysis as incomplete coverage (#131) |
| `2a70773` | 2026-11-20 | fix(capabilities): plan a Semgrep target only on files its scan reaches (P0: Cursor-Governance TS instance incomplete) (#130) |
| `8c137c3` | 2026-11-20 | chore(toolchain): align every Core lock-owned tool pin with Core's toolchain lock (#129) |
| `015db80` | 2026-11-20 | Merge pull request #117 from Quantum-L9/chore/governance-sync |
| `708a7b7` | 2026-11-20 | feat(semgrep): required central runs disable nosem and scan a declared scope (#128) |
| `dc783c6` | 2026-11-20 | refactor(capabilities): drop unused _ODOO_MANIFEST_NAMES (#127) |
| `eefa41f` | 2026-11-20 | fix(ci): manifest reconcile detects drift and never pushes (#126) |
| `a91abc4` | 2026-11-20 | feat(capabilities): serve JavaScript through the TypeScript Semgrep pack (main-based; replaces #121) (#125) |
| `3e63ec7` | 2026-11-20 | Merge pull request #124 from Quantum-L9/agent/claude-code/ci-ul-r3 |
| `3e6e252` | 2026-11-20 | Merge pull request #123 from Quantum-L9/agent/claude-code/ci-ul-r2 |
| `0089b76` | 2026-11-20 | Merge pull request #122 from Quantum-L9/agent/claude-code/ci-ul-r1 |
| `ab8a255` | 2026-11-15 | revert: undo l9-ci-sdk#111 tool bumps (ruff/mypy/pytest pins restored) (#112) |
| `e0d3d87` | 2026-11-15 | deps: bump ruff 0.17.3, mypy 2.4.1, pytest 9.2.0 with the ruff-pre-commit rev (#111) |
| `6108e4a` | 2026-11-15 | ci: bump pypa/gh-action-pypi-publish (#106) |
| `9fd4efe` | 2026-11-06 | feat(semgrep): L9-PYTHON-WRITABLE-FILE-MODE replaces numeric-order file-permission check (#109) |
| `d09d396` | 2026-11-06 | fix(semgrep): rule precision for EIE false positives without true-positive loss (SDK-U1) (#108) |
| `6d70e82` | 2026-11-05 | fix(rulesets): stop AST-LOGGING-001 and AST-ROUTING-004 flagging prose and ingress (#107) |
| `45342cc` | 2026-10-15 | Merge pull request #105 from Quantum-L9/feat/cg-toolchain-ssot-02-sdk |
| `bc67819` | 2026-09-10 | deps(uv): bump ruff in the python-minor-patch group (#97) |
| `5405fa5` | 2026-09-07 | ci: migrate repository to organization-managed L9 CI (#95) |
| `cb765cb` | 2026-09-06 | chore(repo): reconcile derived repository state |
| `50bb7ca` | 2026-09-06 | feat(observation): derive l9.repository-metadata instead of asserting it |
| `a927011` | 2026-09-06 | chore: strip a trailing blank line the end-of-file-fixer hook rejects |
| `0fb7e53` | 2026-09-06 | chore(manifest): reconcile MANIFEST.md after merging main |
| `0f7cbe9` | 2026-09-06 | fix(observation): catch only validation failures, not every exception |
| `50f971e` | 2026-09-06 | chore(manifest): record the new integration test in MANIFEST.md |
| `2d325a2` | 2026-09-06 | feat(observation): derive l9.sdk-validation instead of asserting it |
| `205f5d3` | 2026-09-05 | Point constellation docs at Quantum-L9/l9-pr-repair. (#93) |
| `4a9cd34` | 2026-09-05 | Stop ignoring session-injected Claude paths in tracked .gitignore. (#92) |
| `5c581c4` | 2026-09-05 | fix(rulesets,security): nest dropped Semgrep constraints and clear all findings (#91) |
| `3204352` | 2026-09-05 | fix(observation): refuse summary counts that cannot be represented (#90) |
| `31003e1` | 2026-09-04 | fix(workflows): add YAML document start to l9-nightly.yml (#89) |
| `13d8e84` | 2026-09-02 | ci: fold analysis-nightly into the org Core nightly (#87) |
| `3c192ce` | 2026-09-02 | deps(uv): update hatchling requirement from >=1.31.0 to >=1.32.0 (#81) |
| `3dae2dd` | 2026-09-02 | deps(uv): bump ruff in the python-minor-patch group (#80) |
| `4ceb240` | 2026-09-02 | fix(semgrep): honour warn-level report errors so required scans can pass (#83) |
| `853bcb9` | 2026-09-02 | fix(ci): delegate SARIF publish permission to Core analysis (#84) |
| `ce58937` | 2026-09-02 | docs: separate intended constellation roles from actual v0.1 consumers (#78) |
| `f127f43` | 2026-09-02 | fix(identity): name provider rules in strict identity failures (#85) |
| `7d7762e` | 2026-08-29 | fix(pre-commit): align ruff hook rev with the requirements-ci pin (#77) |
| `0fbb012` | 2026-08-26 | Merge pull request #76 from Quantum-L9/dependabot/uv/python-minor-patch-6a36569bbf |
| `92b2820` | 2026-08-26 | Merge pull request #75 from Quantum-L9/dependabot/github_actions/Quantum-L9/l9-ci-core/dot-github/workflows/analyze-semgrep.yml-84375ed2bc9e005048dfb6f74076fc420b4bc01c |
| `a4994c6` | 2026-08-26 | Merge pull request #74 from Quantum-L9/dependabot/github_actions/github-actions-minor-patch-a934d7c76e |
| `95a19d7` | 2026-08-26 | Merge pull request #73 from Quantum-L9/chore/ignore-agent-session-artifacts |
| `d7a6aed` | 2026-08-26 | Merge pull request #66 from Quantum-L9/claude/cursor-governance-cognitive-runtime-px6rmx |
| `ab54261` | 2026-08-26 | fix(sdk): remediate CI failures and review findings on this PR |
| `4f93b00` | 2026-08-26 | test(sdk): cover absolute bundle path observation projection |
| `c9ecaf5` | 2026-08-26 | test(sdk): lock editable uv producer version to v2 |
| `505b091` | 2026-08-26 | chore(repo): reconcile derived repository state |
| `adbc858` | 2026-08-26 | ci(sdk): reconcile root lock identity with manifest truth |
| `35866e0` | 2026-08-26 | style(sdk): apply Ruff observation formatting |
| `c6c64ac` | 2026-08-26 | test(sdk): format assurance observation coverage |
| `96342dd` | 2026-08-26 | fix(sdk): format and tighten observation projection |
| `09e54ec` | 2026-08-26 | fix(sdk): format observation CLI and tolerate absolute inputs |
| `f7d7e55` | 2026-08-26 | test(sdk): register observation schema |
| `12956dd` | 2026-08-26 | docs(sdk): define v2 observation promotion gates |
| `b3df0e0` | 2026-08-26 | chore(manifest): reconcile repository truth |
| `66b0234` | 2026-08-26 | docs(sdk): lock observation-first v2 agent contract |
| `d158039` | 2026-08-26 | test(sdk): enforce producer version identity |
| `4aab635` | 2026-08-26 | test(sdk): cover observation CLI contract |
| `7924e67` | 2026-08-26 | test(sdk): prove observation contract and fidelity |
| `6ed73c4` | 2026-08-26 | refactor(sdk): define observation-first v2 architecture |
| `7c97930` | 2026-08-26 | refactor(sdk): lock observation ownership boundary |
| `a613456` | 2026-08-26 | refactor(sdk): make observations authoritative and gate technical |
| `fd4f4c3` | 2026-08-26 | feat(sdk): publish observation API surface |
| `6b80560` | 2026-08-26 | feat(sdk): wire observation CLI |
| `8635462` | 2026-08-26 | feat(sdk): register observation commands |
| `89a6a91` | 2026-08-26 | feat(sdk): export observation boundary |
| `2886068` | 2026-08-26 | feat(sdk): align package version with observation v2 |
| `e7cb084` | 2026-08-26 | feat(sdk): promote observation boundary to v2 |
| `260c802` | 2026-08-26 | feat(sdk): expose observation builder CLI |
| `e300b9e` | 2026-08-26 | feat(sdk): add observation v1 output schema |
| `b4858bc` | 2026-08-26 | feat(sdk): add deterministic assurance observation projection |
| `b1a4914` | 2026-08-06 | PR-005A — Deterministic canonical-bundle → SARIF projection (#57) |
| `65e67c4` | 2026-08-06 | PR-001 — Complete packaged Semgrep execution: versioned ruleset profiles (#56) |
| `5843cfb` | 2026-08-04 | ci: bump Quantum-L9/l9-ci-core/.github/workflows/analyze-semgrep.yml |
| `d8fbfcd` | 2026-08-04 | ci: pin PyYAML installs in self-CI to the canonical requirements.txt (#55) |
| `a012f89` | 2026-07-31 | ci(publish): PyPI API token via GitHub pypi environment (#49) |
| `f0efb58` | 2026-07-31 | docs(release): record l9-ci 1.0.0 PyPI publish (#48) |
| `feeecce` | 2026-07-31 | Merge pull request #47 from Quantum-L9/chore/aud008-seal-closure |
| `bd21a73` | 2026-07-31 | Merge pull request #46 from Quantum-L9/chore/aud008-required-check |

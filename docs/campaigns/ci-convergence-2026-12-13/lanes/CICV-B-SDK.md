# CICV lane B: SDK and corrective intelligence

Campaign `CI-CONVERGENCE-2026-12-13`. Lane B owns `Quantum-L9/l9-ci-sdk`,
`l9-ci-debt-intelligence`, `l9-ci-debt-lsp`, `l9-ci-debt-resolver` and
`l9-pr-repair` (decision CICV-D4). The CTO qualifies and merges (CICV-D1,
CICV-D2). This file is the lane's spec and acceptance ledger. Status labels and
row fields are the campaign pack's own (§9).

## Census at start (2026-12-14)

| Repository | `main` |
|---|---|
| l9-ci-sdk | `0ce94d7dff969cc0dc2c5474875ed33774ef796a` (2.1.1) |
| l9-ci-debt-intelligence | `1c71bb33aecd859f7237ec3017f4d73c2ebbadaf` |
| l9-ci-debt-lsp | `5a6172f07575983016b05fea893a6ee5817430b5` |
| l9-ci-debt-resolver | `93c7da384142aeca5e917dc051629ca0b09dcb70` |
| l9-pr-repair | `771659663836eb442c72415d971333a4655a8584` |
| l9-ci-core (read-only) | `a74d65624f6c35fd949bb138e0c076cfc9b2abeb` |
| l9-assurance (read-only) | `cc475c4a81ee1bf4461296c625512c7b4e3339c4` |

## B1: test observation projector (P1)

**Before:** `l9.tests` was accepted by the SDK schema and by Assurance
(`controls/ci/tests.yaml`, `L9.CI.TESTS`). The only way to produce it was the
generic `observation build --status`, where the caller supplies the verdict.
No projector derived it from evidence.

**Input contract:** Core `l9.core-analyze-receipt/v4`
(`.l9/core-analyze-receipt.schema.json`, `docs/analyze-receipt.md`).
`l9_ci/schemas/external/` carries a content-identical copy (Biome-formatted; canonical-JSON digest pinned), with its provenance
(owner, path, revision and sha256). Core stays the owner (L9-OWNER-001).

**Consumer semantics** (Assurance `src/l9_assurance/controls/evaluate.py`):
`passed` satisfies the control, `failed` fails it, and `error` or `skipped`
leaves it indeterminate.

**Status mapping.** It is derived from the receipt and never asserted:

| Receipt | `l9.tests` status |
|---|---|
| verdict `pass`, every obligation satisfied, collection complete, measured-phase counts known, at least 1 executed, 0 failed or errored | `passed` |
| the same, but 0 executed (scope `none`) | `skipped` |
| measured or final test phase `fail`, or known failed/errored > 0 | `failed` |
| `incomplete`, `unknown`, `cancelled`; a job failure outside the test phase; an omission gate with no failing test; a `pass` the receipt's facts do not support | `error` |
| schema-invalid, unsupported schema, null tested revision, requested ≠ tested revision, or a repository, revision, run or attempt other than the caller's | raises; no observation is written |

**Decisions recorded (lane-local):**
- An omission-gate `fail` with no failing test projects `error`, not `failed`.
  No test was shown to fail, and Core's original verdict stays visible through
  the receipt's digest.
- A pass in which no test executed projects `skipped`. Executing nothing does
  not demonstrate that tests pass.
- A malformed or mismatched receipt raises instead of emitting `error`. An
  observation's subject must not be bound on the caller's word alone. Assurance
  then reports missing evidence explicitly.
- The receipt carries no timestamps, so `startedAt`/`completedAt` come from the
  caller, as they do for every SDK projector. This is a limitation.

**Evidence:**
- Fixtures: three genuine receipts, byte-identical to their Actions artifacts.
  - `pass`: Quantum-L9/.github `56e0bb25`, Core run 49161992063.
  - `fail`: Cursor-Governance `bf400ff4`, run 49136809789.
  - `incomplete`: l9-ci-sdk `4fcddc14`, run 49185204241.
- Negative tests: every derived negative is shown to remain schema-valid before
  it tests the mapping.
- Mutation control: removing the verdict, completeness and obligation checks
  fails 4 tests.
- Assurance end to end, scratch run at Assurance `cc475c4`: admitted 3 of 3,
  rejected 0. `L9.CI.TESTS` evaluated `pass` / `fail` / `indeterminate`.

## B2: finding semantics, metadata and lint (P1 extensions)

Census (helper evidence, read-only):
- **Disposition.** The SDK projects `disposition: open` for every finding. The
  SDK and Assurance schemas both admit `open | accepted | suppressed | resolved
  | not-applicable`, and Assurance blocks only on `open`. Two authorities exist:
  - Assurance control-level waivers: roles `repository-owner` /
    `security-owner`, with an optional signature. They apply to a whole control
    and subject, not to one finding.
  - The SDK per-finding ledger `l9.finding-waivers/v1`: supplied by Core, with
    free-text `owner`, no role check and no signature. It changes the
    classification to `advisory` and keeps the disposition `open`.

  No contract authorizes a per-finding disposition other than `open`, so none
  is transported. This needs a decision packet; it is not an invention.
- **Repository metadata.** The generator and observer are the SDK's
  (`l9_ci/repository/manifest.py`, `observation project-repository-metadata`).
  Core runs it in shadow. Assurance's `MANIFEST.md` is hand-authored in another
  format. Ownership of that file must be settled before any code change.
- **Lint.** Core receipts carry no typed lint outcome (tool, command, coverage,
  result), and no projector exists. `l9.lint` stays indeterminate until an
  owner-side evidence binding exists.

## B3: one corrective-learning witness (P2)

Verified by reading the code and the GitHub runs (and backed by helper evidence):

| Link | State | Evidence |
|---|---|---|
| Failure log + revision → finding | EXISTS | Core `core-nightly-feedback.yml` (`workflow_run` on a failed scheduled sink) → Resolver `resolver-feedback.yml`. Runs 49090148910, 48955609573, 48852016204 and 48748715083 succeeded. |
| Finding → accepted correction | **MISSING** (first missing link) | `resolver-feedback.yml:11-12`: "Nothing is repaired, rerun, or validated here; the event carries the contract's own 'did not happen' values". No component emits a record linking a failure fingerprint to a verified fix. `l9.corpus-correction/v1` only supersedes corpus records. `l9.historical-resolution-event/v1` marks every mined failure `historical_noncanonical`, so it never names a canonical rule (Intelligence `docs/evidence/INT-OUTCOME-BE-2026-12-09.md`). |
| Correction → reusable intelligence | STARVED | `publish-defense-pack.yml` run 48408146939 failed: "no promotion-eligible candidate: the pack would be empty". |
| Intelligence → LSP / pre-publication consumer | STARVED | The LSP reads only a signed defense pack (`packs/installer.py`). No workflow installs a pack before publication. |
| PR Repair witness (#115) | NOT COMPLETED | CNV-11 branch-only witness, DO NOT MERGE. The Copilot findings were classified T4 `protected_file_violation` (they targeted `pr-repair.yml`, not the witness doc), so nothing was applied. The latest Copilot review, 6309933030, started no run. No mutation was made here. |

Result: no failure → correction → retrieval → prevention chain can be evidenced
end to end today. Building the correction producer would create new
cross-component semantics (Resolver, Intelligence and PR Repair contracts).
That is platform expansion, which B3 excludes, so it is routed as a decision
packet. Measured avoidance: UNKNOWN (no evidence exists).

Candidate deterministic witness, if the CTO authorizes a correction producer:
l9-constellation-ingest's pip-audit lock gap. Core nightly sink run
49089340838 logs "no uv.lock … the audit is incomplete", then the ratchet
fails. The repair is one file and the negative control is reproducible. That
repository is lane D's lease.

## Debt Intelligence #160 (SDK 2.1.1 binding)

Qualified at head `937d38f8bdf1fc7e95e01e763b39f11448a7ae65`, base
`1c71bb33` (equal to current `main`), `mergeable_state: clean`. Every check
passed or was skipped; there are no reviews and no threads. The specifier moves
from a commit to tag `v2.1.1`. The tag peels to SDK `0ce94d7d…`, the commit
`uv.lock` records. `locked_sdk_pin` (the only code path that reads the pin)
returns `{'version': '2.1.1', 'revision': '0ce94d7d…'}`, and `uv lock --check`
passes. The marker change (`python_version` → `python_full_version`) is uv's
normalization; for `>= '3.12'` the two are equivalent.

## Acceptance ledger

| work_id | status | exact_input_revision | output | negative_controls | residual |
|---|---|---|---|---|---|
| B1 | MERGED_PENDING_HOSTED (released in 2.2.0) | sdk `0ce94d7` | l9-ci-sdk #191 → `a007c4a3`, released `v2.2.0` | derived negatives + mutation control run; Assurance e2e run | hosted proof waits for Core invoking `observation project-tests` (lane A) |
| SDK-2.2.0 | RELEASED | sdk `02f6c832` | tag `v2.2.0` → `02f6c832`; GitHub Release published 2026-12-14T05:37:29Z; `publish.yml` run 49220813225 (release) success; PyPI `l9-ci==2.2.0` | wheel and sdist sha256 identical on the Release and on PyPI; released CLI smoke-tested on the genuine pass receipt | consumer pins: DI #165, LSP #120 merged (CTO); Core wiring is lane A |
| B2-disposition | MERGED, unreleased (operator WP4a ruling via CICV-M47 supersedes CICV-D6) | sdk `7a980c93` | l9-ci-sdk #198 → `cfc696be`, #200 → `946b92c7` | per-disposition positives; missing evidence, unknown and non-string disposition, conflicting dispositions and unclassified findings fail closed (each witness fails on the unpatched code) | not yet consumed: Core passes no `--waivers`; ships in the next SDK release |
| B2-metadata | MERGED, unreleased (operator ruled REPO via CICV-M47) | sdk `7a980c93` | `manifest verify`: l9-ci-sdk #197 → `c2264283`; schema #199 → `86c1e32` | match passes; stale, missing declaration and generator error fail closed; symlinked manifest path refused | no repository declares `.l9/repository-manifest.json` yet; the repository-metadata projector does not use it yet (B-1) |
| B2-lint | BLOCKED (owner evidence) | core `a74d656` | — | NOT_RUN | Core typed lint record |
| B2-broad-except | FIXED_AND_QUALIFIED, merged (bounded set) | resolver `93c7da3`, intelligence `d85fe7f3` | l9-ci-debt-resolver #111 → `fb7cf9b2`; l9-ci-debt-intelligence #164 → `6a2e10ba` | each new test fails on the unpatched code; successor scan run | remaining reviewed sites classified (see B2 broad-except below) |
| B3 | VERIFIED to candidate compilation (offline) + hosted successor (sink 49248398464); BLOCKED at promotion | intelligence `6a2e10ba` | offline local corpus; hosted sink job 151512198334 (2 → 1 findings) | churn, failed head CI and wrong first parent all run | promotion threshold: corpus recurrence and scope breadth (owner Intelligence / fleet ingest); hosted corpus read-back UNKNOWN |
| DI#160 | MERGED | head `937d38f` | l9-ci-debt-intelligence #160 → `d85fe7f3` | pin read-back + lock check run | none |

## Release 2.2.0

B1 reaches consumers only through a released SDK, and Core production is
never pinned to an unreleased SDK (CICV-M3). The release follows the path
#186 used: bump the version authority and every pin `test_version_alignment`
enforces, and add a dated CHANGELOG section. Core's scheduled
`release-runner.yml` (`.l9/release.json`) then creates the tag, the Release and
its assets, and `publish.yml` uploads them. Nothing here dispatches a workflow.

SDK 2.2.0 is released. The blocker (CICV-M10) cleared through the repository's
own release path, with no dispatch from this lane (CICV-M18).

| Coordinate | Value |
|---|---|
| Tag | `v2.2.0`, annotated (`9266b31d…`), peels to `02f6c832fa99ea652bdf7292f24a3f946a339405` |
| GitHub Release | published 2026-12-14T05:37:29Z |
| `publish.yml` | run 49220813225, event `release`, success, head `02f6c832` |
| `l9_ci-2.2.0-py3-none-any.whl` | sha256 `dfba3a6e181776029cefb7de482885dbfda657d7e215e4c99a3660f05b64b511` (Release = PyPI) |
| `l9_ci-2.2.0.tar.gz` | sha256 `5b31ac6664cd824fe47b80e93b7bf7aa84a6a5d0278e735ec44d3128366aece5` (Release = PyPI) |
| `SHA256SUMS` | sha256 `ff0dd88bc3ff3a64c229f6a42754fd1693d84d2b516c4b02fa13e1a225f25c2d` |
| `l9-release.json` | sha256 `41f5b3c01f851937e85f2ea6ff27caf1b77f92e279948be1fe205a4645ddeadc` |

## B2 broad-except (D1 protocol, bounded set)

| Finding (`L9-PYTHON-BROAD-EXCEPT`) | Classification | Outcome |
|---|---|---|
| resolver `remediation/transaction.py:135` (`93c7da3`) | genuine defect: silent failure loss (a failed restore cleared the original's bytes and dropped the cause) | fixed in #111: failed originals kept for retry, failures chained as an `ExceptionGroup` cause with their paths; the broad catch stays as cleanup isolation |
| intelligence `publication/crypto.py:42` (`d85fe7f3`) | genuine defect: wrong failure semantics (a non-str caller defect was reported as invalid base64) | fixed in #164: catches `ValueError`, the two proven decode failures (`UnicodeEncodeError`, `binascii.Error`); the finding count drops 2 → 1 |
| SDK `commands/*` (15), `pipeline/runner.py:121,191`, `evaluation/source.py:434,556` | legitimate boundary | CLI routes any unrecognised exception to `internal_error` (exit 7); provider exceptions become required, fatal `ProviderFailure`s |
| resolver `transaction.py:107`, `runtime/remediation_service.py:106`; pr-repair `llm_apply.py:164`, `repair_executor.py:128` | legitimate boundary | roll back, then re-raise |
| pr-repair `run_pipeline.py:85`, `logging.py:75` | legitimate boundary | best-effort trace and sink writes, logged, which must not mask the exit code |
| lsp `server.py:480`, `diagnostics/builder.py:82`, `packs/activation.py:129`, `packs/installer.py:155`, validation and trust wrappers; intelligence `crypto.py:157` | legitimate boundary | re-raise from the original, or degrade with an explicit limitation. Residual: `server.py:480` keeps no cause, and `builder.py:82` keeps only the type name |

## B3 witness (CICV-D7, option A per CICV-M7)

This is an offline replay with the existing producer and existing contracts
only. Nothing was written to a hosted store.

- Correction: l9-ci-debt-intelligence #164, merged as `6a2e10ba`. Its first
  parent is `d85fe7f3`.
- SDK bundles (l9-ci at `3711ba13`'s tree, semgrep 1.186.0):
  - first parent: 2 `L9-PYTHON-BROAD-EXCEPT` findings (`crypto.py:40,152`),
    sha256 `02abb7b9…`;
  - merge commit: 1 finding (`crypto.py:157`), sha256 `925b2fb4…`.
- Producer: `python -m l9_debt_intelligence.historical Quantum-L9/l9-ci-debt-intelligence 164 --base-bundle … --head-bundle … --canonical-rule-id L9-PYTHON-BROAD-EXCEPT`.
  - PR facts were read over REST.
  - Head CI validation: `success`.
  - It emitted one `l9.historical-resolution-event/v1` `verification_outcome`
    with `identity_authority: canonical` and `clean_verified`, which was
    **accepted** into a local corpus.
  - Stated limitation: "effort_minutes is unknown".
- Reusable intelligence, from the local snapshot through analytics:
  - `rule-effectiveness` for the rule: `successful_count 1`,
    `success_ratio 1.0`, `confirmed_true_positive_count 1`;
  - recurrence: 2 static findings plus 1 verification outcome, in one scope.
- Candidate compilation: both rule candidates are `deferred`, scoring 2.25 and
  2.1. Components:
  - repair_success 5.0 (this witness)
  - false_positive_safety 5.0
  - effort 0
  - recurrence 1.0
  - scope_breadth 1.0
- Negative controls, run on the real bundles through `attribute_bundle_pair`:
  - churn pair: 0 events;
  - head CI failed: `new_failure`, never `clean_verified`;
  - wrong first parent: refused (`BundleAttributionError`).
- Hosted subsequent result (CICV-M22): Core nightly-sink run 49248398464
  (schedule, 2026-12-14T08:52:51Z, Core `b47e057d`, every leg green).
  - Debt-intelligence leg: job 151512198334, at DI `adffdabf` (= `6a2e10ba`
    plus #165).
  - Its semgrep bundle (artifact 16732936600, SDK 2.1.1) carries 1
    `L9-PYTHON-BROAD-EXCEPT` finding (`crypto.py:157`).
  - The previous scheduled run 49089340838 (job 151002135966, DI `1c71bb33`,
    artifact 16666066451) carried 2 (`crypto.py:40,152`).
  - So the hosted sink independently observes the repair persisting.
  - The 12-13 leg's failure was Biome formatting ("File content differs from
    formatting output"). That is unrelated to this rule, which is shadow and
    INFO severity, so the leg turning green is not attributed to the
    correction.
- Hosted vs offline:

  | Link | Evidence |
  |---|---|
  | Failure, correction and successor revision | hosted (merged PR, its head CI, the sink bundles) |
  | Attribution, corpus admission, analytics and candidate compilation | offline replay into a local corpus |
  | Hosted corpus read-back | UNKNOWN |
  | Prevention (LSP pack) | not reached |
- Missing link: promotion (threshold 4.0).
  - With repair_success and false_positive_safety at 5, a score of 4.0 needs
    0.3·recurrence + 0.2·scope_breadth ≥ 2.25, which still holds with effort
    left unknown. For example, ≥ 50 occurrences across ≥ 4 repositories.
  - That is a corpus-breadth question: fleet bundle ingest (Intelligence owner).
  - Until a pack is published, the LSP prevention consumer has nothing to
    serve. "Prevention" and "time saved" remain UNKNOWN.

## WP4 (SDK side): projecting ledger-accepted findings — design note, evidence only

> **Superseded (CICV-M47, 2026-12-14).** The operator ruled WP4a after this
> note was written: the SDK projects reviewed ledger dispositions, `resolved`
> and `not-applicable` with their evidence and `accepted` only with reviewed
> residual-risk evidence, while a finding with no disposition stays `open` and
> nothing turns a resolved finding into an accepted one. That shipped as
> l9-ci-sdk #198 (`cfc696be`) and #200 (`946b92c7`), using existing
> `l9.observation/v1` fields only (`disposition`, `metadata.ledgerDisposition`).
> The CICV-D6 conclusion and the BLOCKED status below are therefore historical;
> the note is kept as the record of the analysis that preceded the ruling.

CICV-M35 B-f. This note specifies no code and no new contract (CICV-D7). It
describes how a finding that a ledger has accepted reaches Assurance through
contracts that already exist, and where the authority gap is (CICV-D6).

### Existing contracts (verified at sdk `4a95a92`, assurance `cc475c4`)

| Contract | What it carries | What it lacks |
|---|---|---|
| `l9.finding-waivers/v1` (`l9_ci/schemas/v1/finding-waivers.schema.json`), the per-finding ledger | Supplied by Core, never by the scanned repository. Each entry has `id`, `owner`, `reason`, `created`, `expires`, `scope`, `fingerprint` and `source_sha256`. | `owner` is free text. There is no role, no `authorizedBy`, no signature and no decision record. |
| `l9_ci/policy/waivers.py` `apply_waivers` | An active entry that matches by fingerprint and `source_sha256` turns the finding `blocking` → `advisory` and sets `waiver_id`. An expired, not-yet-in-force or non-matching entry is reported, never silently honoured. | It changes classification only. The finding is still present and still `open`. |
| `l9.finding-classification` | `mode`, `resolution_status`, `waiver_id`, `policy_key`/`policy_version`, `baseline_status`. | — |
| `l9.observation/v1` `findings[].disposition` | The enum `open \| accepted \| suppressed \| resolved \| not-applicable`. | No field records who set the disposition, or why. |
| `project_mandatory_findings_observation` (`l9_ci/integration/observation.py`) | Every canonical finding, with `disposition: open`. Its classification, `waiver_id` included, is copied into `metadata.classification`. | — |
| Assurance `waiver.schema.json` + `policy/waiver.py` | A control-level waiver: `authorizedBy{id, roles}`, `riskAcceptance`, `subjectScope`, expiry and an optional signature. Roles come from policy (`repository-owner`, `security-owner`). | Its scope is a whole control and subject, not one finding. |
| Assurance `controls/evaluate.py:155` | Blocks on `disposition == "open"` at a severity in `mandatoryFindingSeverities`. | — |

### What the existing contracts already support (no change needed)

1. Core supplies the ledger. `apply_waivers` marks the accepted finding
   `advisory` and sets `waiver_id`. The source digest binds that acceptance
   to the exact bytes the ledger reviewed.
2. The SDK projects the finding with `disposition: open` and
   `metadata.classification = {mode: advisory, waiver_id, …}`. This keeps the
   raw scanner fact, the acceptance and the pointer to its provenance.
3. Assurance still evaluates the finding as open. The only acceptance that
   changes the verdict is an Assurance waiver: control-level,
   role-authorized and optionally signed. That authority lives in Assurance,
   not in the SDK.

### Why the SDK does not map a ledger entry to `accepted`

A disposition other than `open` drops the finding out of Assurance's blocking
set, so it is a semantic and authority consequence. Nothing in
`l9.finding-waivers/v1` shows that the `owner` holds a role Assurance
recognises, or binds the acceptance to a decision record. Mapping it anyway
would be:
- self-admission by a producer (`l9.contract/admission-and-promotion@1`);
- closure derived from an advisory record.

The pack and L9-PROMOTION-001 forbid both. CICV-D6 therefore stands: the
projection keeps `open`.

### What would make `accepted` projectable from existing pieces (founder decision)

- **Option 1.** The ledger entry carries a reference to an admitted Assurance
  waiver (`waiverId`). The SDK copies that reference into
  `metadata.classification` beside `waiver_id`, as metadata only. Acceptance
  still takes effect in Assurance, through its own waiver. This adds a field
  to `l9.finding-waivers/v1`, so it is a contract change owned by Core and
  Assurance, not an SDK one.
- **Option 2.** Assurance admits per-finding waivers, keyed by `fingerprint`
  and `source_sha256`, under its existing role policy. The SDK projection
  does not change at all.

Negative controls either option must keep:
- A finding whose ledger entry is unknown, expired or not role-authorized
  still projects `open` and still blocks.
- An authorized acceptance stays traceable from the observation
  (`waiver_id`) to the record that authorized it.

**Status (historical):** evidence only, BLOCKED on the founder's authority
decision (CICV-D6). Resolved by the operator's WP4a ruling (CICV-M47); see the
note at the top of this section.

## C4: Core release and pin tooling — evidence only (CICV-M44)

This section is read-only evidence about `Quantum-L9/l9-ci-core` main at
`10f4065ec0c27baeeee0c0787ff7c3aa52099491`.

- `tools/l9_bindings` and `.l9/release.json` belong to master lane B. They
  were excluded and not touched.
- `cto_claims.py check` returned `clear` for these paths.
- No fix is proposed here. Each item routes to the CTO as a plan item, and
  releases are reserved.
- The inventory came from a read-only helper. I re-verified every finding
  marked **(verified)** against the snapshot myself.

### Inventory: what cuts and publishes releases

| Surface | Trigger | Writes | Credential |
|---|---|---|---|
| `docs/release/tag-and-release.sh` | Operator, by hand | Core's annotated `vX.Y.Z` tag (pushed) and its GitHub Release (`gh release create`). It runs a `validate_release.py` preflight first. | The operator's own git and `gh` rights |
| `tools/publish_consumer_ci_tag.sh` | Operator, by hand | Force-moves the local `v2` tag. It only prints the push command. | The operator |
| `.github/workflows/release-validation.yml` | A `v*.*.*` tag push, or dispatch | Nothing. It checks that the tag is annotated, peels to the commit and matches the push SHA, then runs validate-release. | `GITHUB_TOKEN`, read only |
| `tools/l9_release/` via `release-runner.yml` (`workflow_call` from l9-repo-template's daily or dispatched `release-schedule.yml`) | Schedule or dispatch | Consumer repositories only: a create-only exact tag, a Release with assets, and the opt-in major tag moved with a lease. Core itself is refused. | repo-birth App token: read for discovery, `contents: write` per target |
| `tools/advance_core_action_pins.py` | Operator, by hand, then a PR | Rewrites the `Quantum-L9/l9-ci-core/.github/actions/*@sha` pins, in `org-ci.yml` only (the default `--workflow`). | None |
| `tools/check_release_writers.py` | self-ci unit tests and `make check-release-writers` | Nothing. It validates `release_writers` in `.l9/release-plane.yaml`. | None |

### The three binding classes, and what keeps them apart

| Class | Source of truth → producer | Integrity check (runs in CI) |
|---|---|---|
| (a) Generated projection | `.l9/sdk-compatibility.yaml` `default.revision` → `tools/render_sdk_pins.py`. It renders the provision-sdk action, the protocol and architecture YAMLs, the semgrep fallbacks, the test constants, the whole of `nightly-sink.yml`, and the head leg of `promotion-canary.yml`. | `render_sdk_pins.py --check`, self-ci lint job (`self-ci.yml:61`) **(verified)** |
| (a) Generated projection | `toolchain-lock.json` + `core-owned-tools.json` + `tools/l9_repo` → `tools/render_tool_ownership.py` → `install-consumer-ci/tool-ownership.json` | `tests/tools/test_tool_ownership.py`, run by self-ci repository-contract `make test` |
| (a) Generated projection | `requirements-ci.txt` → `uv pip compile --generate-hashes` → `requirements-ci-locked.txt` | `test_self_ci_gating.py:541-563`, which checks hash presence and version agreement only |
| (b) Hand-declared pin | `toolchain-lock.json` versions; binary locks (`install-consumer-ci/locks/*.json`, `install-biome/locks/*.json`); `.l9/sdk-compatibility.yaml` revision; `.l9/repo-spec.yaml` version; literal SHAs in tests | Agreement tests: `test_workflow_toolchain_pins.py`, `test_consumer_ci_binary_locks.py`, `test_install_consumer_ci.py`, run in self-ci unit tests. These check agreement and format, not provenance. |
| (c) Action SHA pin | The `uses: …@<40-hex>` lines themselves, marked `# CORE_ACTIONS_PIN` → `advance_core_action_pins.py` | org-ci `sha-pins` job: 40-hex format, changed files only. `check_core_pin_ancestry.py`: ancestry, for 5 workflows (`self-ci.yml:285`) **(verified)**. `test_org_ci_toolchain_steps.py`: one SHA for the org-ci toolchain-step actions. |

### Bypass surface: where a pin or digest can move without its producer or a check

1. **Ancestry covers 5 of 9 pinning workflows (verified).**
   - `REQUIRED_WORKFLOWS` in `check_core_pin_ancestry.py:42-48` lists
     `org-ci`, `analyze-semgrep`, `publish-analysis`, `publish-sarif` and
     `normalize-semgrep-report`.
   - `central-semgrep.yml` (14 Core pins), `nightly-sink.yml` (15, rendered),
     `promotion-canary.yml` (17) and `profile-normalize-semgrep.yml` are not
     checked for ancestry.
   - **Live instance (verified):** `profile-normalize-semgrep.yml:102` pins
     `normalize-semgrep-report.yml@a715fac67635bf194de9bc1840a633c5b54e07bc`,
     while line 73 and every other workflow pin `b47e057d`.
   - `a715fac` (2026-11-08, #240) is an ancestor of main but 420 commits
     behind it.
   - The pinned reusable workflow has changed since (22 lines in
     `a715fac…b47e057d`).
   - No check flags it.
2. **Pin uniformity is not enforced (verified).**
   - `advance_core_action_pins.py` is exercised only by its unit test
     (`Repo.mk:103`). No CI job runs it as a check.
   - One-SHA is enforced only for the org-ci toolchain-step actions.
   - A hand-edited org-ci pin to any ancestor of main passes.
3. **sha-pins admits frozen Core tags (verified).**
   - `org-ci.yml:1608-1610` accepts `Quantum-L9/l9-ci-core@<frozen tag>`.
   - `publish_consumer_ci_tag.sh` force-moves `v2`, and nothing checks what a
     moved tag resolves to.
   - The job scans only the base..head diff.
4. **Release-writer detection reads shell and YAML, not Python.**
   - `release-plane.yaml:153-155`.
   - Only 5 roots are scanned (`check_release_writers.py:55-61`).
   - Core's own `gh release create` is operator-run. `release-validation.yml`
     validates the tag after the fact but does not attest the Release.
5. **`core-ref` vs the caller's pin.**
   - `release-runner.yml` checks only HEAD == `core-ref`.
   - It does not check that `core-ref` equals the caller's `uses:` SHA, or
     that it is an ancestor of main.
   - Whether the factory caller enforces either is UNKNOWN: it lives in the
     private l9-repo-template.
6. **Locked requirement hashes are only checked for presence and version.**
   - They are never re-resolved.
   - The header of `requirements-ci-locked.txt` names
     `tests/workflows/test_self_ci_hash_locks.py` as its check. **That file
     does not exist (verified).**
7. **Binary-lock and inline SHA256 provenance.**
   - `locks/*.json` and `GITLEAKS_SHA256` (`org-ci.yml:342`) are checked for
     format and version agreement only, not against upstream published
     checksums.
   - A coordinated edit of version, asset and sha passes CI. It fails only if
     the downloaded bytes differ.
8. **SDK revision and the canary base leg.**
   - `sdk-compatibility.yaml` `default.revision` is hand-declared. Re-running
     the renderer after editing it passes `--check`.
   - No SDK-side ancestry check was found (UNKNOWN beyond
     `sdk-contract-check.yml`).
   - The promotion-canary base leg is outside the render. It is checked only
     when the canary runs on a pull request.
9. **Test SHA literals** can be edited together with a pin. These tests
   check agreement, not provenance.

What *is* detected:
- a hand edit to any SDK mirror (`render_sdk_pins.py --check`);
- a stale `tool-ownership.json`;
- a required-workflow Core pin that is not an ancestor of main;
- a floating third-party ref in changed files;
- a second release writer in shell or YAML.

### Plan items for the CTO (not fixes; Core is lane A, releases are reserved)

- **P1.** Extend ancestry, plus a uniformity rule, to every workflow that pins
  Core. Re-pin `profile-normalize-semgrep.yml:102` through
  `advance_core_action_pins.py`, not by hand.
- **P2.** Run `advance_core_action_pins.py --check`, or an equivalent
  uniformity check, in self-ci.
- **P3.** Restore or re-point the missing hash-lock drift test named in
  `requirements-ci-locked.txt`.
- **P4.** Decide whether sha-pins should verify what a frozen Core tag
  resolves to, or stop admitting tags.
- **P5.** Have `release-runner.yml` assert `core-ref` against the caller's
  workflow SHA and main ancestry, or confirm that the factory caller already
  does.

## WP1: SDK v2.3.0 autonomous library-convergence witness (CICV-M75, CICV-M92)

v2.3.0 (tag `v2.3.0` peels to `2fe8ed26`, release run 49451347424) reached
every declared `ci-sdk` consumer through the existing engine: Core
`tools/l9_bindings`, run by l9-repo-template `binding-schedule.yml`. No new
updater, registry or semantic was added.

**Before the real run.** Core `plan` (read-only, Core `cd476e4`, against each
consumer's `origin/main` tree) predicted:
- l9-ci-debt-intelligence and l9-ci-debt-lsp `converged`, both via the
  binding's own refresh command (#168, #123);
- l9-deploy `drifted`, `02f6c832` (2.2.0) to 2.3.0.

The engine fixes the real run needed, each with a negative witness that
failed on the previous main:
- Core #599 (C1, with #600 C2 squashed in): a rerun against an open proposal
  writes nothing, and each proposal branches from the checked-out commit;
- Core #601 (C3): incomplete discovery fails.

Template #118 moved the `binding-converge` `uses:` and `core-ref` together to
Core `5ed95780`.

**Real run** 49467280680 (l9-repo-template `0af159a0`, Core `5ed95780`,
`workflow_dispatch`, success). Discover listed 8 consumers.

| Consumer | Binding | Verdict |
|---|---|---|
| l9-ci-debt-intelligence | ci-sdk | converged (`uv.lock` pins `2fe8ed26`) |
| l9-ci-debt-lsp | ci-sdk | converged (`2fe8ed26`) |
| l9-deploy | ci-sdk | proposed: l9-deploy#128, branch `l9/binding/ci-sdk/2.3.0`, head `00aa7dca`, `pyproject.toml` and `uv.lock` only |
| Cursor-Governance | memory | converged (3.4.8) |
| Constellation.Gate, Enrichment.Inference.Engine, Cognitive.Engine.Graphs | gate-sdk | converged (1.3.4) |
| Mack-5.0 | memory | proposed: Mack-5.0#30 (first run to discover this consumer) |

l9-deploy#128 is HELD behind the Memory production deploy (l9-deploy run
49444798746). Its policy is `auto_merge: false`, so no auto-merge was
requested.

**Idempotent repeat** 49467452326 (same pins, unchanged state, success):
- every converged binding stayed converged;
- l9-deploy reported "#128 already proposes 2.3.0 on
  `l9/binding/ci-sdk/2.3.0`; nothing written";
- Mack-5.0 reported "#30 already proposes 3.4.8 …; nothing written";
- #128 stayed at `00aa7dca` with one commit, and #30 at `96b42fbb` with one
  commit;
- no new binding PR was opened in either repository, and the only workflow runs
  on either proposal branch are the ones from their creation (04:59:40Z to
  04:59:43Z).

Before C1, the same repeat blocked: run 49078814276 (2026-12-13) failed on
`l9-ci-debt-intelligence` with `! [rejected] l9/binding/ci-sdk/2.1.1 (fetch
first)` while #160 was open.

## WP4: deployed-event selection witness (hosted; CICV-M99 to CICV-M105)

Since Core #607 (merged as `d9f453bc`), `binding-converge.yml` takes an `event`
input. Since template #121 (merged as `78c56756`), `binding-schedule.yml`
forwards `toJSON(github.event)` to it on `repository_dispatch` only. An
`l9.deployed.v1` event therefore converges only the bindings whose
`deployed-readiness` source follows the deployed repository. The schedule and a
manual dispatch still run every binding.

Two such bindings exist, both following `Quantum-L9/l9-graphiti-memory` at
`https://memory.quantumaipartners.com/readyz` (`package_version`):
Cursor-Governance `memory` (contract, environment `production`) and Mack-5.0
`memory` (library). The ci-sdk and gate-sdk bindings follow a release channel,
so a deployed event cannot select them. A ci-sdk event would have witnessed
nothing.

**The event.** It replays the real Memory 3.4.10 deploy: l9-deploy run
49444798746, receipt `bd35cde4…`. Its fields are `image_ref` digest
`sha256:796c9a0c64619d0834bf785c9e96418a3d122711dc724713f06d52f474be0c87`,
environment `production`, and source `e290e8c1`, which is what tag `v3.4.10`
peels to. That deploy sent no event of its own: its health probe declares no
`version_field`, so `package_version` was never recorded, and the emitter
refused, which is correct fail-closed behaviour. The fix belongs to Memory's
`.l9/deployment.yaml` and is routed to the Memory owner.

**Runs** (l9-repo-template, `binding-schedule.yml`):
- 49485624905: `workflow_dispatch` at 07:10Z, every binding. It opened
  Cursor-Governance#2134 and Mack-5.0#31, both on `l9/binding/memory/3.4.10`.
- 49502547987: `repository_dispatch` `l9.deployed.v1`, the replay, success.
- 49502739858: `repository_dispatch`, the identical repeat, success.

**PASS (hosted):**
- *Event selection.* Discover listed all 8 consumers. Only the two memory
  bindings were evaluated.
- *Readyz re-check.* Both selected bindings resolved to 3.4.10, the version
  readyz reports. A disagreement would have been `blocked` ("reports a
  different version").
- *Non-selection of the six non-Memory consumers.* l9-ci-debt-intelligence,
  l9-ci-debt-lsp, l9-deploy, Constellation.Gate, Enrichment.Inference.Engine
  and Cognitive.Engine.Graphs each logged `bindings: no binding of <repo>
  follows the deployed version of Quantum-L9/l9-graphiti-memory (production)`
  and wrote nothing.
- *Repeat-delivery idempotency.* Run 49502739858 wrote nothing. Its logs read
  `#2134 already proposes 3.4.10 on l9/binding/memory/3.4.10; nothing written`
  and `#31 already proposes 3.4.10 …; nothing written`. Both PRs still have
  one commit and no new workflow run since their creation at 07:11Z.

**NOT WITNESSED:** the event path opening a *new* proposal. Both proposals
already existed from run 49485624905, so the replay (49502547987) reconciled
them ("already proposes … nothing written") instead of opening them. The first
natural deploy event after this one closes that gap.

Dispositions: Cursor-Governance#2134 is not merged by this campaign (MC-R01).
Mack-5.0#31 (and the stale 3.4.8 proposal #30) goes to the Founder.

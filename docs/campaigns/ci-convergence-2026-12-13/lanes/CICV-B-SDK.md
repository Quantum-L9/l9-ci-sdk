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

Inventory (helper evidence): the producer (`core-nightly-feedback.yml`) and the
Resolver run and publish failure-only `l9.intelligence-feedback-event/v1`. Run
49090148910 reported `published=20 failed=0`. Nothing emits a correction that
links a fingerprint to a fix. The first missing link is therefore
**Resolver → Intelligence correction**. Every later link is starved:
- Intelligence's defense pack is empty (run 48408146939: "no
  promotion-eligible candidate").
- The LSP has nothing to serve.
- PR Repair never reports back.

PR Repair #115 (CNV-11 witness, DO NOT MERGE) has not completed a repair: its
Copilot findings were classified T4 `protected_file_violation`.

## Acceptance ledger

| work_id | status | exact_input_revision | output | negative_controls | residual |
|---|---|---|---|---|---|
| B1 | FIXED_AND_QUALIFIED (pending PR CI) | sdk `0ce94d7` | this PR | derived negatives + mutation control run; Assurance e2e run | hosted wiring is lane A/C (Core must invoke `observation project-tests`); release/pin advance after merge |
| B2-disposition | BLOCKED (decision) | sdk `0ce94d7` | — | NOT_RUN | CTO decision packet |
| B2-metadata | BLOCKED (owner) | sdk `0ce94d7` | — | NOT_RUN | manifest owner per repository |
| B2-lint | BLOCKED (owner evidence) | core `a74d656` | — | NOT_RUN | Core typed lint record |
| B3 | in progress | see inventory | — | NOT_RUN | first missing link above |
| DI#160 | in progress | head `937d38f` | — | NOT_RUN | qualification |

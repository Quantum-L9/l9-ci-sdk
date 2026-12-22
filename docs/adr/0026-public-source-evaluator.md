# ADR 0026: A public, stateless source evaluator over the existing Semgrep provider

## Status
Accepted. Proposed in #159 and accepted as written, with no amendment.
Nothing in this ADR is implemented yet. The implementation is a separate
follow-on order.

**Decision record:** Accepted by the SDK owner (operator), 2026-12-04, recorded
as campaign decision D10 in the CTO session.

**Decision owner:** `Quantum-L9/l9-ci-sdk` owns the public evaluator, its
result protocol and its compatibility. `Quantum-L9/l9-ci-debt-lsp` owns its
`AnalysisSession` protocol (`src/l9_debt_lsp/analysis/sdk_protocol.py`), the
document overlay state, cancellation, and its consumer contract
`l9.sdk-finding/v1` (`schemas/lsp/sdk-finding-consumer.schema.json`).
**Related:** ADR 0004 (versioned artifact protocol), ADR 0005 (provider SPI),
ADR 0009 (packaged Semgrep rules), ADR 0020 (Proposed; lossless provider
evidence), ADR 0025 (subjects, no stored source), `.l9/public-api.yaml`.

## Context

The editor language server (`l9-ci-debt-lsp`, read at `2f912a7d`) has no real
analysis binding. Its `UnavailableAnalysisSession` adapter fails closed: every
evaluation returns `complete=False` with the limitation "SDK AnalysisSession
adapter is unavailable". Its runtime capabilities record direct SDK finding
consumption as `inactive`, because no producer exists.

Today the SDK can analyse code only as a repository-root batch run. The
`l9-ci semgrep run` command and the private
`l9_ci.pipeline.semgrep.run_semgrep_pipeline` read files from disk under a
repository root and write a finding bundle. That leaves three ways for an
editor to get findings for unsaved text, and each is wrong:

1. import private modules (`l9_ci.pipeline.*`,
   `l9_ci.providers.semgrep.provider` internals), which `.l9/public-api.yaml`
   forbids by declaring the exact public surface;
2. copy the Semgrep invocation and normalisation into the LSP, which makes a
   second scanner adapter with its own identity, severity and failure
   semantics;
3. write the edit into the user's working tree, which mutates their
   checkout.

The public surface already exposes the provider pieces: `SemgrepProvider`,
`ProviderExecutionRequest` (whose `targets` field already validates
repository-relative file paths), `ProviderNormalizationContext`, and the
`l9.finding-bundle/v1` records `Finding`, `Coverage` and `ProviderFailure`.
It does not expose the fail-closed sequence that joins them (detect, version,
configure, execute, import, validate shape, normalise:
`l9_ci.pipeline.runner.execute_and_normalize`). A consumer that put that
sequence together from the public parts would re-implement the failure
classification ADR 0025 pins. So the public parts alone are not enough, and
the smallest missing piece is one public function.

## Decision

1. **One new public package, `l9_ci.evaluation`**, exporting exactly:
   `SOURCE_EVALUATION_PROTOCOL` (`"l9.source-evaluation"`),
   `SOURCE_EVALUATION_SCHEMA_VERSION` (`"1.0.0"`), `PackRuleset`,
   `SourceEvaluation`, `SourceEvaluationError` and `evaluate_source`.
   `.l9/public-api.yaml` gains
   this package entry, and the architecture tests keep the exports exact.

2. **Signature:**

   ```python
   def evaluate_source(
       path: str,
       content: str,
       ruleset: str,
       *,
       pack: PackRuleset | None = None,
       timeout_seconds: int = 30,
       output_size_limit_bytes: int = 10_000_000,
   ) -> SourceEvaluation: ...
   ```

   - `path` is a repository-relative POSIX file path. It is validated by the
     same rules as `ProviderExecutionRequest.targets`: no absolute path, no
     leading `-`, no `..`, no NUL. It decides the language and the location
     findings report. The function never reads it from disk.
   - `content` is the exact document text to evaluate, for example one
     unsaved editor version.
   - `ruleset` names a packaged Semgrep profile from
     `l9_ci/rulesets/semgrep/profiles.yaml` (today `l9-standard` or
     `l9-baseline`). The language is derived from the `path` suffix and must
     be one of the `SUPPORTED_LANGUAGES` that `l9-ci semgrep run --language`
     accepts. The profile is composed into `--config` arguments exactly as
     `l9_ci.commands.semgrep` composes them for that language and profile.
     An arbitrary `--config`, a
     consumer-local rule file or a registry name is not accepted. That keeps
     the editor on the reviewed, versioned rules (ADR 0009) and stops a caller
     from weakening them. Pack rules never enter `ruleset`; they come only
     through `pack` (decision 2a).
   - `pack` carries the Semgrep rules of the workspace's active defense pack,
     or `None` for none (decision 2a).
   - An invalid argument (bad path, unknown profile, unsupported language, or
     non-positive bounds) raises `SourceEvaluationError`, and the message
     names its subject (ADR 0025). A scanner-side failure does not raise. It
     is returned as an incomplete evaluation (decision 4).

2a. **Defense-pack rules: a separate, add-only, digest-bound execution
   (the ADR 0021 model).** The LSP's `AnalysisSession.evaluate_document`
   takes `pack: PackContext` (`pack_id`, `pack_version`, `corpus_snapshot`,
   `compiler_version`, `taxonomy_version`, `sdk_contract_version`): the
   workspace's active defense pack. `PackContext` names the pack but carries
   no rules, so the adapter passes the rules itself.
   - `l9_ci.evaluation` also exports `PackRuleset`, a frozen record:
     - `pack_id` and `pack_version`, copied from `PackContext`;
     - `provenance`: `corpus_snapshot`, `compiler_version` and
       `taxonomy_version`, copied from `PackContext`. The SDK records them on
       every pack finding and never interprets them;
     - `rule_files`: repository-relative name → Semgrep rule YAML bytes;
     - `sha256`: one digest per file.
   - The LSP adapter builds `PackRuleset` from the pack it has already
     installed and verified against the pack's own `checksums`. The SDK never
     fetches, installs or trusts a pack by name.
   - `PackContext.sdk_contract_version` must name
     `SOURCE_EVALUATION_PROTOCOL` at a supported major. Otherwise the adapter
     does not call `evaluate_source`: it fails closed as unavailable, like
     today's `UnavailableAnalysisSession`.
   - Before anything runs, the SDK validates the pack with the checks ADR 0021
     decision 2 applies to consumer rules, and refuses the pack with
     `SourceEvaluationError` on any violation:
     - every digest matches;
     - every rule ID is namespaced to the pack and is never a packaged ID;
     - every rule carries `metadata.l9.canonical_rule_id` in the pack's
       namespace;
     - no rule uses Semgrep-wide options, a registry name or a remote include.
   - The pack runs as a second execution over the same private tree and
     target, after the profile execution and separate from it. A Semgrep rule
     cannot suppress another rule's finding, so a pack can only add findings.
     It can never narrow, override or replace the profile's packaged
     baseline, and `ruleset` still governs that baseline.
   - Pack findings and evidence carry `pack_id`, `pack_version`, the rule
     file's digest and the provenance, so a pack finding is never mistaken
     for a packaged one. `complete` is `True` only when both executions are
     complete. A failed pack execution keeps the profile's findings, sets
     `complete=False`, and adds a limitation that names the pack.
   - **Rule kinds.** This evaluator runs Semgrep rules only. The LSP's
     defense-pack contract (`defense-pack-consumer.schema.json` at the pin)
     today declares rule kinds `ast_grep`, `sdk_architecture_contract` and
     `generated_invariant`, and none of them is Semgrep. Until the pack's
     owners (Intelligence for emission, the LSP for the consumer contract) add
     a Semgrep rule kind, no current pack rule can run through
     `evaluate_source`.
   - **Consequence for D22, INT-EMIT and LSP-EMIT, stated not hidden.** An
     INT-EMIT candidate is executable, and may be packed, only if it is a
     Semgrep rule that passes the validation above and runs in the pack
     execution. A candidate of any other kind is emitted `not_executable` and
     never packed (D22). The SDK does not grow a second engine to run
     `ast_grep` or the other kinds (see the alternatives below). LSP-EMIT
     still gets packaged-profile findings without any pack.

3. **Execution reuses the existing provider and sequence, not a copy.** The
   function makes a private temporary tree under the system temporary
   directory, with mode `0700`. It writes `content` there at `path` and
   nothing else. It runs `SemgrepProvider` through the same
   `execute_and_normalize` sequence the batch pipeline uses, with
   `targets=(path,)`, the selected profile's configuration arguments, and the
   given timeout and output bounds. It deletes the tree in a `finally` block.
   The user's checkout is never read or written. There is no second scanner,
   no change to the provider SPI, and no network flag (the SPI removed one as
   inert, DWA-008).

4. **Result: `SourceEvaluation`, a frozen record built from
   `l9.finding-bundle/v1` parts:**

   | Field | Meaning |
   |---|---|
   | `protocol`, `schema_version` | `l9.source-evaluation`, `1.0.0` |
   | `path` | the normalised `path` argument |
   | `content_sha256` | SHA-256 of the UTF-8 `content`; the caller binds the result to its document version with it |
   | `snapshot_id` | content-derived: `sha256:` of `path`, NUL, `content`. It is never a git revision |
   | `ruleset`, `provider_version` | the profile used and the detected Semgrep version |
   | `evidence` | `tuple[EvidenceRecord, ...]`: the provider's canonical evidence records (`ProviderNormalizationResult.evidence`), unchanged, kept separate from findings as the finding-bundle protocol requires |
   | `findings` | `tuple[Finding, ...]`: unchanged `l9.finding-bundle/v1` records, with locations relative to `path`. Construction refuses a result in which any finding's `evidence_ids` does not resolve to a record in `evidence`, so no reference dangles |
   | `coverage` | the provider's `Coverage` record |
   | `failures` | `tuple[ProviderFailure, ...]` |
   | `limitations` | `tuple[str, ...]`; each names its subject |
   | `complete` | `True` only when there are no failures and `coverage` is complete for `path` |

   `complete=False` with no findings never means "clean". This is the same
   rule as ADR 0020 decision 2 and the LSP's own fail-closed adapter. A
   missing `semgrep` executable, an unsupported version, a timeout, an output
   overflow or a parse error each give `complete=False`, with the
   `ProviderFailure` that the batch path would have recorded. The result holds
   no source content (ADR 0025, `.l9/release-policy.yaml`).

5. **Stateless and synchronous.** The SDK keeps no workspace, document
   overlay, version or dependency state, and holds no event loop. The LSP's
   `AnalysisSession` implementation, an adapter in `l9-ci-debt-lsp`, owns
   overlays, versions and cancellation. It runs `evaluate_source` in a worker
   thread, checks `content_sha256` and the document version before it
   publishes, and drops a stale or cancelled result. `dependencies` is `()`,
   because one file is evaluated alone. That is a declared limitation of this
   version, not a hidden gap.

6. **How the result meets the LSP protocol.** The LSP adapter needs only
   public imports: `from l9_ci.evaluation import evaluate_source` and the
   public `l9_ci.contracts` types. Its `evaluate_document` returns
   `SDKAnalysisResult(findings=<projected>, limitations=evaluation.limitations,
   complete=evaluation.complete, dependencies=())`. The LSP diagnostics builder
   checks each finding against `l9.sdk-finding/v1`. The projection builds that
   contract's embedded `evidence` entries from the `EvidenceRecord`s the
   finding references in `evaluation.evidence`. That contract differs from
   `l9.finding-bundle/v1` in more than field names:
   - lines are 0-based, not 1-based;
   - it has `document_identity` and `uri`;
   - it has its own severity vocabulary;
   - its `evidence` is embedded, where the bundle's is referenced.

   So the projection is an explicit step. **Proposed placement:** the LSP owns
   it, because the LSP owns the target contract, its severity vocabulary and
   its document identity. This follows the rule that a projection lives with
   the owner of the target shape, which is why `project_sarif_log` and
   `project_agent_review_payload` live in the SDK. The owners may decide the
   other way instead (see the alternatives below).

7. **Compatibility.** The change only adds a package, so it is a minor version
   (2.0.0 → 2.1.0). No existing export, CLI command, artifact protocol or
   provider changes, and existing consumers keep working unchanged. A
   consumer finds the capability by importing `l9_ci.evaluation` and checking
   `SOURCE_EVALUATION_PROTOCOL` and `SOURCE_EVALUATION_SCHEMA_VERSION`. When
   the module or a compatible version is missing, the consumer keeps its
   fail-closed adapter and reports itself unavailable. It never falls back to
   private modules. A breaking change to `SourceEvaluation` needs a new major
   `schema_version` (ADR 0004).

## Alternatives considered and rejected

- **Packaged profiles only, with pack rules scoped out.** This would leave
  `PackContext` unmapped. Every INT-EMIT candidate would then be
  `not_executable` under D22, and the LSP could never run its pack. Rejected
  in favour of decision 2a, which reuses the accepted ADR 0021 add-only model.
- **Pack rules merged into `ruleset` or the profile.** Rejected: a pack could
  then narrow or override the packaged baseline, and pack findings would lose
  their provenance.
- **The SDK executes `ast_grep`, `sdk_architecture_contract` or
  `generated_invariant` rules.** Rejected: that adds a second engine beside
  the one provider. A new kind of rule goes through the provider SPI's own
  compatibility decision (ADR 0005, ADR 0020 decision 6), not through this
  ADR.

- **The SDK implements the LSP's whole `AnalysisSession` (async, stateful,
  overlays).** This would make the SDK own editor session state, an event loop
  and LSP versioning. That is a second product inside a batch library. It is
  rejected unless the owner prefers that boundary, which is this order's stop
  condition: record the preference and re-plan phase B.
- **The LSP imports `l9_ci.pipeline` or provider internals.** Rejected: it
  breaks `.l9/public-api.yaml` and couples the LSP to unversioned code.
- **The LSP runs Semgrep itself.** Rejected: it creates a second scanner
  adapter, and identity, severity and failure semantics drift (known-bad
  witness).
- **Accept arbitrary rule configuration or a registry name.** Rejected: it lets
  the editor run unreviewed rules and weaken the packaged baseline (ADR 0009).
- **Write the edit into the user's checkout, or scan the checkout.** Rejected:
  it mutates user state, and it evaluates the saved file instead of the exact
  version being edited.
- **Return a whole `FindingBundle`.** Rejected for this use: a bundle carries
  repository snapshot, policy and gate semantics that one in-memory edit does
  not have. The result keeps the bundle's record types instead.
- **The SDK owns the `l9.sdk-finding/v1` projection.** This is a possible
  amendment, not a rejection. The SDK would then be the contract's producer,
  and both owners would have to agree on who owns `l9.sdk-finding/v1`.

## Consequences and follow-through

- It unlocks the INT-EMIT and LSP-EMIT orders and a real LSP binding. INT-EMIT
  emits a candidate as executable only if it runs through this public
  evaluator (campaign D22).
- **Implementation order (after acceptance):**
  - `l9_ci/evaluation/`, built on `execute_and_normalize` and
    `SemgrepProvider`;
  - the `.l9/public-api.yaml` row and exact-export tests;
  - the minor bump of the SDK package version;
  - the tests named under Acceptance conditions.
- The LSP adapter and its projection are a separate order in `l9-ci-debt-lsp`,
  limited to public imports.
- **Limitations of version 1.0.0:**
  - one file at a time;
  - no cross-file taint;
  - Semgrep only;
  - `l9-standard` needs registry access to fetch the community ruleset, so
    `l9-baseline` is the profile that works offline.

## Acceptance conditions

These are witnesses for the implementation order. Each is `NOT_RUN` until
another agent repeats it (campaign D23).

- **B01:** `evaluate_source` runs on an exact in-memory edit, a known-bad
  snippet for a packaged L9 rule. It reports that rule's canonical ID at the
  edited line, with `complete=True`, and every `evidence_ids` entry of that
  finding resolves in `evaluation.evidence`. A known-good edit gives no findings and
  `complete=True`. The test uses a real Semgrep and no mock of the result. No
  private API is imported and no scanner code is copied. Missing Semgrep gives
  `complete=False` with a `not_installed` failure.
- **B02:** `l9_ci.evaluation.__all__` equals its `.l9/public-api.yaml` entry.
  Each existing public package's exports are unchanged. An existing consumer
  test suite passes unchanged. A consumer probe for an unsupported or missing
  version fails closed.
- **Known-good (boundary):** an adapter that uses only public imports
  satisfies `isinstance(adapter, AnalysisSession)` and returns an
  `SDKAnalysisResult` whose projected findings validate against
  `sdk-finding-consumer.schema.json`. Its `evaluate_document` maps
  `PackContext` and the installed pack's Semgrep rule files onto
  `PackRuleset`, and a pack rule's known-bad edit is reported with that pack's
  `pack_id` and `pack_version`.
- **Pack add-only:** a pack that redefines a packaged rule ID, or uses a
  Semgrep-wide option, a registry name or a remote include, is refused before
  anything runs. A digest mismatch is refused the same way. A failing pack
  execution leaves the profile's findings in place with `complete=False`.
- **Known-bad (boundary):** in review, a design that needs an LSP import from
  outside `l9_ci`'s public packages, or a second scanner, is rejected.
- `evaluate_source` never writes outside its private temporary tree, and the
  tree is gone after the function returns or raises.

## Amendment 1 (2026-12-22): the result names the packaged rules that ran

**Decision 4a.** `SourceEvaluation` gains `evaluated_rules`, a tuple of
`EvaluatedRule(canonical_rule_id, provider_rule_id)`, and
`SOURCE_EVALUATION_SCHEMA_VERSION` becomes `1.1.0`. The field has a default
(`()`), so the change is additive (decision 7): a `1.0.0` consumer that probes
the major keeps working and ignores it.

**Why.** A clean result could not be told apart from a rule that never ran.
A consumer holding a reference to a packaged rule (the LSP, for a defense
pack's `semgrep_reference` candidates) therefore had to treat every referenced
rule without a finding as unconfirmed, and reported clean code as incompletely
analysed (issue #213). Only the SDK knows which rules it handed to Semgrep.

**What is listed.** A packaged profile rule is listed when all of these hold:

- the profile run is complete: no failure, complete coverage, no Semgrep
  error. Otherwise the tuple is empty;
- Semgrep's report lists the document under `paths.scanned` and does not
  record it as skipped for every rule;
- the rule applies to every document of the language: it names the language
  and has no `paths` filter;
- its canonical id resolves the way a finding's does (trusted
  `metadata.l9.canonical_rule_id`, then the packaged identity map);
- the report does not name the rule under `skipped_rules`, in an error, or as
  skipped for the document. A rule set aside as `irrelevant_rule` stays
  listed: Semgrep proved the document cannot match it.

**What is not listed.** Community registry rules (`l9-standard`), because the
SDK does not hold their definitions, and the rules of a `PackRuleset`, which
the caller supplied and can already enumerate. An absent rule means "not
confirmed", never "clean".

**Witnesses.** `tests/evaluation/test_evaluate_source.py`: a clean edit names
the packaged rules that ran; a finding's identity is among them; a pack rule
and a rule packaged for another language are not listed; a failed run lists
nothing; a skipped, errored or path-narrowed rule is not listed.

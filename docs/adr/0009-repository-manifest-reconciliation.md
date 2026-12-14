# ADR 0009: Repository Manifest Reconciliation

## Status

Accepted

## Context

Repositories need a deterministic, human-readable inventory (`MANIFEST.md`)
that stays aligned with Git tracked truth. Manual maintenance drifts.
Analysis artifact manifests (Core `build-artifact-manifest`) are a different
concern and must not be conflated with repository file inventory.

Snapshot identity (ADR 0007) already depends on normalized repository file
inventory; a first-class CLI to render and reconcile that inventory makes the
contract operable for CI auto-fix bots.

## Decision

`l9-ci-sdk` owns:

- deterministic `MANIFEST.md` generation;
- self-exclusion of the manifest path from its own inventory;
- atomic, idempotent writes;
- CLI surfaces `manifest generate` (reconcile, exit success) and
  `manifest check` (reconcile, exit gate-failure on drift).

This repository dogfoods an auto-fix GitHub Actions workflow that commits
corrections to same-repo PR heads and uploads a patch artifact for fork PRs.

`l9-ci-core` reusable-workflow packaging is deferred. Downstream consumers
adopt by copying the workflow and invoking a provisioned SDK executable.

## Consequences

- Drift is repaired on PRs rather than blocking merge by default.
- Fork PRs never receive a write-token auto-commit (security).
- Consumer adoption does not require Core code changes.
- Repository inventory remains distinct from analysis artifact manifests.

## Amendment 1 (2026-12-14): the repository's declared generator decides

Status: Accepted. Operator ruling "REPO", carried by CTO directive CICV-M47 (WP4b).

### Context

The repository-metadata check compared every committed manifest with the SDK's
own rendering. A repository with its own manifest format failed, either as
"drift" or by being forced to convert to the SDK format. One case: Assurance's
hand-authored `# Manifest` with a YAML identity block (CICV lane B census).
That judges the SDK's format, not whether the repository's manifest is
current.

### Decision

  `.l9/repository-manifest.json` (`l9.repository-manifest-generator/v1`,
  published as `l9_ci/schemas/v1/repository-manifest-generator.schema.json`):
  `.l9/repository-manifest.json` (`l9.repository-manifest-generator/v1`):

  ```json
  {"schema": "l9.repository-manifest-generator/v1",
   "manifest": "MANIFEST.md",
   "generator": {"kind": "l9-ci-sdk", "tracked_only": true}}
  ```

  or

  ```json
  {"schema": "l9.repository-manifest-generator/v1",
   "manifest": "MANIFEST.md",
   "generator": {"kind": "command", "argv": ["make", "manifest"], "timeout_seconds": 300}}
  ```

  Unknown fields, an escaping path, a non-list `argv` or an unknown `kind` are
  rejected.
- `l9-ci manifest verify` (`l9_ci.repository.manifest.verify_repository_manifest`)
  runs exactly that generator and passes only if the result reproduces the
  committed manifest **byte for byte**.
  - `l9-ci-sdk` renders in memory, honouring the exclusions declared in the
    manifest header, as `manifest generate` does.
  - `command` runs the repository's own argv, without a shell. It runs in a
    scratch copy with the committed manifest removed, so the check never
    mutates the tree it judges, and an empty run cannot pass on stale bytes.
- The check fails closed and is never a pass when:
  - the manifest is stale or absent: reproduced `false`, exit 1;
  - there is no declaration, or the declaration is invalid;
  - the generator exits non-zero, cannot start, times out, or writes no
    manifest.

  The last two cases raise `ManifestVerificationError` and exit 2.
- No consumer is converted to the SDK format. A repository keeps its own
  format and declares its own generator.
- `manifest generate` and `manifest check` are unchanged. `check` still writes
  the reconciled SDK manifest, and its existing callers rely on that.

### Consequences

- The SDK format is no longer the yardstick for repository metadata. Whether
  the manifest is current is judged by its own producer.
- Every repository must add a declaration before it can pass. A repository
  that uses the SDK generator adds a one-line `l9-ci-sdk` declaration and
  changes no format.
- The declared command is repository code, and it runs wherever the check
  runs. Core already executes repository code in the same job
  (`make validate`/`test`), so this adds no new trust.
- Switching the hosted `l9.repository-metadata` observation
  (`project_repository_metadata_observation`) to `verify` is a separate,
  routed step (CICV-M47 scope question). Until it lands, the hosted check
  still uses the SDK rendering.

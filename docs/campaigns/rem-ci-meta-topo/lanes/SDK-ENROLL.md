# SDK-ENROLL — enroll l9-ci-sdk in Core's centralized release engine

Campaign: rem-ci-meta-topo (activation step)
Lane: SDK-ENROLL (Quantum-L9/l9-ci-sdk)
Brief-SHA256: 9907c5b7daedb6db255c35170394a9d9f0956e8ad90b6b0feccda02048d59b4a

## Objective

Enroll `l9-ci-sdk` in Core's existing release engine, then show a real
publication through it. Consumers (`l9-ci-debt-intelligence`,
`l9-ci-debt-lsp`) can then bind the SDK by a ref that resolves to a tag, and
Core's binding engine (`tools/l9_bindings`, class `library`) can converge them.

## What the engine requires (evidence)

The source is `Quantum-L9/l9-ci-core`. Docs and code were read at `840f94d`.
The front door's pinned engine is `e878e94` (Cursor-Governance
`ops/config/release-core.json`).

| Requirement | Source | Status before this lane |
|---|---|---|
| A `.l9/release.json` declaration (`l9.release/v1`) that is closed and has every field. `python-uv` must name `pyproject.toml` as its version authority. | `docs/RELEASING.md` §1, `tools/l9_release/config.py` `parse_config` | absent |
| A dated `## X.Y.Z - YYYY-MM-DD` section in the declared changelog, whenever work is pending | `docs/RELEASING.md` §2, `tools/l9_release/identity.py` `changelog_section`, `plan.py:223` | no `CHANGELOG.md` |
| A static, strict SemVer `[project].version`, strictly greater than every existing `vX.Y.Z` tag | `docs/RELEASING.md` §1–2 | `2.1.0`; tags are `v0.1.0` and `v1.0.0`, so the requirement holds |
| `lifecycle: current` membership in the L9 repository registry | `docs/RELEASING.md` §4 "Candidates" | `l9-ci-sdk` is `lifecycle: current` (`Quantum-L9/.github` `semantics/repository_registry.yaml`) |
| make-v1 `setup validate check test` pass in a clean clone; uv taken from Core's lock | `docs/RELEASING.md` §4 "make-v1 phases", "Toolchain" | proven by the DRY_RUN below |
| Two clean builds are byte-identical | `docs/RELEASING.md` §2 "build" | proven by the DRY_RUN below |

The engine requires nothing else, so the lane changes only these files:

- `.l9/release.json`: `python-uv`, `pyproject.toml`, `CHANGELOG.md`,
  `major_tag: false`. The exact tag `vX.Y.Z` is the ref consumers bind, and
  no mutable `vX` alias is opted into.
- `CHANGELOG.md`: a dated `## 2.1.0` section, condensed from the qualified
  notes (`docs/campaigns/ci-constellation-v4/SDK-REL-2/RELEASE_NOTES_v2.1.0.md`)
  plus the changes merged after the RC. It also has a `## 1.0.0` entry.
- `MANIFEST.md`: regenerated for the new tracked files.

There is no version change: `pyproject.toml` stays `2.1.0`, equal to
`l9_ci.__version__` and `.l9/integration-contract.yaml`. There is no contract
change and no Core edit.

## DRY_RUN through the centralized engine

PR-head DRY_RUN evidence is recorded in the PR description. It comes from
`l9 release` and `l9 release DRY_RUN=1` (Cursor-Governance `ops/make/release.mk`
to Core `tools.l9_release` at `e878e94`) at the PR head.

## Publication

Publication happens after merge, through the factory release schedule
(`Quantum-L9/l9-repo-template` `release-schedule.yml` → Core
`release-runner.yml`), dispatched with `l9 release DISPATCH=1`. The evidence
(tag, peeled commit, Release, assets, `SHA256SUMS`, run id) is reported to the
CTO and recorded on the PR.

## Acceptance criteria

- l9-ci-sdk is enrolled exactly as Core's release-engine documentation
  requires. Cite the doc path and the commit.
- A DRY_RUN through the centralized engine succeeds at the PR head, with its
  run id cited.
- After merge, a publication through the centralized engine produces a tag, a
  Release and its artifacts, each verified by revision.
- No existing test, assertion or coverage is removed, skipped or weakened. No
  contract or version authority is bypassed.
- Every required and non-required check on the PR head is green.

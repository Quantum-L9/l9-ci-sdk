# R-SDK-RUNTIME-PIN-RANGES — exact runtime pins block consumer dependency updates

Campaign: rem-ci-meta-topo (CI x META x TOPOLOGY continuous remediation)
Lane: R-SDK (Quantum-L9/l9-ci-sdk)
Finding: shared cause routed by CTO ANSWER R-15 (confirmed by R-INT and R-LSP)
Brief-SHA256: de96286d588609f5d9148aae6c4ab6c32c81915282ab8faafc02ef969a69f2b7

## Defect evidence

- `pyproject.toml` `[project].dependencies` pins every runtime library
  exactly: `jsonschema==4.26.0`, `referencing==0.37.0` and `pyyaml==6.0.3`.
  The pins arrived in 1c1aedf (#22), an unrelated feature commit, with no
  rationale. They contradict `constraints.txt`, which says it records exact
  versions from "the abstract ranges in pyproject.toml".
- l9-ci-debt-intelligence and l9-ci-debt-lsp depend on `l9-ci` 2.1.0 by git
  revision and declare `pyyaml>=6.0,<7` themselves. Their Dependabot uv groups
  failed (intelligence jobs 148080973338 and 147825577699; lsp likewise, per
  R-LSP).
- Reproduced with uv, resolving lsp's pinned SDK revision `3595cfa` together
  with `pyyaml==6.0.4`:
  `l9-ci==2.1.0 depends on pyyaml==6.0.3 … your requirements are unsatisfiable`.

## Root cause

An exact runtime pin in a library's metadata forces one version on every
consumer environment. A consumer's own bump of the same shared library can
then never resolve.

## Fix

- Runtime dependencies become patch-compatible ranges: `jsonschema~=4.26.0`,
  `referencing~=0.37.0` and `pyyaml~=6.0.3` (`>=X.Y.Z,<X.(Y+1)`). This is the
  smallest range that admits patch releases such as PyYAML 6.0.4 without
  admitting a new minor version.
- `uv.lock` changes only the three `requires-dist` specifiers. The resolved
  versions and lock revision are unchanged, and `uv lock --check` passes.
- `constraints.txt` and `requirements.txt` keep the exact validated versions,
  and SDK CI still installs those.

## Regression test

`tests/architecture/test_runtime_dependency_ranges.py`:

- `test_runtime_dependencies_are_not_exact_pins` fails at base `2d5671f` with
  `{'jsonschema': '==4.26.0', 'referencing': '==0.37.0', 'pyyaml': '==6.0.3'}`.
  It passes at head.
- `test_runtime_ranges_admit_the_constrained_versions` keeps the validated
  `constraints.txt` version installable under every range.

## Paths

`pyproject.toml`, `uv.lock`,
`tests/architecture/test_runtime_dependency_ranges.py`, this spec, and
`MANIFEST.md` (regenerated).

## Consumers and compatibility

| Consumer | How it consumes l9-ci | Effect |
|---|---|---|
| l9-ci-debt-intelligence | `l9-ci @ git+…@e6db9e7` (dev extra) | Unchanged until it bumps the SDK revision. Then its uv group can take PyYAML/jsonschema/referencing patch releases. |
| l9-ci-debt-lsp | `l9-ci @ git+…@3595cfa` | Same. Verified: the head SDK plus `pyyaml==6.0.4` resolves. |
| l9-ci-core | `provision-sdk` installs a Core-owned hash lock derived from the SDK's `requirements.txt` (`lock_runtime.py`). It never installs pyproject ranges. | No change: `requirements.txt` is unchanged, so Core's requirements digest is unchanged. |

No other campaign repository depends on `l9-ci`: assurance, harness,
pr-repair, observability-core, debt-resolver, meta-injector,
constellation-topology and Cursor-Governance were searched.

Can widening change consumer behaviour? Nothing changes until a consumer
relocks. After that, it may resolve a newer patch release of PyYAML,
jsonschema or referencing. Minor and major releases stay excluded.

## Acceptance criteria

1. The regression test fails at base `2d5671f` and passes at head.
2. No existing test, assertion or coverage is removed, skipped or weakened.
3. Only the paths listed above change.
4. Every required and non-required check on the PR head is green.
5. The consumers are named above, and their compatibility has been verified.

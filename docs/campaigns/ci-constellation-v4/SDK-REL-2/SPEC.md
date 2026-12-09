<!-- L9_META
l9_schema: 1
origin: l9-ci-sdk
layer: [docs, release]
tags: [L9_CI, release, qualification, v2.1.0]
owner: platform
status: active
/L9_META -->

# SDK-REL-2 — qualify the `l9-ci` 2.1.0 release candidate

Campaign CI-CONSTELLATION-OPERATIONAL-CONVERGENCE v4 (A3). Operator decision
FW-D21: qualify the current release candidate and prepare its governed release;
do not cut a mismatched `v2.0.0` tag and do not weaken Assurance's trusted range.

This lane produces evidence and a release request. It creates no tag, no GitHub
release and no PyPI upload, and it does not dispatch `publish.yml`.

## Scope

| Path | Change |
|---|---|
| `docs/campaigns/ci-constellation-v4/SDK-REL-2/SPEC.md` | this specification and its qualification evidence |
| `docs/campaigns/ci-constellation-v4/SDK-REL-2/RELEASE_NOTES_v2.1.0.md` | release notes, `v1.0.0..RC` |
| `docs/campaigns/ci-constellation-v4/SDK-REL-2/l9_ci-2.1.0.cdx.json` | CycloneDX 1.6 SBOM of the built wheel |
| `docs/PUBLISHING.md` | version facts only (`1.0.0` → `2.1.0`) |

Not touched: package code, tests, workflows, `pyproject.toml`, Assurance, and
the files of open PRs #165/#166 (FW-D10).

## Release candidate

| Item | Value |
|---|---|
| RC SHA | `342f80b547eb228b394cb70464d34ac0897ec2bc` |
| RC commit time | `2026-12-07T15:18:19+00:00` (`SOURCE_DATE_EPOCH=1796656699`) |
| RC pinning | pinned at `342f80b` by master CTO decision (2026-12-09); it was also the live `main` head at qualification (`git rev-parse origin/main` → `342f80b547eb228b394cb70464d34ac0897ec2bc`) |
| SDK-154 (`6156ce9cbe70d92eba8a540599f964593925e387`) ancestor of RC | yes — `git merge-base --is-ancestor 6156ce9c 342f80b` exit 0 |
| `v1.0.0` (`f546f122d33601ea5a4b2592e3482c5c39eddd82`) ancestor of RC | yes — `git merge-base --is-ancestor f546f122 342f80b` exit 0 |

The RC is pinned at `342f80b` by master CTO decision: `v2.1.0` is tagged at this
SHA, without later changes on `main` (R6 excluded), and is not requalified if
`main` moves. The qualification and digests below are bound to `342f80b` only
(L9-COORD-001); they say nothing about any later `main` head.

## Acceptance 1 — CI on the RC

Command: `gh api repos/Quantum-L9/l9-ci-sdk/commits/342f80b547eb228b394cb70464d34ac0897ec2bc/check-runs?per_page=100`
(exit 0, `total_count` 19).

| Check run | Status | Conclusion |
|---|---|---|
| Lint, type-check, test, coverage (×2) | completed | success |
| L9 Self-CI Gate | completed | success |
| Typecheck (mypy, advisory) | completed | success |
| Secret Scan (new secrets only, advisory) | completed | success |
| Lint (Ruff, advisory) | completed | success |
| L9 Audit (advisory) | completed | success |
| Validate (YAML + Python syntax) | completed | success |
| Semgrep (L9 AST, advisory) | completed | success |
| Analyze (python) (×2) | completed | success |
| Analyze (actions) | completed | success |
| yaml-governance / Governance JSON contract | completed | success |
| yaml-governance / zizmor security audit | completed | success |
| yaml-governance / yamllint | completed | success |
| yaml-governance / actionlint | completed | success |
| biome ci | completed | success |
| Classify PR | completed | success |
| Supply Chain / SBOM (advisory) | completed | **skipped** |

18 of 19 check runs are `success`; none failed. The one non-success is
`Supply Chain / SBOM (advisory)`, `skipped` by its own condition
`if: needs.classify.outputs.sbom_relevant == 'true'`
(`.github/workflows/l9-self-ci.yml:479`): `342f80b` changed no dependency
manifest, so the job did not run. It is advisory, it is not a failure, and the
SBOM it would have produced is produced in Acceptance 4 instead, from the built
wheel. The legacy combined-status endpoint (`commits/<sha>/status`) reports
`pending` with zero statuses, which is its answer when no commit status exists;
all CI on this repository reports through check runs.

## Acceptance 2 — version consistency at the RC

| Declaration | Value at `342f80b` |
|---|---|
| `pyproject.toml:7` `version` | `2.1.0` |
| `l9_ci/__init__.py:6` `__version__` | `2.1.0` |
| `.l9/integration-contract.yaml:6` `metadata.version` | `2.1.0` |
| `.l9/architecture.yaml:5` `version` | `2.1.0` |
| `uv.lock:174-175` (`l9-ci`, editable) | `2.1.0` |
| `docs/PUBLISHING.md:25-27,34` | was `1.0.0`; **fixed to `2.1.0` in this PR** |
| built wheel / sdist metadata | `l9_ci-2.1.0` (Acceptance 3) |

Enforced by `tests/architecture/test_version_alignment.py` and
`tests/evaluation/test_evaluate_source.py:192`.

Other version declarations found, outside this lane's write paths and listed,
not changed:

| Location | Value | Nature |
|---|---|---|
| `README.md:20` | `pip install "l9-ci==1.0.0"` | stale install example |
| `CHANGE_SUMMARY.md` "SDK runtime version" | `1.0.0` | stale snapshot (see Decisions) |
| `.l9/release-policy.yaml` `metadata.version` | `2.0.0` | release-policy document version |
| `.l9/release-policy.yaml` `ObservationV2.producer_version` | `2.0.0` | producer version the v2 observation channel was defined at |
| `tests/capabilities/trees.py:21` `SDK_VERSION` | `2.0.0` | test input passed to `build_capability_inventory`, not a package declaration |
| `docs/release/*` | `1.0.0` | historical v1.0.0 release record |

None of these is read by the build or by the version-alignment tests.

## Acceptance 3 — reproducible build

Two builds, each from a clean `git archive` of the RC, plus a third build with
build isolation (the path `publish.yml` uses):

```bash
RC=342f80b547eb228b394cb70464d34ac0897ec2bc
export SOURCE_DATE_EPOCH=$(git log -1 --format=%ct "$RC")   # 1796656699
python3.12 -m venv bv && bv/bin/pip install hatchling==1.33.0 build==1.3.0 twine
for n in 1 2; do
  mkdir -p src$n out$n && git archive "$RC" | tar -x -C src$n
  (cd src$n && ../bv/bin/python -m build --no-isolation --outdir ../out$n)
done
mkdir -p src3 out3 && git archive "$RC" | tar -x -C src3
(cd src3 && ../bv/bin/python -m build --outdir ../out3)          # isolated; resolves hatchling>=1.33.0
sha256sum out*/*; bv/bin/twine check out1/*
```

All commands exited 0. `twine check`: PASSED for both files.

| Artifact | sha256 (build 1 = build 2 = build 3) |
|---|---|
| `l9_ci-2.1.0-py3-none-any.whl` | `66f2339a41c6e3677fe35d85a63c62669b471401e957255b7f797d47267d056f` |
| `l9_ci-2.1.0.tar.gz` | `723a307f5cd8b807ae15bc7bd00fbf7ae46f6bc699aa8c7c7eaaa59edcb5e3dc` |

Build environment: CPython 3.12.3, hatchling 1.33.0, build 1.3.0, packaging
26.4, pathspec 1.1.1, pluggy 1.7.0, trove-classifiers 2026.9.21.13, pip 24.0,
twine 7.0.0, git 2.43.0, GNU tar 1.35, Linux x86_64. The isolated build
resolved `hatchling>=1.33.0` to 1.33.0 at qualification time; a later hatchling
release could change the isolated digest, so the pinned no-isolation recipe
above is the reproduction of record.

The sdist digest holds for a source tree extracted from `git archive`; an sdist
built from a working checkout with untracked files is a different input.

## Acceptance 4 — SBOM

The repository's own SBOM job (`l9-self-ci.yml:474-511`) runs an unpinned
`cyclonedx-bom` over `requirements-ci.txt`, which describes the CI tool
environment, not the wheel. The SBOM here uses the same tool, pinned, over an
environment that contains only the built wheel and its resolved dependencies:

```bash
python3.12 -m venv sbomtool && sbomtool/bin/pip install cyclonedx-bom==9.0.2   # cyclonedx-python-lib 11.14.0
uv venv --python python3.12 target                                               # no pip in the target env
VIRTUAL_ENV=$PWD/target uv pip install out1/l9_ci-2.1.0-py3-none-any.whl
sbomtool/bin/cyclonedx-py environment --pyproject src1/pyproject.toml \
  --sv 1.6 --of JSON --output-reproducible -o sbom.cdx.json target/bin/python
```

Exit 0; two runs produced byte-identical output.

| Item | Value |
|---|---|
| Committed file | `docs/campaigns/ci-constellation-v4/SDK-REL-2/l9_ci-2.1.0.cdx.json` |
| sha256 of committed file | `5a0cfa8c053398fa428716cdb541a03fdba2f6ecf8401abf012bda2882231710` |
| sha256 of raw generator output | `76deda59060985cdb3a55bf2e95b7f27a9d34f41fbbb520004a50557749238f6` |
| Format | CycloneDX 1.6 JSON, `cdx:reproducible=true` |
| Root component | `l9-ci` `2.1.0` |
| Components | PyYAML 6.0.3, attrs 26.1.0, jsonschema 4.26.0, jsonschema-specifications 2025.9.1, referencing 0.37.0, rpds-py 2026.9.1, typing_extensions 4.16.0 |

The committed file is the raw output reformatted by the repository's JSON
formatter (`biome format`, Biome 2.5.8, required by the `biome ci` check); the
parsed JSON of the two is identical (`json.load(raw) == json.load(committed)`
→ `True`). The release request uses the committed file's digest.

The three direct runtime dependencies are exact pins of the SDK; the four
transitive ones are not pinned by the SDK and record what resolved on
2026-12-09.

## Acceptance 5 — release notes

[`RELEASE_NOTES_v2.1.0.md`](RELEASE_NOTES_v2.1.0.md) covers every first-parent
change `v1.0.0..342f80b` (110 rows, from
`git log --first-parent f546f122..342f80b`), calls out four breaking changes
explicitly, and records known limitations. `2.0.0` was never released, so the
notes cover the 2.0.0 major and the 2.1.0 minor together.

## Acceptance 6 — Assurance compatibility (read-only, no Assurance change)

Read at `Quantum-L9/l9-assurance@42fd8d578601b1517d6449ad565f3ba4a336f321`:

- Trusted range: `src/l9_assurance/protocol/release-zero/registry/producers.yaml:8-9`
  — `"candidate_version_range": ">=2.0.0 <3.0.0"`,
  `"allowed_versions": ">=2.0.0 <3.0.0"` for producer `l9-ci-sdk`,
  `authorization_status: trusted` (line 7). The same range appears in the fixture
  `src/l9_assurance/protocol/release-zero/fixtures/compatibility/producer-registry.trusted.json:8-9`.
- Evaluator: `src/l9_assurance/evidence/admission.py:246-247` calls
  `satisfies_range(observation["producer"]["version"], producer["allowed_versions"])`,
  defined at `src/l9_assurance/evidence/semver.py:43-63`: whitespace-separated
  clauses, all must hold.

Results:

| Evaluation | Result |
|---|---|
| Assurance `satisfies_range("2.1.0", ">=2.0.0 <3.0.0")` | `True` (also `2.0.0` True, `1.0.0` False, `3.0.0` False) |
| `packaging.specifiers.SpecifierSet(">=2.0.0,<3.0.0").contains("2.1.0")` (packaging 26.4) | `True` |
| `packaging.specifiers.SpecifierSet(">=2.0.0 <3.0.0")` (literal registry string) | raises `InvalidSpecifier` |

The registry string is Assurance's own space-separated semver range, not PEP 440
syntax, so `packaging` cannot parse it verbatim; its PEP 440 equivalent
(comma-separated) contains `2.1.0`, and Assurance's own evaluator admits
`2.1.0`. 2.1.0 is inside the trusted range; no Assurance change is needed or
made.

What `registry/producers.yaml` would need to bind this exact build (for the
Assurance owner to decide; text only, not an edit): the producer entry today
binds a version range and no artifact digest. Binding the release would add, for
version `2.1.0`, the source revision `342f80b547eb228b394cb70464d34ac0897ec2bc`,
the wheel sha256 `66f2339a41c6e3677fe35d85a63c62669b471401e957255b7f797d47267d056f`,
the sdist sha256 `723a307f5cd8b807ae15bc7bd00fbf7ae46f6bc699aa8c7c7eaaa59edcb5e3dc`
and the SBOM sha256 `5a0cfa8c053398fa428716cdb541a03fdba2f6ecf8401abf012bda2882231710`.
The field names are Assurance's to define; its current schema has none for
digests, so that is a schema change in Assurance, not a value change.

## Decisions

- **RC pinned at `342f80b` by master CTO decision**, not tracking `main`; R6
  is out of this release.
- **Builds use `--no-isolation` with pinned hatchling 1.33.0** so the recipe is
  reproducible beyond the day it ran; the isolated build was run as well and
  matched.
- **SBOM over a wheel-only environment** rather than `requirements-ci.txt`,
  because the acceptance asks for an SBOM of the built wheel. `cyclonedx-bom`
  pinned to 9.0.2, the latest release on qualification day.
- **SBOM committed Biome-formatted**, with both digests recorded, because
  `biome ci` is a check on this PR and rejects the generator's layout.
- **`CHANGE_SUMMARY.md` not edited.** It is a single "current main snapshot"
  document, not a per-release changelog; the per-release convention in this
  repository is `docs/release/v1.0.0-notes.md`. The notes therefore live in this
  lane's directory. Copying them to `docs/release/v2.1.0-notes.md` and
  refreshing `README.md:20` and `CHANGE_SUMMARY.md` are outside this lane's write
  paths.

## Governed release request

For the operator. Agents do not run these steps.

| Field | Value |
|---|---|
| Tag | `v2.1.0` (annotated) |
| Qualified SHA | `342f80b547eb228b394cb70464d34ac0897ec2bc` |
| Wheel `l9_ci-2.1.0-py3-none-any.whl` sha256 | `66f2339a41c6e3677fe35d85a63c62669b471401e957255b7f797d47267d056f` |
| sdist `l9_ci-2.1.0.tar.gz` sha256 | `723a307f5cd8b807ae15bc7bd00fbf7ae46f6bc699aa8c7c7eaaa59edcb5e3dc` |
| SBOM `l9_ci-2.1.0.cdx.json` sha256 | `5a0cfa8c053398fa428716cdb541a03fdba2f6ecf8401abf012bda2882231710` |
| Release notes | `docs/campaigns/ci-constellation-v4/SDK-REL-2/RELEASE_NOTES_v2.1.0.md` |

Operator command (tag the qualified SHA, not whatever `main` is at the time):

```bash
git fetch origin 342f80b547eb228b394cb70464d34ac0897ec2bc
git tag -a v2.1.0 -m "l9-ci 2.1.0" 342f80b547eb228b394cb70464d34ac0897ec2bc
git push origin v2.1.0
```

The tag push triggers `.github/workflows/publish.yml`, which verifies the tag
against `pyproject.toml` (`2.1.0`), builds, runs `twine check` and uploads to
PyPI from the `pypi` environment. Before or after upload, compare the workflow's
`l9-ci-dist` artifact digests to the table above; `publish.yml` builds with
isolation on the runner's Python 3.12, which matched these digests on
2026-12-09 but is not pinned.

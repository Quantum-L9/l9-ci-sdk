# CIA-SDK-RELEASE-2.1.1: spec

Campaign `ci-autonomy-12-11`, lane `CIA-SDK-RELEASE-2.1.1`. The scheduled release after #185 (run 48910942426) cut nothing: "v2.1.0 already exists at 2b5e8bd8…; this push is not a new release", because `.l9/release.json` makes `pyproject.toml` the version authority and it still said 2.1.0.

## SPEC

- pyproject.toml: version 2.1.0 → 2.1.1 (a patch: the AST-ROUTING-004 precision fix is a behaviour narrowing with no API change).
- uv.lock regenerated in the same change: `uv lock`, the project's own version entry only.
- CHANGELOG.md gets a 2.1.1 entry naming the gateclient-bypass-execute precision fix (#185): client calls to /execute only, route declarations no longer flagged.
- Any test, manifest or MANIFEST.md that pins the package version is updated so the gate is green. Change nothing else.

## Notes

- Package-version pins moved together (`tests/architecture/test_version_alignment.py` enforces them equal): `pyproject.toml`, `l9_ci/__init__.py` `__version__`, `.l9/integration-contract.yaml` and `.l9/architecture.yaml` `metadata.version`, the `uv.lock` editable root, and the two tests that assert the literal (`test_version_alignment.py`, `test_evaluate_source.py`).
- Left unchanged, because they are not the package version: SARIF `2.1.0` (format version), `tests/rulesets/test_rulepack_composition.py` (arbitrary `SDK_version` inputs), `tests/architecture/test_publish_workflow.py` `VERSION` (the label of synthetic wheels that test builds, not read from `pyproject.toml`), and historical docs.
- `uv lock` with the container's uv 0.11.32 also rewrote the lock format `revision = 5` to `3`; relocked with uv 0.13.14, the diff is the `l9-ci` version entry only.
- CHANGELOG states the fact precisely: the AST-ROUTING-004 rule behaviour already shipped in 2.1.0 (#107 and later); #185 added regression fixtures only. 2.1.1 therefore releases those fixtures and carries no rule-text change.

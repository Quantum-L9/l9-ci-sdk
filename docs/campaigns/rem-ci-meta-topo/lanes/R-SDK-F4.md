# R-SDK-F4 — Dependabot uv updates fail on non-normalized dependency names

Campaign: rem-ci-meta-topo (CI x META x TOPOLOGY continuous remediation)
Lane: R-SDK (Quantum-L9/l9-ci-sdk)
Brief-SHA256: de96286d588609f5d9148aae6c4ab6c32c81915282ab8faafc02ef969a69f2b7

## Defect evidence

- The weekly managed Dependabot `uv in /.` update has failed on main since
  2026-08-25: runs 32792727525, 33454995820, 34172740954, 34912448657,
  36502147459, 37392822520, 43985856688, 44819231578, 45088854281,
  46328964524 and 47722513487 (2026-12-07, job 146313202645).
- Run 47722513487's log records exactly two errors, both
  `dependency_file_content_not_changed {message: "Content did not change!"}`:
  one for `pyyaml` and one for `types-pyyaml`. Newer versions exist on PyPI
  (PyYAML 6.0.4, types-PyYAML 6.0.12.20261206). These are the only two
  dependencies that `pyproject.toml` spells with capital letters
  (`"PyYAML==6.0.3"` on line 15 and `"types-PyYAML==6.0.12.20260724"` on
  line 22).

## Root cause

dependabot-core's uv file updater
(`uv/lib/dependabot/uv/file_updater/lock_file_updater.rb`, `replace_dep` and
`escape_package_name`) builds the regular expression
`(["']<name>)([^"']+)(["'])` from the dependency's PEP 503-normalized name
(`pyyaml`). The expression treats `-`, `_` and `.` as interchangeable, but it
is case-sensitive, so it never matches the capitalized declaration. The
pyproject therefore never changes, and the updater aborts the run.

The upstream owner of the declaration is this repository's `pyproject.toml`.
`.github/dependabot.yml` is rendered and managed by Quantum-L9/.github, and it
is correct.

## Fix

- `pyproject.toml`: declare `pyyaml==6.0.3` and `types-pyyaml==6.0.12.20260724`
  under their normalized names. The versions are unchanged.
- The `uv.lock` bytes do not change: uv already records the normalized names,
  and `uv lock --check` passes.

## Regression test

`tests/architecture/test_dependency_name_normalization.py`:

- `test_dependency_names_are_pep503_normalized` fails at base `2e996d4` with
  the following assertion:

  ```
  ["'PyYAML==6.0.3' -> 'pyyaml'", "'types-PyYAML==6.0.12.20260724' -> 'types-pyyaml'"]
  ```

  It passes at the PR head.
- `test_pyproject_declares_requirements` guards against a vacuous pass.

## Paths

`pyproject.toml`, `tests/architecture/test_dependency_name_normalization.py`,
this spec, and `MANIFEST.md` (regenerated).

## Downstream compatibility

- Installers compare names after normalization (PEP 503), so consumers that
  pin or install `l9-ci` resolve identically.
- The built wheel's `Requires-Dist` changes letter case only. This is verified
  by `tests/rulesets/test_packaging.py`, which builds and installs the wheel
  and passes locally.
- `requirements.txt`, `constraints.txt` and `requirements-ci.txt` are not part
  of the uv ecosystem update, and they are left unchanged.

## Acceptance criteria

1. The regression test fails at base `2e996d4` and passes at the head.
2. No existing test, assertion or coverage is removed, skipped or weakened.
3. Only the paths listed above change.
4. Every required and non-required check on the PR head is green.
5. The next scheduled Dependabot uv run no longer reports
   `dependency_file_content_not_changed` for pyyaml or types-pyyaml. This is
   observable after merge.

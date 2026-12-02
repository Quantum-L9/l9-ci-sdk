"""The one definition of "this test needs the real Semgrep executable".

Every test that runs the ``semgrep`` binary is decorated with
:func:`requires_semgrep`, which does two things:

* marks it ``semgrep``, so the ``semgrep rule fixtures`` step of
  .github/workflows/ci.yml selects every such test with ``-m semgrep`` (no
  hand-maintained file list; docs/ci/SDK-PR-COVERAGE.md);
* skips it when no ``semgrep`` is on PATH, unless ``L9_REQUIRE_SEMGREP=1``,
  where a missing executable is a broken step, not a reason to skip, so the
  test runs and fails.

The pull-request pytest step (``make repo-test-fast``) has no Semgrep binary,
so these tests skip there and run in the Semgrep step instead. The guard
tests/repository/test_pr_test_coverage.py fails on any test that checks for
the executable some other way.
"""

from __future__ import annotations

import os
import shutil
from typing import TypeVar

import pytest

SEMGREP: str | None = shutil.which("semgrep")
_REQUIRED = os.environ.get("L9_REQUIRE_SEMGREP") == "1"

_T = TypeVar("_T")


def requires_semgrep(obj: _T) -> _T:
    """Mark ``obj`` as needing Semgrep and skip it where Semgrep is absent."""
    skip = pytest.mark.skipif(
        SEMGREP is None and not _REQUIRED,
        reason="semgrep executable not available on PATH",
    )
    marked: _T = pytest.mark.semgrep(skip(obj))
    return marked

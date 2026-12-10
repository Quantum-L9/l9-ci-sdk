"""The one definition of "this test needs the real gitleaks executable".

Modelled on :mod:`tests.semgrep_requirement`. Every test that runs the
``gitleaks`` binary is decorated with :func:`requires_gitleaks`, which:

* marks it ``gitleaks``, so a step that installs gitleaks can select every such
  test with ``-m gitleaks``;
* skips it when no ``gitleaks`` is on PATH, unless ``L9_REQUIRE_GITLEAKS=1``,
  where a missing executable is a broken step, not a reason to skip, so the
  test runs and fails.
"""

from __future__ import annotations

import os
import shutil
from typing import TypeVar, cast

import pytest

GITLEAKS: str | None = shutil.which("gitleaks")
_REQUIRED = os.environ.get("L9_REQUIRE_GITLEAKS") == "1"

_T = TypeVar("_T")


def requires_gitleaks(obj: _T) -> _T:
    """Mark ``obj`` as needing gitleaks and skip it where gitleaks is absent."""
    skip = pytest.mark.skipif(
        GITLEAKS is None and not _REQUIRED,
        reason="gitleaks executable not available on PATH",
    )
    return cast(_T, pytest.mark.gitleaks(skip(obj)))

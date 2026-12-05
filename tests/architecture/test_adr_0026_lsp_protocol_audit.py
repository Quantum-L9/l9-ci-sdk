"""Auditor finding for lane SDK-EVAL-API (CI-CONSTELLATION v4), PR #159.

Committed by the independent auditor. The builder must not edit, move or
delete this file; amend docs/adr/0026-public-source-evaluator.md instead.

The lane's known-good witness: the ADR's interface satisfies the LSP
``AnalysisSession`` protocol as read from
``Quantum-L9/l9-ci-debt-lsp:src/l9_debt_lsp/analysis/sdk_protocol.py`` at the
campaign pin ``2f912a7dee0cdeba27f2d5479c310eedcc05fecb`` (unchanged at LSP main
``f47348283898167f05c62ff059921b552c72c7d3``). Its ``evaluate_document`` takes
``pack: PackContext`` (``pack_id``, ``pack_version``, ``corpus_snapshot``,
``compiler_version``, ``taxonomy_version``, ``sdk_contract_version``): the LSP
evaluates each document against the workspace's active defense pack. ADR 0026
maps ``evaluate_document`` onto ``evaluate_source(path, content, ruleset)`` where
``ruleset`` may only name a packaged SDK profile, and never says what becomes of
the pack. A pack's rules (Intelligence-emitted candidates) then cannot run
through the evaluator, which also contradicts the ADR's own consequence that an
INT-EMIT candidate is executable only if it runs through this evaluator (D22).
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ADR = ROOT / "docs/adr/0026-public-source-evaluator.md"


def test_adr_0026_maps_the_lsp_pack_context() -> None:
    text = ADR.read_text(encoding="utf-8")
    assert "PackContext" in text, (
        "ADR 0026 must state how AnalysisSession.evaluate_document's "
        "`pack: PackContext` (the workspace's active defense pack) maps onto "
        "evaluate_source: which rules a pack supplies, how they reach the "
        "evaluator, and how that squares with decision 2's packaged-profile-only "
        "`ruleset` and the D22 consequence for INT-EMIT candidates"
    )

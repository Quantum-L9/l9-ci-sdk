"""Public stateless source evaluator (ADR 0026)."""

from __future__ import annotations

from .source import (
    SOURCE_EVALUATION_PROTOCOL,
    SOURCE_EVALUATION_SCHEMA_VERSION,
    EvaluatedRule,
    PackRuleset,
    SourceEvaluation,
    SourceEvaluationError,
    evaluate_source,
)

__all__ = [
    "EvaluatedRule",
    "PackRuleset",
    "SOURCE_EVALUATION_PROTOCOL",
    "SOURCE_EVALUATION_SCHEMA_VERSION",
    "SourceEvaluation",
    "SourceEvaluationError",
    "evaluate_source",
]

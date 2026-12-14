"""Non-mutating optimization and refactoring suggestions grounded in real static findings."""

from __future__ import annotations

from typing import List

from .models import (
    ComplexityMetric,
    ComplexityThresholds,
    FindingCategory,
    FindingSeverity,
    StaticFinding,
)


def generate_optimization_suggestions(
    findings: List[StaticFinding],
    complexity_metrics: List[ComplexityMetric],
    thresholds: ComplexityThresholds,
) -> List[StaticFinding]:
    """Derive concrete non-mutating suggestions strictly from verified static findings."""
    suggestions: List[StaticFinding] = []
    sug_counter = 1

    for finding in findings:
        if finding.category in (
            FindingCategory.UNUSED_VARIABLE,
            FindingCategory.UNUSED_PARAMETER,
        ):
            suggestions.append(
                StaticFinding(
                    finding_id=f"SUG_{sug_counter}",
                    unit_name=finding.unit_name,
                    unit_kind=finding.unit_kind,
                    category=FindingCategory.OPTIMIZATION_SUGGESTION,
                    severity=FindingSeverity.INFO,
                    title=f"Clean up unused symbol in '{finding.unit_name}'",
                    description=(
                        f"Identified: {finding.title}. "
                        f"Why it matters: {finding.rationale or 'Unread assignments add noise and extra TAC operations.'}"
                    ),
                    line=finding.line,
                    column=finding.column,
                    suggestion=finding.suggestion,
                    rationale=finding.rationale,
                )
            )
            sug_counter += 1

        elif finding.category in (FindingCategory.UNREACHABLE_CODE, FindingCategory.DEAD_CODE):
            suggestions.append(
                StaticFinding(
                    finding_id=f"SUG_{sug_counter}",
                    unit_name=finding.unit_name,
                    unit_kind=finding.unit_kind,
                    category=FindingCategory.OPTIMIZATION_SUGGESTION,
                    severity=FindingSeverity.INFO,
                    title=f"Eliminate dead/unreachable logic in '{finding.unit_name}'",
                    description=(
                        f"Identified: {finding.title}. "
                        f"Why it matters: {finding.rationale or 'Dead statements can never contribute to runtime behavior.'}"
                    ),
                    line=finding.line,
                    column=finding.column,
                    suggestion=finding.suggestion,
                    rationale=finding.rationale,
                )
            )
            sug_counter += 1

        elif finding.category == FindingCategory.UNUSED_FUNCTION:
            suggestions.append(
                StaticFinding(
                    finding_id=f"SUG_{sug_counter}",
                    unit_name=finding.unit_name,
                    unit_kind=finding.unit_kind,
                    category=FindingCategory.OPTIMIZATION_SUGGESTION,
                    severity=FindingSeverity.INFO,
                    title=f"Review unreferenced function '{finding.unit_name}'",
                    description=(
                        f"Identified: Function '{finding.unit_name}' has no static callers. "
                        "Why it matters: Unused declarations increase program footprint and maintenance overhead."
                    ),
                    line=finding.line,
                    column=finding.column,
                    suggestion=finding.suggestion,
                    rationale=finding.rationale,
                )
            )
            sug_counter += 1

    # Highlight overly complex or deeply nested control flow if above project-defined thresholds
    for metric in complexity_metrics:
        if metric.complexity > thresholds.low_max or metric.max_nesting_depth >= 3:
            suggestions.append(
                StaticFinding(
                    finding_id=f"SUG_{sug_counter}",
                    unit_name=metric.unit_name,
                    unit_kind=metric.unit_kind,
                    category=FindingCategory.OPTIMIZATION_SUGGESTION,
                    severity=FindingSeverity.INFO,
                    title=f"Simplify control flow in '{metric.unit_name}'",
                    description=(
                        f"Identified: Cyclomatic complexity {metric.complexity} ({metric.classification}) "
                        f"with max nesting depth {metric.max_nesting_depth} in '{metric.unit_name}'. "
                        "Why it matters: Deep conditional nesting and many branches make execution paths harder to reason about and test."
                    ),
                    line=metric.line,
                    column=1 if metric.line is not None else None,
                    suggestion=(
                        f"Consider extracting independent branch logic inside '{metric.unit_name}' into focused helper FUNCTIONs "
                        "or using early RETURN statements."
                    ),
                    rationale="Smaller functions lower cognitive load and reduce edge-case test combinations.",
                )
            )
            sug_counter += 1

    return suggestions

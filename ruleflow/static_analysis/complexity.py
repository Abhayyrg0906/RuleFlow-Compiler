"""Cyclomatic complexity calculation with project-defined classification thresholds."""

from __future__ import annotations

from typing import List, Optional, Tuple

from ruleflow.ast.nodes import (
    ASTNode,
    BinaryOpNode,
    FunctionCallNode,
    FunctionDeclarationNode,
    IfStatementNode,
    ProgramNode,
    RuleDeclarationNode,
    UnaryOpNode,
    WhileStatementNode,
)

from .models import (
    ComplexityMetric,
    ComplexityThresholds,
    FindingCategory,
    FindingSeverity,
    StaticFinding,
)


def _count_boolean_ops(expr: Optional[ASTNode]) -> int:
    """Count AND / OR logical decision operators inside a boolean expression."""
    if expr is None:
        return 0
    if isinstance(expr, BinaryOpNode):
        cur = 1 if expr.op in ("AND", "OR") else 0
        return cur + _count_boolean_ops(expr.left) + _count_boolean_ops(expr.right)
    if isinstance(expr, UnaryOpNode):
        return _count_boolean_ops(expr.operand)
    if isinstance(expr, FunctionCallNode):
        return sum(_count_boolean_ops(arg) for arg in expr.args)
    return 0


def _measure_block_decisions(stmts: List[ASTNode], depth: int = 0) -> Tuple[int, int, int, int, int]:
    """Return (if_cnt, elif_cnt, while_cnt, bool_op_cnt, max_depth) over statements."""
    if_cnt = 0
    elif_cnt = 0
    while_cnt = 0
    bool_cnt = 0
    max_depth = depth

    for stmt in stmts:
        if isinstance(stmt, IfStatementNode):
            if_cnt += 1
            bool_cnt += _count_boolean_ops(stmt.condition)
            next_d = depth + 1
            max_depth = max(max_depth, next_d)

            t_counts = _measure_block_decisions(stmt.then_branch, next_d)
            if_cnt += t_counts[0]
            elif_cnt += t_counts[1]
            while_cnt += t_counts[2]
            bool_cnt += t_counts[3]
            max_depth = max(max_depth, t_counts[4])

            for elif_b in stmt.elif_branches:
                elif_cnt += 1
                bool_cnt += _count_boolean_ops(elif_b.condition)
                e_counts = _measure_block_decisions(elif_b.body, next_d)
                if_cnt += e_counts[0]
                elif_cnt += e_counts[1]
                while_cnt += e_counts[2]
                bool_cnt += e_counts[3]
                max_depth = max(max_depth, e_counts[4])

            if stmt.else_branch:
                el_counts = _measure_block_decisions(stmt.else_branch, next_d)
                if_cnt += el_counts[0]
                elif_cnt += el_counts[1]
                while_cnt += el_counts[2]
                bool_cnt += el_counts[3]
                max_depth = max(max_depth, el_counts[4])

        elif isinstance(stmt, WhileStatementNode):
            while_cnt += 1
            bool_cnt += _count_boolean_ops(stmt.condition)
            next_d = depth + 1
            max_depth = max(max_depth, next_d)
            w_counts = _measure_block_decisions(stmt.body, next_d)
            if_cnt += w_counts[0]
            elif_cnt += w_counts[1]
            while_cnt += w_counts[2]
            bool_cnt += w_counts[3]
            max_depth = max(max_depth, w_counts[4])

    return if_cnt, elif_cnt, while_cnt, bool_cnt, max_depth


def compute_unit_complexity(
    unit_name: str,
    unit_kind: str,
    statements: List[ASTNode],
    line: Optional[int] = None,
    thresholds: Optional[ComplexityThresholds] = None,
    include_boolean_operators: bool = False,
) -> ComplexityMetric:
    """Compute cyclomatic complexity (1 + decision points) for a single RuleFlow unit."""
    thresh = thresholds or ComplexityThresholds()
    if_cnt, elif_cnt, while_cnt, bool_cnt, max_depth = _measure_block_decisions(statements)
    decision_points = if_cnt + elif_cnt + while_cnt + (bool_cnt if include_boolean_operators else 0)
    score = 1 + decision_points
    return ComplexityMetric(
        unit_name=unit_name,
        unit_kind=unit_kind,
        complexity=score,
        decision_points=decision_points,
        if_count=if_cnt,
        elif_count=elif_cnt,
        while_count=while_cnt,
        boolean_operator_count=bool_cnt,
        max_nesting_depth=max_depth,
        classification=thresh.classify(score),
        line=line,
    )


def analyze_complexity(
    ast: ProgramNode,
    thresholds: Optional[ComplexityThresholds] = None,
    include_boolean_operators: bool = False,
) -> Tuple[List[ComplexityMetric], List[StaticFinding]]:
    """Measure cyclomatic complexity across all rules/functions and flag elevated units."""
    thresh = thresholds or ComplexityThresholds()
    metrics: List[ComplexityMetric] = []
    findings: List[StaticFinding] = []
    top_level: List[ASTNode] = []

    for stmt in ast.statements:
        if isinstance(stmt, FunctionDeclarationNode):
            metrics.append(
                compute_unit_complexity(
                    stmt.name,
                    "FUNCTION",
                    stmt.body,
                    line=stmt.line,
                    thresholds=thresh,
                    include_boolean_operators=include_boolean_operators,
                )
            )
        elif isinstance(stmt, RuleDeclarationNode):
            metrics.append(
                compute_unit_complexity(
                    stmt.name,
                    "RULE",
                    stmt.body,
                    line=stmt.line,
                    thresholds=thresh,
                    include_boolean_operators=include_boolean_operators,
                )
            )
        else:
            top_level.append(stmt)

    if top_level:
        metrics.append(
            compute_unit_complexity(
                "__global__",
                "GLOBAL",
                top_level,
                line=top_level[0].line,
                thresholds=thresh,
                include_boolean_operators=include_boolean_operators,
            )
        )

    for idx, metric in enumerate(metrics, start=1):
        if metric.complexity > thresh.moderate_max:
            findings.append(
                StaticFinding(
                    finding_id=f"CMP_{idx}",
                    unit_name=metric.unit_name,
                    unit_kind=metric.unit_kind,
                    category=FindingCategory.COMPLEXITY,
                    severity=FindingSeverity.WARNING,
                    title=f"High cyclomatic complexity ({metric.complexity}) in '{metric.unit_name}'",
                    description=(
                        f"{metric.unit_kind} '{metric.unit_name}' has cyclomatic complexity {metric.complexity} "
                        f"({metric.decision_points} decision point(s), max nesting {metric.max_nesting_depth}), "
                        f"exceeding the project-defined Moderate threshold ({thresh.moderate_max})."
                    ),
                    line=metric.line,
                    column=1 if metric.line is not None else None,
                    suggestion=f"Decompose nested branches in '{metric.unit_name}' into smaller helper FUNCTIONs.",
                    rationale="Elevated cyclomatic complexity increases the number of independent execution paths to test and maintain.",
                )
            )
        elif metric.complexity > thresh.low_max:
            findings.append(
                StaticFinding(
                    finding_id=f"CMP_{idx}",
                    unit_name=metric.unit_name,
                    unit_kind=metric.unit_kind,
                    category=FindingCategory.COMPLEXITY,
                    severity=FindingSeverity.INFO,
                    title=f"Moderate cyclomatic complexity ({metric.complexity}) in '{metric.unit_name}'",
                    description=(
                        f"{metric.unit_kind} '{metric.unit_name}' has cyclomatic complexity {metric.complexity} "
                        f"({metric.decision_points} decision point(s)), classified as '{metric.classification}' "
                        f"under project-defined thresholds (Low <= {thresh.low_max}, Moderate <= {thresh.moderate_max})."
                    ),
                    line=metric.line,
                    column=1 if metric.line is not None else None,
                    suggestion=f"Monitor branching growth in '{metric.unit_name}' or extract reusable helper functions.",
                    rationale="Moderate complexity benefits from clear branch test cases covering every decision path.",
                )
            )

    return metrics, findings

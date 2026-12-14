"""Unreachable statement and provably dead conditional/loop branch detection."""

from __future__ import annotations

from typing import List, Optional, Tuple

from ruleflow.ast.nodes import (
    ASTNode,
    BinaryOpNode,
    FunctionDeclarationNode,
    IdentifierNode,
    IfStatementNode,
    LiteralNode,
    ProgramNode,
    ReturnStatementNode,
    RuleDeclarationNode,
    UnaryOpNode,
    WhileStatementNode,
)

from .models import FindingCategory, FindingSeverity, StaticFinding


def _eval_constant_boolean(expr: ASTNode) -> Optional[bool]:
    """Conservatively evaluate purely literal boolean expressions (never loops or variables)."""
    if isinstance(expr, LiteralNode) and expr.literal_type in ("BOOLEAN", "BOOL") and isinstance(expr.value, bool):
        return expr.value
    if isinstance(expr, IdentifierNode):
        upper = expr.name.upper()
        if upper == "TRUE":
            return True
        if upper == "FALSE":
            return False
        return None
    if isinstance(expr, UnaryOpNode) and expr.op == "NOT":
        inner = _eval_constant_boolean(expr.operand)
        return (not inner) if inner is not None else None
    if isinstance(expr, BinaryOpNode) and expr.op in ("AND", "OR"):
        lv = _eval_constant_boolean(expr.left)
        rv = _eval_constant_boolean(expr.right)
        if expr.op == "AND":
            if lv is False or rv is False:
                return False
            if lv is True and rv is True:
                return True
        if expr.op == "OR":
            if lv is True or rv is True:
                return True
            if lv is False and rv is False:
                return False
    return None


def _block_always_terminates(stmts: List[ASTNode]) -> bool:
    """Return True only when *stmts* guarantees unconditional termination via RETURN."""
    for stmt in stmts:
        if isinstance(stmt, ReturnStatementNode):
            return True
        if isinstance(stmt, IfStatementNode):
            # Terminates only when THEN, all ELSE IFs, AND a non-empty ELSE all terminate
            if not stmt.else_branch:
                continue
            if (
                _block_always_terminates(stmt.then_branch)
                and all(_block_always_terminates(b.body) for b in stmt.elif_branches)
                and _block_always_terminates(stmt.else_branch)
            ):
                return True
        # WHILE loops may execute zero times, so they do NOT guarantee termination
    return False


def _scan_statements(
    unit_name: str,
    unit_kind: str,
    stmts: List[ASTNode],
    findings: List[StaticFinding],
    counter_ref: List[int],
) -> None:
    terminated = False
    termination_line: Optional[int] = None

    for stmt in stmts:
        if terminated:
            idx = counter_ref[0]
            counter_ref[0] += 1
            stmt_kind = stmt.__class__.__name__.replace("Node", "")
            reason_suffix = (
                f" after terminating control flow at line {termination_line}"
                if termination_line is not None
                else ""
            )
            findings.append(
                StaticFinding(
                    finding_id=f"UNR_{unit_name}_{idx}",
                    unit_name=unit_name,
                    unit_kind=unit_kind,
                    category=FindingCategory.UNREACHABLE_CODE,
                    severity=FindingSeverity.WARNING,
                    title=f"Unreachable statement ({stmt_kind})",
                    description=(
                        f"Statement '{stmt_kind}' at line {stmt.line} in '{unit_name}' "
                        f"cannot execute because earlier control flow already terminated{reason_suffix}."
                    ),
                    line=stmt.line,
                    column=stmt.column,
                    suggestion=f"Remove the unreachable statement at line {stmt.line} or adjust the preceding RETURN branch.",
                    rationale="Unreachable statements never execute and often signal misplaced RETURN statements or logic bugs.",
                )
            )
            continue

        if isinstance(stmt, ReturnStatementNode):
            terminated = True
            termination_line = stmt.line
            continue

        if isinstance(stmt, IfStatementNode):
            const_cond = _eval_constant_boolean(stmt.condition)
            if const_cond is False and stmt.then_branch:
                idx = counter_ref[0]
                counter_ref[0] += 1
                findings.append(
                    StaticFinding(
                        finding_id=f"DEAD_{unit_name}_{idx}",
                        unit_name=unit_name,
                        unit_kind=unit_kind,
                        category=FindingCategory.DEAD_CODE,
                        severity=FindingSeverity.WARNING,
                        title="Provably false IF condition (dead THEN branch)",
                        description=(
                            f"IF condition at line {stmt.condition.line} in '{unit_name}' "
                            "always evaluates to FALSE, making its THEN branch dead code."
                        ),
                        line=stmt.condition.line,
                        column=stmt.condition.column,
                        suggestion="Remove the dead THEN branch or correct the constant boolean condition.",
                        rationale="A branch guarded by constant FALSE can never execute at runtime.",
                    )
                )
            elif const_cond is True and (stmt.elif_branches or stmt.else_branch):
                target_branch = stmt.elif_branches[0] if stmt.elif_branches else stmt.else_branch[0]
                idx = counter_ref[0]
                counter_ref[0] += 1
                findings.append(
                    StaticFinding(
                        finding_id=f"DEAD_{unit_name}_{idx}",
                        unit_name=unit_name,
                        unit_kind=unit_kind,
                        category=FindingCategory.DEAD_CODE,
                        severity=FindingSeverity.WARNING,
                        title="Provably true IF condition (dead ELSE/ELSE IF branch)",
                        description=(
                            f"IF condition at line {stmt.condition.line} in '{unit_name}' "
                            "always evaluates to TRUE, so trailing ELSE IF / ELSE branches are dead code."
                        ),
                        line=target_branch.line,
                        column=target_branch.column,
                        suggestion="Simplify the conditional and remove unreachable ELSE IF / ELSE fallback branches.",
                        rationale="When an IF condition is constantly TRUE, alternative branches are never entered.",
                    )
                )

            _scan_statements(unit_name, unit_kind, stmt.then_branch, findings, counter_ref)
            for elif_b in stmt.elif_branches:
                _scan_statements(unit_name, unit_kind, elif_b.body, findings, counter_ref)
            if stmt.else_branch:
                _scan_statements(unit_name, unit_kind, stmt.else_branch, findings, counter_ref)

            if stmt.else_branch and _block_always_terminates([stmt]):
                terminated = True
                termination_line = stmt.line
            continue

        if isinstance(stmt, WhileStatementNode):
            const_cond = _eval_constant_boolean(stmt.condition)
            if const_cond is False and stmt.body:
                idx = counter_ref[0]
                counter_ref[0] += 1
                findings.append(
                    StaticFinding(
                        finding_id=f"DEAD_{unit_name}_{idx}",
                        unit_name=unit_name,
                        unit_kind=unit_kind,
                        category=FindingCategory.DEAD_CODE,
                        severity=FindingSeverity.WARNING,
                        title="Provably false WHILE condition (dead loop body)",
                        description=(
                            f"WHILE condition at line {stmt.condition.line} in '{unit_name}' "
                            "always evaluates to FALSE, so the loop body can never execute."
                        ),
                        line=stmt.condition.line,
                        column=stmt.condition.column,
                        suggestion="Remove the unused WHILE loop or verify the loop condition variables.",
                        rationale="A WHILE loop with a constant FALSE condition contributes no runtime iterations.",
                    )
                )
            _scan_statements(unit_name, unit_kind, stmt.body, findings, counter_ref)


def analyze_unreachability_and_dead_code(ast: ProgramNode) -> List[StaticFinding]:
    """Detect unreachable statements after RETURN/terminating IF-ELSE and constant dead branches."""
    findings: List[StaticFinding] = []
    counter_ref = [1]
    top_level: List[ASTNode] = []

    for stmt in ast.statements:
        if isinstance(stmt, FunctionDeclarationNode):
            _scan_statements(stmt.name, "FUNCTION", stmt.body, findings, counter_ref)
        elif isinstance(stmt, RuleDeclarationNode):
            _scan_statements(stmt.name, "RULE", stmt.body, findings, counter_ref)
        else:
            top_level.append(stmt)

    if top_level:
        _scan_statements("__global__", "GLOBAL", top_level, findings, counter_ref)

    return findings

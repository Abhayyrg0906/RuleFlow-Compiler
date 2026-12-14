"""Variable and parameter usage, shadowing, and overwrite-before-read analysis."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

from ruleflow.ast.nodes import (
    ASTNode,
    AssignmentNode,
    BinaryOpNode,
    FunctionCallNode,
    FunctionDeclarationNode,
    IdentifierNode,
    IfStatementNode,
    ProgramNode,
    ReturnStatementNode,
    RuleDeclarationNode,
    UnaryOpNode,
    WhileStatementNode,
)

from .models import FindingCategory, FindingSeverity, StaticFinding, VariableRecord


@dataclass
class _MutableVarState:
    name: str
    is_parameter: bool = False
    is_external_input: bool = False
    first_write_line: Optional[int] = None
    first_write_column: Optional[int] = None
    write_count: int = 0
    read_count: int = 0
    read_lines: List[int] = field(default_factory=list)
    unread_write_pending: Optional[Tuple[int, int]] = None  # (line, column)
    overwritten_before_read: List[Tuple[int, int]] = field(default_factory=list)


def _collect_reads_in_expr(expr: Optional[ASTNode], on_read) -> None:
    """Traverse an expression AST in evaluation order and invoke *on_read(name, line, col)*."""
    if expr is None:
        return
    if isinstance(expr, IdentifierNode):
        if expr.name.upper() not in ("TRUE", "FALSE"):
            on_read(expr.name, expr.line, expr.column)
    elif isinstance(expr, BinaryOpNode):
        _collect_reads_in_expr(expr.left, on_read)
        _collect_reads_in_expr(expr.right, on_read)
    elif isinstance(expr, UnaryOpNode):
        _collect_reads_in_expr(expr.operand, on_read)
    elif isinstance(expr, FunctionCallNode):
        for arg in expr.args:
            _collect_reads_in_expr(arg, on_read)


def _analyze_unit_variables(
    unit_name: str,
    unit_kind: str,
    statements: List[ASTNode],
    external_inputs: Set[str],
    parameters: Optional[List[Any]] = None,
) -> Tuple[List[VariableRecord], List[StaticFinding]]:
    """Analyze reads, writes, unused parameters, and overwrite-before-read in one lexical unit."""
    states: Dict[str, _MutableVarState] = {}

    if unit_kind != "FUNCTION":
        for ext_name in sorted(external_inputs):
            states[ext_name] = _MutableVarState(name=ext_name, is_external_input=True)

    param_nodes = parameters or []
    for param in param_nodes:
        states[param.name] = _MutableVarState(
            name=param.name,
            is_parameter=True,
            first_write_line=param.line,
            first_write_column=param.column,
            write_count=1,
            unread_write_pending=(param.line, param.column),
        )

    def record_read(var_name: str, line: int, _col: int) -> None:
        st = states.get(var_name)
        if st is None:
            st = _MutableVarState(name=var_name, is_external_input=(var_name in external_inputs and unit_kind != "FUNCTION"))
            states[var_name] = st
        st.read_count += 1
        if line not in st.read_lines:
            st.read_lines.append(line)
        st.unread_write_pending = None

    def record_write(var_name: str, line: int, col: int, in_conditional_or_loop: bool) -> None:
        st = states.get(var_name)
        if st is None:
            st = _MutableVarState(
                name=var_name,
                is_external_input=(var_name in external_inputs and unit_kind != "FUNCTION"),
            )
            states[var_name] = st
        if st.first_write_line is None:
            st.first_write_line = line
            st.first_write_column = col
        st.write_count += 1

        # Flag overwrite-before-read only for confident straight-line overwrites
        if not in_conditional_or_loop and not st.is_parameter and st.unread_write_pending is not None:
            st.overwritten_before_read.append(st.unread_write_pending)
        st.unread_write_pending = (line, col) if not in_conditional_or_loop else None

    def visit_block(stmts: List[ASTNode], in_conditional_or_loop: bool) -> None:
        for stmt in stmts:
            if isinstance(stmt, AssignmentNode):
                # Evaluate RHS BEFORE recording LHS write (correctly handles x = x + 1)
                _collect_reads_in_expr(stmt.value, record_read)
                record_write(stmt.target, stmt.line, stmt.column, in_conditional_or_loop)
            elif isinstance(stmt, ReturnStatementNode):
                _collect_reads_in_expr(stmt.expression, record_read)
            elif isinstance(stmt, IfStatementNode):
                _collect_reads_in_expr(stmt.condition, record_read)
                # Snapshots prevent a write in THEN from wrongly looking like straight-line overwrite of ELSE
                pre_pending = {k: v.unread_write_pending for k, v in states.items()}
                visit_block(stmt.then_branch, True)
                for elif_b in stmt.elif_branches:
                    for k, v in states.items():
                        v.unread_write_pending = pre_pending.get(k)
                    _collect_reads_in_expr(elif_b.condition, record_read)
                    visit_block(elif_b.body, True)
                if stmt.else_branch:
                    for k, v in states.items():
                        v.unread_write_pending = pre_pending.get(k)
                    visit_block(stmt.else_branch, True)
                # After conditional merge conservatively clear pending straight-line overwrite flags
                for v in states.values():
                    v.unread_write_pending = None
            elif isinstance(stmt, WhileStatementNode):
                _collect_reads_in_expr(stmt.condition, record_read)
                visit_block(stmt.body, True)
                # Variables read inside a loop body remain live across iterations
                _collect_reads_in_expr(stmt.condition, lambda _n, _l, _c: None)
                for v in states.values():
                    v.unread_write_pending = None
            else:
                _collect_reads_in_expr(stmt, record_read)

    visit_block(statements, False)

    records: List[VariableRecord] = []
    findings: List[StaticFinding] = []
    fid_counter = 1

    for name in sorted(states.keys()):
        st = states[name]
        records.append(
            VariableRecord(
                name=st.name,
                unit_name=unit_name,
                unit_kind=unit_kind,
                is_parameter=st.is_parameter,
                is_external_input=st.is_external_input,
                first_write_line=st.first_write_line,
                first_write_column=st.first_write_column,
                write_count=st.write_count,
                read_count=st.read_count,
                read_lines=list(st.read_lines),
                overwritten_before_read_lines=[ln for ln, _col in st.overwritten_before_read],
            )
        )

        # 1. Unused parameter
        if st.is_parameter and st.read_count == 0:
            findings.append(
                StaticFinding(
                    finding_id=f"VAR_{unit_name}_{fid_counter}",
                    unit_name=unit_name,
                    unit_kind=unit_kind,
                    category=FindingCategory.UNUSED_PARAMETER,
                    severity=FindingSeverity.WARNING,
                    title=f"Unused parameter '{st.name}'",
                    description=f"Parameter '{st.name}' in function '{unit_name}' is never read inside the function body.",
                    line=st.first_write_line,
                    column=st.first_write_column,
                    suggestion=f"Use parameter '{st.name}' in the computation or remove it from '{unit_name}' if no longer needed.",
                    rationale="Unused function parameters increase call-site complexity without contributing to the return value.",
                )
            )
            fid_counter += 1
            continue

        # 2. Overwritten before ever being read
        for prev_line, prev_col in st.overwritten_before_read:
            findings.append(
                StaticFinding(
                    finding_id=f"VAR_{unit_name}_{fid_counter}",
                    unit_name=unit_name,
                    unit_kind=unit_kind,
                    category=FindingCategory.UNUSED_VARIABLE,
                    severity=FindingSeverity.WARNING,
                    title=f"Value assigned to '{st.name}' overwritten before read",
                    description=(
                        f"The assignment to '{st.name}' at line {prev_line} in '{unit_name}' is overwritten "
                        "by a subsequent assignment without ever being read."
                    ),
                    line=prev_line,
                    column=prev_col,
                    suggestion=f"Remove the redundant assignment to '{st.name}' at line {prev_line} or read it before reassigning.",
                    rationale="Redundant sequential assignments waste computation and often indicate a missed expression reference.",
                )
            )
            fid_counter += 1

        # 3. Assigned inside source but never read anywhere in unit (skip pure external inputs unless written inside)
        if st.write_count > 0 and st.read_count == 0 and not st.is_parameter:
            is_rule_output_note = (
                " Note: in RuleFlow RULE blocks, assigned variables are exported to runtime outputs."
                if unit_kind == "RULE"
                else ""
            )
            findings.append(
                StaticFinding(
                    finding_id=f"VAR_{unit_name}_{fid_counter}",
                    unit_name=unit_name,
                    unit_kind=unit_kind,
                    category=FindingCategory.UNUSED_VARIABLE,
                    severity=FindingSeverity.INFO if unit_kind == "RULE" else FindingSeverity.WARNING,
                    title=f"Variable '{st.name}' assigned but never read",
                    description=(
                        f"Variable '{st.name}' in {unit_kind.lower()} '{unit_name}' is assigned "
                        f"({st.write_count} time(s)) but never read in any expression, condition, or return.{is_rule_output_note}"
                    ),
                    line=st.first_write_line,
                    column=st.first_write_column,
                    suggestion=(
                        f"Verify whether '{st.name}' is an intentional output variable or an unused intermediate in '{unit_name}'."
                        if unit_kind == "RULE"
                        else f"Remove unused local variable '{st.name}' from function '{unit_name}' or include it in the return expression."
                    ),
                    rationale="Variables written inside functions or intermediate rule calculations without reads may indicate leftover debug state or typos.",
                )
            )
            fid_counter += 1

    return records, findings


def analyze_variables(
    ast: ProgramNode,
    external_inputs: Optional[Set[str]] = None,
) -> Tuple[List[VariableRecord], List[StaticFinding]]:
    """Analyze variable and parameter usage across every isolated scope in *ast*."""
    ext_set = set(external_inputs or set())
    all_records: List[VariableRecord] = []
    all_findings: List[StaticFinding] = []
    top_level_stmts: List[ASTNode] = []

    for stmt in ast.statements:
        if isinstance(stmt, FunctionDeclarationNode):
            recs, finds = _analyze_unit_variables(
                unit_name=stmt.name,
                unit_kind="FUNCTION",
                statements=stmt.body,
                external_inputs=set(),  # Functions cannot access rule-level/global variables
                parameters=stmt.parameters,
            )
            all_records.extend(recs)
            all_findings.extend(finds)
        elif isinstance(stmt, RuleDeclarationNode):
            recs, finds = _analyze_unit_variables(
                unit_name=stmt.name,
                unit_kind="RULE",
                statements=stmt.body,
                external_inputs=ext_set,
            )
            all_records.extend(recs)
            all_findings.extend(finds)
        else:
            top_level_stmts.append(stmt)

    if top_level_stmts:
        recs, finds = _analyze_unit_variables(
            unit_name="__global__",
            unit_kind="GLOBAL",
            statements=top_level_stmts,
            external_inputs=ext_set,
        )
        all_records.extend(recs)
        all_findings.extend(finds)

    return all_records, all_findings

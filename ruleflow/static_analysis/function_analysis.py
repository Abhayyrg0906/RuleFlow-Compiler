"""Function declaration usage, call graph relationships, and recursion detection."""

from __future__ import annotations

from typing import Dict, List, Set, Tuple

from ruleflow.ast.nodes import (
    ASTNode,
    AssignmentNode,
    BinaryOpNode,
    FunctionCallNode,
    FunctionDeclarationNode,
    IfStatementNode,
    ProgramNode,
    ReturnStatementNode,
    RuleDeclarationNode,
    UnaryOpNode,
    WhileStatementNode,
)
from ruleflow.diagnostics.suggestions import BUILTIN_FUNCTIONS

from .models import (
    FindingCategory,
    FindingSeverity,
    FunctionCallEdge,
    FunctionUsageRecord,
    StaticFinding,
)

_BUILTIN_SET = frozenset(name.upper() for name in BUILTIN_FUNCTIONS)


def _extract_calls_from_expr(expr: ASTNode) -> List[FunctionCallNode]:
    """Return all FunctionCallNode instances inside *expr*, including nested arguments."""
    calls: List[FunctionCallNode] = []
    if isinstance(expr, FunctionCallNode):
        calls.append(expr)
        for arg in expr.args:
            calls.extend(_extract_calls_from_expr(arg))
    elif isinstance(expr, BinaryOpNode):
        calls.extend(_extract_calls_from_expr(expr.left))
        calls.extend(_extract_calls_from_expr(expr.right))
    elif isinstance(expr, UnaryOpNode):
        calls.extend(_extract_calls_from_expr(expr.operand))
    return calls


def _extract_calls_from_statements(stmts: List[ASTNode]) -> List[FunctionCallNode]:
    """Collect all calls across statements, conditions, branches, loops, and returns."""
    calls: List[FunctionCallNode] = []
    for stmt in stmts:
        if isinstance(stmt, AssignmentNode):
            calls.extend(_extract_calls_from_expr(stmt.value))
        elif isinstance(stmt, ReturnStatementNode):
            calls.extend(_extract_calls_from_expr(stmt.expression))
        elif isinstance(stmt, IfStatementNode):
            calls.extend(_extract_calls_from_expr(stmt.condition))
            calls.extend(_extract_calls_from_statements(stmt.then_branch))
            for elif_b in stmt.elif_branches:
                calls.extend(_extract_calls_from_expr(elif_b.condition))
                calls.extend(_extract_calls_from_statements(elif_b.body))
            calls.extend(_extract_calls_from_statements(stmt.else_branch))
        elif isinstance(stmt, WhileStatementNode):
            calls.extend(_extract_calls_from_expr(stmt.condition))
            calls.extend(_extract_calls_from_statements(stmt.body))
        elif isinstance(stmt, FunctionCallNode):
            calls.extend(_extract_calls_from_expr(stmt))
    return calls


def _find_cycle_functions(adj: Dict[str, Set[str]]) -> Set[str]:
    """Return function names participating in self-recursion or mutual call cycles."""
    recursive: Set[str] = set()
    for start in adj:
        visited: Set[str] = set()
        stack = list(adj.get(start, ()))
        while stack:
            cur = stack.pop()
            if cur == start:
                recursive.add(start)
                break
            if cur not in visited:
                visited.add(cur)
                stack.extend(adj.get(cur, ()))
    return recursive


def analyze_functions(
    ast: ProgramNode,
) -> Tuple[List[FunctionUsageRecord], List[FunctionCallEdge], List[StaticFinding]]:
    """Analyze declared functions, outgoing/incoming call edges, cycles, and unused declarations."""
    declared_funcs: Dict[str, FunctionDeclarationNode] = {}
    edges: List[FunctionCallEdge] = []
    top_level_stmts: List[ASTNode] = []

    for stmt in ast.statements:
        if isinstance(stmt, FunctionDeclarationNode):
            declared_funcs[stmt.name] = stmt
        elif not isinstance(stmt, RuleDeclarationNode):
            top_level_stmts.append(stmt)

    def collect_unit(caller_name: str, caller_kind: str, stmts: List[ASTNode]) -> None:
        for call in _extract_calls_from_statements(stmts):
            is_builtin = call.name.upper() in _BUILTIN_SET
            edges.append(
                FunctionCallEdge(
                    caller_name=caller_name,
                    caller_kind=caller_kind,
                    callee_name=call.name,
                    is_builtin=is_builtin,
                    line=call.line,
                    column=call.column,
                )
            )

    for stmt in ast.statements:
        if isinstance(stmt, FunctionDeclarationNode):
            collect_unit(stmt.name, "FUNCTION", stmt.body)
        elif isinstance(stmt, RuleDeclarationNode):
            collect_unit(stmt.name, "RULE", stmt.body)

    if top_level_stmts:
        collect_unit("__global__", "GLOBAL", top_level_stmts)

    # Build call graph among user-defined functions to detect cycles / recursion
    fn_adj: Dict[str, Set[str]] = {name: set() for name in declared_funcs}
    for e in edges:
        if e.caller_kind == "FUNCTION" and not e.is_builtin and e.callee_name in declared_funcs:
            fn_adj.setdefault(e.caller_name, set()).add(e.callee_name)

    recursive_fns = _find_cycle_functions(fn_adj)

    usage_records: List[FunctionUsageRecord] = []
    findings: List[StaticFinding] = []
    fid = 1

    for name, fn_node in declared_funcs.items():
        incoming = [e for e in edges if not e.is_builtin and e.callee_name == name]
        non_self_incoming = [e for e in incoming if not (e.caller_kind == "FUNCTION" and e.caller_name == name)]
        callers = sorted({f"{e.caller_kind}:{e.caller_name}" for e in incoming})
        calls_made = sorted({e.callee_name for e in edges if e.caller_kind == "FUNCTION" and e.caller_name == name})
        is_rec = name in recursive_fns
        # Unused if never invoked externally or from any rule/other function (only calling itself does not count as reachable)
        is_unused = len(non_self_incoming) == 0

        usage_records.append(
            FunctionUsageRecord(
                name=name,
                line=fn_node.line,
                column=fn_node.column,
                call_count=len(incoming),
                callers=callers,
                calls_made=calls_made,
                is_recursive=is_rec,
                is_unused=is_unused,
            )
        )

        if is_rec:
            findings.append(
                StaticFinding(
                    finding_id=f"FN_{fid}",
                    unit_name=name,
                    unit_kind="FUNCTION",
                    category=FindingCategory.CONTROL_FLOW,
                    severity=FindingSeverity.INFO,
                    title=f"Recursive / cyclic call path involving '{name}'",
                    description=f"Function '{name}' participates in a recursive or cyclic call chain.",
                    line=fn_node.line,
                    column=fn_node.column,
                    suggestion="Ensure iterative WHILE loops are used where RuleFlow disallows recursive runtime calls.",
                    rationale="RuleFlow's semantic checker restricts recursive calls unless replaced with bounded loops.",
                )
            )
            fid += 1

        if is_unused:
            findings.append(
                StaticFinding(
                    finding_id=f"FN_{fid}",
                    unit_name=name,
                    unit_kind="FUNCTION",
                    category=FindingCategory.UNUSED_FUNCTION,
                    severity=FindingSeverity.WARNING,
                    title=f"Unused user-defined function '{name}'",
                    description=f"Function '{name}' is declared but never called by any rule or other function in this program.",
                    line=fn_node.line,
                    column=fn_node.column,
                    suggestion=f"Call '{name}' from a RULE or remove the unused function declaration to reduce dead code.",
                    rationale="Unreferenced functions accumulate dead code and complicate maintenance.",
                )
            )
            fid += 1

    return usage_records, edges, findings

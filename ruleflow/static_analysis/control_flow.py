"""Reusable AST-based Control Flow Graph (CFG) construction for RuleFlow units."""

from __future__ import annotations

from typing import List, Optional, Tuple

from ruleflow.ast.nodes import (
    ASTNode,
    FunctionDeclarationNode,
    IfStatementNode,
    ProgramNode,
    ReturnStatementNode,
    RuleDeclarationNode,
    WhileStatementNode,
)

from .models import CFGBlock, CFGEdge, ControlFlowGraph


class _CFGBuilder:
    """Constructs basic blocks and edges from structured RuleFlow statements."""

    def __init__(self, unit_name: str, unit_kind: str) -> None:
        self.unit_name = unit_name
        self.unit_kind = unit_kind
        self._counter = 0
        self.blocks: List[CFGBlock] = []
        self.edges: List[CFGEdge] = []
        self.decision_points = 0
        self.loop_count = 0
        self.return_paths = 0
        self.max_nesting_depth = 0
        self.exit_id = self._new_block("EXIT", f"{unit_kind} Exit")

    def _new_block(
        self,
        kind: str,
        label: str,
        line_start: Optional[int] = None,
        line_end: Optional[int] = None,
        statement_count: int = 0,
    ) -> str:
        self._counter += 1
        bid = f"B{self._counter}"
        self.blocks.append(
            CFGBlock(
                block_id=bid,
                kind=kind,
                label=label,
                line_start=line_start,
                line_end=line_end,
                statement_count=statement_count,
            )
        )
        return bid

    def build(self, statements: List[ASTNode]) -> ControlFlowGraph:
        entry_id = self._new_block("ENTRY", f"{self.unit_kind}: {self.unit_name}")
        tail_ids = self._build_sequence(statements, [entry_id], depth=0)
        for tid in tail_ids:
            self.edges.append(CFGEdge(source_id=tid, target_id=self.exit_id, label="NEXT"))
        return ControlFlowGraph(
            unit_name=self.unit_name,
            unit_kind=self.unit_kind,
            blocks=self.blocks,
            edges=self.edges,
            decision_points=self.decision_points,
            loop_count=self.loop_count,
            return_paths=self.return_paths,
            max_nesting_depth=self.max_nesting_depth,
        )

    def _flush_sequential(
        self,
        seq: List[ASTNode],
        incoming: List[str],
    ) -> List[str]:
        if not seq:
            return incoming
        seq_id = self._new_block(
            "BLOCK",
            f"Statements ({len(seq)})",
            line_start=seq[0].line,
            line_end=seq[-1].line,
            statement_count=len(seq),
        )
        for inc in incoming:
            self.edges.append(CFGEdge(source_id=inc, target_id=seq_id, label="NEXT"))
        return [seq_id]

    def _build_sequence(
        self,
        stmts: List[ASTNode],
        incoming: List[str],
        depth: int,
    ) -> List[str]:
        cur_incoming = list(incoming)
        pending_seq: List[ASTNode] = []

        for stmt in stmts:
            if not cur_incoming:
                # Subsequent statements after guaranteed RETURN stay unreachable in CFG flow
                break

            if isinstance(stmt, ReturnStatementNode):
                cur_incoming = self._flush_sequential(pending_seq, cur_incoming)
                pending_seq.clear()
                self.return_paths += 1
                ret_id = self._new_block(
                    "RETURN",
                    "RETURN",
                    line_start=stmt.line,
                    line_end=stmt.line,
                    statement_count=1,
                )
                for inc in cur_incoming:
                    self.edges.append(CFGEdge(source_id=inc, target_id=ret_id, label="NEXT"))
                self.edges.append(CFGEdge(source_id=ret_id, target_id=self.exit_id, label="RETURN"))
                cur_incoming = []
                continue

            if isinstance(stmt, IfStatementNode):
                cur_incoming = self._flush_sequential(pending_seq, cur_incoming)
                pending_seq.clear()
                next_depth = depth + 1
                self.max_nesting_depth = max(self.max_nesting_depth, next_depth)
                cur_incoming = self._build_if(stmt, cur_incoming, next_depth)
                continue

            if isinstance(stmt, WhileStatementNode):
                cur_incoming = self._flush_sequential(pending_seq, cur_incoming)
                pending_seq.clear()
                next_depth = depth + 1
                self.max_nesting_depth = max(self.max_nesting_depth, next_depth)
                cur_incoming = self._build_while(stmt, cur_incoming, next_depth)
                continue

            pending_seq.append(stmt)

        cur_incoming = self._flush_sequential(pending_seq, cur_incoming)
        return cur_incoming

    def _build_if(
        self,
        node: IfStatementNode,
        incoming: List[str],
        depth: int,
    ) -> List[str]:
        self.decision_points += 1
        head_id = self._new_block(
            "DECISION",
            "IF condition",
            line_start=node.line,
            line_end=node.line,
            statement_count=1,
        )
        for inc in incoming:
            self.edges.append(CFGEdge(source_id=inc, target_id=head_id, label="NEXT"))

        exits: List[str] = []
        # THEN branch
        if node.then_branch:
            t_entry = self._new_block("BLOCK", "THEN entry", line_start=node.then_branch[0].line)
            self.edges.append(CFGEdge(source_id=head_id, target_id=t_entry, label="TRUE"))
            exits.extend(self._build_sequence(node.then_branch, [t_entry], depth))
        else:
            exits.append(head_id)

        # ELSE IF chain
        false_source_id = head_id
        for elif_b in node.elif_branches:
            self.decision_points += 1
            elif_id = self._new_block(
                "DECISION",
                "ELSE IF condition",
                line_start=elif_b.line,
                line_end=elif_b.line,
                statement_count=1,
            )
            self.edges.append(CFGEdge(source_id=false_source_id, target_id=elif_id, label="FALSE"))
            if elif_b.body:
                b_entry = self._new_block("BLOCK", "ELSE IF entry", line_start=elif_b.body[0].line)
                self.edges.append(CFGEdge(source_id=elif_id, target_id=b_entry, label="TRUE"))
                exits.extend(self._build_sequence(elif_b.body, [b_entry], depth))
            else:
                exits.append(elif_id)
            false_source_id = elif_id

        # ELSE branch or fallthrough FALSE edge
        if node.else_branch:
            e_entry = self._new_block("BLOCK", "ELSE entry", line_start=node.else_branch[0].line)
            self.edges.append(CFGEdge(source_id=false_source_id, target_id=e_entry, label="FALSE"))
            exits.extend(self._build_sequence(node.else_branch, [e_entry], depth))
        else:
            merge_id = self._new_block("BLOCK", "IF join")
            self.edges.append(CFGEdge(source_id=false_source_id, target_id=merge_id, label="FALSE"))
            exits.append(merge_id)

        return exits

    def _build_while(
        self,
        node: WhileStatementNode,
        incoming: List[str],
        depth: int,
    ) -> List[str]:
        self.decision_points += 1
        self.loop_count += 1
        loop_head = self._new_block(
            "LOOP_HEADER",
            "WHILE condition",
            line_start=node.line,
            line_end=node.line,
            statement_count=1,
        )
        for inc in incoming:
            self.edges.append(CFGEdge(source_id=inc, target_id=loop_head, label="NEXT"))

        if node.body:
            body_entry = self._new_block("BLOCK", "WHILE body", line_start=node.body[0].line)
            self.edges.append(CFGEdge(source_id=loop_head, target_id=body_entry, label="TRUE"))
            body_tails = self._build_sequence(node.body, [body_entry], depth)
            for bt in body_tails:
                self.edges.append(CFGEdge(source_id=bt, target_id=loop_head, label="LOOP_BACK"))
        else:
            self.edges.append(CFGEdge(source_id=loop_head, target_id=loop_head, label="LOOP_BACK"))

        after_loop = self._new_block("BLOCK", "After WHILE")
        self.edges.append(CFGEdge(source_id=loop_head, target_id=after_loop, label="FALSE"))
        return [after_loop]


def build_cfg_for_unit(unit_name: str, unit_kind: str, statements: List[ASTNode]) -> ControlFlowGraph:
    """Build an AST Control Flow Graph for a rule, function, or global statement list."""
    return _CFGBuilder(unit_name=unit_name, unit_kind=unit_kind).build(statements)


def build_program_cfgs(ast: ProgramNode) -> List[ControlFlowGraph]:
    """Construct Control Flow Graphs for every function, rule, and top-level block in *ast*."""
    cfgs: List[ControlFlowGraph] = []
    top_level: List[ASTNode] = []

    for stmt in ast.statements:
        if isinstance(stmt, FunctionDeclarationNode):
            cfgs.append(build_cfg_for_unit(stmt.name, "FUNCTION", stmt.body))
        elif isinstance(stmt, RuleDeclarationNode):
            cfgs.append(build_cfg_for_unit(stmt.name, "RULE", stmt.body))
        else:
            top_level.append(stmt)

    if top_level:
        cfgs.append(build_cfg_for_unit("__global__", "GLOBAL", top_level))

    return cfgs

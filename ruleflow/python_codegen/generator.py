"""Python Code Generator for RuleFlow DSL.

Translates semantically verified RuleFlow ASTs into clean, readable,
syntactically valid Python source code using an explicit AST visitor.
"""

from __future__ import annotations

import keyword
from typing import Any, Dict, List, Optional, Set, Tuple

from ruleflow.ast.nodes import (
    ASTNode,
    AssignmentNode,
    BinaryOpNode,
    ElseIfNode,
    FunctionCallNode,
    FunctionDeclarationNode,
    IdentifierNode,
    IfStatementNode,
    LiteralNode,
    ParameterNode,
    ProgramNode,
    ReturnStatementNode,
    RuleDeclarationNode,
    UnaryOpNode,
    WhileStatementNode,
)
from ruleflow.diagnostics import (
    Diagnostic,
    DiagnosticCategory,
    DiagnosticCode,
    DiagnosticFormatter,
    DiagnosticSeverity,
)


class PythonCodeGenerationError(Exception):
    """Structured error raised when an AST node cannot be translated to Python."""

    def __init__(
        self,
        message: str,
        line: Optional[int] = None,
        column: Optional[int] = None,
        node_type: Optional[str] = None,
        source_line: Optional[str] = None,
        suggestion: Optional[str] = None,
        diagnostic: Optional[Diagnostic] = None,
    ):
        self.message = message
        self.line = line
        self.column = column
        self.node_type = node_type
        self.source_line = source_line
        self.suggestion = suggestion or (
            "Ensure the program passes Lexical, Syntax, and Semantic Analysis "
            "and uses only supported RuleFlow constructs."
        )
        self.diagnostic = diagnostic or Diagnostic(
            code=DiagnosticCode.GEN_INTERNAL_ERROR,
            category=DiagnosticCategory.CODE_GENERATION,
            severity=DiagnosticSeverity.ERROR,
            message=message,
            line=line,
            column=column,
            source_line=source_line,
            suggestion=self.suggestion,
        )
        super().__init__(self._format_message())

    def _format_message(self) -> str:
        loc_parts: List[str] = []
        if self.line is not None:
            loc_parts.append(f"Line {self.line}")
        if self.column is not None:
            loc_parts.append(f"Col {self.column}")
        loc_prefix = f"[{', '.join(loc_parts)}] " if loc_parts else ""
        return f"{loc_prefix}{self.message}"


class PythonCodeGenerator:
    """Structured AST visitor generating readable Python code from RuleFlow ASTs."""

    BUILTIN_FUNCTION_MAP: Dict[str, str] = {
        "ABS": "abs",
        "MIN": "_rf_min",
        "MAX": "_rf_max",
        "ROUND": "round",
        "LENGTH": "len",
    }

    DEFAULT_MAX_LOOP_STEPS: int = 10000

    GENERATED_HELPER_NAMES: Set[str] = {
        "_rf_min",
        "_rf_max",
        "_rf_parse_bool",
        "_rf_max_steps",
        "_rf_step_count",
        "_rf_check_step_limit",
    }

    PYTHON_BUILTIN_SHADOWS: Set[str] = {"abs", "min", "max", "round", "len"} | GENERATED_HELPER_NAMES
    PYTHON_VAR_RESERVED_BUILTINS: Set[str] = {
        "abs",
        "min",
        "max",
        "round",
        "len",
        "int",
        "float",
        "str",
        "bool",
        "input",
        "print",
        "locals",
    } | GENERATED_HELPER_NAMES

    BINARY_OP_PRECEDENCE: Dict[str, int] = {
        "OR": 1,
        "AND": 2,
        "==": 4,
        "!=": 4,
        "<": 4,
        "<=": 4,
        ">": 4,
        ">=": 4,
        "+": 5,
        "-": 5,
        "*": 6,
        "/": 6,
        "%": 6,
    }

    BINARY_OP_MAP: Dict[str, str] = {
        "AND": "and",
        "OR": "or",
        "+": "+",
        "-": "-",
        "*": "*",
        "/": "/",
        "%": "%",
        "==": "==",
        "!=": "!=",
        "<": "<",
        "<=": "<=",
        ">": ">",
        ">=": ">=",
    }

    UNARY_OP_PRECEDENCE: Dict[str, int] = {
        "NOT": 3,
        "+": 7,
        "-": 7,
    }

    RELATIONAL_OPS: Set[str] = {"==", "!=", "<", "<=", ">", ">="}
    NON_ASSOC_RIGHT_OPS: Set[str] = {"-", "/", "%"}

    def __init__(
        self,
        ast: Optional[ProgramNode] = None,
        symbol_tables: Optional[Dict[str, Any]] = None,
        input_types: Optional[Dict[str, str]] = None,
        source_code: str = "",
    ):
        self.ast = ast
        self.symbol_tables = symbol_tables or {}
        self.input_types = self._normalize_input_types(input_types, self.symbol_tables)
        self.source_code = source_code or ""
        self._indent_unit = "    "
        self._lines: List[str] = []
        self._has_external_inputs = False
        self._declared_functions: Set[str] = set()

    @staticmethod
    def _normalize_input_types(
        input_types: Optional[Dict[str, str]],
        symbol_tables: Dict[str, Any],
    ) -> Dict[str, str]:
        normalized: Dict[str, str] = {}
        if input_types:
            for name, dtype in input_types.items():
                val = dtype.value if hasattr(dtype, "value") else str(dtype)
                normalized[str(name)] = val.strip().upper()
        for scope_name, table in symbol_tables.items():
            if str(scope_name).startswith("FUNCTION_"):
                continue
            entries = table.to_dict() if hasattr(table, "to_dict") else table
            if isinstance(entries, dict):
                for sym_name, meta in entries.items():
                    if isinstance(meta, dict) and meta.get("is_input"):
                        typ = meta.get("type", "UNKNOWN")
                        normalized.setdefault(str(sym_name), str(typ).strip().upper())
        return normalized

    def _source_line_at(self, line: Optional[int]) -> Optional[str]:
        if line is not None and self.source_code:
            return DiagnosticFormatter.extract_source_line(self.source_code, line)
        return None

    def _error(
        self,
        message: str,
        node: Optional[ASTNode] = None,
        suggestion: Optional[str] = None,
    ) -> PythonCodeGenerationError:
        line = getattr(node, "line", None) if node is not None else None
        column = getattr(node, "column", None) if node is not None else None
        node_type = node.__class__.__name__ if node is not None else None
        return PythonCodeGenerationError(
            message=message,
            line=line,
            column=column,
            node_type=node_type,
            source_line=self._source_line_at(line),
            suggestion=suggestion,
        )

    def _safe_identifier(self, name: str, is_function: bool = False) -> str:
        if not name or not isinstance(name, str):
            raise ValueError(f"Invalid identifier name: {name!r}")
        if keyword.iskeyword(name):
            return f"{name}_rf"
        if is_function:
            if name in self.PYTHON_BUILTIN_SHADOWS:
                return f"{name}_rf"
        else:
            if name in self.PYTHON_VAR_RESERVED_BUILTINS or name in self._declared_functions:
                return f"{name}_rf"
        if not name.isidentifier():
            cleaned = "".join(ch if (ch.isalnum() or ch == "_") else "_" for ch in name)
            if not cleaned or cleaned[0].isdigit():
                cleaned = f"v_{cleaned}"
            return cleaned
        return name

    def _emit(self, text: str = "", indent: int = 0) -> None:
        if text == "":
            self._lines.append("")
        else:
            self._lines.append(f"{self._indent_unit * indent}{text}")

    # ---------------------------------------------------------
    # Public Entry Points
    # ---------------------------------------------------------

    def generate(self, ast: Optional[ProgramNode] = None) -> str:
        """Translate a parsed RuleFlow ProgramNode into Python source code."""
        target_ast = ast if ast is not None else self.ast
        if target_ast is None:
            raise self._error(
                "Cannot generate Python code: AST is None.",
                suggestion="Run lexical, syntax, and semantic analysis successfully before generating Python code.",
            )
        if not isinstance(target_ast, ProgramNode):
            raise self._error(
                f"Expected ProgramNode as AST root, got unsupported node '{target_ast.__class__.__name__}'.",
                node=target_ast,
            )

        self._lines = []
        self._has_external_inputs = False
        self._declared_functions = set()
        self._emit("# Generated by RuleFlow Compiler (RuleFlow DSL -> Python)")

        if not target_ast.statements:
            self._emit("# Empty RuleFlow program")
            return "\n".join(self._lines) + "\n"

        functions: List[FunctionDeclarationNode] = []
        rules: List[RuleDeclarationNode] = []
        top_statements: List[ASTNode] = []

        for stmt in target_ast.statements:
            if isinstance(stmt, FunctionDeclarationNode):
                functions.append(stmt)
            elif isinstance(stmt, RuleDeclarationNode):
                rules.append(stmt)
            elif isinstance(
                stmt,
                (
                    AssignmentNode,
                    IfStatementNode,
                    WhileStatementNode,
                    ReturnStatementNode,
                    BinaryOpNode,
                    UnaryOpNode,
                    LiteralNode,
                    IdentifierNode,
                    FunctionCallNode,
                ),
            ):
                top_statements.append(stmt)
            else:
                raise self._error(
                    f"Unsupported top-level AST node '{stmt.__class__.__name__}'.",
                    node=stmt,
                )

        self._declared_functions = {fn.name for fn in functions}

        # Collect required runtime helpers (emitted ONLY when actually needed)
        uses_min, uses_max, uses_while = self._scan_feature_usage(target_ast.statements)

        # 1. Determine external inputs genuinely read by rules / top statements
        exec_nodes: List[ASTNode] = [*rules, *top_statements]
        external_inputs = self._collect_required_inputs(exec_nodes)
        uses_bool_input = any(
            self.input_types.get(v, "STRING") == "BOOLEAN" for v in external_inputs
        )

        # Emit minimal RuleFlow runtime compatibility helpers where used
        self._emit_runtime_helpers(
            uses_min=uses_min,
            uses_max=uses_max,
            uses_bool_input=uses_bool_input,
            uses_while=uses_while,
        )

        if external_inputs:
            self._has_external_inputs = True
            self._emit("")
            self._emit("# External Inputs")
            for var_name in external_inputs:
                var_type = self.input_types.get(var_name, "STRING")
                self._emit(self._format_input_statement(var_name, var_type))
            self._emit("print()")

        # 2. Emit user-defined functions before rule execution
        if functions:
            self._emit("")
            self._emit("# User-Defined Functions")
            for idx, func_node in enumerate(functions):
                if idx > 0:
                    self._emit("")
                    self._emit("")
                self._visit_function_declaration(func_node)

        # 3. Emit rule execution blocks preserving declaration order
        if rules:
            if functions:
                self._emit("")
            for rule_idx, rule_node in enumerate(rules):
                if rule_idx > 0:
                    self._emit("")
                self._emit("")
                self._visit_rule_declaration(rule_node, external_inputs)

        # 4. Emit any standalone top-level statements (when code exists outside RULE blocks)
        if top_statements:
            if functions and not rules:
                self._emit("")
            self._emit("")
            self._emit("# Program Execution")
            assigned_order: List[str] = []
            definitely_assigned: Set[str] = set(external_inputs)
            for stmt in top_statements:
                self._visit_statement(stmt, indent=0)
                self._track_assignments(stmt, assigned_order, definitely_assigned)
            self._emit_outputs_section(assigned_order, definitely_assigned, indent=0)

        return "\n".join(self._lines) + "\n"

    @classmethod
    def from_source(
        cls,
        source_code: str,
        input_types: Optional[Dict[str, str]] = None,
    ) -> str:
        """Compile RuleFlow source through Lexer -> Parser -> SemanticAnalyzer -> PythonCodeGenerator.

        Only generates Python code when lexical, syntax, and semantic analysis succeed.
        """
        from ruleflow.lexer import Lexer
        from ruleflow.parser import Parser
        from ruleflow.semantic import SemanticAnalyzer

        tokens = Lexer(source_code).tokenize()
        ast = Parser(tokens, source_code=source_code, recovery=False).parse()
        analyzer = SemanticAnalyzer(ast, input_types=input_types, source_code=source_code, recovery=False)
        analyzer.analyze()

        generator = cls(
            ast=ast,
            symbol_tables=analyzer.symbol_tables,
            input_types=input_types,
            source_code=source_code,
        )
        return generator.generate()

    # ---------------------------------------------------------
    # Input Detection & Assignment Analysis
    # ---------------------------------------------------------

    def _collect_required_inputs(self, nodes: List[ASTNode]) -> List[str]:
        """Collect variables read before assignment inside executable rules/statements."""
        required: List[str] = []
        seen_required: Set[str] = set()

        def scan_expr(expr: ASTNode, local_assigned: Set[str]) -> None:
            if isinstance(expr, IdentifierNode):
                if expr.name not in local_assigned and expr.name not in seen_required:
                    seen_required.add(expr.name)
                    required.append(expr.name)
            elif isinstance(expr, BinaryOpNode):
                scan_expr(expr.left, local_assigned)
                scan_expr(expr.right, local_assigned)
            elif isinstance(expr, UnaryOpNode):
                scan_expr(expr.operand, local_assigned)
            elif isinstance(expr, FunctionCallNode):
                for arg in expr.args:
                    scan_expr(arg, local_assigned)
            elif isinstance(expr, LiteralNode):
                return
            else:
                raise self._error(
                    f"Unsupported expression AST node '{expr.__class__.__name__}'.",
                    node=expr,
                )

        def scan_stmts(stmts: List[ASTNode], local_assigned: Set[str]) -> Set[str]:
            current = set(local_assigned)
            for s in stmts:
                if isinstance(s, AssignmentNode):
                    scan_expr(s.value, current)
                    current.add(s.target)
                elif isinstance(s, IfStatementNode):
                    scan_expr(s.condition, current)
                    then_vars = scan_stmts(s.then_branch, current)
                    branch_vars = [then_vars]
                    for el in s.elif_branches:
                        scan_expr(el.condition, current)
                        branch_vars.append(scan_stmts(el.body, current))
                    if s.else_branch:
                        branch_vars.append(scan_stmts(s.else_branch, current))
                        common = branch_vars[0]
                        for bv in branch_vars[1:]:
                            common = common & bv
                        current = current | common
                elif isinstance(s, WhileStatementNode):
                    scan_expr(s.condition, current)
                    scan_stmts(s.body, current)
                elif isinstance(s, ReturnStatementNode):
                    scan_expr(s.expression, current)
                elif isinstance(s, RuleDeclarationNode):
                    current = scan_stmts(s.body, current)
                else:
                    scan_expr(s, current)
            return current

        scan_stmts(nodes, set())
        # Preserve explicit input_types order for declared used inputs, followed by inferred reads
        ordered: List[str] = []
        for name in self.input_types:
            if name in seen_required and name not in ordered:
                ordered.append(name)
        for name in required:
            if name not in ordered:
                ordered.append(name)
        return ordered

    def _scan_feature_usage(self, statements: List[ASTNode]) -> Tuple[bool, bool, bool]:
        """Scan all AST nodes to determine which minimal runtime helpers are needed."""
        uses_min = False
        uses_max = False
        uses_while = False

        def visit_expr(node: Optional[ASTNode]) -> None:
            nonlocal uses_min, uses_max
            if node is None:
                return
            if isinstance(node, FunctionCallNode):
                upper_name = node.name.upper()
                if upper_name == "MIN":
                    uses_min = True
                elif upper_name == "MAX":
                    uses_max = True
                for arg in node.args:
                    visit_expr(arg)
            elif isinstance(node, BinaryOpNode):
                visit_expr(node.left)
                visit_expr(node.right)
            elif isinstance(node, UnaryOpNode):
                visit_expr(node.operand)

        def visit_stmt(node: ASTNode) -> None:
            nonlocal uses_while
            if isinstance(node, RuleDeclarationNode):
                for s in node.body:
                    visit_stmt(s)
            elif isinstance(node, FunctionDeclarationNode):
                for s in node.body:
                    visit_stmt(s)
            elif isinstance(node, WhileStatementNode):
                uses_while = True
                visit_expr(node.condition)
                for s in node.body:
                    visit_stmt(s)
            elif isinstance(node, IfStatementNode):
                visit_expr(node.condition)
                for s in node.then_branch:
                    visit_stmt(s)
                for el in node.elif_branches:
                    visit_expr(el.condition)
                    for s in el.body:
                        visit_stmt(s)
                for s in node.else_branch:
                    visit_stmt(s)
            elif isinstance(node, AssignmentNode):
                visit_expr(node.value)
            elif isinstance(node, ReturnStatementNode):
                visit_expr(node.expression)
            else:
                visit_expr(node)

        for stmt in statements:
            visit_stmt(stmt)

        return uses_min, uses_max, uses_while

    def _emit_runtime_helpers(
        self,
        *,
        uses_min: bool,
        uses_max: bool,
        uses_bool_input: bool,
        uses_while: bool,
    ) -> None:
        """Emit only the RuleFlow compatibility helpers actually referenced by the program."""
        if not (uses_min or uses_max or uses_bool_input or uses_while):
            return

        self._emit("")
        self._emit("# Runtime Compatibility Helpers")

        emitted_block = False
        if uses_bool_input:
            self._emit("def _rf_parse_bool(raw_value, var_name='input'):")
            self._emit("normalized = raw_value.strip().lower()", indent=1)
            self._emit("if normalized == 'true':", indent=1)
            self._emit("return True", indent=2)
            self._emit("if normalized == 'false':", indent=1)
            self._emit("return False", indent=2)
            self._emit(
                "raise ValueError(f\"Invalid BOOLEAN input for '{var_name}': Expected 'true' or 'false', got {raw_value!r}.\")",
                indent=1,
            )
            emitted_block = True

        if uses_min:
            if emitted_block:
                self._emit("")
            self._emit("def _rf_min(*args):")
            self._emit("res = min(args)", indent=1)
            self._emit("return float(res) if any(isinstance(a, float) for a in args) else int(res)", indent=1)
            emitted_block = True

        if uses_max:
            if emitted_block:
                self._emit("")
            self._emit("def _rf_max(*args):")
            self._emit("res = max(args)", indent=1)
            self._emit("return float(res) if any(isinstance(a, float) for a in args) else int(res)", indent=1)
            emitted_block = True

        if uses_while:
            if emitted_block:
                self._emit("")
            self._emit(f"_rf_max_steps = {self.DEFAULT_MAX_LOOP_STEPS}")
            self._emit("_rf_step_count = 0")
            self._emit("")
            self._emit("def _rf_check_step_limit():")
            self._emit("global _rf_step_count", indent=1)
            self._emit("_rf_step_count += 1", indent=1)
            self._emit("if _rf_step_count > _rf_max_steps:", indent=1)
            self._emit(
                "raise RuntimeError(f'Execution step limit exceeded ({_rf_max_steps} steps). Potential infinite loop detected.')",
                indent=2,
            )

    def _format_input_statement(self, var_name: str, var_type: str) -> str:
        safe_var = self._safe_identifier(var_name)
        prompt = f"Enter {var_name} ({var_type}): "
        if var_type == "INTEGER":
            return f"{safe_var} = int(input({prompt!r}))"
        if var_type == "DECIMAL":
            return f"{safe_var} = float(input({prompt!r}))"
        if var_type == "BOOLEAN":
            bool_prompt = f"Enter {var_name} (BOOLEAN, true/false): "
            return f"{safe_var} = _rf_parse_bool(input({bool_prompt!r}), {var_name!r})"
        return f"{safe_var} = input({prompt!r})"

    def _track_assignments(
        self,
        stmt: ASTNode,
        assigned_order: List[str],
        definitely_assigned: Set[str],
    ) -> None:
        if isinstance(stmt, AssignmentNode):
            if stmt.target not in assigned_order:
                assigned_order.append(stmt.target)
            definitely_assigned.add(stmt.target)
        elif isinstance(stmt, IfStatementNode):
            then_def: Set[str] = set()
            for s in stmt.then_branch:
                self._collect_branch_assignments(s, assigned_order, then_def)

            branch_def_sets: List[Set[str]] = [then_def]
            for el in stmt.elif_branches:
                el_def: Set[str] = set()
                for s in el.body:
                    self._collect_branch_assignments(s, assigned_order, el_def)
                branch_def_sets.append(el_def)

            if stmt.else_branch:
                else_def: Set[str] = set()
                for s in stmt.else_branch:
                    self._collect_branch_assignments(s, assigned_order, else_def)
                branch_def_sets.append(else_def)
                guaranteed = branch_def_sets[0]
                for sset in branch_def_sets[1:]:
                    guaranteed = guaranteed & sset
                definitely_assigned.update(guaranteed)
        elif isinstance(stmt, WhileStatementNode):
            dummy_def: Set[str] = set()
            for s in stmt.body:
                self._collect_branch_assignments(s, assigned_order, dummy_def)

    def _collect_branch_assignments(
        self,
        stmt: ASTNode,
        assigned_order: List[str],
        branch_def: Set[str],
    ) -> None:
        if isinstance(stmt, AssignmentNode):
            if stmt.target not in assigned_order:
                assigned_order.append(stmt.target)
            branch_def.add(stmt.target)
        elif isinstance(stmt, IfStatementNode):
            self._track_assignments(stmt, assigned_order, branch_def)
        elif isinstance(stmt, WhileStatementNode):
            self._track_assignments(stmt, assigned_order, branch_def)

    def _emit_outputs_section(
        self,
        assigned_order: List[str],
        definitely_assigned: Set[str],
        indent: int = 0,
    ) -> None:
        if not assigned_order:
            return
        self._emit("", indent=indent)
        self._emit("# Rule Outputs", indent=indent)
        for var_name in assigned_order:
            safe_var = self._safe_identifier(var_name)
            label = f"{var_name} ="
            if var_name in definitely_assigned:
                self._emit(f"print({label!r}, {safe_var})", indent=indent)
            else:
                self._emit(f"if {safe_var!r} in locals():", indent=indent)
                self._emit(f"print({label!r}, {safe_var})", indent=indent + 1)

    # ---------------------------------------------------------
    # AST Statement Visitors
    # ---------------------------------------------------------

    def _visit_rule_declaration(
        self,
        node: RuleDeclarationNode,
        initial_defined: List[str],
    ) -> None:
        self._emit(f"# Rule: {node.name}")
        assigned_order: List[str] = []
        definitely_assigned: Set[str] = set(initial_defined)

        for stmt in node.body:
            self._visit_statement(stmt, indent=0)
            self._track_assignments(stmt, assigned_order, definitely_assigned)

        self._emit_outputs_section(assigned_order, definitely_assigned, indent=0)

    def _visit_function_declaration(self, node: FunctionDeclarationNode) -> None:
        func_name = self._safe_identifier(node.name, is_function=True)
        params_formatted: List[str] = []
        for param in node.parameters:
            if not isinstance(param, ParameterNode):
                raise self._error(
                    f"Unsupported parameter AST node '{param.__class__.__name__}' in function '{node.name}'.",
                    node=param,
                )
            params_formatted.append(self._safe_identifier(param.name))

        param_list = ", ".join(params_formatted)
        self._emit(f"def {func_name}({param_list}):")

        if not node.body:
            self._emit("pass", indent=1)
            return

        for stmt in node.body:
            self._visit_statement(stmt, indent=1)

    def _visit_statement(self, stmt: ASTNode, indent: int = 0) -> None:
        if isinstance(stmt, AssignmentNode):
            self._visit_assignment(stmt, indent=indent)
        elif isinstance(stmt, IfStatementNode):
            self._visit_if_statement(stmt, indent=indent)
        elif isinstance(stmt, WhileStatementNode):
            self._visit_while_statement(stmt, indent=indent)
        elif isinstance(stmt, ReturnStatementNode):
            self._visit_return_statement(stmt, indent=indent)
        elif isinstance(stmt, (FunctionCallNode, BinaryOpNode, UnaryOpNode, LiteralNode, IdentifierNode)):
            self._emit(self._visit_expression(stmt), indent=indent)
        elif isinstance(stmt, ElseIfNode):
            raise self._error(
                "Standalone ElseIfNode encountered outside an IfStatementNode.",
                node=stmt,
            )
        elif isinstance(stmt, ParameterNode):
            raise self._error(
                "Standalone ParameterNode encountered outside a FunctionDeclarationNode.",
                node=stmt,
            )
        else:
            raise self._error(
                f"Unsupported AST node '{stmt.__class__.__name__}' during Python code generation.",
                node=stmt,
            )

    def _visit_assignment(self, node: AssignmentNode, indent: int = 0) -> None:
        target = self._safe_identifier(node.target)
        value_expr = self._visit_expression(node.value)
        self._emit(f"{target} = {value_expr}", indent=indent)

    def _visit_if_statement(self, node: IfStatementNode, indent: int = 0) -> None:
        cond_code = self._visit_expression(node.condition)
        self._emit(f"if {cond_code}:", indent=indent)
        self._emit_block(node.then_branch, indent=indent + 1)

        for elif_node in node.elif_branches:
            if not isinstance(elif_node, ElseIfNode):
                raise self._error(
                    f"Expected ElseIfNode in elif_branches, got '{elif_node.__class__.__name__}'.",
                    node=elif_node,
                )
            elif_cond = self._visit_expression(elif_node.condition)
            self._emit(f"elif {elif_cond}:", indent=indent)
            self._emit_block(elif_node.body, indent=indent + 1)

        if node.else_branch:
            self._emit("else:", indent=indent)
            self._emit_block(node.else_branch, indent=indent + 1)

    def _visit_while_statement(self, node: WhileStatementNode, indent: int = 0) -> None:
        cond_code = self._visit_expression(node.condition)
        self._emit(f"while {cond_code}:", indent=indent)
        self._emit("_rf_check_step_limit()", indent=indent + 1)
        for stmt in node.body:
            self._visit_statement(stmt, indent=indent + 1)

    def _visit_return_statement(self, node: ReturnStatementNode, indent: int = 0) -> None:
        expr_code = self._visit_expression(node.expression)
        self._emit(f"return {expr_code}", indent=indent)

    def _emit_block(self, statements: List[ASTNode], indent: int) -> None:
        if not statements:
            self._emit("pass", indent=indent)
            return
        for stmt in statements:
            self._visit_statement(stmt, indent=indent)

    # ---------------------------------------------------------
    # AST Expression Visitors & Precedence Handling
    # ---------------------------------------------------------

    def _get_precedence(self, node: ASTNode) -> int:
        if isinstance(node, BinaryOpNode):
            norm = node.op.upper() if node.op.upper() in ("AND", "OR") else node.op
            return self.BINARY_OP_PRECEDENCE.get(norm, 0)
        if isinstance(node, UnaryOpNode):
            norm = node.op.upper() if node.op.upper() == "NOT" else node.op
            return self.UNARY_OP_PRECEDENCE.get(norm, 0)
        return 8

    def _visit_expression(self, node: ASTNode) -> str:
        if isinstance(node, LiteralNode):
            return self._visit_literal(node)
        if isinstance(node, IdentifierNode):
            return self._safe_identifier(node.name)
        if isinstance(node, FunctionCallNode):
            return self._visit_function_call(node)
        if isinstance(node, UnaryOpNode):
            return self._visit_unary_op(node)
        if isinstance(node, BinaryOpNode):
            return self._visit_binary_op(node)
        raise self._error(
            f"Unsupported AST expression node '{node.__class__.__name__}'.",
            node=node,
        )

    def _visit_literal(self, node: LiteralNode) -> str:
        ltype = str(node.literal_type).upper()
        if ltype == "INTEGER":
            return str(int(node.value))
        if ltype == "DECIMAL":
            return repr(float(node.value))
        if ltype == "STRING":
            return repr(str(node.value))
        if ltype == "BOOLEAN":
            return "True" if bool(node.value) else "False"
        raise self._error(
            f"Unsupported literal type '{node.literal_type}'.",
            node=node,
        )

    def _visit_function_call(self, node: FunctionCallNode) -> str:
        args_code = ", ".join(self._visit_expression(arg) for arg in node.args)
        upper_name = node.name.upper()
        if upper_name in self.BUILTIN_FUNCTION_MAP:
            py_func = self.BUILTIN_FUNCTION_MAP[upper_name]
        else:
            py_func = self._safe_identifier(node.name, is_function=True)
        return f"{py_func}({args_code})"

    def _visit_unary_op(self, node: UnaryOpNode) -> str:
        norm_op = node.op.upper() if node.op.upper() == "NOT" else node.op
        if norm_op not in self.UNARY_OP_PRECEDENCE:
            raise self._error(
                f"Unsupported unary operator '{node.op}'.",
                node=node,
            )
        op_prec = self.UNARY_OP_PRECEDENCE[norm_op]
        operand_code = self._visit_expression(node.operand)
        child_prec = self._get_precedence(node.operand)

        needs_parens = child_prec < op_prec or isinstance(node.operand, UnaryOpNode)
        if needs_parens:
            operand_code = f"({operand_code})"

        if norm_op == "NOT":
            return f"not {operand_code}"
        return f"{norm_op}{operand_code}"

    def _visit_binary_op(self, node: BinaryOpNode) -> str:
        norm_op = node.op.upper() if node.op.upper() in ("AND", "OR") else node.op
        if norm_op not in self.BINARY_OP_MAP:
            raise self._error(
                f"Unsupported binary operator '{node.op}'.",
                node=node,
            )

        parent_prec = self.BINARY_OP_PRECEDENCE[norm_op]
        py_op = self.BINARY_OP_MAP[norm_op]

        left_code = self._visit_expression(node.left)
        right_code = self._visit_expression(node.right)

        left_prec = self._get_precedence(node.left)
        right_prec = self._get_precedence(node.right)

        # Relational operators in Python chain if unparenthesized; preserve left-associative AST
        if norm_op in self.RELATIONAL_OPS:
            if left_prec <= parent_prec:
                left_code = f"({left_code})"
            if right_prec <= parent_prec:
                right_code = f"({right_code})"
        else:
            if left_prec < parent_prec:
                left_code = f"({left_code})"
            if right_prec < parent_prec or (
                right_prec == parent_prec and norm_op in self.NON_ASSOC_RIGHT_OPS
            ):
                right_code = f"({right_code})"

        return f"{left_code} {py_op} {right_code}"

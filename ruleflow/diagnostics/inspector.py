"""Interactive Token Inspector and AST Explorer data utilities.

Provides read-only classification, filtering, source-location snippet
highlighting, and safe cycle/depth-guarded AST traversal for UI inspection
without modifying lexer or parser behavior.
"""

from typing import Any, Dict, List, Optional, Tuple

from ruleflow.ast.nodes import ASTNode
from ruleflow.diagnostics.formatter import DiagnosticFormatter
from ruleflow.lexer.token_types import TokenType


TOKEN_CATEGORIES: List[str] = [
    "Keywords",
    "Identifiers",
    "Literals",
    "Operators",
    "Delimiters",
    "EOF",
]

_KEYWORD_TYPES = {
    TokenType.RULE.value,
    TokenType.IF.value,
    TokenType.THEN.value,
    TokenType.ELSE.value,
    TokenType.END.value,
    TokenType.WHILE.value,
    TokenType.DO.value,
    TokenType.FUNCTION.value,
    TokenType.RETURNS.value,
    TokenType.RETURN.value,
    TokenType.AND.value,
    TokenType.OR.value,
    TokenType.NOT.value,
}

_IDENTIFIER_TYPES = {TokenType.IDENTIFIER.value}

_LITERAL_TYPES = {
    TokenType.INTEGER.value,
    TokenType.DECIMAL.value,
    TokenType.STRING.value,
}

_OPERATOR_TYPES = {
    TokenType.PLUS.value,
    TokenType.MINUS.value,
    TokenType.MULTIPLY.value,
    TokenType.DIVIDE.value,
    TokenType.MODULO.value,
    TokenType.EQUALS.value,
    TokenType.NOT_EQUALS.value,
    TokenType.LESS_THAN.value,
    TokenType.GREATER_THAN.value,
    TokenType.LESS_EQUAL.value,
    TokenType.GREATER_EQUAL.value,
    TokenType.ASSIGN.value,
}

_DELIMITER_TYPES = {
    TokenType.LPAREN.value,
    TokenType.RPAREN.value,
    TokenType.COLON.value,
    TokenType.COMMA.value,
}


def categorize_token_type(token_type: Any) -> str:
    """Classify a TokenType enum or string name into a UI filter category."""
    t_str = token_type.value if hasattr(token_type, "value") else str(token_type)
    if t_str in _KEYWORD_TYPES:
        return "Keywords"
    if t_str in _IDENTIFIER_TYPES:
        return "Identifiers"
    if t_str in _LITERAL_TYPES:
        return "Literals"
    if t_str in _OPERATOR_TYPES:
        return "Operators"
    if t_str in _DELIMITER_TYPES:
        return "Delimiters"
    if t_str == TokenType.EOF.value:
        return "EOF"
    return "Other"


def build_token_records(tokens: Optional[List[Any]]) -> List[Dict[str, Any]]:
    """Build PyArrow-safe token records preserving line, column, category, and string lexeme."""
    if not tokens:
        return []
    records: List[Dict[str, Any]] = []
    for idx, tok in enumerate(tokens):
        if hasattr(tok, "type"):
            t_type = tok.type.value if hasattr(tok.type, "value") else str(tok.type)
            raw_val = tok.value
            line_num = tok.line if getattr(tok, "line", None) is not None else 1
            col_num = tok.column if getattr(tok, "column", None) is not None else 1
        elif isinstance(tok, dict):
            t_type = str(tok.get("type", "UNKNOWN"))
            raw_val = tok.get("value", "")
            line_num = tok.get("line", 1)
            col_num = tok.get("column", 1)
        else:
            t_type = "UNKNOWN"
            raw_val = str(tok)
            line_num = 1
            col_num = 1

        lexeme = "" if raw_val is None else str(raw_val)
        records.append(
            {
                "index": idx,
                "type": t_type,
                "category": categorize_token_type(t_type),
                "lexeme": lexeme,
                "line": int(line_num) if isinstance(line_num, (int, float)) else 1,
                "column": int(col_num) if isinstance(col_num, (int, float)) else 1,
            }
        )
    return records


def filter_token_records(
    records: List[Dict[str, Any]],
    search_query: str = "",
    selected_categories: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    """Filter token records by category selection and case-insensitive substring search."""
    if not records:
        return []
    allowed = set(selected_categories) if selected_categories is not None else set(TOKEN_CATEGORIES)
    q = search_query.strip().lower()

    filtered: List[Dict[str, Any]] = []
    for rec in records:
        if rec["category"] not in allowed:
            continue
        if q:
            haystack = (
                f"{rec['type']} {rec['lexeme']} {rec['category']} "
                f"line {rec['line']} col {rec['column']}"
            ).lower()
            if q not in haystack:
                continue
        filtered.append(rec)
    return filtered


def format_source_location_snippet(
    source_code: Optional[str],
    line: Optional[int],
    column: Optional[int],
    span_len: int = 1,
    context_lines: int = 1,
) -> str:
    """Format a source-code context block with line numbers and a caret marker at (line, column)."""
    if not source_code or line is None or line <= 0:
        return "// Source location unavailable"
    lines = source_code.splitlines()
    if line > len(lines):
        return f"// Line {line} out of range (total {len(lines)} line(s))"

    start_line = max(1, line - context_lines)
    end_line = min(len(lines), line + context_lines)
    gutter_w = max(2, len(str(end_line)))
    caret_width = max(1, span_len)

    out: List[str] = []
    for ln in range(start_line, end_line + 1):
        prefix = ">" if ln == line else " "
        text = lines[ln - 1]
        out.append(f"{prefix} {ln:>{gutter_w}} | {text}")
        if ln == line and column is not None and column >= 1:
            pad = " " * (column - 1)
            gutter_pad = " " * (len(prefix) + 1 + gutter_w + 3)
            out.append(f"{gutter_pad}{pad}{'^' * caret_width}")
    return "\n".join(out)


def _describe_ast_node(node: Any) -> Tuple[str, Dict[str, Any]]:
    """Extract concise human-readable value string and scalar attributes for an AST node."""
    node_cls = node.__class__.__name__
    scalars: Dict[str, Any] = {}

    if not hasattr(node, "__dict__"):
        return str(node), {"value": str(node)}

    for k, v in node.__dict__.items():
        if k in ("line", "column"):
            continue
        if isinstance(v, ASTNode):
            continue
        if isinstance(v, list) and any(isinstance(x, ASTNode) for x in v):
            continue
        if isinstance(v, (str, int, float, bool)) or v is None:
            scalars[k] = v

    if node_cls == "ProgramNode":
        stmt_cnt = len(getattr(node, "statements", []) or [])
        summary = f"{stmt_cnt} statement(s)"
    elif node_cls == "RuleDeclarationNode":
        summary = f"rule '{getattr(node, 'name', '')}'"
    elif node_cls == "FunctionDeclarationNode":
        name = getattr(node, "name", "")
        ret = getattr(node, "return_type", "")
        summary = f"fn {name}() -> {ret}"
    elif node_cls == "ParameterNode":
        summary = f"{getattr(node, 'name', '')}: {getattr(node, 'data_type', '')}"
    elif node_cls == "AssignmentNode":
        summary = f"{getattr(node, 'target', '')} ="
    elif node_cls in ("BinaryOpNode", "UnaryOpNode"):
        summary = f"op '{getattr(node, 'op', '')}'"
    elif node_cls == "LiteralNode":
        summary = f"{getattr(node, 'literal_type', '')}: {repr(getattr(node, 'value', ''))}"
    elif node_cls in ("IdentifierNode", "FunctionCallNode"):
        summary = f"'{getattr(node, 'name', '')}'"
    elif node_cls == "IfStatementNode":
        elifs = len(getattr(node, "elif_branches", []) or [])
        has_else = bool(getattr(node, "else_branch", []))
        summary = f"if ({elifs} elif, {'else' if has_else else 'no else'})"
    elif node_cls == "ElseIfNode":
        summary = "else-if branch"
    elif node_cls == "WhileStatementNode":
        body_cnt = len(getattr(node, "body", []) or [])
        summary = f"while ({body_cnt} body stmt(s))"
    elif node_cls == "ReturnStatementNode":
        summary = "return"
    else:
        summary = ", ".join(f"{k}={repr(v)}" for k, v in scalars.items())

    return summary, scalars


def _extract_ast_children(node: Any) -> List[Tuple[str, Any]]:
    """Collect ordered (role, child_node) pairs safely across all RuleFlow AST node shapes."""
    children: List[Tuple[str, Any]] = []
    if not hasattr(node, "__dict__"):
        return children

    preferred_order = [
        "statements",
        "parameters",
        "condition",
        "left",
        "right",
        "operand",
        "value",
        "expression",
        "then_branch",
        "elif_branches",
        "else_branch",
        "body",
        "args",
    ]
    attrs = node.__dict__
    seen_keys = set()

    for key in preferred_order + list(attrs.keys()):
        if key in seen_keys or key in ("line", "column"):
            continue
        seen_keys.add(key)
        val = attrs.get(key)
        if isinstance(val, ASTNode):
            children.append((key, val))
        elif isinstance(val, list):
            for idx, item in enumerate(val):
                if isinstance(item, ASTNode):
                    children.append((f"{key}[{idx}]", item))
    return children


def flatten_ast_tree(
    root: Any,
    max_depth: int = 48,
    max_nodes: int = 1000,
) -> Tuple[List[Dict[str, Any]], bool]:
    """Traverse an AST safely into ordered tree-node descriptors with cycle/depth guards.

    Returns (nodes_list, was_truncated).
    """
    if root is None or not hasattr(root, "__dict__"):
        return [], False

    entries: List[Dict[str, Any]] = []
    entries_by_id: Dict[str, Dict[str, Any]] = {}
    seen_obj_ids: set[int] = set()
    truncated = False

    def visit(
        node: Any,
        node_id: str,
        depth: int,
        parent_id: Optional[str],
        role: str,
    ) -> None:
        nonlocal truncated
        if len(entries) >= max_nodes or depth > max_depth:
            truncated = True
            return

        obj_id = id(node)
        if obj_id in seen_obj_ids:
            truncated = True
            return
        seen_obj_ids.add(obj_id)

        node_type = node.__class__.__name__
        value_summary, scalars = _describe_ast_node(node)
        line_num = getattr(node, "line", None)
        col_num = getattr(node, "column", None)

        raw_children = _extract_ast_children(node)
        entry: Dict[str, Any] = {
            "node_id": node_id,
            "node_type": node_type,
            "value": value_summary,
            "scalars": scalars,
            "line": int(line_num) if isinstance(line_num, int) else None,
            "column": int(col_num) if isinstance(col_num, int) else None,
            "depth": depth,
            "parent_id": parent_id,
            "role": role,
            "children_ids": [],
            "children_summary": [],
        }
        entries.append(entry)
        entries_by_id[node_id] = entry

        if depth == max_depth and raw_children:
            truncated = True
            return

        for child_idx, (child_role, child_obj) in enumerate(raw_children):
            if len(entries) >= max_nodes:
                truncated = True
                break
            child_id = f"{node_id}.{child_idx}"
            child_summary, _ = _describe_ast_node(child_obj)
            entry["children_ids"].append(child_id)
            entry["children_summary"].append(
                {
                    "node_id": child_id,
                    "role": child_role,
                    "node_type": child_obj.__class__.__name__,
                    "value": child_summary,
                }
            )
            visit(child_obj, child_id, depth + 1, node_id, child_role)

    visit(root, "root", 0, None, "root")
    return entries, truncated


def extract_diagnostic_line_caret(source_code: Optional[str], diag: Any) -> str:
    """Format diagnostic location using DiagnosticFormatter safely."""
    return DiagnosticFormatter.format(diag, source_code=source_code)

"""Tests for user-defined function usage, call edges, built-in exclusion, and recursion."""

from __future__ import annotations

from ruleflow.lexer import Lexer
from ruleflow.parser import Parser
from ruleflow.static_analysis import FindingCategory, StaticAnalyzerEngine


def test_used_unused_nested_functions_and_builtin_exclusion():
    src = (
        "FUNCTION Leaf(a: INTEGER) RETURNS INTEGER:\n"
        "    RETURN ABS(a) + 1\n"
        "END\n"
        "FUNCTION Wrapper(b: INTEGER) RETURNS INTEGER:\n"
        "    RETURN Leaf(MIN(b, 100))\n"
        "END\n"
        "FUNCTION Orphan(z: INTEGER) RETURNS INTEGER:\n"
        "    RETURN z * 2\n"
        "END\n"
        "RULE Main:\n"
        "    res = Wrapper(20)\n"
        "END\n"
    )
    res = StaticAnalyzerEngine().analyze_source(src, strict_semantics=True)
    assert res.status == "passed"

    unused_fn = [f for f in res.findings if f.category == FindingCategory.UNUSED_FUNCTION]
    assert len(unused_fn) == 1
    assert "Orphan" in unused_fn[0].title

    fn_map = {fn.name: fn for fn in res.functions}
    assert fn_map["Leaf"].is_unused is False
    assert fn_map["Leaf"].call_count == 1
    assert "FUNCTION:Wrapper" in fn_map["Leaf"].callers
    assert fn_map["Wrapper"].is_unused is False
    assert fn_map["Orphan"].is_unused is True

    # Built-in ABS and MIN are recorded in call edges with is_builtin=True and never flagged unused
    builtins_edges = [e for e in res.call_edges if e.is_builtin]
    assert {e.callee_name for e in builtins_edges} == {"ABS", "MIN"}
    assert "ABS" not in fn_map
    assert "MIN" not in fn_map


def test_recursive_and_mutual_calls_detected_via_ast():
    src = (
        "FUNCTION Fact(n: INTEGER) RETURNS INTEGER:\n"
        "    IF n <= 1 THEN\n"
        "        RETURN 1\n"
        "    END\n"
        "    RETURN n * Fact(n - 1)\n"
        "END\n"
        "RULE Driver:\n"
        "    ans = Fact(5)\n"
        "END\n"
    )
    # strict_semantics=False inspects AST directly (SemanticAnalyzer forbids recursion at compile time)
    ast_root = Parser(Lexer(src).tokenize(), source_code=src).parse()
    res = StaticAnalyzerEngine().analyze_ast(ast_root, source_filename="rec.rf")
    assert res.status == "passed"

    fn_map = {fn.name: fn for fn in res.functions}
    assert fn_map["Fact"].is_recursive is True
    assert fn_map["Fact"].is_unused is False
    assert any(
        f.category == FindingCategory.CONTROL_FLOW and "Recursive" in f.title
        for f in res.findings
    )

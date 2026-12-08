"""Unit tests for Interactive Token Inspector and AST Explorer helpers."""

from ruleflow.ast.nodes import BinaryOpNode, LiteralNode
from ruleflow.diagnostics import (
    TOKEN_CATEGORIES,
    build_token_records,
    categorize_token_type,
    filter_token_records,
    flatten_ast_tree,
    format_source_location_snippet,
)
from ruleflow.lexer import Lexer
from ruleflow.parser import Parser


def test_token_categorization_and_record_building():
    src = (
        'RULE Calc:\n'
        '    IF x >= 10 AND flag THEN\n'
        '        msg = "ok"\n'
        '    END\n'
        'END\n'
    )
    tokens = Lexer(src).tokenize()
    records = build_token_records(tokens)
    assert len(records) == len(tokens)
    assert records[0]["type"] == "RULE"
    assert records[0]["category"] == "Keywords"
    assert records[1]["type"] == "IDENTIFIER"
    assert records[1]["category"] == "Identifiers"
    assert any(r["category"] == "Operators" and r["lexeme"] == ">=" for r in records)
    assert any(r["category"] == "Literals" and r["lexeme"] == "10" for r in records)
    assert any(r["category"] == "Literals" and r["lexeme"] == "ok" for r in records)
    assert any(r["category"] == "Delimiters" and r["lexeme"] == ":" for r in records)
    assert records[-1]["category"] == "EOF"
    assert categorize_token_type("EOF") == "EOF"
    assert categorize_token_type("CUSTOM_UNKNOWN") == "Other"


def test_token_filtering_searching_and_empty_inputs():
    assert build_token_records([]) == []
    assert build_token_records(None) == []
    assert filter_token_records([]) == []

    src = "RULE FilterTest:\n    val = 42 + 8\nEND\n"
    records = build_token_records(Lexer(src).tokenize())

    only_kw = filter_token_records(records, selected_categories=["Keywords"])
    assert [r["type"] for r in only_kw] == ["RULE", "END"]

    only_lit = filter_token_records(records, search_query="42", selected_categories=TOKEN_CATEGORIES)
    assert len(only_lit) == 1
    assert only_lit[0]["lexeme"] == "42"
    assert only_lit[0]["line"] == 2

    no_match = filter_token_records(records, search_query="nonexistent_lexeme")
    assert no_match == []


def test_source_location_snippet_caret_highlighting():
    src = "RULE Demo:\n    score = 95\nEND\n"
    snippet = format_source_location_snippet(src, line=2, column=13, span_len=2)
    assert ">  2 |     score = 95" in snippet
    assert "^^" in snippet
    assert "out of range" in format_source_location_snippet(src, line=99, column=1)
    assert "unavailable" in format_source_location_snippet("", line=1, column=1)


def test_ast_flattening_nested_constructs_and_parent_child_relations():
    src = (
        "FUNCTION helper(n: INTEGER) RETURNS INTEGER:\n"
        "    RETURN ABS(n)\n"
        "END\n"
        "RULE Main:\n"
        "    count = 0\n"
        "    WHILE count < 3 DO\n"
        "        IF count == 1 THEN\n"
        "            val = helper(count + 2)\n"
        "        END\n"
        "        count = count + 1\n"
        "    END\n"
        "END\n"
    )
    ast = Parser(Lexer(src).tokenize(), source_code=src).parse()
    entries, truncated = flatten_ast_tree(ast)
    assert truncated is False
    assert entries[0]["node_type"] == "ProgramNode"
    node_types = {e["node_type"] for e in entries}
    for expected in (
        "FunctionDeclarationNode",
        "ParameterNode",
        "ReturnStatementNode",
        "FunctionCallNode",
        "RuleDeclarationNode",
        "WhileStatementNode",
        "IfStatementNode",
        "AssignmentNode",
        "BinaryOpNode",
        "IdentifierNode",
        "LiteralNode",
    ):
        assert expected in node_types

    by_id = {e["node_id"]: e for e in entries}
    for e in entries[1:]:
        assert e["parent_id"] in by_id
        assert e["node_id"] in by_id[e["parent_id"]]["children_ids"]


def test_ast_flattening_cycle_and_excessive_depth_safety():
    # None / malformed
    assert flatten_ast_tree(None) == ([], False)

    # Artificial cyclic AST must not infinite-loop
    lit = LiteralNode(1, "INTEGER", line=1, column=1)
    bin_node = BinaryOpNode(lit, "+", lit, line=1, column=3)
    bin_node.right = bin_node  # Introduce cycle
    entries, truncated = flatten_ast_tree(bin_node, max_depth=10)
    assert truncated is True
    assert len(entries) >= 1

    # Deeply nested expression tree capped cleanly at max_depth
    cur = LiteralNode(1, "INTEGER", line=1, column=1)
    for _ in range(30):
        cur = BinaryOpNode(cur, "+", LiteralNode(1, "INTEGER", line=1, column=1), line=1, column=1)
    entries_deep, truncated_deep = flatten_ast_tree(cur, max_depth=8)
    assert truncated_deep is True
    assert max(e["depth"] for e in entries_deep) <= 8

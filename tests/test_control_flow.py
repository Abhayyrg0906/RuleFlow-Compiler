"""Tests for reusable AST Control Flow Graph (CFG) construction."""

from __future__ import annotations

from ruleflow.lexer import Lexer
from ruleflow.parser import Parser
from ruleflow.static_analysis import build_program_cfgs


def test_cfg_decision_points_loops_returns_and_nesting():
    src = (
        "FUNCTION Steps(n: INTEGER) RETURNS INTEGER:\n"
        "    acc = 0\n"
        "    WHILE n > 0 DO\n"
        "        IF n % 2 == 0 THEN\n"
        "            acc = acc + n\n"
        "        ELSE\n"
        "            acc = acc + 1\n"
        "        END\n"
        "        n = n - 1\n"
        "    END\n"
        "    RETURN acc\n"
        "END\n"
    )
    ast_root = Parser(Lexer(src).tokenize(), source_code=src).parse()
    cfgs = build_program_cfgs(ast_root)
    assert len(cfgs) == 1
    cfg = cfgs[0]
    assert cfg.unit_name == "Steps"
    assert cfg.unit_kind == "FUNCTION"
    assert cfg.decision_points == 2  # 1 WHILE + 1 IF
    assert cfg.loop_count == 1
    assert cfg.return_paths == 1
    assert cfg.max_nesting_depth == 2
    assert any(e.label == "LOOP_BACK" for e in cfg.edges)
    assert any(e.label == "RETURN" for e in cfg.edges)

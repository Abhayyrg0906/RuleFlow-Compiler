"""Tests for unreachable statement and provably dead branch detection."""

from __future__ import annotations

from ruleflow.static_analysis import FindingCategory, StaticAnalyzerEngine


def test_unreachable_statement_after_return_inside_function():
    src = (
        "FUNCTION Calc(x: INTEGER) RETURNS INTEGER:\n"
        "    y = x + 1\n"
        "    RETURN y\n"
        "    z = y + 5\n"
        "END\n"
        "RULE Run:\n"
        "    out = Calc(3)\n"
        "END\n"
    )
    res = StaticAnalyzerEngine().analyze_source(
        src,
        source_filename="unr_func.rf",
        strict_semantics=False,
    )
    assert res.status == "passed"

    unr = [f for f in res.findings if f.category == FindingCategory.UNREACHABLE_CODE]
    assert len(unr) == 1
    assert unr[0].unit_name == "Calc"
    assert unr[0].line == 4


def test_nested_if_else_termination_and_valid_else_preservation():
    src = (
        "FUNCTION Classify(n: INTEGER) RETURNS STRING:\n"
        "    IF n > 0 THEN\n"
        '        RETURN "Positive"\n'
        "    ELSE\n"
        '        RETURN "NonPositive"\n'
        "    END\n"
        '    fallback = "NeverRuns"\n'
        "    RETURN fallback\n"
        "END\n"
        "RULE ValidBranch:\n"
        "    IF val > 10 THEN\n"
        "        res = 1\n"
        "    ELSE\n"
        "        res = 2\n"
        "    END\n"
        "END\n"
    )
    res = StaticAnalyzerEngine().analyze_source(
        src,
        input_types={"val": "INTEGER"},
        strict_semantics=True,
    )
    assert res.status == "passed"

    unr = [f for f in res.findings if f.category == FindingCategory.UNREACHABLE_CODE]
    assert len(unr) == 2  # both fallback assignment and trailing RETURN
    assert {f.line for f in unr} == {7, 8}
    assert all(f.unit_name == "Classify" for f in unr)


def test_loops_not_assumed_to_execute_or_terminate_and_dead_constant_branch():
    src = (
        "FUNCTION PartialLoop(n: INTEGER) RETURNS INTEGER:\n"
        "    WHILE n > 0 DO\n"
        "        RETURN n\n"
        "    END\n"
        "    RETURN 0\n"
        "END\n"
        "RULE DeadBranches:\n"
        "    IF FALSE THEN\n"
        "        never_set = 1\n"
        "    END\n"
        "    WHILE FALSE DO\n"
        "        dead_loop = 2\n"
        "    END\n"
        "    out = PartialLoop(3)\n"
        "END\n"
    )
    res = StaticAnalyzerEngine().analyze_source(
        src,
        source_filename="partial_loop.rf",
        strict_semantics=False,
    )
    assert res.status == "passed"

    # RETURN 0 after WHILE is still reachable because WHILE may execute 0 times
    unr_in_partial = [
        f
        for f in res.findings
        if f.unit_name == "PartialLoop" and f.category == FindingCategory.UNREACHABLE_CODE
    ]
    assert unr_in_partial == []

    dead_branches = [f for f in res.findings if f.category == FindingCategory.DEAD_CODE]
    assert len(dead_branches) == 2

"""Tests for cyclomatic complexity calculation and project-defined thresholds."""

from __future__ import annotations

from ruleflow.static_analysis import ComplexityThresholds, StaticAnalyzerEngine


def test_cyclomatic_complexity_across_constructs():
    src = (
        "FUNCTION Straight(a: INTEGER) RETURNS INTEGER:\n"
        "    RETURN a + 1\n"
        "END\n"
        "FUNCTION OneIf(a: INTEGER) RETURNS INTEGER:\n"
        "    IF a > 0 THEN\n"
        "        RETURN 1\n"
        "    END\n"
        "    RETURN 0\n"
        "END\n"
        "FUNCTION ElifChain(a: INTEGER) RETURNS INTEGER:\n"
        "    res = 0\n"
        "    IF a > 10 THEN\n"
        "        res = 2\n"
        "    ELSE IF a > 5 THEN\n"
        "        res = 1\n"
        "    ELSE\n"
        "        res = 0\n"
        "    END\n"
        "    RETURN res\n"
        "END\n"
        "FUNCTION LoopOnly(n: INTEGER) RETURNS INTEGER:\n"
        "    s = 0\n"
        "    WHILE n > 0 DO\n"
        "        s = s + n\n"
        "        n = n - 1\n"
        "    END\n"
        "    RETURN s\n"
        "END\n"
        "RULE NestedRule:\n"
        "    IF score >= 80 AND bonus > 0 THEN\n"
        "        WHILE extra > 0 DO\n"
        "            IF extra == 1 OR extra == 2 THEN\n"
        "                out = 10\n"
        "            END\n"
        "            extra = extra - 1\n"
        "        END\n"
        "    END\n"
        "    r1 = Straight(1)\n"
        "    r2 = OneIf(1)\n"
        "    r3 = ElifChain(1)\n"
        "    r4 = LoopOnly(1)\n"
        "END\n"
    )
    res = StaticAnalyzerEngine(
        thresholds=ComplexityThresholds(low_max=2, moderate_max=3, high_max=6),
    ).analyze_source(
        src,
        input_types={"score": "INTEGER", "bonus": "INTEGER", "extra": "INTEGER"},
        strict_semantics=True,
    )
    assert res.status == "passed"
    by_name = {m.unit_name: m for m in res.complexity_metrics}

    assert by_name["Straight"].complexity == 1
    assert by_name["Straight"].classification == "Low"
    assert by_name["OneIf"].complexity == 2
    assert by_name["ElifChain"].complexity == 3
    assert by_name["ElifChain"].classification == "Moderate"
    assert by_name["LoopOnly"].complexity == 2
    assert by_name["NestedRule"].complexity == 4  # 1 base + 2 IFs + 1 WHILE
    assert by_name["NestedRule"].max_nesting_depth == 3
    assert by_name["NestedRule"].boolean_operator_count == 2  # AND + OR
    assert by_name["NestedRule"].classification == "High"

    # With optional boolean decision operator counting enabled
    res_bool = StaticAnalyzerEngine(include_boolean_operators_in_complexity=True).analyze_source(
        src,
        input_types={"score": "INTEGER", "bonus": "INTEGER", "extra": "INTEGER"},
        strict_semantics=True,
    )
    by_name_bool = {m.unit_name: m for m in res_bool.complexity_metrics}
    assert by_name_bool["NestedRule"].complexity == 6  # 4 + 2 boolean ops

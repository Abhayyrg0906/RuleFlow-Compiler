"""Tests for variable, parameter, scope-isolation, and overwrite-before-read analysis."""

from __future__ import annotations

from ruleflow.static_analysis import FindingCategory, FindingSeverity, StaticAnalyzerEngine


def test_assigned_but_never_read_and_external_input_exclusion():
    src = (
        "RULE Evaluate:\n"
        "    unused_local = 42\n"
        "    final_score = input_score + 10\n"
        "END\n"
    )
    res = StaticAnalyzerEngine().analyze_source(
        src,
        input_types={"input_score": "INTEGER"},
        strict_semantics=True,
    )
    assert res.status == "passed"

    by_title = {f.title: f for f in res.findings}
    assert "Variable 'unused_local' assigned but never read" in by_title
    # Externally supplied input_score was read, never flagged as unused
    assert not any("input_score" in f.title for f in res.findings)


def test_variables_used_in_expression_condition_and_nested_block_not_flagged():
    src = (
        "RULE Nested:\n"
        "    base = seed * 2\n"
        "    bonus = 5\n"
        "    IF base >= 10 THEN\n"
        "        WHILE bonus > 0 DO\n"
        "            base = base + bonus\n"
        "            bonus = bonus - 1\n"
        "        END\n"
        "    END\n"
        "    out = base\n"
        "END\n"
    )
    res = StaticAnalyzerEngine().analyze_source(
        src,
        input_types={"seed": "INTEGER"},
        strict_semantics=True,
    )
    assert res.status == "passed"
    assert not any(
        f.category in (FindingCategory.UNUSED_VARIABLE, FindingCategory.UNUSED_PARAMETER)
        and "'base'" in f.title or "'bonus'" in f.title or "'seed'" in f.title
        for f in res.findings
    )


def test_function_used_and_unused_parameters():
    src = (
        "FUNCTION Compute(used_p: INTEGER, unused_p: INTEGER) RETURNS INTEGER:\n"
        "    local_dead = 99\n"
        "    RETURN used_p * 3\n"
        "END\n"
        "RULE Main:\n"
        "    out = Compute(4, 10)\n"
        "END\n"
    )
    res = StaticAnalyzerEngine().analyze_source(src, strict_semantics=True)
    assert res.status == "passed"

    param_findings = [f for f in res.findings if f.category == FindingCategory.UNUSED_PARAMETER]
    assert len(param_findings) == 1
    assert "unused_p" in param_findings[0].title
    assert param_findings[0].severity == FindingSeverity.WARNING

    local_unused = [
        f
        for f in res.findings
        if f.category == FindingCategory.UNUSED_VARIABLE and f.unit_name == "Compute"
    ]
    assert len(local_unused) == 1
    assert "local_dead" in local_unused[0].title
    assert local_unused[0].severity == FindingSeverity.WARNING


def test_variable_shadowing_and_separate_scopes():
    src = (
        "FUNCTION Helper(x: INTEGER) RETURNS INTEGER:\n"
        "    RETURN x + 1\n"
        "END\n"
        "RULE FirstRule:\n"
        "    shared_name = 10\n"
        "    used_here = shared_name + Helper(5)\n"
        "END\n"
        "RULE SecondRule:\n"
        "    shared_name = 20\n"
        "END\n"
    )
    res = StaticAnalyzerEngine().analyze_source(src, strict_semantics=True)
    assert res.status == "passed"

    # SecondRule assigns shared_name without reading it, even though FirstRule read its own shared_name
    second_rule_unused = [
        f
        for f in res.findings
        if f.unit_name == "SecondRule" and f.category == FindingCategory.UNUSED_VARIABLE
    ]
    assert len(second_rule_unused) == 1
    assert "shared_name" in second_rule_unused[0].title
    # Helper's parameter x and FirstRule's shared_name were read cleanly
    assert not any(f.unit_name == "Helper" and f.category == FindingCategory.UNUSED_PARAMETER for f in res.findings)


def test_variable_overwritten_before_read():
    src = (
        "RULE Overwrite:\n"
        "    tmp = 10\n"
        "    tmp = 25\n"
        "    result = tmp + 1\n"
        "END\n"
    )
    res = StaticAnalyzerEngine().analyze_source(src, strict_semantics=True)
    assert res.status == "passed"

    overwrites = [
        f
        for f in res.findings
        if f.category == FindingCategory.UNUSED_VARIABLE and "overwritten before read" in f.title.lower()
    ]
    assert len(overwrites) == 1
    assert overwrites[0].line == 2
    assert overwrites[0].severity == FindingSeverity.WARNING

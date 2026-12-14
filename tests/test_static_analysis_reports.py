"""Tests for static analysis JSON/Markdown serialization and invalid-source reports."""

from __future__ import annotations

import json

from ruleflow.static_analysis import (
    FindingCategory,
    FindingSeverity,
    StaticAnalyzerEngine,
    format_static_analysis_json,
    format_static_analysis_markdown,
)


def test_json_and_markdown_reports_and_empty_findings():
    # Program where every parameter and input variable is read (yields truly 0 findings)
    clean_src = (
        "FUNCTION Double(n: INTEGER) RETURNS INTEGER:\n"
        "    RETURN n * 2\n"
        "END\n"
        "RULE Clean:\n"
        "    x = Double(x)\n"
        "END\n"
    )
    clean_res = StaticAnalyzerEngine().analyze_source(
        clean_src,
        input_types={"x": "INTEGER"},
        source_filename="clean.rf",
    )
    assert clean_res.status == "passed"
    assert clean_res.findings == []

    json_payload = json.loads(format_static_analysis_json(clean_res))
    assert json_payload["source_filename"] == "clean.rf"
    assert json_payload["status"] == "passed"
    assert json_payload["summary"]["total_findings"] == 0

    md_text = format_static_analysis_markdown(clean_res)
    assert "# RuleFlow Static Analysis Report" in md_text
    assert "## Cyclomatic Complexity" in md_text
    assert "No static analysis findings or issues were detected." in md_text

    # Single-branch rule with helper call remains error-free
    func_clean_src = (
        "FUNCTION Inc(v: INTEGER) RETURNS INTEGER:\n"
        "    RETURN v + 1\n"
        "END\n"
        "RULE CallOnly:\n"
        "    IF Inc(5) > 0 THEN\n"
        "        flag = TRUE\n"
        "    END\n"
        "END\n"
    )
    r2 = StaticAnalyzerEngine().analyze_source(func_clean_src, source_filename="ok.rf")
    assert all(f.severity != FindingSeverity.ERROR for f in r2.findings)


def test_invalid_source_blocked_report():
    bad_src = "RULE Broken:\n    a = 10 @ 2\nEND\n"
    res = StaticAnalyzerEngine().analyze_source(bad_src, source_filename="broken.rf")
    assert res.status == "blocked"
    assert res.compile_error_stage == "Lexical Analysis"
    assert len(res.compile_diagnostics) >= 1

    md_blocked = format_static_analysis_markdown(res)
    assert "Compilation Gate Blocker" in md_blocked
    json_blocked = json.loads(format_static_analysis_json(res))
    assert json_blocked["status"] == "blocked"

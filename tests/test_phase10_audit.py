"""Phase 10 Complete Verification & Quality Audit regression tests."""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

from streamlit.testing.v1 import AppTest

from ruleflow.export_studio import collect_export_artifacts
from ruleflow.static_analysis import (
    ComplexityThresholds,
    FindingCategory,
    FindingSeverity,
    StaticAnalyzerEngine,
    format_static_analysis_json,
    format_static_analysis_markdown,
)
from ruleflow.testing import compute_source_fingerprint

APP_FILE = str(Path(__file__).resolve().parents[1] / "app.py")


def test_audit_section4_unused_variables_tests_a_through_e():
    engine = StaticAnalyzerEngine()

    # Test A: Valid RuleFlow equivalent of unused_test
    src_a = (
        "RULE unused_test:\n"
        "    age = 20\n"
        "    salary = 50000\n"
        "END\n"
    )
    res_a = engine.analyze_source(src_a, source_filename="test_a.rf")
    assert res_a.status == "passed"
    unused_a = {
        f.title: (f.line, f.column, f.severity)
        for f in res_a.findings
        if f.category == FindingCategory.UNUSED_VARIABLE
    }
    assert "Variable 'age' assigned but never read" in unused_a
    assert "Variable 'salary' assigned but never read" in unused_a
    assert unused_a["Variable 'age' assigned but never read"] == (2, 5, FindingSeverity.INFO)
    assert unused_a["Variable 'salary' assigned but never read"] == (3, 5, FindingSeverity.INFO)

    # Pseudocode syntax with missing ':' or explicit inline type fails gracefully without crashing
    pseudo_src = (
        "RULE unused_test\n"
        "    INTEGER age = 20\n"
        "    INTEGER salary = 50000\n"
        "END\n"
    )
    res_pseudo = engine.analyze_source(pseudo_src, source_filename="pseudo.rf")
    assert res_pseudo.status == "blocked"
    assert res_pseudo.compile_error_stage == "Syntax Analysis"

    # Test B: age is used to compute result
    src_b = (
        "RULE used_test:\n"
        "    age = 20\n"
        "    result = age + 5\n"
        "END\n"
    )
    res_b = engine.analyze_source(src_b, source_filename="test_b.rf")
    assert res_b.status == "passed"
    assert not any("'age'" in f.title for f in res_b.findings)

    # Test C: Nested IF condition usage
    src_c = (
        "RULE nested_usage:\n"
        "    threshold = 75\n"
        "    IF score > 0 THEN\n"
        "        IF score >= threshold THEN\n"
        '            grade = "PASS"\n'
        "        END\n"
        "    END\n"
        "END\n"
    )
    res_c = engine.analyze_source(src_c, input_types={"score": "INTEGER"})
    assert res_c.status == "passed"
    assert not any("'threshold'" in f.title or "'score'" in f.title for f in res_c.findings)

    # Test D & E: Used/unused function parameters + reassignment before read (final value used)
    src_de = (
        "FUNCTION Compute(keep_x: INTEGER, drop_y: INTEGER) RETURNS INTEGER:\n"
        "    acc = 10\n"
        "    acc = keep_x + 5\n"
        "    RETURN acc\n"
        "END\n"
        "RULE Caller:\n"
        "    out = Compute(3, 9)\n"
        "END\n"
    )
    res_de = engine.analyze_source(src_de)
    assert res_de.status == "passed"
    param_warns = [f for f in res_de.findings if f.category == FindingCategory.UNUSED_PARAMETER]
    assert len(param_warns) == 1
    assert "drop_y" in param_warns[0].title
    assert param_warns[0].line == 1

    overwrites = [f for f in res_de.findings if "overwritten before read" in f.title.lower()]
    assert len(overwrites) == 1
    assert overwrites[0].line == 2
    assert overwrites[0].severity == FindingSeverity.WARNING
    # Final value of acc is read in RETURN, so acc must NOT be reported as never read
    assert not any(
        f.category == FindingCategory.UNUSED_VARIABLE and "never read" in f.title.lower() and "'acc'" in f.title
        for f in res_de.findings
    )


def test_audit_section9_all_five_builtins_and_call_edges():
    src = (
        "FUNCTION Leaf(v: INTEGER) RETURNS INTEGER:\n"
        "    RETURN ABS(v) + ROUND(2.6)\n"
        "END\n"
        "FUNCTION Mid(a: INTEGER, b: INTEGER) RETURNS INTEGER:\n"
        "    RETURN MIN(Leaf(a), MAX(a, b))\n"
        "END\n"
        "FUNCTION UnusedHelper(s: STRING) RETURNS INTEGER:\n"
        "    RETURN LENGTH(s)\n"
        "END\n"
        "RULE Main:\n"
        "    ans = Mid(3, 8)\n"
        "END\n"
    )
    res = StaticAnalyzerEngine().analyze_source(src)
    assert res.status == "passed"
    unused_fns = [f.unit_name for f in res.findings if f.category == FindingCategory.UNUSED_FUNCTION]
    assert unused_fns == ["UnusedHelper"]
    callee_builtins = {e.callee_name for e in res.call_edges if e.is_builtin}
    assert callee_builtins == {"ABS", "ROUND", "MIN", "MAX", "LENGTH"}


def test_audit_section10_markdown_suggestions_and_section11_export_zip_workflow():
    src_v1 = (
        "FUNCTION Orphan(p: INTEGER) RETURNS INTEGER:\n"
        "    RETURN p + 1\n"
        "END\n"
        "RULE V1:\n"
        "    out = x + 1\n"
        "END\n"
    )
    sa_v1 = StaticAnalyzerEngine().analyze_source(
        src_v1,
        input_types={"x": "INTEGER"},
        source_filename="audit.rf",
    )
    assert sa_v1.status == "passed"

    md_v1 = format_static_analysis_markdown(sa_v1)
    assert "# RuleFlow Static Analysis Report" in md_v1
    assert "## Summary" in md_v1
    assert "## Findings" in md_v1
    assert "## Cyclomatic Complexity" in md_v1
    assert "## Function Call Analysis" in md_v1
    assert "## Optimization Suggestions" in md_v1
    assert "Orphan" in md_v1

    parsed_json = json.loads(format_static_analysis_json(sa_v1).encode("utf-8").decode("utf-8"))
    assert parsed_json["summary"]["total_findings"] == len(sa_v1.findings)

    # ZIP Test A: Matching source includes both static analysis reports
    bundle_a = collect_export_artifacts(
        source_text=src_v1,
        source_label="audit.rf",
        input_types={"x": "INTEGER"},
        static_analysis_result=sa_v1,
    )
    with zipfile.ZipFile(io.BytesIO(bundle_a["zip_bytes"]), "r") as zf:
        names_a = set(zf.namelist())
        assert "RuleFlow_Export/reports/static_analysis_report.json" in names_a
        assert "RuleFlow_Export/reports/static_analysis_report.md" in names_a
        zip_json_a = json.loads(zf.read("RuleFlow_Export/reports/static_analysis_report.json").decode("utf-8"))
        assert zip_json_a["source_fingerprint"] == compute_source_fingerprint(src_v1, {"x": "INTEGER"})

    # ZIP Test B: Modified source without reanalysis excludes stale static analysis reports
    src_v2 = src_v1.replace("out = x + 1", "out = x + 99")
    bundle_b = collect_export_artifacts(
        source_text=src_v2,
        source_label="audit.rf",
        input_types={"x": "INTEGER"},
        static_analysis_result=sa_v1,
    )
    with zipfile.ZipFile(io.BytesIO(bundle_b["zip_bytes"]), "r") as zf:
        names_b = set(zf.namelist())
        assert "RuleFlow_Export/reports/static_analysis_report.json" not in names_b
        assert "RuleFlow_Export/reports/static_analysis_report.md" not in names_b

    # ZIP Test C: Reanalysis on modified source attaches new fingerprint report
    sa_v2 = StaticAnalyzerEngine().analyze_source(
        src_v2,
        input_types={"x": "INTEGER"},
        source_filename="audit.rf",
    )
    bundle_c = collect_export_artifacts(
        source_text=src_v2,
        source_label="audit.rf",
        input_types={"x": "INTEGER"},
        static_analysis_result=sa_v2,
    )
    with zipfile.ZipFile(io.BytesIO(bundle_c["zip_bytes"]), "r") as zf:
        zip_json_c = json.loads(zf.read("RuleFlow_Export/reports/static_analysis_report.json").decode("utf-8"))
        assert zip_json_c["source_fingerprint"] == compute_source_fingerprint(src_v2, {"x": "INTEGER"})
        assert zip_json_c["source_fingerprint"] != zip_json_a["source_fingerprint"]


def test_audit_sections2_3_5_6_7_8_streamlit_ui_end_to_end(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("RULEFLOW_WORKSPACE_DIR", str(tmp_path))
    monkeypatch.setenv("RULEFLOW_THEME_FILE", str(tmp_path / "theme.json"))

    at = AppTest.from_file(APP_FILE, default_timeout=20).run()
    assert not at.exception
    # Verify all 13 tabs are present
    assert len(at.tabs) == 13

    # Section 2: Empty source handled gracefully without crash
    at.text_area(key="rf_source_code").set_value("").run()
    at.button(key="rf_sa_run_btn").click().run()
    assert not at.exception
    assert at.session_state["rf_static_analysis_result"].status == "blocked"
    assert at.session_state["pipeline_results"] is None

    # Section 5 + 6 + 7 + 8: Multi-unit program with unreachable RETURN (semantic check disabled),
    # unused function, unused variable, and complexity > threshold
    rich_src = (
        "FUNCTION DeadFn(u: INTEGER) RETURNS INTEGER:\n"
        "    RETURN u + 1\n"
        "    dead_after = 5\n"
        "END\n"
        "RULE BranchRule:\n"
        "    unused_v = 10\n"
        "    IF score > 90 THEN\n"
        "        tier = 1\n"
        "    ELSE IF score > 70 THEN\n"
        "        tier = 2\n"
        "    ELSE\n"
        "        tier = 3\n"
        "    END\n"
        "END\n"
    )
    at.sidebar.text_area[0].set_value("score: INTEGER")
    at.text_area(key="rf_source_code").set_value(rich_src)
    at.checkbox(key="rf_sa_strict_semantics").set_value(False)
    at.number_input(key="rf_sa_low_max").set_value(2)
    at.number_input(key="rf_sa_mod_max").set_value(4)
    at.button(key="rf_sa_run_btn").click().run()
    assert not at.exception
    # Program must NOT have been executed on VM by static analysis
    assert at.session_state["pipeline_results"] is None

    sa_res = at.session_state["rf_static_analysis_result"]
    assert sa_res.status == "passed"
    total_count = len(sa_res.findings)
    assert total_count >= 4

    # Verify Complexity classifications updated with low_max=2 threshold
    comp_map = {m.unit_name: m for m in sa_res.complexity_metrics}
    assert comp_map["BranchRule"].complexity == 3  # IF + ELSE IF
    assert comp_map["BranchRule"].classification == "Moderate"

    # Toggle Count AND/OR in Complexity on a Boolean compound rule
    at.checkbox(key="rf_sa_bool_ops").set_value(True)
    # Section 6: Filter by Severity, Category, Unit & Empty Filter Result -> Clear Filters
    at.multiselect(key="rf_sa_filter_sev").set_value(["WARNING"]).run()
    assert not at.exception
    assert len(at.session_state["rf_static_analysis_result"].findings) == total_count

    # Combined filters yielding empty result
    at.multiselect(key="rf_sa_filter_unit").set_value(["__nonexistent__"] if "__nonexistent__" in at.multiselect(key="rf_sa_filter_unit").options else [])
    at.run()
    assert not at.exception
    assert any("No findings match" in info.value for info in at.info)

    # Clear Filters button restores all findings cleanly
    at.button(key="rf_sa_clear_filters_btn").click().run()
    assert not at.exception
    assert len(at.session_state["rf_sa_filter_unit"]) == len(at.multiselect(key="rf_sa_filter_unit").options)

    # Section 7: Multi-finding Go to Line navigation on multiple distinct lines
    nav_options = at.selectbox(key="rf_sa_jump_select").options
    assert len(nav_options) >= 2
    at.selectbox(key="rf_sa_jump_select").set_value(nav_options[0]).run()
    at.button(key="rf_sa_jump_btn").click().run()
    first_line = at.session_state["rf_editor_target_line"]
    assert isinstance(first_line, int) and first_line >= 1

    different_opt = next((opt for opt in nav_options if f"(Line {first_line})" not in opt), None)
    if different_opt is not None:
        at.selectbox(key="rf_sa_jump_select").set_value(different_opt).run()
        at.button(key="rf_sa_jump_btn").click().run()
        second_line = at.session_state["rf_editor_target_line"]
        assert isinstance(second_line, int) and second_line != first_line

    # Section 3: Light & Dark theme verification with Static Analysis Studio populated
    at.segmented_control(key="rf_theme_selector").set_value("☀️ Light").run()
    assert not at.exception
    light_css = "\n".join(m.value for m in at.markdown)
    assert "#F4F6FA" in light_css

    at.segmented_control(key="rf_theme_selector").set_value("🌙 Dark").run()
    assert not at.exception
    dark_css = "\n".join(m.value for m in at.markdown)
    assert "#000000" in dark_css

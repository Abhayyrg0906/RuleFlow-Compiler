"""End-to-end Static Analyzer Engine, Export Studio integration, and Streamlit UI tests."""

from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

from ruleflow.export_studio import collect_export_artifacts
from ruleflow.static_analysis import FindingCategory, StaticAnalyzerEngine
from ruleflow.workspace import WorkspaceManager

APP_FILE = str(Path(__file__).resolve().parents[1] / "app.py")


def test_static_analysis_suggestions_and_export_studio_fingerprint_gating():
    src = (
        "FUNCTION Helper(used_a: INTEGER, dead_param: INTEGER) RETURNS INTEGER:\n"
        "    RETURN used_a * 2\n"
        "    dead_after = 123\n"
        "END\n"
        "RULE Main:\n"
        "    out = Helper(10, 20)\n"
        "END\n"
    )
    sa_res = StaticAnalyzerEngine().analyze_source(
        src,
        source_filename="sample.rf",
        strict_semantics=False,
    )
    assert sa_res.status == "passed"
    assert any(f.category == FindingCategory.UNUSED_PARAMETER for f in sa_res.findings)
    assert any(f.category == FindingCategory.UNREACHABLE_CODE for f in sa_res.findings)
    suggestions = [f for f in sa_res.findings if f.category == FindingCategory.OPTIMIZATION_SUGGESTION]
    assert len(suggestions) >= 2
    assert all("Identified:" in s.description and "Why it matters:" in s.description for s in suggestions)

    # Export Studio includes static analysis reports when fingerprint matches
    bundle_fresh = collect_export_artifacts(
        source_text=src,
        source_label="sample.rf",
        input_types={},
        static_analysis_result=sa_res,
    )
    assert "RuleFlow_Export/reports/static_analysis_report.json" in bundle_fresh["zip_paths"]
    assert "RuleFlow_Export/reports/static_analysis_report.md" in bundle_fresh["zip_paths"]

    # Export Studio omits stale static analysis reports after source change
    bundle_stale = collect_export_artifacts(
        source_text=src + "\n// edited\n",
        source_label="sample.rf",
        input_types={},
        static_analysis_result=sa_res,
    )
    assert "RuleFlow_Export/reports/static_analysis_report.json" not in bundle_stale["zip_paths"]


def test_ui_static_analysis_studio_valid_invalid_stale_workspace_and_themes(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("RULEFLOW_WORKSPACE_DIR", str(tmp_path))
    monkeypatch.setenv("RULEFLOW_THEME_FILE", str(tmp_path / "theme.json"))

    mgr = WorkspaceManager(tmp_path)
    proj = mgr.create_project(
        name="SA Demo",
        initial_filename="analyze_me.rf",
        initial_source=(
            "FUNCTION UnusedFn(p: INTEGER) RETURNS INTEGER:\n"
            "    RETURN p + 1\n"
            "END\n"
            "RULE Demo:\n"
            "    IF x >= 10 THEN\n"
            "        res = 1\n"
            "    ELSE\n"
            "        res = 2\n"
            "    END\n"
            "END\n"
        ),
        input_types={"x": "INTEGER"},
        runtime_values={"x": 12},
        raw_inputs_text="x: INTEGER",
        raw_values_text="x = 12",
    )

    at = AppTest.from_file(APP_FILE, default_timeout=20).run()
    assert not at.exception

    # Open Workspace project and run Static Analysis without executing VM
    at.button(key="rf_ws_open_proj_btn").click().run()
    assert at.session_state["rf_active_project_id"] == proj.project_id
    assert at.session_state["pipeline_results"] is None

    at.button(key="rf_sa_run_btn").click().run()
    assert not at.exception
    # Static analysis never executes the VM program on its own
    assert at.session_state["pipeline_results"] is None
    sa_res = at.session_state["rf_static_analysis_result"]
    assert sa_res is not None
    assert sa_res.status == "passed"
    assert any(f.category == FindingCategory.UNUSED_FUNCTION for f in sa_res.findings)

    # Finding jump navigates editor target line cleanly
    at.button(key="rf_sa_jump_btn").click().run()
    assert at.session_state["rf_editor_target_line"] is not None

    # Editing source automatically invalidates stale static analysis results
    at.text_area(key="rf_source_code").set_value("RULE BadLex:\n    a = 10 @ 2\nEND\n").run()
    assert at.session_state["rf_static_analysis_result"] is None

    # Invalid source handled gracefully without app crash
    at.button(key="rf_sa_run_btn").click().run()
    assert not at.exception
    sa_blocked = at.session_state["rf_static_analysis_result"]
    assert sa_blocked is not None
    assert sa_blocked.status == "blocked"
    assert sa_blocked.compile_error_stage == "Lexical Analysis"

    # Verify Light and Dark themes render cleanly
    at.segmented_control(key="rf_theme_selector").set_value("☀️ Light").run()
    assert not at.exception
    at.segmented_control(key="rf_theme_selector").set_value("🌙 Dark").run()
    assert not at.exception

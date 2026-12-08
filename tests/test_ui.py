"""Automated UI Integration and Regression Tests for RuleFlow Compiler Studio.

Uses Streamlit's official AppTest framework to verify UI rendering,
state transitions, compiler pipeline stages, and diagnostic displays.
"""

import pytest
from pathlib import Path
from streamlit.testing.v1 import AppTest

APP_FILE = str(Path(__file__).parent.parent / "app.py")


def test_ui_initial_state():
    """Verify that the initial application loads with dark IDE components and zero exceptions."""
    at = AppTest.from_file(APP_FILE, default_timeout=10)
    at.run()
    assert len(at.exception) == 0
    assert len(at.button) >= 2
    button_labels = [b.label for b in at.button]
    assert "⚡ Run Compiler Pipeline" in button_labels
    assert "🔄 Reset State" in button_labels


def test_ui_compile_default_program():
    """Verify compiling the default SampleRule program through all 7 pipeline stages."""
    at = AppTest.from_file(APP_FILE, default_timeout=10)
    at.run()
    # Click Compile & Execute
    at.button[0].click().run()
    assert len(at.exception) == 0

    # Verify metrics
    metrics = {m.label: m.value for m in at.metric}
    assert "Total Tokens Emitted" in metrics
    assert "Root AST Node" in metrics
    assert "Rules Parsed" in metrics
    assert int(metrics["Rules Parsed"]) >= 1
    assert "Execution Result" in metrics
    assert metrics["Execution Result"] == "SUCCESS"
    assert "Total VM Steps" in metrics
    assert int(metrics["Total VM Steps"]) > 0


def test_ui_compile_while_loop_example():
    """Verify compiling while_loop.rf and observing VM iteration metrics."""
    at = AppTest.from_file(APP_FILE, default_timeout=10)
    at.run()
    at.sidebar.selectbox[0].select("while_loop.rf").run()
    at.button[0].click().run()
    assert len(at.exception) == 0

    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Execution Result"] == "SUCCESS"
    assert int(metrics["Total VM Steps"]) > 5


def test_ui_compile_error_example_diagnostics():
    """Verify that compiling an invalid program halts the pipeline and displays diagnostics."""
    at = AppTest.from_file(APP_FILE, default_timeout=10)
    at.run()
    at.sidebar.selectbox[0].select("undefined_variable_error.rf").run()
    at.button[0].click().run()
    assert len(at.exception) == 0

    # Ensure pipeline results captured failed stage
    pipeline_res = at.session_state["pipeline_results"]
    assert pipeline_res["failed_stage"] == 2  # Semantic analysis
    assert len(pipeline_res["diagnostics"]) >= 1
    diag = pipeline_res["diagnostics"][0]
    assert diag.code == "SEM001"
    assert "attendance" in diag.suggestion


def test_ui_reset_button():
    """Verify clicking the Reset State button clears the compiler session state."""
    at = AppTest.from_file(APP_FILE, default_timeout=10)
    at.run()
    at.button[0].click().run()
    assert at.session_state["pipeline_results"] is not None

    # Click Reset button
    at.button[1].click().run()
    assert at.session_state["pipeline_results"] is None


def test_ui_compile_optimization_example():
    """Verify compiling arithmetic_folding.rf demonstrates constant folding and instruction reduction."""
    at = AppTest.from_file(APP_FILE, default_timeout=10)
    at.run()
    at.sidebar.selectbox[0].select("arithmetic_folding.rf").run()
    at.button[0].click().run()
    assert len(at.exception) == 0

    metrics = {m.label: m.value for m in at.metric}
    assert "Raw TAC Instructions" in metrics
    assert "Optimized Instructions" in metrics
    assert "Instructions Eliminated" in metrics
    raw = int(metrics["Raw TAC Instructions"])
    opt = int(metrics["Optimized Instructions"])
    elim = int(metrics["Instructions Eliminated"])
    assert raw > opt
    assert elim > 0
    assert elim == (raw - opt)


def test_ui_architecture_pipeline_rendering_regression():
    """Verify that redesigned architecture pipeline renders clean HTML, progress telemetry, and all states."""
    at = AppTest.from_file(APP_FILE, default_timeout=10)
    at.run()
    assert len(at.exception) == 0

    def find_arch_md(app_test):
        for m in app_test.markdown:
            if '<div class="rf-arch-wrapper">' in m.value:
                return m.value
        return None

    # 1. Initial State: Locate rf-arch-wrapper and verify all 9 nodes + telemetry
    arch_md = find_arch_md(at)
    assert arch_md is not None, "Architecture pipeline markdown container not found."
    for expected_name in (
        "Source Code",
        "Lexer",
        "Parser",
        "Semantics",
        "IR Generation",
        "Optimizer",
        "Code Generation",
        "Execution",
        "Final Output",
    ):
        assert expected_name in arch_md

    assert "rf-arch-node state-passed" in arch_md
    assert "rf-arch-connector" in arch_md
    assert "READY" in arch_md
    assert "STAGE 01" in arch_md
    assert "IDLE" in arch_md
    assert "STAGE 07" in arch_md
    assert "OUTPUT" in arch_md
    assert "PENDING" in arch_md
    assert "0 / 7" in arch_md
    assert "0%" in arch_md

    # Ensure no lines have 4-space indentation or code blocks that cause Markdown pre/code leakage
    for line in arch_md.splitlines():
        assert not line.startswith("    "), f"Indented line found in architecture HTML: {line}"
        assert not line.startswith("\t"), f"Tabbed line found in architecture HTML: {line}"

    # 2. Executed State: All 7 stages PASSED and Final Output READY / COMPLETED
    at.button[0].click().run()
    assert len(at.exception) == 0

    arch_md_after = find_arch_md(at)
    assert arch_md_after is not None
    assert "STAGE 01" in arch_md_after
    assert "✓ PASS" in arch_md_after
    assert "✓ READY" in arch_md_after
    assert "conn-passed" in arch_md_after
    assert "7 / 7" in arch_md_after
    assert "100%" in arch_md_after
    assert "COMPLETED" in arch_md_after

    # 3. Failed State (Syntax Error): Verify FAILED, SKIPPED, BLOCKED, and partial progress
    at.sidebar.selectbox[0].select("syntax_error_recovery.rf").run()
    at.button[0].click().run()
    assert len(at.exception) == 0

    arch_md_err = find_arch_md(at)
    assert arch_md_err is not None
    assert "state-failed" in arch_md_err
    assert "state-skipped" in arch_md_err
    assert "✕ FAIL" in arch_md_err
    assert "SKIPPED" in arch_md_err
    assert "BLOCKED" in arch_md_err
    assert "conn-failed" in arch_md_err
    assert "conn-skipped" in arch_md_err
    assert "FAILED" in arch_md_err
    assert "1 / 7" in arch_md_err


def _get_source_text_area(at_instance):
    """Locate the main RuleFlow DSL source editor text area reliably by label."""
    for ta in at_instance.text_area:
        if ta.label == "RuleFlow DSL Source Code":
            return ta
    raise AssertionError("Source code editor text_area not found.")


def _find_arch_markdown(at_instance):
    """Locate the Connected Compiler Architecture Pipeline markdown block."""
    for m in at_instance.markdown:
        if '<div class="rf-arch-wrapper">' in m.value:
            return m.value
    return None


def test_ui_empty_and_comment_only_submission():
    """Verify submitting empty or comment-only source results in clean ready state without crashing."""
    at = AppTest.from_file(APP_FILE, default_timeout=10)
    at.run()

    # 1. Empty source submission
    _get_source_text_area(at).set_value("")
    at.button[0].click().run()
    assert len(at.exception) == 0

    res_empty = at.session_state["pipeline_results"]
    assert res_empty["failed_stage"] is None
    assert res_empty["execution_result"].status == "ready"
    arch_empty = _find_arch_markdown(at)
    assert "EMPTY" in arch_empty
    assert "No code loaded" in arch_empty
    assert "✓ READY" in arch_empty

    # 2. Comment-only source submission
    _get_source_text_area(at).set_value("// Comment only\n# Second comment")
    at.button[0].click().run()
    assert len(at.exception) == 0
    res_comment = at.session_state["pipeline_results"]
    assert res_comment["failed_stage"] is None
    assert res_comment["execution_result"].status == "ready"


def test_ui_lexical_error_and_repeated_recompilation():
    """Verify Stage 1 LEX error handling (SKIPPED stages 02..07) and repeated compilation recovery."""
    at = AppTest.from_file(APP_FILE, default_timeout=10)
    at.run()

    # 1. Invalid lexical input -> fails at Stage 0 (Lexer)
    _get_source_text_area(at).set_value("RULE BadLex:\n    x = 10 @ 2\nEND")
    at.button[0].click().run()
    assert len(at.exception) == 0

    res_lex = at.session_state["pipeline_results"]
    assert res_lex["failed_stage"] == 0
    assert res_lex["diagnostics"][0].code == "LEX001"
    arch_lex = _find_arch_markdown(at)
    assert "✕ FAIL" in arch_lex
    assert "SKIPPED" in arch_lex
    assert "BLOCKED" in arch_lex
    assert "0 / 7" in arch_lex
    assert "0%" in arch_lex

    # 2. Fix code and recompile repeatedly -> recovers cleanly to 7/7 COMPLETED
    _get_source_text_area(at).set_value("RULE GoodRule:\n    x = 10 + 2\nEND")
    at.button[0].click().run()
    assert len(at.exception) == 0

    res_ok = at.session_state["pipeline_results"]
    assert res_ok["failed_stage"] is None
    assert res_ok["execution_result"].status == "success"
    assert res_ok["execution_result"].outputs["x"] == 12
    arch_ok = _find_arch_markdown(at)
    assert "7 / 7" in arch_ok
    assert "100%" in arch_ok
    assert "COMPLETED" in arch_ok


def test_ui_switching_examples_clears_stale_pipeline_results():
    """Verify switching example programs clears stale compilation outputs until newly compiled."""
    at = AppTest.from_file(APP_FILE, default_timeout=10)
    at.run()

    # Compile user_defined_functions.rf
    at.sidebar.selectbox[0].select("user_defined_functions.rf").run()
    at.button[0].click().run()
    assert len(at.exception) == 0
    assert at.session_state["pipeline_results"]["execution_result"].outputs["final_salary"] == 55000.0

    # Switch to grade_evaluation.rf without clicking Run yet -> stale results must clear
    at.sidebar.selectbox[0].select("grade_evaluation.rf").run()
    assert at.session_state["pipeline_results"] is None
    arch_idle = _find_arch_markdown(at)
    assert "0 / 7" in arch_idle
    assert "IDLE" in arch_idle

    # Compile grade_evaluation.rf -> outputs match marks=82 -> grade="B"
    at.button[0].click().run()
    assert len(at.exception) == 0
    res_grade = at.session_state["pipeline_results"]
    assert res_grade["execution_result"].status == "success"
    assert res_grade["execution_result"].outputs["grade"] == "B"






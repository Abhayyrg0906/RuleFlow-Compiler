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





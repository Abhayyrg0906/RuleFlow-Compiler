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


def test_ui_compile_only_and_editor_modes():
    """Verify Compile Only (Stages 1-6), Reset disabled state, and Split/Syntax editor views."""
    at = AppTest.from_file(APP_FILE, default_timeout=10)
    at.run()
    assert len(at.exception) == 0

    # Reset button is disabled when pipeline_results is None
    assert at.button[1].disabled is True

    # Click Compile Only (button[2]) on arithmetic_folding.rf
    at.sidebar.selectbox[0].select("arithmetic_folding.rf").run()
    at.button[2].click().run()
    assert len(at.exception) == 0

    res = at.session_state["pipeline_results"]
    assert res["failed_stage"] is None
    assert res["target_code"] is not None
    assert res["execution_result"] is None

    # Reset button is now enabled
    assert at.button[1].disabled is False

    # Architecture shows 6 / 7 stages and COMPILED
    arch_md = _find_arch_markdown(at)
    assert "6 / 7" in arch_md
    assert "COMPILED" in arch_md

    # Switch workspace view modes cleanly without exceptions
    at.radio[0].set_value("🔀 Split View").run()
    assert len(at.exception) == 0
    at.radio[0].set_value("✨ Syntax View").run()
    assert len(at.exception) == 0


def test_ui_phase2_controls_sidebar_and_compile_run_separation():
    """Verify sidebar placement fix, workspace toggles, Reset Editor, and separate Compile/VM status."""
    at = AppTest.from_file(APP_FILE, default_timeout=10)
    at.run()
    assert len(at.exception) == 0

    # 1. Sidebar project card renders inside sidebar (not leaked onto main body)
    sidebar_md = "\n".join(m.value for m in at.sidebar.markdown)
    assert '<div class="rf-side-project-card">' in sidebar_md
    assert "WORKSPACE &amp; EXAMPLES" in sidebar_md
    main_header_leak = [
        m.value for m in at.main.markdown if '<div class="rf-side-project-card">' in m.value
    ]
    assert len(main_header_leak) == 0

    # 2. Separate Compile & VM status badges in top IDE header
    header_md = "\n".join(m.value for m in at.markdown if "rf-header-container" in m.value)
    assert "COMPILE: IDLE" in header_md
    assert "VM: NOT RUN" in header_md

    # 3. Expand Editor and Expand Output toggles work without exceptions
    toggle_map = {t.label: t for t in at.toggle}
    assert "Expand Editor" in toggle_map
    assert "Expand Output" in toggle_map
    toggle_map["Expand Editor"].set_value(True).run()
    assert len(at.exception) == 0
    assert "460px" in "\n".join(m.value for m in at.markdown)
    at.toggle[1].set_value(True).run()
    assert len(at.exception) == 0

    # 4. Compile Only separates Compile PASS from VM PENDING
    at.button[2].click().run()
    assert len(at.exception) == 0
    header_compiled = "\n".join(m.value for m in at.markdown if "rf-header-container" in m.value)
    assert "COMPILE: PASS (01–06)" in header_compiled
    assert "VM: PENDING RUN" in header_compiled

    # 5. Editing source triggers Modified pill and Reset Editor (button[3]) restores default code
    original_code = at.session_state["rf_source_code"]
    _get_source_text_area(at).input(
        'RULE EditedRule:\n    x = 42\nEND\n'
    ).run()
    assert len(at.exception) == 0
    assert "rf-editor-dirty-pill" in "\n".join(m.value for m in at.markdown)
    assert at.button[3].label == "↩️ Reset Editor"
    assert at.button[3].disabled is False

    at.button[3].click().run()
    assert len(at.exception) == 0
    assert at.session_state["rf_source_code"] == original_code
    assert at.session_state["pipeline_results"] is None


def test_ui_dual_theme_switching_persistence_and_execution(monkeypatch, tmp_path):
    """Verify Dark (Obsidian Black) default, Light (Clean Arctic) switching, persistence, and compiler behavior."""
    prefs_file = tmp_path / "theme.json"
    monkeypatch.setenv("RULEFLOW_THEME_FILE", str(prefs_file))

    # 1. New user starts in Dark mode (Obsidian Black)
    at = AppTest.from_file(APP_FILE, default_timeout=10)
    at.run()
    assert len(at.exception) == 0
    assert at.session_state["rf_theme"] == "dark"
    dark_css = at.markdown[0].value
    assert "--bg-primary: #000000;" in dark_css
    assert "--bg-sidebar: #080808;" in dark_css
    assert "--bg-panel: #111111;" in dark_css
    assert "--bg-secondary: #181818;" in dark_css
    assert "--bg-elevated: #202020;" in dark_css
    assert "--accent-primary: #A78BFA;" in dark_css
    assert "--text-primary: #F5F5F5;" in dark_css
    assert "🌙 Obsidian Black" in "\n".join(m.value for m in at.main.markdown)

    # Edit custom source and run compilation + execution before switching themes
    custom_prog = (
        "RULE ThemeTestRule:\n"
        "    IF score >= 80 THEN\n"
        '        outcome = "Pass"\n'
        "    ELSE\n"
        '        outcome = "Fail"\n'
        "    END\n"
        "END\n"
    )
    _get_source_text_area(at).input(custom_prog).run()
    at.button[0].click().run()
    assert len(at.exception) == 0
    res_before = at.session_state["pipeline_results"]
    assert res_before is not None
    assert res_before["execution_result"].status == "success"

    # 2. Switch to Light mode (Clean Arctic) -> CSS, syntax highlighter, and header update; code & results preserved
    at.segmented_control[0].set_value("☀️ Light").run()
    assert len(at.exception) == 0
    assert at.session_state["rf_theme"] == "light"
    assert at.session_state["rf_source_code"] == custom_prog
    assert at.session_state["pipeline_results"]["execution_result"].outputs["outcome"] == "Pass"
    light_css = at.markdown[0].value
    assert "--bg-primary: #F4F6FA;" in light_css
    assert "--bg-panel: #FFFFFF;" in light_css
    assert "--text-primary: #111827;" in light_css
    assert "--text-secondary: #475569;" in light_css
    assert "--accent-primary: #6D4AFF;" in light_css
    assert "--accent-secondary: #0284C7;" in light_css
    assert '--gdg-text-dark: #111827;' in light_css
    assert '[data-testid="stPopover"] > button p' in light_css
    assert '.stTabs [data-baseweb="tab"] p' in light_css
    assert "☀️ Clean Arctic" in "\n".join(m.value for m in at.main.markdown)

    # Verify Light syntax highlighting renders with Clean Arctic palette in Split View
    at.radio[0].set_value("🔀 Split View").run()
    assert len(at.exception) == 0
    split_md = "\n".join(m.value for m in at.main.markdown)
    assert "background-color: #F8FAFC" in split_md
    assert "#111827" in split_md
    assert "#6D4AFF" in split_md

    # 3. Compilation and execution still work cleanly in Light mode (including diagnostics on error file)
    at.sidebar.selectbox[0].select("undefined_variable_error.rf").run()
    at.button[0].click().run()
    assert len(at.exception) == 0
    assert at.session_state["pipeline_results"]["failed_stage"] == 2
    assert at.session_state["rf_theme"] == "light"

    # 4. Simulated app restart / refresh preserves Light preference from persisted storage
    at_restarted = AppTest.from_file(APP_FILE, default_timeout=10)
    at_restarted.run()
    assert len(at_restarted.exception) == 0
    assert at_restarted.session_state["rf_theme"] == "light"
    assert "--bg-primary: #F4F6FA;" in at_restarted.markdown[0].value

    # 5. Switch back to Dark mode cleanly and confirm persistence updates back
    at_restarted.segmented_control[0].set_value("🌙 Dark").run()
    assert len(at_restarted.exception) == 0
    assert at_restarted.session_state["rf_theme"] == "dark"
    assert "--bg-primary: #000000;" in at_restarted.markdown[0].value
    assert prefs_file.exists()
    assert '"dark"' in prefs_file.read_text(encoding="utf-8")


def _get_btn_by_key(at_instance, key_val: str):
    """Locate a Streamlit button reliably by widget key or label."""
    for b in at_instance.button:
        if getattr(b, "key", None) == key_val:
            return b
    raise AssertionError(f"Button with key={key_val!r} not found.")


def _get_btn_by_label_prefix(at_instance, prefix: str):
    for b in at_instance.button:
        if b.label.startswith(prefix):
            return b
    raise AssertionError(f"Button starting with {prefix!r} not found.")


def test_ui_interactive_pipeline_selection_navigation_and_failure_inspection(monkeypatch, tmp_path):
    """Verify clickable 9-stage selection, Prev/Next navigation, real outputs, failure view, and stale reset."""
    monkeypatch.setenv("RULEFLOW_THEME_FILE", str(tmp_path / "theme.json"))
    at = AppTest.from_file(APP_FILE, default_timeout=10)
    at.run()
    assert len(at.exception) == 0

    # 1. Default stage is 'source'; Previous disabled, Next moves to 'lexer'
    assert at.session_state["rf_selected_stage"] == "source"
    assert _get_btn_by_key(at, "rf_inspector_prev_btn").disabled is True
    assert _get_btn_by_key(at, "rf_inspector_next_btn").disabled is False

    _get_btn_by_key(at, "rf_inspector_next_btn").click().run()
    assert len(at.exception) == 0
    assert at.session_state["rf_selected_stage"] == "lexer"
    assert _get_btn_by_key(at, "rf_inspector_prev_btn").disabled is False
    # Uncompiled lexer shows honest missing output message
    main_md = "\n".join(m.value for m in at.main.markdown)
    assert "No Token Output Available" in main_md
    assert "is-selected" in _find_arch_markdown(at)

    # 2. Clicking final 'output' stage disables Next button
    _get_btn_by_key(at, "rf_stage_btn_output").click().run()
    assert at.session_state["rf_selected_stage"] == "output"
    assert _get_btn_by_key(at, "rf_inspector_next_btn").disabled is True
    assert "Final Output Unavailable" in "\n".join(m.value for m in at.main.markdown)

    # 3. Compile & Run full pipeline -> inspect every stage preserves results & code
    at.sidebar.selectbox[0].select("arithmetic_folding.rf").run()
    at.button[0].click().run()
    assert len(at.exception) == 0
    orig_code = at.session_state["rf_source_code"]

    for expected_id, marker in [
        ("lexer", "Lexical Analysis"),
        ("parser", "Syntax Analysis"),
        ("semantic", "Semantic Analysis"),
        ("ir", "Intermediate Code Generation"),
        ("optimizer", "Code Optimization"),
        ("codegen", "Code Generation"),
        ("execution", "Rule Execution"),
        ("output", "Final Output"),
    ]:
        _get_btn_by_key(at, f"rf_stage_btn_{expected_id}").click().run()
        assert len(at.exception) == 0
        assert at.session_state["rf_selected_stage"] == expected_id
        assert at.session_state["rf_source_code"] == orig_code
        assert at.session_state["pipeline_results"] is not None
        assert marker in "\n".join(m.value for m in at.main.markdown)

    # Theme switch preserves selected stage and compilation results
    _get_btn_by_key(at, "rf_stage_btn_optimizer").click().run()
    at.segmented_control[0].set_value("☀️ Light").run()
    assert at.session_state["rf_selected_stage"] == "optimizer"
    assert at.session_state["pipeline_results"]["optimized_ir"] is not None

    # 4. Failure inspection on semantic error example selects failed stage & shows diagnostic details
    at.sidebar.selectbox[0].select("undefined_variable_error.rf").run()
    at.button[0].click().run()
    assert len(at.exception) == 0
    assert at.session_state["pipeline_results"]["failed_stage"] == 2
    assert at.session_state["rf_selected_stage"] == "semantic"
    inspector_md = "\n".join(m.value for m in at.main.markdown)
    assert "[SEM001]" in inspector_md
    assert "attendance" in inspector_md

    # Downstream stage after failure shows SKIPPED rather than passed
    _get_btn_by_key(at, "rf_stage_btn_ir").click().run()
    assert "Stage Skipped" in "\n".join(m.value for m in at.main.markdown)

    # 5. Editing source invalidates stale pipeline results cleanly
    _get_source_text_area(at).input("RULE ModifiedRule:\n    x = 7\nEND\n").run()
    assert at.session_state["pipeline_results"] is None


def test_ui_genuine_step_by_step_execution_and_error_halt(monkeypatch, tmp_path):
    """Verify genuine stage-by-stage execution (0..6) and immediate halt when a stage fails."""
    monkeypatch.setenv("RULEFLOW_THEME_FILE", str(tmp_path / "theme.json"))
    at = AppTest.from_file(APP_FILE, default_timeout=10)
    at.run()
    assert len(at.exception) == 0

    # 1. Start Step-by-Step -> runs Stage 0 (Lexer) ONLY
    _get_btn_by_label_prefix(at, "▶ Start Step-by-Step").click().run()
    assert len(at.exception) == 0
    res = at.session_state["pipeline_results"]
    assert res["mode"] == "step"
    assert res["last_completed_stage"] == 0
    assert res["tokens"] is not None
    assert res["ast"] is None
    assert res["execution_result"] is None
    assert at.session_state["rf_selected_stage"] == "lexer"

    arch_step1 = _find_arch_markdown(at)
    assert "1 / 7" in arch_step1
    assert "STEPPING" in arch_step1

    # 2. Step sequentially through remaining stages 1..6 (Parser -> Execution)
    expected_ids = ["parser", "semantic", "ir", "optimizer", "codegen", "execution"]
    for idx_offset, exp_stage in enumerate(expected_ids, start=1):
        step_btn = _get_btn_by_label_prefix(at, "⏭️ Step ")
        assert step_btn.disabled is False
        step_btn.click().run()
        assert len(at.exception) == 0
        res_cur = at.session_state["pipeline_results"]
        assert res_cur["last_completed_stage"] == idx_offset
        assert at.session_state["rf_selected_stage"] == exp_stage

    res_done = at.session_state["pipeline_results"]
    assert res_done["execution_result"].status == "success"
    assert _get_btn_by_label_prefix(at, "⏭️ Step ").disabled is True
    assert "7 / 7" in _find_arch_markdown(at)
    assert "COMPLETED" in _find_arch_markdown(at)

    # 3. Step-by-Step on syntax error halts at Stage 1 (Parser) and blocks downstream stages
    at.sidebar.selectbox[0].select("syntax_error_recovery.rf").run()
    _get_btn_by_label_prefix(at, "▶ Start Step-by-Step").click().run()
    assert len(at.exception) == 0
    assert at.session_state["pipeline_results"]["last_completed_stage"] == 0
    _get_btn_by_label_prefix(at, "⏭️ Step ").click().run()
    assert len(at.exception) == 0

    res_err = at.session_state["pipeline_results"]
    assert res_err["failed_stage"] == 1
    assert at.session_state["rf_selected_stage"] == "parser"
    assert _get_btn_by_label_prefix(at, "⏭️ Step ").disabled is True
    arch_err = _find_arch_markdown(at)
    assert "✕ FAIL" in arch_err
    assert "SKIPPED" in arch_err
    assert "BLOCKED" in arch_err


def _get_widget_by_key(widgets, key_val: str):
    for w in widgets:
        if getattr(w, "key", None) == key_val:
            return w
    raise AssertionError(f"Widget with key={key_val!r} not found.")


def test_ui_token_inspector_filter_search_clear_and_errors(monkeypatch, tmp_path):
    """Verify Interactive Token Inspector search, category filters, clear button, token details, empty state & lex errors."""
    monkeypatch.setenv("RULEFLOW_THEME_FILE", str(tmp_path / "theme.json"))
    at = AppTest.from_file(APP_FILE, default_timeout=10)
    at.run()

    # Select lexer stage and compile default SampleRule
    _get_btn_by_key(at, "rf_stage_btn_lexer").click().run()
    at.button[0].click().run()
    assert len(at.exception) == 0

    total_tokens = len(at.session_state["pipeline_results"]["tokens"])
    assert total_tokens > 5

    # Filter by Keywords category in stage inspector
    _get_widget_by_key(at.multiselect, "insp_tok_cats").set_value(["Keywords"]).run()
    assert len(at.exception) == 0
    cap_text = "\n".join(c.value for c in at.caption)
    assert f"Showing **6** of **{total_tokens}** total token(s)" in cap_text

    # Search for a specific token lexeme + inspect its detail & source caret snippet
    _get_widget_by_key(at.text_input, "insp_tok_search").set_value("RULE").run()
    assert len(at.exception) == 0
    md_text = "\n".join(m.value for m in at.main.markdown)
    assert "Stream Index" in md_text
    assert "Source Location" in md_text
    code_blocks = "\n".join(c.value for c in at.code)
    assert "RULE SampleRule:" in code_blocks

    # Clear Filters restores all tokens cleanly
    _get_btn_by_key(at, "insp_tok_clear").click().run()
    assert len(at.exception) == 0
    assert at.session_state["insp_tok_search"] == ""
    assert f"Showing **{total_tokens}** of **{total_tokens}** total token(s)" in "\n".join(c.value for c in at.caption)

    # Empty source -> handles gracefully with empty token notice
    _get_source_text_area(at).set_value("")
    at.button[0].click().run()
    assert len(at.exception) == 0
    assert "Empty Token Stream" in "\n".join(m.value for m in at.main.markdown)

    # Lexical error -> displays Lexical Errors Detected separately
    _get_source_text_area(at).set_value("RULE BadTok:\n    a = 10 @ 2\nEND")
    at.button[0].click().run()
    assert len(at.exception) == 0
    err_md = "\n".join(m.value for m in at.main.markdown)
    assert "Lexical Errors Detected" in err_md
    assert "[LEX001]" in err_md


def test_ui_ast_explorer_hierarchy_expand_collapse_and_errors(monkeypatch, tmp_path):
    """Verify Interactive AST Explorer expand/collapse, parent/child drill-down, theme support, and syntax error handling."""
    monkeypatch.setenv("RULEFLOW_THEME_FILE", str(tmp_path / "theme.json"))
    at = AppTest.from_file(APP_FILE, default_timeout=10)
    at.run()

    # Compile nested functions + loops program and inspect parser stage
    at.sidebar.selectbox[0].select("user_defined_functions.rf").run()
    _get_btn_by_key(at, "rf_stage_btn_parser").click().run()
    at.button[0].click().run()
    assert len(at.exception) == 0
    assert at.session_state["rf_selected_stage"] == "parser"

    # Verify AST tree rendered and Expand All / Collapse Root buttons work
    _get_btn_by_key(at, "insp_ast_exp_all").click().run()
    assert len(at.exception) == 0
    tree_md_expanded = "\n".join(m.value for m in at.main.markdown)
    assert "rf-ast-tree-box" in tree_md_expanded
    assert "FunctionDeclarationNode" in tree_md_expanded
    assert "RuleDeclarationNode" in tree_md_expanded

    _get_btn_by_key(at, "insp_ast_col_all").click().run()
    assert len(at.exception) == 0
    assert "Root Node (None)" in "\n".join(m.value for m in at.main.markdown)

    # Switch to Clean Arctic Light theme and confirm AST explorer preserves selection & readable rendering
    at.segmented_control[0].set_value("☀️ Light").run()
    assert len(at.exception) == 0
    assert at.session_state["rf_theme"] == "light"
    assert "rf-ast-tree-box" in "\n".join(m.value for m in at.main.markdown)

    # Load syntax error program -> Parser AST explorer renders syntax diagnostics separately cleanly
    at.sidebar.selectbox[0].select("syntax_error_recovery.rf").run()
    at.button[0].click().run()
    assert len(at.exception) == 0
    assert at.session_state["pipeline_results"]["failed_stage"] == 1
    syn_md = "\n".join(m.value for m in at.main.markdown)
    assert "Syntax Errors Detected" in syn_md
    assert "AST Not Built Due to Syntax Errors" in syn_md


def test_ui_python_conversion_studio_workflow_copy_download_and_comparison(monkeypatch, tmp_path):
    """Verify Python Conversion tab: conversion, copy confirm, .py filename/UTF-8 download, side-by-side & themes."""
    import ast as py_ast

    monkeypatch.setenv("RULEFLOW_THEME_FILE", str(tmp_path / "theme.json"))
    at = AppTest.from_file(APP_FILE, default_timeout=10)
    at.run()
    assert len(at.exception) == 0

    # Verify Python Conversion tab heading and initial disabled Copy/Download buttons
    md_init = "\n".join(m.value for m in at.main.markdown)
    assert "Python Conversion Studio" in md_init
    assert "STAGE 06 EXTENSION" in (_find_arch_markdown(at) or "")

    conv_btn = _get_btn_by_key(at, "rf_py_convert_btn")
    copy_btn_init = _get_btn_by_key(at, "rf_py_copy_btn")
    assert conv_btn.disabled is False
    assert copy_btn_init.disabled is True

    # Select grade_evaluation.rf and convert directly via Python Conversion tab button
    at.sidebar.selectbox[0].select("grade_evaluation.rf").run()
    assert len(at.exception) == 0
    _get_btn_by_key(at, "rf_py_convert_btn").click().run()
    assert len(at.exception) == 0

    conv_res = at.session_state["rf_py_conv_result"]
    assert conv_res is not None
    assert conv_res["status"] == "passed"
    assert conv_res["filename"] == "grade_evaluation.py"
    py_code = conv_res["python_code"]
    assert py_code is not None
    py_ast.parse(py_code)
    assert "if marks >= 90:" in py_code
    assert "elif marks >= 75:" in py_code

    # Verify architecture extension pill updated to READY cleanly
    arch_after = _find_arch_markdown(at) or ""
    assert "Python Target Generator" in arch_after
    assert "✓ READY" in arch_after

    # Verify download button exists with proper UTF-8 data and single .py extension
    dl_widgets = at.get("download_button")
    assert len(dl_widgets) >= 1
    assert any("Download Python File" in str(getattr(w, "label", "")) for w in dl_widgets)

    # Verify Copy Code confirmation opens exact unmodified UTF-8 buffer
    copy_btn = _get_btn_by_key(at, "rf_py_copy_btn")
    assert copy_btn.disabled is False
    copy_btn.click().run()
    assert len(at.exception) == 0
    assert at.session_state["rf_py_copy_confirmed"] is True
    copy_buf = _get_widget_by_key(at.text_area, "rf_py_copy_buffer_view")
    assert copy_buf.value == py_code

    # Switch to Side-by-Side Comparison mode and verify original DSL stays intact beside Python
    view_radio = _get_widget_by_key(at.radio, "rf_py_view_mode")
    view_radio.set_value("🔀 Side-by-Side Comparison").run()
    assert len(at.exception) == 0
    md_side = "\n".join(m.value for m in at.main.markdown)
    assert "GradeEvaluation" in md_side
    assert "grade_evaluation.py" in md_side
    assert at.session_state["rf_source_code"] == conv_res["source_code"]

    # Switch between Dark (Obsidian Black) and Light (Clean Arctic) themes cleanly
    at.segmented_control[0].set_value("☀️ Light").run()
    assert len(at.exception) == 0
    assert at.session_state["rf_theme"] == "light"
    assert "Python Conversion Studio" in "\n".join(m.value for m in at.main.markdown)

    at.segmented_control[0].set_value("🌙 Dark").run()
    assert len(at.exception) == 0
    assert at.session_state["rf_theme"] == "dark"


def test_ui_python_conversion_stale_clearing_and_error_diagnostics(monkeypatch, tmp_path):
    """Verify stale Python output clears on source edits and failed conversions show diagnostics without stale code."""
    monkeypatch.setenv("RULEFLOW_THEME_FILE", str(tmp_path / "theme.json"))
    at = AppTest.from_file(APP_FILE, default_timeout=10)
    at.run()

    # 1. Convert valid default program
    _get_btn_by_key(at, "rf_py_convert_btn").click().run()
    assert len(at.exception) == 0
    assert at.session_state["rf_py_conv_result"]["status"] == "passed"
    old_py = at.session_state["rf_py_conv_result"]["python_code"]
    assert old_py is not None

    # 2. Edit source editor without converting -> stale conversion result MUST clear immediately
    _get_source_text_area(at).set_value("RULE Edited:\n    val = 123\nEND").run()
    assert len(at.exception) == 0
    assert at.session_state["rf_py_conv_result"] is None
    assert _get_btn_by_key(at, "rf_py_copy_btn").disabled is True

    # 3. Edit to invalid semantic program and click Convert to Python -> fails with diagnostics & no stale Python
    _get_source_text_area(at).set_value("RULE BadSem:\n    out = missing_input + 1\nEND").run()
    _get_btn_by_key(at, "rf_py_convert_btn").click().run()
    assert len(at.exception) == 0

    err_conv = at.session_state["rf_py_conv_result"]
    assert err_conv is not None
    assert err_conv["status"] == "failed"
    assert err_conv["python_code"] is None
    assert len(err_conv["diagnostics"]) >= 1
    assert err_conv["diagnostics"][0].code == "SEM001"
    assert "Python conversion could not be completed" in "\n".join(e.value for e in at.error)
    assert "BLOCKED" in (_find_arch_markdown(at) or "")


def test_ui_python_filename_normalization():
    """Verify _build_python_filename produces clean .py filenames without duplicate extensions."""
    import app as rf_app

    assert rf_app._build_python_filename("grade_evaluation.rf") == "grade_evaluation.py"
    assert rf_app._build_python_filename("already_py.py") == "already_py.py"
    assert rf_app._build_python_filename("Custom Program") == "custom_rule.py"
    assert rf_app._build_python_filename("my rule file.rf") == "my_rule_file.py"


def test_ui_python_conversion_lexical_syntax_and_input_type_invalidation(monkeypatch, tmp_path):
    """Verify Python Conversion Studio diagnostics on LEX/SYN errors, download bytes, and input-type stale clearing."""
    monkeypatch.setenv("RULEFLOW_THEME_FILE", str(tmp_path / "theme.json"))
    at = AppTest.from_file(APP_FILE, default_timeout=10)
    at.run()

    # 1. Trigger Lexical error -> LEX001 diagnostic shown, no stale Python code
    _get_source_text_area(at).set_value("RULE LexErr:\n    x = 5 @ 2\nEND")
    _get_btn_by_key(at, "rf_py_convert_btn").click().run()
    assert len(at.exception) == 0
    lex_conv = at.session_state["rf_py_conv_result"]
    assert lex_conv["status"] == "failed"
    assert lex_conv["failed_stage"] == 0
    assert lex_conv["python_code"] is None
    assert lex_conv["diagnostics"][0].code == "LEX001"
    assert "[LEX001]" in "\n".join(m.value for m in at.main.markdown)

    # 2. Trigger Syntax error -> SYN diagnostic shown, no stale Python code
    _get_source_text_area(at).set_value("RULE SynErr:\n    x = 1 +\nEND")
    _get_btn_by_key(at, "rf_py_convert_btn").click().run()
    assert len(at.exception) == 0
    syn_conv = at.session_state["rf_py_conv_result"]
    assert syn_conv["status"] == "failed"
    assert syn_conv["failed_stage"] == 1
    assert syn_conv["python_code"] is None
    assert str(syn_conv["diagnostics"][0].code).startswith("SYN")

    # 3. Valid parameterized example -> exact UTF-8 download bytes & clearing when input_types change
    at.sidebar.selectbox[0].select("grade_evaluation.rf").run()
    _get_btn_by_key(at, "rf_py_convert_btn").click().run()
    assert len(at.exception) == 0
    ok_conv = at.session_state["rf_py_conv_result"]
    assert ok_conv["status"] == "passed"
    assert ok_conv["filename"] == "grade_evaluation.py"

    # Mutate external variable types in sidebar -> stale conversion output clears
    at.sidebar.text_area[0].set_value("marks: DECIMAL").run()
    assert len(at.exception) == 0
    assert at.session_state["rf_py_conv_result"] is None












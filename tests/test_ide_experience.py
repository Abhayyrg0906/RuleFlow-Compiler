"""Automated tests for Phase 9: Professional Compiler IDE Experience."""

from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

from ruleflow.diagnostics import highlight_ruleflow_html
from ruleflow.ide import (
    build_execution_console_state,
    check_bracket_balance,
    compute_next_line_indent,
    extract_diagnostic_targets,
    find_matches,
    format_ruleflow_indentation,
    line_col_to_char_offset,
    replace_all_matches,
    replace_single_match,
)
from ruleflow.workspace import WorkspaceManager

APP_FILE = str(Path(__file__).resolve().parents[1] / "app.py")


# ---------------------------------------------------------------------------
# 1. Syntax Highlighter Enhancements (Comments, Target Line & Search Marks)
# ---------------------------------------------------------------------------

def test_syntax_highlighter_supports_hash_target_line_and_search_marks():
    src = (
        "# Hash comment\n"
        "// Slash comment\n"
        "RULE Demo:\n"
        "    score = MIN(10, 20)\n"
        "END\n"
    )
    matches = find_matches(src, "MIN", case_sensitive=True, whole_word=True)
    assert len(matches) == 1
    active_span = (matches[0].start, matches[0].end)

    for theme in ("dark", "light"):
        html_out = highlight_ruleflow_html(
            src,
            theme=theme,
            highlight_line=4,
            search_query="MIN",
            search_case_sensitive=True,
            search_whole_word=True,
            active_match_span=active_span,
        )
        assert "# Hash comment" in html_out
        assert "// Slash comment" in html_out
        assert "rf-code-line-target" in html_out
        assert 'data-line="4"' in html_out
        assert "rf-search-mark-active" in html_out


# ---------------------------------------------------------------------------
# 2. Find & Replace Engine Tests
# ---------------------------------------------------------------------------

def test_find_and_replace_engine():
    src = "RULE Test:\n    val = 10\n    VALUE = val + val\nEND\n"

    # Empty search handled safely
    assert find_matches(src, "") == []
    assert replace_all_matches(src, "", "x") == (src, 0)

    # No match behavior
    assert find_matches(src, "MISSING") == []
    assert replace_all_matches(src, "MISSING", "x") == (src, 0)

    # Case-insensitive vs Case-sensitive vs Whole word
    ci_matches = find_matches(src, "val", case_sensitive=False, whole_word=False)
    assert len(ci_matches) == 4  # val, VALUE's VAL, val, val

    ww_matches = find_matches(src, "val", case_sensitive=True, whole_word=True)
    assert len(ww_matches) == 3
    assert (ww_matches[0].line, ww_matches[0].column) == (2, 5)

    # Replace single match preserves literal replacement characters cleanly
    one_replaced, cnt_one = replace_single_match(src, ww_matches, 1, "score_\\1")
    assert cnt_one == 1
    assert "VALUE = score_\\1 + val" in one_replaced

    # Replace all occurrences
    all_replaced, cnt_all = replace_all_matches(src, "val", "total", case_sensitive=True, whole_word=True)
    assert cnt_all == 3
    assert "total = 10" in all_replaced
    assert "VALUE = total + total" in all_replaced


# ---------------------------------------------------------------------------
# 3. Auto-Indentation & Bracket Balance Tests
# ---------------------------------------------------------------------------

def test_ruleflow_indentation_and_bracket_balance():
    unformatted = (
        'RULE Check:\n'
        'IF score >= 80 THEN\n'
        'label = "IF END"\n'
        'ELSE IF score >= 60 THEN\n'
        'label = "Pass"\n'
        'ELSE\n'
        'label = "Retry"\n'
        'END\n'
        'END\n'
    )
    formatted = format_ruleflow_indentation(unformatted)
    expected = (
        'RULE Check:\n'
        '    IF score >= 80 THEN\n'
        '        label = "IF END"\n'
        '    ELSE IF score >= 60 THEN\n'
        '        label = "Pass"\n'
        '    ELSE\n'
        '        label = "Retry"\n'
        '    END\n'
        'END\n'
    )
    assert formatted == expected

    assert compute_next_line_indent("    IF x > 0 THEN") == "        "
    assert compute_next_line_indent("        WHILE n > 0 DO") == "            "
    assert compute_next_line_indent("        END") == "    "

    ok_status = check_bracket_balance('RULE A:\n    x = MIN(1, MAX(2, 3)) // "(unclosed)"\nEND\n')
    assert ok_status.balanced is True

    bad_status = check_bracket_balance("RULE B:\n    x = (1 + 2))\nEND\n")
    assert bad_status.balanced is False
    assert len(bad_status.unexpected_closings) == 1
    assert (bad_status.unexpected_closings[0].line, bad_status.unexpected_closings[0].column) == (2, 16)
    unclosed = check_bracket_balance("RULE C:\n    x = (1 + 2\nEND\n")
    assert not unclosed.balanced
    assert len(unclosed.unclosed_openings) == 1
    assert (unclosed.unclosed_openings[0].line, unclosed.unclosed_openings[0].column) == (2, 9)

    offset = line_col_to_char_offset("abc\ndefgh\n", 2, 3)
    assert "abc\ndefgh\n"[offset] == "f"


# ---------------------------------------------------------------------------
# 4. Execution Console & Diagnostic Targets Unit Tests
# ---------------------------------------------------------------------------

def test_execution_console_state_transitions():
    ready = build_execution_console_state(None)
    assert ready.status_key == "ready"
    assert ready.compile_ok is None

    compiling = build_execution_console_state(None, is_compiling=True)
    assert compiling.status_key == "compiling"

    comp_fail = build_execution_console_state(
        {
            "failed_stage": 1,
            "error_message": "Expected END",
            "compile_duration_ms": 4.2,
            "source_filename": "bad.rf",
        }
    )
    assert comp_fail.status_key == "compile_failed"
    assert comp_fail.compile_ok is False
    assert comp_fail.exec_ok is False
    assert comp_fail.compile_duration_ms == 4.2

    cleared = build_execution_console_state(
        {"failed_stage": None, "compile_duration_ms": 3.0},
        console_cleared=True,
    )
    assert cleared.status_key == "ready"
    assert cleared.stdout_lines == []


def test_extract_diagnostic_targets_preserves_missing_locations():
    targets = extract_diagnostic_targets(
        {"failed_stage": 6, "error_message": "Runtime failure", "source_filename": "prog.rf"},
        active_filename="prog.rf",
    )
    assert len(targets) == 1
    assert targets[0].has_location is False
    assert "Location unavailable" in targets[0].location_label


# ---------------------------------------------------------------------------
# 5. Streamlit AppTest End-to-End IDE Experience Tests
# ---------------------------------------------------------------------------

def test_ide_find_replace_format_and_workspace_sync(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("RULEFLOW_WORKSPACE_DIR", str(tmp_path))

    mgr = WorkspaceManager(tmp_path)
    proj = mgr.create_project(
        name="IDE Project",
        initial_filename="main.rf",
        initial_source="RULE R:\nIF x >= 1 THEN\nval = x + 1\nEND\nEND\n",
        input_types={"x": "INTEGER"},
        runtime_values={"x": 5},
        raw_inputs_text="x: INTEGER",
        raw_values_text="x = 5",
    )

    at = AppTest.from_file(APP_FILE, default_timeout=20).run()
    assert not at.exception

    # Open Project in Workspace Studio
    at.button(key="rf_ws_open_proj_btn").click().run()
    assert not at.exception
    assert at.session_state["rf_active_project_id"] == proj.project_id

    # Explicit Format Indentation
    at.button(key="rf_ide_format_btn").click().run()
    assert not at.exception
    assert "    IF x >= 1 THEN\n        val = x + 1\n    END" in at.session_state["rf_source_code"]

    # Find & Replace Next / Replace Current / Replace All
    at.text_input(key="rf_find_query").set_value("val").run()
    at.button(key="rf_find_next_btn").click().run()
    assert at.session_state["rf_editor_target_line"] == 3

    at.text_input(key="rf_replace_query").set_value("answer").run()
    at.button(key="rf_replace_all_btn").click().run()
    assert not at.exception
    assert "answer = x + 1" in at.session_state["rf_source_code"]
    # Dirty state detected because buffer differs from saved disk file
    assert at.session_state["rf_source_code"] != at.session_state["rf_saved_file_content"]

    # Save Active File via IDE toolbar button (Ctrl+S target)
    at.button(key="rf_ide_save_btn").click().run()
    assert not at.exception
    assert at.session_state["rf_source_code"] == at.session_state["rf_saved_file_content"]
    assert "answer = x + 1" in mgr.read_source_file(proj.project_id, "main.rf")


def test_ide_diagnostic_navigation_execution_console_and_themes(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("RULEFLOW_WORKSPACE_DIR", str(tmp_path))
    monkeypatch.setenv("RULEFLOW_THEME_FILE", str(tmp_path / "theme.json"))

    mgr = WorkspaceManager(tmp_path)
    proj = mgr.create_project(
        name="Diag Nav Proj",
        initial_filename="first.rf",
        initial_source="RULE First:\n    bad = 10 @ 2\nEND\n",
    )
    mgr.create_source_file(
        proj.project_id,
        "second.rf",
        content="RULE Second:\n    ok = 42\nEND\n",
        set_active=False,
    )

    at = AppTest.from_file(APP_FILE, default_timeout=20).run()
    assert not at.exception
    at.button(key="rf_ws_open_proj_btn").click().run()
    assert at.session_state["rf_active_project_file"] == "first.rf"

    # 1. Lexical error + navigation
    at.button[0].click().run()
    assert not at.exception
    res_lex = at.session_state["pipeline_results"]
    assert res_lex["failed_stage"] == 0
    at.button(key="rf_diag_nav_0").click().run()
    assert at.session_state["rf_editor_target_line"] == 2
    assert at.session_state["rf_selected_stage"] == "lexer"

    # 2. Syntax error + navigation (Parser reports unexpected 'END' on line 3 after '+')
    at.text_area(key="rf_source_code").set_value("RULE Syn:\n    a = 1 +\nEND\n").run()
    at.button[0].click().run()
    res_syn = at.session_state["pipeline_results"]
    assert res_syn["failed_stage"] == 1
    expected_syn_line = res_syn["diagnostics"][0].line
    at.button(key="rf_diag_nav_0").click().run()
    assert at.session_state["rf_editor_target_line"] == expected_syn_line
    assert at.session_state["rf_selected_stage"] == "parser"

    # 3. Semantic error + navigation
    at.text_area(key="rf_source_code").set_value("RULE Sem:\n    a = unknown_var + 1\nEND\n").run()
    at.button[0].click().run()
    assert at.session_state["pipeline_results"]["failed_stage"] == 2
    at.button(key="rf_diag_nav_0").click().run()
    assert at.session_state["rf_editor_target_line"] == 2
    assert at.session_state["rf_selected_stage"] == "semantic"

    # 4. Runtime division by zero error + Console error stream
    at.text_area(key="rf_source_code").set_value("RULE RunErr:\n    d = 0\n    out = 10 / d\nEND\n").run()
    at.button[0].click().run()
    res_run = at.session_state["pipeline_results"]
    assert res_run["failed_stage"] == 6
    assert res_run["execution_result"].status == "failed"
    at.button(key="rf_diag_nav_0").click().run()
    assert at.session_state["rf_selected_stage"] == "execution"

    # 4. Valid execution + Console Output & Clear Output
    at.text_area(key="rf_source_code").set_value("RULE Valid:\n    out = 10 + 5\nEND\n").run()
    at.button[0].click().run()
    res_ok = at.session_state["pipeline_results"]
    assert res_ok["failed_stage"] is None
    assert res_ok["execution_result"].outputs["out"] == 15
    assert res_ok["compile_duration_ms"] >= 0.0
    assert res_ok["execution_duration_ms"] >= 0.0

    at.button(key="rf_console_clear_btn").click().run()
    assert at.session_state["rf_console_cleared"] is True
    at.button(key="rf_console_restore_btn").click().run()
    assert at.session_state["rf_console_cleared"] is False

    # 5. Light & Dark theme toggle works cleanly alongside IDE controls
    at.segmented_control(key="rf_theme_selector").set_value("☀️ Light").run()
    assert not at.exception
    at.segmented_control(key="rf_theme_selector").set_value("🌙 Dark").run()
    assert not at.exception

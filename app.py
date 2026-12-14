"""Streamlit User Interface for RuleFlow Compiler Studio.

A sleek, dark IDE-inspired developer workbench for the RuleFlow Compiler,
visualizing the complete pipeline from source code to TAC virtual machine execution.
"""

import html
import json
import os
import statistics
import time
import uuid
from pathlib import Path
from typing import Dict, Any, List, Optional
import altair as alt
import pandas as pd
import streamlit as st

from ruleflow.lexer import Lexer, LexerError
from ruleflow.parser import Parser, ParserError
from ruleflow.semantic import SemanticAnalyzer, SemanticError
from ruleflow.ir import IRGenerator
from ruleflow.optimizer import Optimizer
from ruleflow.codegen import CodeGenerator
from ruleflow.export_studio import build_export_filename, collect_export_artifacts, sanitize_export_stem
from ruleflow.benchmark import (
    MAX_REPETITIONS,
    MAX_WARMUP_RUNS,
    append_benchmark_history,
    build_benchmark_csv,
    build_benchmark_json,
    build_benchmark_markdown,
    build_benchmark_report,
    filter_benchmark_history,
    format_duration_adaptive,
    run_benchmark,
)
from ruleflow.testing import (
    TestCase,
    TestStatus,
    build_test_report,
    compute_source_fingerprint,
    parse_key_value_assignments,
    run_test_suite,
    validate_inputs_against_types,
)
from ruleflow.python_codegen import PythonCodeGenerationError, PythonCodeGenerator
from ruleflow.execution import Executor, ExecutionError
from ruleflow.ide import (
    build_execution_console_state,
    check_bracket_balance,
    extract_diagnostic_targets,
    find_matches,
    format_ruleflow_indentation,
    line_col_to_char_offset,
    replace_all_matches,
    replace_single_match,
)
from ruleflow.static_analysis import (
    ComplexityThresholds,
    FindingCategory,
    FindingSeverity,
    StaticAnalyzerEngine,
    append_analysis_history,
    build_cfg_mermaid,
    compare_analysis_snapshots,
    compute_function_hub_metrics,
    filter_and_sort_findings,
    format_static_analysis_json,
    format_static_analysis_markdown,
    render_cfg_flow_html,
)
from ruleflow.workspace import (
    ArchiveSecurityError,
    MalformedWorkspaceError,
    WorkspaceConflictError,
    WorkspaceError,
    WorkspaceManager,
    WorkspaceNotFoundError,
    WorkspaceValidationError,
    export_project_zip,
    import_project_zip,
)
from ruleflow.diagnostics import (
    DiagnosticFormatter,
    DiagnosticReporter,
    DiagnosticSeverity,
    TOKEN_CATEGORIES,
    build_token_records,
    filter_token_records,
    flatten_ast_tree,
    format_source_location_snippet,
    format_tokens_for_display,
    highlight_ruleflow_html,
)

# -------------------------------------------------------------
# Page Configuration
# -------------------------------------------------------------
st.set_page_config(
    page_title="RuleFlow Compiler Studio",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded",
)


def clean_html_markup(html_str: str) -> str:
    """Strip indentation and blank lines so CommonMark never creates code blocks."""
    return "\n".join(line.strip() for line in html_str.splitlines() if line.strip())


def render_html(html_str: str) -> None:
    """Render HTML safely without markdown indentation issues."""
    st.markdown(clean_html_markup(html_str), unsafe_allow_html=True)


def render_html_into(container: Any, html_str: str) -> None:
    """Render HTML safely into a specific Streamlit container or st.empty placeholder."""
    container.markdown(clean_html_markup(html_str), unsafe_allow_html=True)


def _count_ast_nodes(node: Any) -> int:
    """Count total AST nodes recursively for accurate parser statistics."""
    if node is None:
        return 0
    if isinstance(node, list):
        return sum(_count_ast_nodes(item) for item in node)
    if not hasattr(node, "__dict__"):
        return 0
    total = 1
    for key, val in node.__dict__.items():
        if key in ("line", "column"):
            continue
        if isinstance(val, list) or hasattr(val, "__dict__"):
            total += _count_ast_nodes(val)
    return total


# -------------------------------------------------------------
# Dual Theme Architecture & Persistence
# -------------------------------------------------------------
THEME_SELECTOR_OPTIONS = ["🌙 Dark", "☀️ Light"]
THEME_OPTION_TO_KEY = {"🌙 Dark": "dark", "☀️ Light": "light"}
THEME_KEY_TO_OPTION = {"dark": "🌙 Dark", "light": "☀️ Light"}
THEME_DISPLAY_NAMES = {
    "dark": "🌙 Obsidian Black",
    "light": "☀️ Clean Arctic",
}

THEME_CONFIGS: Dict[str, Dict[str, str]] = {
    "dark": {
        "color_scheme": "dark",
        "bg_primary": "#000000",
        "bg_sidebar": "#080808",
        "bg_panel": "#111111",
        "bg_secondary": "#181818",
        "bg_elevated": "#202020",
        "bg_editor": "#0A0A0A",
        "accent_primary": "#A78BFA",
        "accent_primary_hover": "#8B5CF6",
        "accent_primary_soft": "rgba(167, 139, 250, 0.14)",
        "accent_primary_border": "rgba(167, 139, 250, 0.34)",
        "accent_primary_text": "#C4B5FD",
        "accent_secondary": "#38BDF8",
        "accent_secondary_soft": "rgba(56, 189, 248, 0.12)",
        "accent_secondary_border": "rgba(56, 189, 248, 0.30)",
        "accent_secondary_text": "#7DD3FC",
        "text_primary": "#F5F5F5",
        "text_secondary": "#A1A1AA",
        "text_muted": "#71717A",
        "border_color": "#292929",
        "border_strong": "#3F3F46",
        "color_success": "#34D399",
        "color_success_soft": "rgba(52, 211, 153, 0.12)",
        "color_success_border": "rgba(52, 211, 153, 0.28)",
        "color_warning": "#FBBF24",
        "color_warning_soft": "rgba(251, 191, 36, 0.12)",
        "color_warning_border": "rgba(251, 191, 36, 0.28)",
        "color_error": "#F87171",
        "color_error_soft": "rgba(248, 113, 113, 0.12)",
        "color_error_border": "rgba(248, 113, 113, 0.32)",
        "diag_bg": "rgba(248, 113, 113, 0.08)",
        "diag_sug_text": "#E4E4E7",
        "clean_bg": "rgba(52, 211, 153, 0.07)",
        "neutral_soft": "rgba(161, 161, 170, 0.12)",
        "track_idle": "rgba(113, 113, 122, 0.35)",
        "tab_hover_bg": "rgba(255, 255, 255, 0.06)",
        "scrollbar_thumb": "rgba(113, 113, 122, 0.45)",
        "shadow_card": "0 1px 2px rgba(0, 0, 0, 0.45)",
        "shadow_elevated": "0 6px 16px rgba(0, 0, 0, 0.65)",
        "primary_btn_text": "#09090B",
        "code_kw": "#C4B5FD",
        "code_str": "#34D399",
        "code_num": "#FBBF24",
        "code_com": "#71717A",
        "code_fn": "#38BDF8",
        "code_op": "#D4D4D8",
        "gdg_bg_cell": "#111111",
        "gdg_bg_header": "#181818",
        "gdg_text": "#F5F5F5",
        "gdg_text_header": "#A1A1AA",
    },
    "light": {
        "color_scheme": "light",
        "bg_primary": "#F4F6FA",
        "bg_sidebar": "#FFFFFF",
        "bg_panel": "#FFFFFF",
        "bg_secondary": "#F8FAFC",
        "bg_elevated": "#F1F5F9",
        "bg_editor": "#FFFFFF",
        "accent_primary": "#6D4AFF",
        "accent_primary_hover": "#5935DC",
        "accent_primary_soft": "rgba(109, 74, 255, 0.10)",
        "accent_primary_border": "rgba(109, 74, 255, 0.28)",
        "accent_primary_text": "#5935DC",
        "accent_secondary": "#0284C7",
        "accent_secondary_soft": "rgba(2, 132, 199, 0.10)",
        "accent_secondary_border": "rgba(2, 132, 199, 0.28)",
        "accent_secondary_text": "#0369A1",
        "text_primary": "#111827",
        "text_secondary": "#475569",
        "text_muted": "#64748B",
        "border_color": "#E2E8F0",
        "border_strong": "#CBD5E1",
        "color_success": "#059669",
        "color_success_soft": "rgba(5, 150, 105, 0.10)",
        "color_success_border": "rgba(5, 150, 105, 0.28)",
        "color_warning": "#B45309",
        "color_warning_soft": "rgba(180, 83, 9, 0.10)",
        "color_warning_border": "rgba(180, 83, 9, 0.28)",
        "color_error": "#DC2626",
        "color_error_soft": "rgba(220, 38, 38, 0.08)",
        "color_error_border": "rgba(220, 38, 38, 0.28)",
        "diag_bg": "rgba(220, 38, 38, 0.05)",
        "diag_sug_text": "#0F172A",
        "clean_bg": "rgba(5, 150, 105, 0.07)",
        "neutral_soft": "rgba(100, 116, 139, 0.10)",
        "track_idle": "rgba(100, 116, 139, 0.25)",
        "tab_hover_bg": "rgba(15, 23, 42, 0.04)",
        "scrollbar_thumb": "rgba(100, 116, 139, 0.30)",
        "shadow_card": "0 1px 2px rgba(15, 23, 42, 0.05), 0 1px 3px rgba(15, 23, 42, 0.04)",
        "shadow_elevated": "0 4px 12px rgba(15, 23, 42, 0.09)",
        "primary_btn_text": "#FFFFFF",
        "code_kw": "#6D4AFF",
        "code_str": "#047857",
        "code_num": "#B45309",
        "code_com": "#64748B",
        "code_fn": "#0284C7",
        "code_op": "#475569",
        "gdg_bg_cell": "#FFFFFF",
        "gdg_bg_header": "#F8FAFC",
        "gdg_text": "#111827",
        "gdg_text_header": "#475569",
    },
}


def _get_theme_prefs_path() -> Path:
    """Return path to persisted local theme preference JSON file."""
    override = os.environ.get("RULEFLOW_THEME_FILE")
    if override:
        return Path(override)
    return Path.home() / ".ruleflow_studio" / "theme.json"


def _load_saved_theme() -> str:
    """Load persisted theme from query_params or local preferences, defaulting to dark."""
    try:
        qp_val = st.query_params.get("theme")
        if isinstance(qp_val, list):
            qp_val = qp_val[0] if qp_val else None
        if isinstance(qp_val, str) and qp_val.lower() in THEME_CONFIGS:
            return qp_val.lower()
    except Exception:
        pass

    prefs_path = _get_theme_prefs_path()
    try:
        if prefs_path.exists():
            data = json.loads(prefs_path.read_text(encoding="utf-8"))
            saved = str(data.get("theme", "")).lower()
            if saved in THEME_CONFIGS:
                return saved
    except Exception:
        pass

    return "dark"


def _persist_theme(theme_key: str) -> None:
    """Persist selected theme in Streamlit query_params and user preference file."""
    if theme_key not in THEME_CONFIGS:
        return
    try:
        st.query_params["theme"] = theme_key
    except Exception:
        pass
    prefs_path = _get_theme_prefs_path()
    try:
        prefs_path.parent.mkdir(parents=True, exist_ok=True)
        prefs_path.write_text(json.dumps({"theme": theme_key}), encoding="utf-8")
    except OSError:
        pass


def _on_theme_change() -> None:
    """Handle theme segmented-control transitions smoothly without resetting workspace state."""
    selected_label = st.session_state.get("rf_theme_selector")
    if selected_label in THEME_OPTION_TO_KEY:
        new_theme = THEME_OPTION_TO_KEY[selected_label]
        st.session_state["rf_theme"] = new_theme
        _persist_theme(new_theme)
    else:
        current = st.session_state.get("rf_theme", "dark")
        st.session_state["rf_theme_selector"] = THEME_KEY_TO_OPTION.get(current, "🌙 Dark")


if "rf_theme" not in st.session_state:
    st.session_state["rf_theme"] = _load_saved_theme()
active_theme = st.session_state["rf_theme"]
if active_theme not in THEME_CONFIGS:
    active_theme = "dark"
    st.session_state["rf_theme"] = active_theme

if "rf_theme_selector" not in st.session_state:
    st.session_state["rf_theme_selector"] = THEME_KEY_TO_OPTION[active_theme]


def build_theme_css(theme_key: str) -> str:
    """Generate complete semantic CSS stylesheet parameterized by active theme tokens."""
    t = THEME_CONFIGS.get(theme_key, THEME_CONFIGS["dark"])
    return f"""
<style>
/* 1. Design Tokens ({theme_key.upper()}) */
:root {{
    color-scheme: {t["color_scheme"]};
    --bg-primary: {t["bg_primary"]};
    --bg-main: {t["bg_primary"]};
    --bg-sidebar: {t["bg_sidebar"]};
    --bg-panel: {t["bg_panel"]};
    --bg-secondary: {t["bg_secondary"]};
    --bg-elevated: {t["bg_elevated"]};
    --bg-editor: {t["bg_editor"]};
    --border-color: {t["border_color"]};
    --border-subtle: {t["border_color"]};
    --border-strong: {t["border_strong"]};
    --accent-primary: {t["accent_primary"]};
    --accent-violet: {t["accent_primary"]};
    --accent-primary-hover: {t["accent_primary_hover"]};
    --accent-primary-soft: {t["accent_primary_soft"]};
    --accent-violet-soft: {t["accent_primary_soft"]};
    --accent-primary-border: {t["accent_primary_border"]};
    --accent-primary-text: {t["accent_primary_text"]};
    --accent-secondary: {t["accent_secondary"]};
    --accent-cyan: {t["accent_secondary"]};
    --accent-secondary-soft: {t["accent_secondary_soft"]};
    --accent-cyan-soft: {t["accent_secondary_soft"]};
    --accent-secondary-border: {t["accent_secondary_border"]};
    --accent-secondary-text: {t["accent_secondary_text"]};
    --status-success: {t["color_success"]};
    --color-success: {t["color_success"]};
    --color-success-soft: {t["color_success_soft"]};
    --color-success-border: {t["color_success_border"]};
    --status-warning: {t["color_warning"]};
    --color-warning: {t["color_warning"]};
    --color-warning-soft: {t["color_warning_soft"]};
    --color-warning-border: {t["color_warning_border"]};
    --status-error: {t["color_error"]};
    --color-error: {t["color_error"]};
    --color-error-soft: {t["color_error_soft"]};
    --color-error-border: {t["color_error_border"]};
    --diag-bg: {t["diag_bg"]};
    --diag-sug-text: {t["diag_sug_text"]};
    --clean-bg: {t["clean_bg"]};
    --neutral-soft: {t["neutral_soft"]};
    --track-idle: {t["track_idle"]};
    --tab-hover-bg: {t["tab_hover_bg"]};
    --scrollbar-thumb: {t["scrollbar_thumb"]};
    --shadow-card: {t["shadow_card"]};
    --shadow-elevated: {t["shadow_elevated"]};
    --primary-btn-text: {t["primary_btn_text"]};
    --code-kw: {t["code_kw"]};
    --code-str: {t["code_str"]};
    --code-num: {t["code_num"]};
    --code-com: {t["code_com"]};
    --code-fn: {t["code_fn"]};
    --code-op: {t["code_op"]};
    --gdg-bg-cell: {t["gdg_bg_cell"]};
    --gdg-bg-cell-medium: {t["gdg_bg_cell"]};
    --gdg-bg-header: {t["gdg_bg_header"]};
    --gdg-bg-header-has-focus: {t["bg_elevated"]};
    --gdg-bg-header-hovered: {t["bg_elevated"]};
    --gdg-text-dark: {t["gdg_text"]};
    --gdg-text-medium: {t["text_secondary"]};
    --gdg-text-light: {t["text_muted"]};
    --gdg-text-header: {t["gdg_text_header"]};
    --gdg-border-color: {t["border_color"]};
    --gdg-accent-color: {t["accent_primary"]};
    --gdg-accent-light: {t["accent_primary_soft"]};
    --text-primary: {t["text_primary"]};
    --text-secondary: {t["text_secondary"]};
    --text-muted: {t["text_muted"]};
    --font-sans: "Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    --font-mono: "JetBrains Mono", "Fira Code", Consolas, "Courier New", monospace;
    --radius-md: 8px;
    --radius-lg: 10px;
}}

/* 2. Global Workspace, Native App Chrome & Scrollbars */
html, body, .stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"] {{
    background-color: var(--bg-primary) !important;
    color: var(--text-primary) !important;
    font-family: var(--font-sans);
    transition: background-color 0.2s ease, color 0.18s ease;
}}

[data-testid="stHeader"] {{
    background-color: var(--bg-primary) !important;
    border-bottom: 1px solid var(--border-color) !important;
    color: var(--text-secondary) !important;
}}

[data-testid="stHeader"] button,
[data-testid="stToolbar"] button,
[data-testid="stSidebarCollapseButton"] button {{
    color: var(--text-secondary) !important;
}}

[data-testid="stHeader"] svg,
[data-testid="stToolbar"] svg,
[data-testid="stSidebarCollapseButton"] svg {{
    fill: currentColor !important;
    color: var(--text-secondary) !important;
}}

.block-container {{
    padding-top: 1.15rem !important;
    padding-bottom: 2rem !important;
    max-width: 98% !important;
}}

h1, h2, h3, h4, p, li, label,
[data-testid="stMarkdownContainer"] p,
[data-testid="stMarkdownContainer"] li,
[data-testid="stMarkdownContainer"] strong {{
    color: var(--text-primary);
}}

h1, h2, h3, h4 {{
    font-family: var(--font-sans);
    letter-spacing: -0.015em;
}}

[data-testid="stCaptionContainer"],
[data-testid="stCaptionContainer"] * {{
    color: var(--text-secondary) !important;
}}

code, pre, [data-testid="stCode"], [data-testid="stCodeBlock"] {{
    font-family: var(--font-mono) !important;
}}

[data-testid="stCodeBlock"] pre,
[data-testid="stCodeBlock"] > div {{
    background-color: var(--bg-editor) !important;
    color: var(--text-primary) !important;
    border: 1px solid var(--border-color) !important;
    border-radius: var(--radius-md) !important;
}}

[data-testid="stCodeBlock"] code,
[data-testid="stMarkdownContainer"] code {{
    background-color: var(--bg-secondary) !important;
    color: var(--accent-primary-text) !important;
    border: 1px solid var(--border-color);
    border-radius: 4px;
    padding: 0.08rem 0.32rem;
}}

[data-testid="stCodeBlock"] pre code {{
    background-color: transparent !important;
    color: var(--text-primary) !important;
    border: none !important;
    padding: 0 !important;
    font-family: var(--font-mono) !important;
}}

[data-testid="stCodeBlock"] .token {{
    background-color: transparent !important;
    border: none !important;
}}

[data-testid="stCodeBlock"] .token.keyword,
[data-testid="stCodeBlock"] .token.control {{
    color: var(--code-kw) !important;
    font-weight: 600;
}}

[data-testid="stCodeBlock"] .token.string,
[data-testid="stCodeBlock"] .token.char {{
    color: var(--code-str) !important;
}}

[data-testid="stCodeBlock"] .token.number,
[data-testid="stCodeBlock"] .token.boolean {{
    color: var(--code-num) !important;
}}

[data-testid="stCodeBlock"] .token.comment {{
    color: var(--code-com) !important;
    font-style: italic;
}}

[data-testid="stCodeBlock"] .token.builtin,
[data-testid="stCodeBlock"] .token.function {{
    color: var(--code-fn) !important;
}}

[data-testid="stCodeBlock"] .token.operator,
[data-testid="stCodeBlock"] .token.punctuation {{
    color: var(--code-op) !important;
}}

[data-testid="stCodeCopyButton"] {{
    color: var(--text-secondary) !important;
    background-color: var(--bg-secondary) !important;
    border: 1px solid var(--border-color) !important;
    border-radius: 6px !important;
}}

[data-testid="stJson"],
[data-testid="stJson"] * {{
    background-color: var(--bg-editor) !important;
    color: var(--text-primary) !important;
}}

*::-webkit-scrollbar {{
    width: 8px;
    height: 8px;
}}
*::-webkit-scrollbar-track {{
    background: transparent;
}}
*::-webkit-scrollbar-thumb {{
    background: var(--scrollbar-thumb);
    border-radius: 999px;
}}

/* 3. Sidebar Workspace */
[data-testid="stSidebar"],
[data-testid="stSidebarContent"] {{
    background-color: var(--bg-sidebar) !important;
    color: var(--text-primary) !important;
}}

[data-testid="stSidebar"] {{
    border-right: 1px solid var(--border-color) !important;
    transition: background-color 0.2s ease, border-color 0.2s ease;
}}

[data-testid="stSidebar"] label,
[data-testid="stSidebar"] label p,
[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p,
[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] li,
[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] strong {{
    color: var(--text-primary) !important;
}}

[data-testid="stSidebar"] hr {{
    border-color: var(--border-color) !important;
    margin: 0.75rem 0 !important;
}}

.rf-side-label {{
    font-size: 0.68rem;
    font-weight: 700;
    letter-spacing: 0.11em;
    text-transform: uppercase;
    color: var(--text-muted);
    margin: 0.25rem 0 0.45rem 0;
}}

.rf-side-project-card {{
    background: var(--bg-panel);
    border: 1px solid var(--border-color);
    border-radius: var(--radius-md);
    padding: 0.65rem 0.8rem;
    margin-bottom: 0.75rem;
    box-shadow: var(--shadow-card);
}}

.rf-side-project-title {{
    font-size: 0.84rem;
    font-weight: 700;
    color: var(--text-primary);
    display: flex;
    align-items: center;
    justify-content: space-between;
}}

.rf-side-project-version {{
    font-size: 0.68rem;
    color: var(--accent-primary-text);
    font-weight: 700;
}}

.rf-side-project-meta {{
    font-size: 0.71rem;
    color: var(--text-secondary);
    margin-top: 0.2rem;
}}

.rf-side-stage-list {{
    display: flex;
    flex-direction: column;
    gap: 0.28rem;
    margin-top: 0.35rem;
}}

.rf-side-stage-item {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 0.34rem 0.55rem;
    border-radius: 6px;
    background: var(--bg-secondary);
    border: 1px solid var(--border-color);
    font-size: 0.74rem;
    color: var(--text-secondary);
    transition: background-color 0.16s ease, border-color 0.16s ease;
}}

.rf-side-stage-item.is-passed {{
    color: var(--text-primary);
    border-color: var(--color-success-border);
}}

.rf-side-stage-item.is-failed {{
    color: var(--color-error);
    border-color: var(--color-error-border);
    background: var(--color-error-soft);
}}

.rf-side-stage-item.is-skipped {{
    opacity: 0.5;
}}

.rf-side-dot {{
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background: var(--text-muted);
    display: inline-block;
}}
.rf-side-dot.passed {{ background: var(--color-success); }}
.rf-side-dot.failed {{ background: var(--color-error); }}
.rf-side-dot.pending {{ background: var(--accent-secondary); }}

/* 4. Top IDE Header & Theme Switcher */
.rf-header-container {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.75rem;
    padding: 0.85rem 1.15rem;
    background: var(--bg-panel);
    border: 1px solid var(--border-color);
    border-radius: var(--radius-lg);
    box-shadow: var(--shadow-card);
    margin-bottom: 0.35rem;
    transition: background-color 0.2s ease, border-color 0.2s ease;
}}

.rf-header-left {{
    display: flex;
    align-items: center;
    gap: 0.85rem;
}}

.rf-logo-badge {{
    width: 38px;
    height: 38px;
    display: flex;
    align-items: center;
    justify-content: center;
    background: var(--accent-primary-soft);
    color: var(--accent-primary-text);
    border: 1px solid var(--accent-primary-border);
    border-radius: var(--radius-md);
    font-weight: 800;
    font-size: 0.95rem;
    letter-spacing: -0.03em;
    flex-shrink: 0;
}}

.rf-title {{
    font-size: 1.15rem;
    font-weight: 700;
    color: var(--text-primary) !important;
    margin: 0;
    line-height: 1.25;
}}

.rf-subtitle {{
    font-size: 0.78rem;
    color: var(--text-secondary) !important;
    margin: 0.12rem 0 0 0;
}}

.rf-header-badges {{
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.45rem;
}}

.rf-badge {{
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
    padding: 0.28rem 0.65rem;
    font-size: 0.72rem;
    font-weight: 600;
    border-radius: 9999px;
    border: 1px solid transparent;
}}

.rf-badge-status-idle {{
    background: var(--neutral-soft);
    color: var(--text-secondary);
    border-color: var(--border-color);
}}

.rf-badge-status-pass {{
    background: var(--color-success-soft);
    color: var(--color-success);
    border-color: var(--color-success-border);
}}

.rf-badge-status-warn {{
    background: var(--color-warning-soft);
    color: var(--color-warning);
    border-color: var(--color-warning-border);
}}

.rf-badge-status-fail {{
    background: var(--color-error-soft);
    color: var(--color-error);
    border-color: var(--color-error-border);
}}

.rf-badge-theme {{
    background: var(--accent-secondary-soft);
    color: var(--accent-secondary-text);
    border-color: var(--accent-secondary-border);
}}

.rf-badge-version {{
    background: var(--accent-primary-soft);
    color: var(--accent-primary-text);
    border-color: var(--accent-primary-border);
}}

.rf-github-link {{
    color: var(--text-secondary) !important;
    text-decoration: none !important;
    font-size: 0.73rem;
    font-weight: 600;
    padding: 0.28rem 0.65rem;
    background: var(--bg-secondary);
    border: 1px solid var(--border-color);
    border-radius: 9999px;
    transition: border-color 0.18s ease, color 0.18s ease, background-color 0.18s ease;
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
}}
.rf-github-link:hover {{
    color: var(--accent-secondary) !important;
    border-color: var(--accent-secondary) !important;
}}

.rf-theme-switch-label {{
    font-size: 0.64rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    color: var(--text-muted);
    margin-bottom: 0.25rem;
}}

[data-testid="stSegmentedControl"] {{
    background: var(--bg-panel);
    border: 1px solid var(--border-color);
    border-radius: var(--radius-md);
    padding: 0.2rem;
    box-shadow: var(--shadow-card);
}}

[data-testid="stSegmentedControl"] button,
[data-testid="stSegmentedControl"] button * {{
    border-radius: 6px !important;
    font-size: 0.76rem !important;
    font-weight: 600 !important;
    color: var(--text-secondary) !important;
    background: transparent !important;
    border-color: transparent !important;
    transition: all 0.16s ease !important;
}}

[data-testid="stSegmentedControl"] button:hover,
[data-testid="stSegmentedControl"] button:hover * {{
    color: var(--text-primary) !important;
}}

[data-testid="stSegmentedControl"] button[aria-checked="true"],
[data-testid="stSegmentedControl"] button[aria-checked="true"] *,
[data-testid="stSegmentedControl"] button[aria-pressed="true"],
[data-testid="stSegmentedControl"] button[aria-pressed="true"] * {{
    background-color: var(--accent-primary) !important;
    color: var(--primary-btn-text) !important;
    border-color: var(--accent-primary) !important;
}}

.rf-divider {{
    height: 1px;
    background: var(--border-color);
    margin: 0.3rem 0 0.85rem 0;
}}

/* 5. Compact 6-Card Compiler KPIs */
.rf-kpi-grid {{
    display: grid;
    grid-template-columns: repeat(6, minmax(0, 1fr));
    gap: 0.6rem;
    margin-bottom: 0.9rem;
}}

.rf-kpi-card {{
    background: var(--bg-panel);
    border: 1px solid var(--border-color);
    border-radius: var(--radius-md);
    padding: 0.7rem 0.85rem;
    box-shadow: var(--shadow-card);
    transition: border-color 0.18s ease, background-color 0.2s ease;
}}

.rf-kpi-card:hover {{
    border-color: var(--border-strong);
}}

.rf-kpi-top {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 0.25rem;
}}

.rf-kpi-label {{
    font-size: 0.67rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: var(--text-muted);
}}

.rf-kpi-icon {{
    color: var(--accent-secondary);
    opacity: 0.9;
    display: inline-flex;
}}

.rf-kpi-value {{
    font-size: 1.15rem;
    font-weight: 700;
    color: var(--text-primary);
    font-family: var(--font-mono);
    line-height: 1.2;
}}

.rf-kpi-sub {{
    font-size: 0.7rem;
    color: var(--text-secondary);
    margin-top: 0.18rem;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}}

/* 6. Source Code IDE Editor Surface */
.rf-editor-chrome {{
    background: var(--bg-secondary);
    border: 1px solid var(--border-color);
    border-radius: var(--radius-md);
    padding: 0.5rem 0.9rem;
    margin-bottom: 0.35rem;
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 0.5rem;
    box-shadow: var(--shadow-card);
}}

.rf-editor-tab-active {{
    display: inline-flex;
    align-items: center;
    gap: 0.45rem;
    font-size: 0.78rem;
    font-weight: 600;
    color: var(--text-primary);
    font-family: var(--font-mono);
}}

.rf-editor-dot {{
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background: var(--accent-primary);
}}

.rf-editor-dirty-pill {{
    font-size: 0.65rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: var(--color-warning);
    background: var(--color-warning-soft);
    border: 1px solid var(--color-warning-border);
    padding: 0.08rem 0.42rem;
    border-radius: 999px;
}}

.rf-editor-meta {{
    font-size: 0.71rem;
    color: var(--text-secondary);
    font-family: var(--font-mono);
}}

[data-testid="stTextArea"] textarea,
[data-testid="stTextInput"] input {{
    font-family: var(--font-mono) !important;
    font-size: 0.86rem !important;
    line-height: 1.55 !important;
    background-color: var(--bg-editor) !important;
    color: var(--text-primary) !important;
    border: 1px solid var(--border-color) !important;
    border-radius: var(--radius-md) !important;
    padding: 0.75rem 0.9rem !important;
    caret-color: var(--accent-secondary) !important;
    transition: background-color 0.2s ease, color 0.18s ease, border-color 0.16s ease;
}}

[data-testid="stTextArea"] textarea::placeholder,
[data-testid="stTextInput"] input::placeholder {{
    color: var(--text-muted) !important;
    opacity: 1 !important;
}}

[data-testid="stTextArea"] textarea:focus,
[data-testid="stTextInput"] input:focus {{
    border-color: var(--accent-primary) !important;
    box-shadow: 0 0 0 1px var(--accent-primary) !important;
}}

[data-testid="stTextInput"] label,
[data-testid="stTextArea"] label {{
    color: var(--text-secondary) !important;
}}

/* Radio mode pill group & Toggles */
[data-testid="stRadio"] > div[role="radiogroup"] {{
    background: var(--bg-panel);
    border: 1px solid var(--border-color);
    border-radius: var(--radius-md);
    padding: 0.22rem 0.5rem;
    gap: 0.5rem;
    box-shadow: var(--shadow-card);
}}

[data-testid="stRadio"] label,
[data-testid="stRadio"] label p,
[data-testid="stRadio"] span,
[data-testid="stCheckbox"] label,
[data-testid="stCheckbox"] label p,
[data-testid="stCheckbox"] span {{
    color: var(--text-primary) !important;
}}

/* 7. Action Control Buttons */
.stButton > button {{
    height: 2.5rem !important;
    border-radius: var(--radius-md) !important;
    font-weight: 600 !important;
    font-size: 0.82rem !important;
    transition: background-color 0.16s ease, border-color 0.16s ease, color 0.16s ease !important;
}}

button[kind="primary"],
button[kind="primary"] p,
button[kind="primary"] span,
button[kind="primary"] div {{
    color: var(--primary-btn-text) !important;
}}

button[kind="primary"] {{
    background-color: var(--accent-primary) !important;
    border: 1px solid var(--accent-primary) !important;
}}

button[kind="primary"]:hover:not(:disabled) {{
    background-color: var(--accent-primary-hover) !important;
    border-color: var(--accent-primary-hover) !important;
}}

button[kind="secondary"] {{
    background-color: var(--bg-panel) !important;
    color: var(--text-primary) !important;
    border: 1px solid var(--border-color) !important;
    box-shadow: var(--shadow-card);
}}

button[kind="secondary"] p,
button[kind="secondary"] span,
button[kind="secondary"] div {{
    color: var(--text-primary) !important;
}}

button[kind="secondary"]:hover:not(:disabled),
button[kind="secondary"]:hover:not(:disabled) p,
button[kind="secondary"]:hover:not(:disabled) span {{
    border-color: var(--accent-secondary) !important;
    color: var(--accent-secondary) !important;
}}

button[kind="secondary"]:hover:not(:disabled) {{
    background-color: var(--bg-secondary) !important;
}}

.stButton > button:disabled {{
    opacity: 0.45 !important;
    cursor: not-allowed !important;
}}

/* 8. Connected 9-Node Compiler Pipeline Visualization */
@keyframes rf-node-pulse {{
    0%, 100% {{ border-color: var(--accent-secondary); }}
    50% {{ border-color: var(--accent-primary); }}
}}

@keyframes rf-beam-flow {{
    0% {{ transform: translateX(-100%); }}
    100% {{ transform: translateX(220%); }}
}}

@keyframes rf-beam-flow-vertical {{
    0% {{ transform: translateY(-100%); }}
    100% {{ transform: translateY(220%); }}
}}

@keyframes rf-dot-blink {{
    0%, 100% {{ opacity: 1; }}
    50% {{ opacity: 0.4; }}
}}

.rf-arch-wrapper {{
    background: var(--bg-panel);
    border: 1px solid var(--border-color);
    border-radius: var(--radius-lg);
    padding: 0.85rem 1rem;
    margin-bottom: 0.9rem;
    box-shadow: var(--shadow-card);
    transition: background-color 0.2s ease, border-color 0.2s ease;
}}

.rf-arch-title-bar {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.55rem;
    margin-bottom: 0.75rem;
    padding-bottom: 0.55rem;
    border-bottom: 1px solid var(--border-color);
}}

.rf-arch-heading-group {{
    display: flex;
    align-items: center;
    gap: 0.5rem;
}}

.rf-arch-title-dot {{
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: var(--text-muted);
}}
.rf-arch-title-dot.running {{
    background: var(--accent-secondary);
    animation: rf-dot-blink 1s ease-in-out infinite;
}}
.rf-arch-title-dot.passed {{ background: var(--color-success); }}
.rf-arch-title-dot.failed {{ background: var(--color-error); }}

.rf-arch-title-text {{
    font-size: 0.76rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    color: var(--text-primary);
}}

.rf-arch-subtitle-chip {{
    font-size: 0.67rem;
    font-weight: 600;
    color: var(--text-secondary);
    background: var(--bg-secondary);
    border: 1px solid var(--border-color);
    padding: 0.12rem 0.48rem;
    border-radius: 999px;
}}

.rf-arch-telemetry {{
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.45rem;
    font-size: 0.71rem;
}}

.rf-telemetry-chip {{
    display: inline-flex;
    align-items: center;
    gap: 0.3rem;
    padding: 0.18rem 0.5rem;
    border-radius: 6px;
    background: var(--bg-secondary);
    border: 1px solid var(--border-color);
}}

.rf-telemetry-label {{
    color: var(--text-muted);
    font-weight: 600;
    text-transform: uppercase;
    font-size: 0.63rem;
}}

.rf-telemetry-val {{
    color: var(--text-primary);
    font-weight: 600;
    font-family: var(--font-mono);
}}

.rf-arch-pipeline {{
    display: flex;
    align-items: stretch;
    justify-content: space-between;
    gap: 0;
    overflow-x: auto;
    padding: 0.3rem 0.1rem 0.45rem 0.1rem;
    scrollbar-width: thin;
    scrollbar-color: var(--scrollbar-thumb) transparent;
}}

.rf-arch-pipeline::-webkit-scrollbar {{ height: 5px; }}
.rf-arch-pipeline::-webkit-scrollbar-thumb {{
    background: var(--scrollbar-thumb);
    border-radius: 999px;
}}

.rf-arch-node {{
    flex: 1 0 106px;
    min-width: 106px;
    position: relative;
    background: var(--bg-secondary);
    border: 1px solid var(--border-color);
    border-radius: var(--radius-md);
    padding: 0.6rem 0.45rem;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: space-between;
    gap: 0.28rem;
    text-align: center;
    transition: border-color 0.18s ease, transform 0.18s ease, background-color 0.2s ease, box-shadow 0.18s ease;
}}

.rf-arch-node:hover {{
    transform: translateY(-1px);
    border-color: var(--border-strong);
}}

.rf-arch-node.is-selected {{
    border: 2px solid var(--accent-primary) !important;
    box-shadow: 0 0 0 1px var(--accent-primary);
    background: var(--bg-panel);
}}

.rf-selected-badge {{
    font-size: 0.56rem;
    font-weight: 700;
    letter-spacing: 0.07em;
    text-transform: uppercase;
    color: var(--accent-primary-text);
    background: var(--accent-primary-soft);
    border: 1px solid var(--accent-primary-border);
    padding: 0.06rem 0.38rem;
    border-radius: 999px;
    margin-bottom: 0.1rem;
}}

.rf-arch-node.state-passed {{
    border-color: var(--color-success-border);
    border-top: 2px solid var(--color-success);
}}

.rf-arch-node.state-running,
.rf-arch-node.state-active {{
    border-color: var(--accent-secondary) !important;
    border-top: 2px solid var(--accent-secondary) !important;
    animation: rf-node-pulse 1.2s ease-in-out infinite;
}}

.rf-arch-node.state-failed {{
    border-color: var(--color-error-border);
    border-top: 2px solid var(--color-error);
    background: var(--diag-bg);
}}

.rf-arch-node.state-skipped {{
    opacity: 0.58;
    border-style: dashed;
}}

.rf-arch-icon-wrap {{
    width: 28px;
    height: 28px;
    border-radius: 7px;
    display: flex;
    align-items: center;
    justify-content: center;
    background: var(--bg-panel);
    border: 1px solid var(--border-color);
    color: var(--text-secondary);
}}

.rf-arch-node.state-passed .rf-arch-icon-wrap {{
    color: var(--color-success);
    border-color: var(--color-success-border);
}}

.rf-arch-node.state-running .rf-arch-icon-wrap {{
    color: var(--accent-secondary);
    border-color: var(--accent-secondary-border);
}}

.rf-arch-node.state-failed .rf-arch-icon-wrap {{
    color: var(--color-error);
    border-color: var(--color-error-border);
}}

.rf-arch-node-num {{
    font-size: 0.59rem;
    font-weight: 700;
    color: var(--text-muted);
    text-transform: uppercase;
    letter-spacing: 0.06em;
}}

.rf-arch-node-name {{
    font-size: 0.75rem;
    font-weight: 700;
    color: var(--text-primary);
    line-height: 1.2;
    max-width: 100%;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
}}

.rf-arch-node-desc {{
    font-size: 0.64rem;
    color: var(--text-secondary);
    line-height: 1.25;
    min-height: 1.5em;
}}

.rf-arch-node-pill {{
    font-size: 0.6rem;
    font-weight: 700;
    padding: 0.12rem 0.44rem;
    border-radius: 999px;
    display: inline-flex;
    align-items: center;
    gap: 0.25rem;
    border: 1px solid transparent;
}}

.rf-pill-passed {{
    background: var(--color-success-soft);
    color: var(--color-success);
    border-color: var(--color-success-border);
}}

.rf-pill-running {{
    background: var(--accent-secondary-soft);
    color: var(--accent-secondary-text);
    border-color: var(--accent-secondary-border);
}}

.rf-pill-failed {{
    background: var(--color-error-soft);
    color: var(--color-error);
    border-color: var(--color-error-border);
}}

.rf-pill-pending {{
    background: var(--neutral-soft);
    color: var(--text-secondary);
    border-color: var(--border-color);
}}

.rf-pill-skipped {{
    background: var(--neutral-soft);
    color: var(--text-muted);
    border-color: var(--border-color);
}}

.rf-pill-dot {{
    width: 5px;
    height: 5px;
    border-radius: 50%;
    background: currentColor;
}}

/* Connectors */
.rf-arch-connector {{
    flex: 0 0 18px;
    display: flex;
    align-items: center;
    justify-content: center;
    user-select: none;
}}

.rf-conn-track {{
    position: relative;
    flex: 1 1 auto;
    height: 2px;
    background: var(--track-idle);
    border-radius: 999px;
    overflow: hidden;
}}

.rf-conn-fill {{
    position: absolute;
    inset: 0;
    width: 0%;
}}

.rf-conn-pulse {{
    display: none;
    position: absolute;
    inset: 0;
    width: 60%;
    background: linear-gradient(90deg, transparent, var(--accent-secondary), var(--accent-primary), transparent);
}}

.rf-conn-head {{
    width: 5px;
    height: 5px;
    border-top: 1.5px solid var(--text-muted);
    border-right: 1.5px solid var(--text-muted);
    transform: rotate(45deg);
    margin-left: -3px;
    flex-shrink: 0;
}}

.rf-arch-connector.conn-passed .rf-conn-fill {{
    width: 100%;
    background: linear-gradient(90deg, var(--color-success), var(--accent-secondary));
}}
.rf-arch-connector.conn-passed .rf-conn-head {{ border-color: var(--accent-secondary); }}

.rf-arch-connector.conn-running .rf-conn-fill {{
    width: 100%;
    background: var(--accent-secondary-border);
}}
.rf-arch-connector.conn-running .rf-conn-pulse {{
    display: block;
    animation: rf-beam-flow 1.1s linear infinite;
}}
.rf-arch-connector.conn-running .rf-conn-head {{ border-color: var(--accent-secondary); }}

.rf-arch-connector.conn-failed .rf-conn-fill {{
    width: 100%;
    background: linear-gradient(90deg, var(--color-success), var(--color-error));
}}
.rf-arch-connector.conn-failed .rf-conn-head {{ border-color: var(--color-error); }}

.rf-arch-connector.conn-skipped {{ opacity: 0.35; }}

/* Progress Footer */
.rf-arch-progress-footer {{
    margin-top: 0.55rem;
    padding-top: 0.5rem;
    border-top: 1px solid var(--border-color);
    display: flex;
    flex-direction: column;
    gap: 0.35rem;
}}

.rf-arch-progress-track {{
    width: 100%;
    height: 5px;
    background: var(--bg-editor);
    border: 1px solid var(--border-color);
    border-radius: 999px;
    overflow: hidden;
}}

.rf-arch-progress-fill {{
    height: 100%;
    border-radius: 999px;
    transition: width 0.3s ease;
}}
.rf-arch-progress-fill.prog-idle {{ background: var(--track-idle); }}
.rf-arch-progress-fill.prog-running {{ background: linear-gradient(90deg, var(--accent-primary), var(--accent-secondary)); }}
.rf-arch-progress-fill.prog-passed {{ background: linear-gradient(90deg, var(--color-success), var(--accent-secondary)); }}
.rf-arch-progress-fill.prog-failed {{ background: linear-gradient(90deg, var(--color-warning), var(--color-error)); }}

.rf-arch-progress-meta {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.45rem;
    font-size: 0.7rem;
    color: var(--text-secondary);
}}

/* 9. Diagnostics & Stage Panels */
.rf-diag-card {{
    background: var(--diag-bg);
    border: 1px solid var(--color-error-border);
    border-left: 3px solid var(--color-error);
    border-radius: var(--radius-md);
    padding: 0.9rem 1.05rem;
    margin-bottom: 0.75rem;
}}

.rf-diag-header {{
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.5rem;
    margin-bottom: 0.35rem;
}}

.rf-diag-code {{
    background: var(--color-error-soft);
    color: var(--color-error);
    border: 1px solid var(--color-error-border);
    font-family: var(--font-mono);
    font-weight: 700;
    font-size: 0.72rem;
    padding: 0.12rem 0.45rem;
    border-radius: 4px;
}}

.rf-diag-loc {{
    color: var(--text-secondary);
    font-size: 0.76rem;
    font-weight: 600;
    font-family: var(--font-mono);
}}

.rf-diag-msg {{
    color: var(--text-primary);
    font-size: 0.88rem;
    font-weight: 600;
    margin: 0.2rem 0;
}}

.rf-diag-suggestion {{
    background: var(--accent-secondary-soft);
    border-left: 3px solid var(--accent-secondary);
    color: var(--diag-sug-text);
    font-size: 0.79rem;
    padding: 0.4rem 0.75rem;
    border-radius: 0 5px 5px 0;
    margin-top: 0.45rem;
}}

/* Phase 9: Execution Console & IDE Workbench */
.rf-console-card {{
    background: var(--bg-panel);
    border: 1px solid var(--border-color);
    border-radius: var(--radius-md);
    padding: 0.85rem 1rem;
    margin: 0.5rem 0 0.85rem 0;
    box-shadow: var(--shadow-card);
}}

.rf-console-header {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 0.6rem;
    padding-bottom: 0.55rem;
    border-bottom: 1px solid var(--border-color);
    margin-bottom: 0.65rem;
}}

.rf-console-title {{
    font-size: 0.84rem;
    font-weight: 700;
    color: var(--text-primary);
    letter-spacing: 0.04em;
    text-transform: uppercase;
}}

.rf-console-metrics {{
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.5rem;
    font-family: var(--font-mono);
    font-size: 0.74rem;
    color: var(--text-secondary);
}}

.rf-console-chip {{
    background: var(--bg-secondary);
    border: 1px solid var(--border-color);
    border-radius: 999px;
    padding: 0.14rem 0.55rem;
    font-size: 0.71rem;
    font-weight: 600;
    color: var(--text-primary);
}}

.rf-console-chip.status-exec-success {{
    color: var(--color-success);
    border-color: var(--color-success-border);
    background: var(--color-success-soft);
}}

.rf-console-chip.status-compile-success {{
    color: var(--accent-secondary);
    border-color: var(--accent-secondary);
    background: var(--accent-secondary-soft);
}}

.rf-console-chip.status-compiling {{
    color: var(--color-warning);
    border-color: var(--color-warning-border);
    background: var(--color-warning-soft);
}}

.rf-console-chip.status-compile-failed,
.rf-console-chip.status-runtime-error {{
    color: var(--color-error);
    border-color: var(--color-error-border);
    background: var(--color-error-soft);
}}

.rf-console-stream {{
    background: var(--bg-editor);
    border: 1px solid var(--border-color);
    border-radius: var(--radius-sm);
    padding: 0.65rem 0.85rem;
    font-family: var(--font-mono);
    font-size: 0.8rem;
    line-height: 1.55;
    max-height: 210px;
    overflow-y: auto;
    color: var(--text-primary);
}}

.rf-console-stream.is-error {{
    border-color: var(--color-error-border);
    background: var(--diag-bg);
    color: var(--color-error);
}}

.rf-editor-target-pill {{
    font-size: 0.66rem;
    font-weight: 700;
    color: var(--accent-secondary);
    background: var(--accent-secondary-soft);
    border: 1px solid var(--accent-secondary);
    padding: 0.08rem 0.45rem;
    border-radius: 999px;
    font-family: var(--font-mono);
}}

.rf-bracket-warn-pill {{
    font-size: 0.66rem;
    font-weight: 600;
    color: var(--color-warning);
    background: var(--color-warning-soft);
    border: 1px solid var(--color-warning-border);
    padding: 0.08rem 0.42rem;
    border-radius: 999px;
    font-family: var(--font-mono);
}}

.rf-diag-clean-state {{
    background: var(--clean-bg);
    border: 1px solid var(--color-success-border);
    border-radius: var(--radius-md);
    padding: 0.75rem 1rem;
    margin-bottom: 0.9rem;
    display: flex;
    align-items: center;
    gap: 0.75rem;
}}

.rf-stage-header {{
    background: var(--bg-panel);
    border: 1px solid var(--border-color);
    border-radius: var(--radius-md);
    padding: 0.8rem 1.05rem;
    margin-bottom: 0.9rem;
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.5rem;
    box-shadow: var(--shadow-card);
}}

.rf-stage-title-wrap {{
    display: flex;
    align-items: center;
    gap: 0.65rem;
}}

.rf-stage-chip {{
    font-size: 0.7rem;
    font-weight: 700;
    letter-spacing: 0.06em;
    color: var(--accent-primary-text);
    background: var(--accent-primary-soft);
    border: 1px solid var(--accent-primary-border);
    padding: 0.2rem 0.5rem;
    border-radius: 5px;
    font-family: var(--font-mono);
}}

.rf-stage-heading {{
    font-size: 1rem;
    font-weight: 700;
    color: var(--text-primary);
    margin: 0;
}}

.rf-stage-desc {{
    font-size: 0.75rem;
    color: var(--text-secondary);
    margin: 0.12rem 0 0 0;
}}

.rf-skipped-state {{
    background: var(--bg-panel);
    border: 1px dashed var(--border-strong);
    border-radius: var(--radius-md);
    padding: 1.4rem;
    text-align: center;
    color: var(--text-secondary);
    font-size: 0.86rem;
}}

/* 10. IDE Stage Navigation Tabs */
.stTabs [data-baseweb="tab-list"] {{
    display: flex;
    gap: 0.25rem;
    background-color: var(--bg-panel);
    padding: 0.28rem;
    border-radius: var(--radius-md);
    border: 1px solid var(--border-color);
    box-shadow: var(--shadow-card);
    overflow-x: auto;
    white-space: nowrap;
}}

.stTabs [data-baseweb="tab"],
.stTabs [data-baseweb="tab"] p,
.stTabs [data-baseweb="tab"] span,
.stTabs [data-baseweb="tab"] div {{
    color: var(--text-secondary) !important;
}}

.stTabs [data-baseweb="tab"] {{
    border-radius: 6px;
    font-weight: 600;
    font-size: 0.8rem;
    padding: 0.42rem 0.8rem;
    background-color: transparent;
    border: 1px solid transparent;
    transition: color 0.15s ease, background-color 0.15s ease;
}}

.stTabs [data-baseweb="tab"]:hover,
.stTabs [data-baseweb="tab"]:hover p,
.stTabs [data-baseweb="tab"]:hover span {{
    color: var(--text-primary) !important;
}}

.stTabs [data-baseweb="tab"]:hover {{
    background-color: var(--tab-hover-bg);
}}

.stTabs [aria-selected="true"],
.stTabs [aria-selected="true"] p,
.stTabs [aria-selected="true"] span,
.stTabs [aria-selected="true"] div {{
    color: var(--text-primary) !important;
}}

.stTabs [aria-selected="true"] {{
    background-color: var(--bg-secondary) !important;
    border-color: var(--accent-primary-border) !important;
}}

.stTabs [data-baseweb="tab-highlight"] {{
    background-color: var(--accent-primary) !important;
}}

/* 11. Virtual Machine Terminal Console */
.rf-terminal {{
    background: var(--bg-editor);
    border: 1px solid var(--border-color);
    border-radius: var(--radius-lg);
    overflow: hidden;
    font-family: var(--font-mono);
    margin-top: 0.65rem;
    box-shadow: var(--shadow-card);
}}

.rf-terminal-topbar {{
    background: var(--bg-panel);
    padding: 0.45rem 0.85rem;
    display: flex;
    align-items: center;
    justify-content: space-between;
    border-bottom: 1px solid var(--border-color);
}}

.rf-terminal-dots {{ display: flex; gap: 0.35rem; }}
.rf-dot {{ width: 9px; height: 9px; border-radius: 50%; }}
.rf-dot-red {{ background: #ef4444; }}
.rf-dot-yellow {{ background: #eab308; }}
.rf-dot-green {{ background: #22c55e; }}

.rf-terminal-title {{
    color: var(--text-secondary);
    font-size: 0.72rem;
    font-weight: 600;
}}

.rf-terminal-body {{
    padding: 0.8rem 1rem;
    color: var(--text-primary);
    font-size: 0.8rem;
    line-height: 1.55;
    max-height: 340px;
    overflow-y: auto;
}}

.rf-terminal-body.is-expanded {{
    max-height: 540px;
}}

.rf-trace-step {{
    padding: 0.15rem 0;
    border-bottom: 1px solid var(--border-color);
}}

.rf-trace-step-label {{ color: var(--color-success); font-weight: 600; }}
.rf-trace-pc {{ color: var(--accent-secondary); font-weight: 600; }}
.rf-trace-inst {{ color: var(--text-primary); }}

/* 11.5 Unified Native Controls, Dropdowns, Tooltips, Alerts & Accessibility */
button:focus-visible,
[role="tab"]:focus-visible,
[role="radio"]:focus-visible,
textarea:focus-visible,
input:focus-visible,
a:focus-visible {{
    outline: 2px solid var(--accent-secondary) !important;
    outline-offset: 2px !important;
}}

[data-testid="stSelectbox"] label,
[data-testid="stSelectbox"] label p {{
    color: var(--text-secondary) !important;
    font-size: 0.78rem !important;
    font-weight: 600 !important;
}}

[data-testid="stSelectbox"] > div > div,
[data-testid="stSelectbox"] [data-baseweb="select"] > div {{
    background-color: var(--bg-panel) !important;
    border-color: var(--border-color) !important;
    border-radius: var(--radius-md) !important;
    color: var(--text-primary) !important;
}}

[data-testid="stSelectbox"] [data-baseweb="select"] span,
[data-testid="stSelectbox"] [data-baseweb="select"] div,
[data-testid="stSelectbox"] input {{
    color: var(--text-primary) !important;
}}

[data-testid="stSelectbox"] > div > div:hover {{
    border-color: var(--border-strong) !important;
}}

[data-testid="stSelectbox"] svg {{
    fill: var(--text-secondary) !important;
}}

[data-baseweb="popover"],
[data-baseweb="popover"] > div,
[data-baseweb="menu"],
[role="listbox"] {{
    background-color: var(--bg-panel) !important;
    color: var(--text-primary) !important;
    border-color: var(--border-color) !important;
    box-shadow: var(--shadow-elevated) !important;
}}

[role="option"],
[role="option"] * {{
    background-color: var(--bg-panel) !important;
    color: var(--text-primary) !important;
}}

[role="option"]:hover,
[role="option"]:hover *,
[role="option"][aria-selected="true"],
[role="option"][aria-selected="true"] * {{
    background-color: var(--bg-secondary) !important;
    color: var(--accent-primary-text) !important;
}}

[data-baseweb="tooltip"],
[data-baseweb="tooltip"] *,
[data-testid="stTooltipContent"],
[data-testid="stTooltipContent"] * {{
    background-color: var(--bg-elevated) !important;
    color: var(--text-primary) !important;
    border-color: var(--border-color) !important;
}}

[data-testid="stExpander"] details {{
    background-color: var(--bg-panel) !important;
    border: 1px solid var(--border-color) !important;
    border-radius: var(--radius-md) !important;
    box-shadow: var(--shadow-card);
}}

[data-testid="stExpander"] summary,
[data-testid="stExpander"] summary *,
[data-testid="stExpander"] details > div,
[data-testid="stExpander"] details > div p,
[data-testid="stExpander"] details > div span,
[data-testid="stExpander"] details > div li {{
    color: var(--text-primary) !important;
}}

[data-testid="stExpander"] summary,
[data-testid="stExpander"] summary p {{
    font-size: 0.82rem !important;
    font-weight: 600 !important;
}}

[data-testid="stExpander"] summary svg {{
    fill: var(--text-secondary) !important;
}}

[data-testid="stMetric"] {{
    background-color: var(--bg-panel);
    border: 1px solid var(--border-color);
    border-radius: var(--radius-md);
    padding: 0.65rem 0.85rem;
    box-shadow: var(--shadow-card);
}}

[data-testid="stMetricLabel"],
[data-testid="stMetricLabel"] * {{
    font-size: 0.7rem !important;
    color: var(--text-secondary) !important;
    text-transform: uppercase;
    letter-spacing: 0.04em;
}}

[data-testid="stMetricValue"],
[data-testid="stMetricValue"] * {{
    font-size: 1.2rem !important;
    font-family: var(--font-mono) !important;
    color: var(--text-primary) !important;
}}

[data-testid="stAlert"] {{
    background-color: var(--bg-panel) !important;
    border: 1px solid var(--border-color) !important;
    border-radius: var(--radius-md) !important;
    color: var(--text-primary) !important;
}}

[data-testid="stAlert"] * {{
    color: var(--text-primary) !important;
}}

[data-testid="stPopover"] > button {{
    height: 2.2rem !important;
    background-color: var(--bg-panel) !important;
    color: var(--text-primary) !important;
    border: 1px solid var(--border-color) !important;
    border-radius: var(--radius-md) !important;
    font-size: 0.78rem !important;
    font-weight: 600 !important;
    box-shadow: var(--shadow-card);
}}

[data-testid="stPopover"] > button p,
[data-testid="stPopover"] > button span,
[data-testid="stPopover"] > button svg {{
    color: var(--text-primary) !important;
    fill: var(--text-primary) !important;
}}

[data-testid="stPopover"] > button:hover,
[data-testid="stPopover"] > button:hover p,
[data-testid="stPopover"] > button:hover span {{
    border-color: var(--accent-secondary) !important;
    color: var(--accent-secondary) !important;
}}

[data-testid="stPopoverBody"],
[data-testid="stPopoverBody"] p,
[data-testid="stPopoverBody"] span {{
    background-color: var(--bg-panel) !important;
    border-color: var(--border-color) !important;
    color: var(--text-primary) !important;
}}

[data-testid="stDataFrame"] {{
    background-color: var(--bg-panel);
    border: 1px solid var(--border-color);
    border-radius: var(--radius-md);
    overflow: hidden;
}}

[data-testid="stSpinner"] {{
    color: var(--text-secondary) !important;
}}

.rf-workflow-banner {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 0.5rem;
    padding: 0.5rem 0.85rem;
    border-radius: var(--radius-md);
    background: var(--bg-panel);
    border: 1px solid var(--border-color);
    font-size: 0.77rem;
    color: var(--text-secondary);
    margin: 0.35rem 0 0.75rem 0;
    box-shadow: var(--shadow-card);
}}

.rf-workflow-banner.is-compiled {{
    border-left: 3px solid var(--accent-secondary);
}}

.rf-workflow-banner.is-executed {{
    border-left: 3px solid var(--color-success);
}}

.rf-workflow-banner.is-failed {{
    border-left: 3px solid var(--color-error);
    background: var(--diag-bg);
}}

.rf-workflow-banner-strong {{
    color: var(--text-primary);
    font-weight: 600;
}}

.rf-empty-state {{
    background: var(--bg-panel);
    border: 1px dashed var(--border-strong);
    border-radius: var(--radius-md);
    padding: 1.25rem 1.15rem;
    display: flex;
    align-items: flex-start;
    gap: 0.8rem;
    margin-top: 0.35rem;
}}

.rf-empty-state-icon {{
    font-size: 1.2rem;
    line-height: 1.2;
    flex-shrink: 0;
}}

.rf-empty-state-title {{
    font-size: 0.86rem;
    font-weight: 700;
    color: var(--text-primary);
    margin-bottom: 0.2rem;
}}

.rf-empty-state-desc {{
    font-size: 0.78rem;
    color: var(--text-secondary);
    line-height: 1.45;
}}

/* 11.6 Interactive Pipeline Controls, Overview & Inspector Panel */
.rf-pipeline-selector-caption {{
    font-size: 0.72rem;
    font-weight: 600;
    color: var(--text-secondary);
    margin: 0.15rem 0 0.3rem 0;
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 0.4rem;
}}

.rf-overview-grid {{
    display: grid;
    grid-template-columns: repeat(6, minmax(0, 1fr));
    gap: 0.5rem;
    margin: 0.55rem 0 0.75rem 0;
}}

.rf-overview-item {{
    background: var(--bg-panel);
    border: 1px solid var(--border-color);
    border-radius: var(--radius-md);
    padding: 0.48rem 0.7rem;
    box-shadow: var(--shadow-card);
}}

.rf-overview-label {{
    font-size: 0.62rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: var(--text-muted);
}}

.rf-overview-val {{
    font-size: 0.84rem;
    font-weight: 700;
    color: var(--text-primary);
    font-family: var(--font-mono);
    margin-top: 0.12rem;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}}

.rf-inspector-card {{
    background: var(--bg-panel);
    border: 1px solid var(--border-color);
    border-left: 3px solid var(--accent-primary);
    border-radius: var(--radius-lg);
    padding: 0.9rem 1.05rem;
    margin-bottom: 0.65rem;
    box-shadow: var(--shadow-card);
}}

.rf-inspector-top {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 0.6rem;
    padding-bottom: 0.65rem;
    margin-bottom: 0.7rem;
    border-bottom: 1px solid var(--border-color);
}}

.rf-inspector-title-row {{
    display: flex;
    align-items: center;
    gap: 0.6rem;
    flex-wrap: wrap;
}}

.rf-inspector-title {{
    font-size: 1.02rem;
    font-weight: 700;
    color: var(--text-primary);
    margin: 0;
}}

.rf-inspector-purpose {{
    font-size: 0.82rem;
    color: var(--text-secondary);
    margin: 0.15rem 0 0 0;
}}

.rf-algo-box {{
    background: var(--bg-secondary);
    border: 1px solid var(--border-color);
    border-radius: var(--radius-md);
    padding: 0.6rem 0.8rem;
    font-size: 0.78rem;
    color: var(--text-primary);
    line-height: 1.45;
}}

.rf-algo-label {{
    font-size: 0.65rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.07em;
    color: var(--accent-secondary-text);
    margin-bottom: 0.2rem;
}}

.rf-io-header {{
    font-size: 0.72rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: var(--text-secondary);
    margin-bottom: 0.35rem;
}}

/* 11.7 MultiSelect, Interactive Token Inspector & AST Explorer */
[data-testid="stMultiSelect"] label,
[data-testid="stMultiSelect"] label p {{
    color: var(--text-secondary) !important;
    font-size: 0.78rem !important;
    font-weight: 600 !important;
}}

[data-testid="stMultiSelect"] > div > div {{
    background-color: var(--bg-panel) !important;
    border-color: var(--border-color) !important;
    border-radius: var(--radius-md) !important;
    color: var(--text-primary) !important;
}}

[data-testid="stMultiSelect"] [data-baseweb="tag"] {{
    background-color: var(--accent-primary-soft) !important;
    border: 1px solid var(--accent-primary-border) !important;
    color: var(--accent-primary-text) !important;
}}

[data-testid="stMultiSelect"] [data-baseweb="tag"] span {{
    color: var(--accent-primary-text) !important;
}}

[data-testid="stMultiSelect"] svg {{
    fill: var(--text-secondary) !important;
}}

.rf-sub-detail-card {{
    background: var(--bg-secondary);
    border: 1px solid var(--border-color);
    border-radius: var(--radius-md);
    padding: 0.7rem 0.85rem;
    margin: 0.45rem 0;
}}

.rf-detail-kv-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(115px, 1fr));
    gap: 0.45rem;
    margin-bottom: 0.4rem;
}}

.rf-detail-kv {{
    background: var(--bg-panel);
    border: 1px solid var(--border-color);
    border-radius: 6px;
    padding: 0.38rem 0.55rem;
}}

.rf-detail-k {{
    font-size: 0.62rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: var(--text-muted);
}}

.rf-detail-v {{
    font-size: 0.82rem;
    font-weight: 600;
    color: var(--text-primary);
    font-family: var(--font-mono);
    word-break: break-word;
}}

.rf-ast-tree-box {{
    background: var(--bg-editor);
    border: 1px solid var(--border-color);
    border-radius: var(--radius-md);
    padding: 0.5rem 0.6rem;
    max-height: 360px;
    overflow-y: auto;
    font-family: var(--font-mono);
}}

.rf-ast-row {{
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.38rem;
    padding: 0.28rem 0.45rem;
    border-radius: 5px;
    font-size: 0.77rem;
    color: var(--text-primary);
    border-left: 2px solid transparent;
}}

.rf-ast-row.is-selected {{
    background: var(--accent-primary-soft);
    border-left-color: var(--accent-primary);
}}

.rf-ast-toggle-icon {{
    color: var(--accent-secondary);
    font-weight: 700;
    width: 14px;
    display: inline-block;
    text-align: center;
}}

.rf-ast-type-pill {{
    font-weight: 700;
    color: var(--accent-primary-text);
    background: var(--accent-primary-soft);
    border: 1px solid var(--accent-primary-border);
    padding: 0.04rem 0.36rem;
    border-radius: 4px;
    font-size: 0.72rem;
}}

.rf-ast-role-pill {{
    color: var(--text-secondary);
    font-size: 0.68rem;
    background: var(--bg-secondary);
    border: 1px solid var(--border-color);
    padding: 0.02rem 0.32rem;
    border-radius: 4px;
}}

.rf-ast-val {{
    color: var(--text-primary);
    font-size: 0.75rem;
}}

.rf-ast-loc {{
    color: var(--text-muted);
    font-size: 0.68rem;
    margin-left: auto;
}}

/* 11.8 Stage 06 Python Extension & Python Conversion Studio */
.rf-py-ext-bar {{
    margin-top: 0.55rem;
    padding: 0.45rem 0.72rem;
    border-radius: var(--radius-md);
    background: var(--bg-secondary);
    border: 1px dashed var(--border-strong);
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 0.5rem;
    font-size: 0.72rem;
}}

.rf-py-ext-left {{
    display: flex;
    align-items: center;
    gap: 0.45rem;
    flex-wrap: wrap;
    color: var(--text-primary);
    font-weight: 600;
}}

.rf-py-ext-badge {{
    font-family: var(--font-mono);
    font-size: 0.62rem;
    font-weight: 700;
    padding: 0.1rem 0.42rem;
    border-radius: 4px;
    background: var(--accent-secondary-soft);
    color: var(--accent-secondary-text);
    border: 1px solid var(--accent-secondary-border);
}}

.rf-py-status-bar {{
    background: var(--bg-panel);
    border: 1px solid var(--border-color);
    border-left: 3px solid var(--accent-secondary);
    border-radius: var(--radius-lg);
    padding: 0.65rem 0.9rem;
    margin-bottom: 0.65rem;
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 0.5rem;
    box-shadow: var(--shadow-card);
}}

.rf-py-status-bar.is-passed {{
    border-left-color: var(--color-success);
}}

.rf-py-status-bar.is-failed {{
    border-left-color: var(--color-error);
}}

.rf-py-meta-row {{
    display: flex;
    align-items: center;
    gap: 0.8rem;
    flex-wrap: wrap;
    font-size: 0.78rem;
    color: var(--text-secondary);
}}

.rf-py-meta-row strong {{
    color: var(--text-primary);
    font-family: var(--font-mono);
}}

/* 11.9 Export Studio Cards */
.rf-export-card {{
    background: var(--bg-panel);
    border: 1px solid var(--border-color);
    border-radius: var(--radius-lg);
    padding: 0.72rem 0.9rem;
    margin-bottom: 0.45rem;
    box-shadow: var(--shadow-card);
}}

.rf-export-card-top {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.5rem;
    margin-bottom: 0.25rem;
}}

.rf-export-card-title {{
    font-size: 0.86rem;
    font-weight: 700;
    color: var(--text-primary);
}}

.rf-export-card-desc {{
    font-size: 0.76rem;
    color: var(--text-secondary);
    line-height: 1.4;
}}

.rf-export-file-chip {{
    font-family: var(--font-mono);
    font-size: 0.68rem;
    padding: 0.1rem 0.42rem;
    border-radius: 4px;
    background: var(--bg-secondary);
    color: var(--accent-secondary-text);
    border: 1px solid var(--border-color);
}}

/* 12. Responsive Breakpoints */
@media (max-width: 1180px) {{
    .rf-kpi-grid,
    .rf-overview-grid {{
        grid-template-columns: repeat(3, minmax(0, 1fr));
    }}
    .rf-header-container {{
        padding: 0.8rem 1rem;
    }}
}}

@media (max-width: 768px) {{
    .block-container {{
        padding-top: 0.85rem !important;
        padding-left: 0.75rem !important;
        padding-right: 0.75rem !important;
    }}
    .rf-kpi-grid,
    .rf-overview-grid {{
        grid-template-columns: repeat(2, minmax(0, 1fr));
    }}
    .rf-header-container {{
        flex-direction: column;
        align-items: flex-start;
    }}
    .rf-arch-pipeline {{
        flex-direction: column;
        align-items: stretch;
        overflow-x: visible;
    }}
    .rf-arch-node {{
        flex: none;
        min-width: 0;
        width: 100%;
    }}
    .rf-arch-connector {{
        flex: 0 0 20px;
        flex-direction: column;
        padding: 2px 0;
    }}
    .rf-conn-track {{
        width: 2px;
        height: 14px;
        flex: none;
    }}
    .rf-conn-pulse {{
        width: 4px;
        height: 55%;
        left: -1px;
        top: 0;
    }}
    .rf-arch-connector.conn-running .rf-conn-pulse {{
        animation: rf-beam-flow-vertical 1.1s linear infinite;
    }}
    .rf-conn-head {{
        transform: rotate(135deg);
        margin-left: 0;
        margin-top: -4px;
    }}
}}

@media (prefers-reduced-motion: reduce) {{
    .stApp,
    [data-testid="stSidebar"],
    .rf-header-container,
    .rf-kpi-card,
    .rf-arch-wrapper,
    .rf-arch-node,
    .rf-arch-node.state-running,
    .rf-arch-title-dot.running,
    .rf-arch-connector.conn-running .rf-conn-pulse,
    .rf-arch-progress-fill {{
        animation: none !important;
        transition: none !important;
    }}
}}
</style>
"""


st.markdown(build_theme_css(active_theme), unsafe_allow_html=True)

# -------------------------------------------------------------
# Constants & Stage Definitions
# -------------------------------------------------------------
STAGE_NAMES = [
    "Lexical Analysis",
    "Syntax Analysis (Parser)",
    "Semantic Analysis",
    "Intermediate Code Generation",
    "Code Optimization",
    "Target Code Generation",
    "Rule Execution",
]

STAGE_SHORT_NAMES = [
    "Lexer",
    "Parser",
    "Semantics",
    "IR Gen",
    "Optimizer",
    "Codegen",
    "Execution",
]

STAGE_ICONS = [
    "🔤",
    "🌳",
    "🛡️",
    "⚙️",
    "⚡",
    "📦",
    "🚀",
]

STAGE_DESCRIPTIONS = [
    "Tokenizes raw RuleFlow source into typed lexemes with line and column tracking.",
    "Constructs hierarchical Abstract Syntax Tree (AST) using recursive-descent parsing.",
    "Validates variable scopes, definite assignment, function signatures, and strict type constraints.",
    "Translates validated AST into machine-independent linear Three-Address Code (TAC).",
    "Performs constant folding, constant propagation, and dead temporary instruction elimination.",
    "Emits final executable Three-Address Code instructions targeted for virtual machine dispatch.",
    "Interprets instruction stream inside an isolated runtime environment and executes rule actions.",
]

ARCH_STAGE_NAMES = [
    "Lexer",
    "Parser",
    "Semantics",
    "IR Generation",
    "Optimizer",
    "Code Generation",
    "Execution",
]

ARCH_STAGE_RESPONSIBILITIES = [
    "Tokenizes source",
    "Builds syntax AST",
    "Type & scope check",
    "Emits 3-address IR",
    "Folds & prunes TAC",
    "Targets VM stream",
    "Runs rule engine",
]

ARCH_SVG_ICONS = {
    "input": '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="16 18 22 12 16 6"></polyline><polyline points="8 6 2 12 8 18"></polyline></svg>',
    0: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="7" height="6" rx="1"></rect><rect x="14" y="4" width="7" height="6" rx="1"></rect><rect x="3" y="14" width="18" height="6" rx="1"></rect></svg>',
    1: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="5" r="2.5"></circle><circle cx="6" cy="18" r="2.5"></circle><circle cx="18" cy="18" r="2.5"></circle><path d="M12 7.5v3.5m0 0-5 4.5m5-4.5 5 4.5"></path></svg>',
    2: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"></path><polyline points="9 12 11 14 15 10"></polyline></svg>',
    3: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polygon points="12 2 2 7 12 12 22 7 12 2"></polygon><polyline points="2 17 12 22 22 17"></polyline><polyline points="2 12 12 17 22 12"></polyline></svg>',
    4: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"></polygon></svg>',
    5: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z"></path><polyline points="3.27 6.96 12 12.01 20.73 6.96"></polyline><line x1="12" y1="22.08" x2="12" y2="12"></line></svg>',
    6: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="4" width="16" height="16" rx="2"></rect><polygon points="10 8 16 12 10 16 10 8"></polygon></svg>',
    "output": '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="4 17 10 11 4 5"></polyline><line x1="12" y1="19" x2="20" y2="19"></line></svg>',
}


PIPELINE_STAGES: List[Dict[str, Any]] = [
    {
        "id": "source",
        "node_idx": 0,
        "compiler_idx": None,
        "badge": "INPUT",
        "name": "Source Code",
        "short": "Source",
        "icon": "📄",
        "purpose": "Captures the raw RuleFlow DSL source program and sidebar external input declarations prior to compilation.",
        "algorithm": "UTF-8 source ingestion, line-boundary indexing, and dirty-state tracking against the active example template.",
    },
    {
        "id": "lexer",
        "node_idx": 1,
        "compiler_idx": 0,
        "badge": "STAGE 01",
        "name": "Lexical Analysis",
        "short": "Lexer",
        "icon": "🔤",
        "purpose": STAGE_DESCRIPTIONS[0],
        "algorithm": "Deterministic longest-match (maximal-munch) regex tokenization producing typed Token(type, value, line, column) objects while skipping comments and whitespace.",
    },
    {
        "id": "parser",
        "node_idx": 2,
        "compiler_idx": 1,
        "badge": "STAGE 02",
        "name": "Syntax Analysis",
        "short": "Parser",
        "icon": "🌳",
        "purpose": STAGE_DESCRIPTIONS[1],
        "algorithm": "Recursive-descent LL parsing with operator-precedence climbing and panic-mode statement synchronization to recover and report multiple syntax errors cleanly.",
    },
    {
        "id": "semantic",
        "node_idx": 3,
        "compiler_idx": 2,
        "badge": "STAGE 03",
        "name": "Semantic Analysis",
        "short": "Semantics",
        "icon": "🛡️",
        "purpose": STAGE_DESCRIPTIONS[2],
        "algorithm": "Scoped symbol-table construction enforcing static types, INTEGER-to-DECIMAL widening, branch definite assignment, WHILE boolean guards, and isolated function scopes.",
    },
    {
        "id": "ir",
        "node_idx": 4,
        "compiler_idx": 3,
        "badge": "STAGE 04",
        "name": "Intermediate Code Generation",
        "short": "IR Gen",
        "icon": "⚙️",
        "purpose": STAGE_DESCRIPTIONS[3],
        "algorithm": "Linear AST lowering to Three-Address Code (TAC) quadruples with compiler temporary allocation (t0, t1, ...) and short-circuit boolean jump lowering.",
    },
    {
        "id": "optimizer",
        "node_idx": 5,
        "compiler_idx": 4,
        "badge": "STAGE 05",
        "name": "Code Optimization",
        "short": "Optimizer",
        "icon": "⚡",
        "purpose": STAGE_DESCRIPTIONS[4],
        "algorithm": "Iterative fixed-point passes combining Constant Propagation, Constant Folding (with division-by-zero safety guards), and Dead Temporary Elimination.",
    },
    {
        "id": "codegen",
        "node_idx": 6,
        "compiler_idx": 5,
        "badge": "STAGE 06",
        "name": "Code Generation",
        "short": "Codegen",
        "icon": "📦",
        "purpose": STAGE_DESCRIPTIONS[5],
        "algorithm": "Finalizes optimized TAC instructions, resolves branch labels and function frame boundaries, and produces the executable stream for VM dispatch.",
    },
    {
        "id": "execution",
        "node_idx": 7,
        "compiler_idx": 6,
        "badge": "STAGE 07",
        "name": "Rule Execution",
        "short": "Execution",
        "icon": "🚀",
        "purpose": STAGE_DESCRIPTIONS[6],
        "algorithm": "Step-limited stackless TAC Virtual Machine executing instructions inside an isolated environment with call stack frames and runtime arithmetic diagnostics.",
    },
    {
        "id": "output",
        "node_idx": 8,
        "compiler_idx": None,
        "badge": "OUTPUT",
        "name": "Final Output",
        "short": "Output",
        "icon": "📊",
        "purpose": "Collects user-visible evaluated rule variables (excluding compiler temporaries), final runtime environment snapshot, and step metrics.",
        "algorithm": "Filters user-declared rule variables from temporary registers and serializes heterogeneous runtime values for typed inspection.",
    },
]

PIPELINE_STAGE_ORDER = [s["id"] for s in PIPELINE_STAGES]
PIPELINE_STAGE_BY_ID = {s["id"]: s for s in PIPELINE_STAGES}


def _get_effective_failed_stage(pipeline_res: Optional[Dict[str, Any]]) -> Optional[int]:
    """Return effective failing compiler stage index (0..6) including runtime VM failures."""
    if not pipeline_res:
        return None
    raw_failed = pipeline_res.get("failed_stage")
    if raw_failed is not None:
        return raw_failed
    exec_res = pipeline_res.get("execution_result")
    if exec_res is not None and exec_res.status not in ("success", "ready"):
        return 6
    return None


def _get_last_completed_stage(pipeline_res: Optional[Dict[str, Any]]) -> int:
    """Return highest completed compiler stage index (-1 if none completed)."""
    if not pipeline_res:
        return -1
    if "last_completed_stage" in pipeline_res and pipeline_res["last_completed_stage"] is not None:
        return int(pipeline_res["last_completed_stage"])
    eff_failed = _get_effective_failed_stage(pipeline_res)
    if eff_failed is not None:
        return eff_failed - 1
    if pipeline_res.get("execution_result") is not None:
        return 6
    if pipeline_res.get("target_code") is not None:
        return 5
    if pipeline_res.get("optimized_ir") is not None:
        return 4
    if pipeline_res.get("ir_instructions") is not None:
        return 3
    if pipeline_res.get("symbol_tables") is not None:
        return 2
    if pipeline_res.get("ast") is not None:
        return 1
    if pipeline_res.get("tokens") is not None:
        return 0
    return -1


def _get_stage_status_meta(
    stage_spec: Dict[str, Any],
    pipeline_res: Optional[Dict[str, Any]],
    source_text: str,
    active_stage: Optional[int] = None,
) -> tuple[str, str, str, str]:
    """Compute (node_state_cls, pill_cls, pill_text, status_summary) for any of the 9 stages."""
    stage_id = stage_spec["id"]
    eff_failed = _get_effective_failed_stage(pipeline_res)
    last_done = _get_last_completed_stage(pipeline_res)
    is_compile_only = bool(pipeline_res and pipeline_res.get("mode") == "compile_only")

    if stage_id == "source":
        has_src = bool(source_text and source_text.strip())
        if has_src:
            return ("state-passed", "rf-pill-passed", "READY", "Source Code Loaded")
        return ("state-skipped", "rf-pill-skipped", "EMPTY", "Empty Source Buffer")

    if stage_id == "output":
        if active_stage is not None or pipeline_res is None:
            return ("state-pending", "rf-pill-pending", "PENDING", "Awaiting Pipeline Execution")
        if eff_failed is not None:
            return ("state-skipped", "rf-pill-failed", "BLOCKED", f"Blocked by Stage 0{eff_failed + 1} Error")
        if is_compile_only or (last_done < 6):
            return ("state-pending", "rf-pill-pending", "PENDING", "Awaiting Rule Execution (Stage 07)")
        exec_res = pipeline_res.get("execution_result")
        if exec_res is not None:
            if exec_res.status in ("success", "ready"):
                return ("state-passed", "rf-pill-passed", "✓ READY", f"Completed ({exec_res.status.upper()})")
            return ("state-failed", "rf-pill-failed", "✕ ERR", "Runtime Execution Failed")
        return ("state-passed", "rf-pill-passed", "✓ READY", "Output Available")

    idx = stage_spec["compiler_idx"]
    assert idx is not None

    if active_stage is not None:
        if idx < active_stage:
            return ("state-passed", "rf-pill-passed", "✓ PASS", "Stage Completed")
        if idx == active_stage:
            return ("state-running", "rf-pill-running", "RUNNING", "Currently Executing")
        return ("state-pending", "rf-pill-pending", "IDLE", "Queued")

    if pipeline_res is None:
        return ("state-pending", "rf-pill-pending", "IDLE", "Not Yet Executed")

    if eff_failed is not None:
        if idx < eff_failed:
            return ("state-passed", "rf-pill-passed", "✓ PASS", "Stage Passed")
        if idx == eff_failed:
            return ("state-failed", "rf-pill-failed", "✕ FAIL", "Halted Here With Error")
        return ("state-skipped", "rf-pill-skipped", "SKIPPED", f"Skipped Due to Stage 0{eff_failed + 1} Failure")

    if idx <= last_done:
        return ("state-passed", "rf-pill-passed", "✓ PASS", "Stage Passed")

    if pipeline_res.get("mode") == "step" and idx == last_done + 1:
        return ("state-pending", "rf-pill-running", "PENDING", "Next Stage Ready to Step")

    return ("state-pending", "rf-pill-pending", "IDLE", "Not Yet Executed")


def _run_single_stage(
    stage_idx: int,
    results: Dict[str, Any],
    input_types: Dict[str, str],
    runtime_inputs: Dict[str, Any],
) -> bool:
    """Execute one compiler/runtime stage (0..6) using genuine compiler modules."""
    source_text = results["source_code"]
    try:
        if stage_idx == 0:
            lexer = Lexer(source_text)
            results["tokens"] = lexer.tokenize()
        elif stage_idx == 1:
            parser = Parser(results["tokens"], source_code=source_text, recovery=True)
            results["ast"] = parser.parse()
        elif stage_idx == 2:
            analyzer = SemanticAnalyzer(
                results["ast"], input_types=input_types, source_code=source_text, recovery=True
            )
            analyzer.analyze()
            results["symbol_tables"] = {
                name: table.to_dict() for name, table in analyzer.symbol_tables.items()
            }
            results["symbol_table"] = analyzer.symbol_table
            # Generate Python source strictly after Lexer, Parser, and Semantic Analysis succeed
            try:
                py_gen = PythonCodeGenerator(
                    ast=results["ast"],
                    symbol_tables=results["symbol_tables"],
                    input_types=input_types,
                    source_code=source_text,
                )
                results["python_code"] = py_gen.generate()
                results["python_codegen_error"] = None
            except PythonCodeGenerationError as py_err:
                results["python_code"] = None
                results["python_codegen_error"] = str(py_err)
        elif stage_idx == 3:
            ir_gen = IRGenerator(results["ast"])
            results["ir_instructions"] = ir_gen.generate()
        elif stage_idx == 4:
            opt_reporter = DiagnosticReporter(source_code=source_text)
            optimizer = Optimizer(results["ir_instructions"], reporter=opt_reporter)
            results["optimized_ir"] = optimizer.optimize()
            results["optimization_log"] = optimizer.get_log()
            results["optimization_warnings"] = opt_reporter.get_warnings()
        elif stage_idx == 5:
            codegen = CodeGenerator(results["optimized_ir"])
            results["target_code"] = codegen.generate()
        elif stage_idx == 6:
            executor = Executor(results["target_code"], symbol_table=results.get("symbol_table", {}))
            exec_t0 = time.perf_counter()
            execution_result = executor.execute(runtime_inputs)
            results["execution_duration_ms"] = (time.perf_counter() - exec_t0) * 1000.0
            results["execution_result"] = execution_result
            if execution_result.status == "failed" and execution_result.diagnostic:
                results["failed_stage"] = 6
                results["error_message"] = execution_result.error or str(execution_result.message)
                results["diagnostics"] = [execution_result.diagnostic]
                return False
            if execution_result.status not in ("success", "ready"):
                results["failed_stage"] = 6
                results["error_message"] = execution_result.error or str(execution_result.message)
                return False
        results["last_completed_stage"] = stage_idx
        return True
    except LexerError as err:
        results["failed_stage"] = 0
        results["error_message"] = str(err)
        results["diagnostics"] = [err.diagnostic]
        return False
    except ParserError as err:
        results["failed_stage"] = 1
        results["error_message"] = str(err)
        results["diagnostics"] = getattr(err, "diagnostics", [err.diagnostic])
        return False
    except SemanticError as err:
        results["failed_stage"] = 2
        results["error_message"] = str(err)
        results["diagnostics"] = getattr(err, "diagnostics", [err.diagnostic])
        return False
    except ExecutionError as err:
        results["failed_stage"] = 6
        results["error_message"] = str(err)
        results["diagnostics"] = [err.diagnostic]
        return False
    except Exception as err:
        results["failed_stage"] = stage_idx
        results["error_message"] = str(err)
        return False


def _build_python_filename(source_label: str) -> str:
    """Derive a clean UTF-8 Python filename from a RuleFlow source label without duplicate extensions."""
    return build_export_filename(source_label, "py")


def _run_python_conversion_workflow(
    source_text: str,
    input_types: Dict[str, str],
    source_label: str,
) -> Dict[str, Any]:
    """Run Lexer -> Parser -> SemanticAnalyzer -> PythonCodeGenerator on current editor source."""
    target_filename = _build_python_filename(source_label)
    res: Dict[str, Any] = {
        "source_code": source_text,
        "input_types": dict(input_types),
        "source_label": source_label,
        "filename": target_filename,
        "status": "failed",
        "failed_stage": None,
        "failed_stage_name": None,
        "python_code": None,
        "error_message": None,
        "diagnostics": [],
    }
    try:
        tokens = Lexer(source_text).tokenize()
        ast_root = Parser(tokens, source_code=source_text, recovery=True).parse()
        analyzer = SemanticAnalyzer(
            ast_root, input_types=input_types, source_code=source_text, recovery=True
        )
        analyzer.analyze()
        sym_tables = {name: tbl.to_dict() for name, tbl in analyzer.symbol_tables.items()}

        py_gen = PythonCodeGenerator(
            ast=ast_root,
            symbol_tables=sym_tables,
            input_types=input_types,
            source_code=source_text,
        )
        res["python_code"] = py_gen.generate()
        res["status"] = "passed"
        return res
    except LexerError as err:
        res["failed_stage"] = 0
        res["failed_stage_name"] = STAGE_NAMES[0]
        res["error_message"] = str(err)
        res["diagnostics"] = [err.diagnostic]
        return res
    except ParserError as err:
        res["failed_stage"] = 1
        res["failed_stage_name"] = STAGE_NAMES[1]
        res["error_message"] = str(err)
        res["diagnostics"] = getattr(err, "diagnostics", [err.diagnostic])
        return res
    except SemanticError as err:
        res["failed_stage"] = 2
        res["failed_stage_name"] = STAGE_NAMES[2]
        res["error_message"] = str(err)
        res["diagnostics"] = getattr(err, "diagnostics", [err.diagnostic])
        return res
    except PythonCodeGenerationError as err:
        res["failed_stage"] = 5
        res["failed_stage_name"] = "Python Code Generation"
        res["error_message"] = str(err)
        res["diagnostics"] = [err.diagnostic]
        return res
    except Exception as err:
        res["failed_stage"] = 5
        res["failed_stage_name"] = "Python Code Generation"
        res["error_message"] = str(err)
        return res


def _sync_py_result_from_pipeline(
    pipeline_res: Dict[str, Any],
    input_types: Dict[str, str],
    source_label: str,
) -> Optional[Dict[str, Any]]:
    """Mirror verified Python output or upstream failure from full/compile-only pipeline runs."""
    if not pipeline_res:
        return None
    eff_fail = _get_effective_failed_stage(pipeline_res)
    last_done = _get_last_completed_stage(pipeline_res)
    src = pipeline_res.get("source_code", "")
    fname = _build_python_filename(source_label)

    if eff_fail is not None and eff_fail in (0, 1, 2):
        return {
            "source_code": src,
            "input_types": dict(input_types),
            "source_label": source_label,
            "filename": fname,
            "status": "failed",
            "failed_stage": eff_fail,
            "failed_stage_name": STAGE_NAMES[eff_fail],
            "python_code": None,
            "error_message": pipeline_res.get("error_message"),
            "diagnostics": list(pipeline_res.get("diagnostics", [])),
        }
    if pipeline_res.get("python_code") is not None and last_done >= 2:
        return {
            "source_code": src,
            "input_types": dict(input_types),
            "source_label": source_label,
            "filename": fname,
            "status": "passed",
            "failed_stage": None,
            "failed_stage_name": None,
            "python_code": pipeline_res["python_code"],
            "error_message": None,
            "diagnostics": [],
        }
    if pipeline_res.get("python_codegen_error") and last_done >= 2:
        return {
            "source_code": src,
            "input_types": dict(input_types),
            "source_label": source_label,
            "filename": fname,
            "status": "failed",
            "failed_stage": 5,
            "failed_stage_name": "Python Code Generation",
            "python_code": None,
            "error_message": pipeline_res["python_codegen_error"],
            "diagnostics": [],
        }
    return None


def build_architecture_pipeline_html(
    pipeline_res: Optional[Dict[str, Any]],
    source_text: str,
    active_stage: Optional[int] = None,
    selected_stage_id: Optional[str] = None,
) -> str:
    """Build the interactive 9-stage compiler architecture HTML and progress telemetry."""
    effective_failed = _get_effective_failed_stage(pipeline_res)
    last_done = _get_last_completed_stage(pipeline_res)
    is_compile_only = bool(
        pipeline_res
        and active_stage is None
        and effective_failed is None
        and pipeline_res.get("execution_result") is None
        and pipeline_res.get("target_code") is not None
    )

    def make_connector(conn_idx: int) -> str:
        if active_stage is not None:
            if conn_idx < active_stage:
                conn_cls = "conn-passed"
            elif conn_idx == active_stage:
                conn_cls = "conn-running"
            else:
                conn_cls = "conn-pending"
        elif pipeline_res is None:
            conn_cls = "conn-pending"
        elif effective_failed is not None:
            if conn_idx < effective_failed:
                conn_cls = "conn-passed"
            elif conn_idx == effective_failed:
                conn_cls = "conn-failed"
            else:
                conn_cls = "conn-skipped"
        elif conn_idx <= last_done:
            conn_cls = "conn-passed"
        else:
            conn_cls = "conn-pending"

        return (
            f'<div class="rf-arch-connector {conn_cls}">'
            f'<div class="rf-conn-track"><div class="rf-conn-fill"></div><div class="rf-conn-pulse"></div></div>'
            f'<div class="rf-conn-head"></div>'
            f'</div>'
        )

    def make_node(
        stage_id: str,
        label_top: str,
        name: str,
        desc: str,
        full_tooltip: str,
        icon_svg: str,
        state_cls: str,
        pill_cls: str,
        pill_text: str,
    ) -> str:
        safe_tip = html.escape(full_tooltip, quote=True)
        safe_name = html.escape(name)
        safe_desc = html.escape(desc)
        sel_cls = " is-selected" if selected_stage_id == stage_id else ""
        sel_tag = '<div class="rf-selected-badge">SELECTED</div>' if selected_stage_id == stage_id else ""
        return (
            f'<div class="rf-arch-node {state_cls}{sel_cls}" title="{safe_tip}">'
            f'{sel_tag}'
            f'<div class="rf-arch-icon-wrap">{icon_svg}</div>'
            f'<div class="rf-arch-node-num">{label_top}</div>'
            f'<div class="rf-arch-node-name">{safe_name}</div>'
            f'<div class="rf-arch-node-desc">{safe_desc}</div>'
            f'<div><span class="rf-arch-node-pill {pill_cls}"><span class="rf-pill-dot"></span>{pill_text}</span></div>'
            f'</div>'
        )

    parts: List[str] = []

    # Node 0: INPUT - Source Code
    src_spec = PIPELINE_STAGES[0]
    src_state, src_pill_cls, src_pill_text, _ = _get_stage_status_meta(
        src_spec, pipeline_res, source_text, active_stage=active_stage
    )
    has_src = bool(source_text and source_text.strip())
    src_lines = len(source_text.strip().splitlines()) if has_src else 0
    parts.append(
        make_node(
            "source",
            "INPUT",
            "Source Code",
            f"{src_lines} line(s) DSL" if has_src else "No code loaded",
            f"{src_spec['name']}: {src_spec['purpose']}",
            ARCH_SVG_ICONS["input"],
            src_state,
            src_pill_cls,
            src_pill_text,
        )
    )

    # Nodes 1..7: Compiler Stages 01..07
    for idx in range(7):
        parts.append(make_connector(idx))
        spec = PIPELINE_STAGES[idx + 1]
        cls_state, pill_cls, pill_text, _ = _get_stage_status_meta(
            spec, pipeline_res, source_text, active_stage=active_stage
        )
        parts.append(
            make_node(
                spec["id"],
                spec["badge"],
                ARCH_STAGE_NAMES[idx],
                ARCH_STAGE_RESPONSIBILITIES[idx],
                f"{STAGE_NAMES[idx]}: {STAGE_DESCRIPTIONS[idx]}",
                ARCH_SVG_ICONS[idx],
                cls_state,
                pill_cls,
                pill_text,
            )
        )

    # Connector 7 -> Final Output
    parts.append(make_connector(7))

    # Node 8: OUTPUT - Final Output
    out_spec = PIPELINE_STAGES[8]
    out_state, out_pill_cls, out_pill_text, _ = _get_stage_status_meta(
        out_spec, pipeline_res, source_text, active_stage=active_stage
    )
    parts.append(
        make_node(
            "output",
            "OUTPUT",
            "Final Output",
            "Result & VM trace",
            f"{out_spec['name']}: {out_spec['purpose']}",
            ARCH_SVG_ICONS["output"],
            out_state,
            out_pill_cls,
            out_pill_text,
        )
    )

    # Real Execution Progress Telemetry
    if active_stage is not None:
        completed_stages = active_stage
        progress_pct = round((active_stage / 7) * 100)
        current_stage_label = f"Stage 0{active_stage + 1} • {ARCH_STAGE_NAMES[active_stage]}"
        final_status_label, prog_cls, dot_cls = "RUNNING", "prog-running", "running"
    elif pipeline_res is None:
        completed_stages = 0
        progress_pct = 0
        current_stage_label = "Awaiting Execution"
        final_status_label, prog_cls, dot_cls = "IDLE", "prog-idle", ""
    elif effective_failed is not None:
        completed_stages = effective_failed
        progress_pct = round((effective_failed / 7) * 100)
        current_stage_label = f"Halted at Stage 0{effective_failed + 1} • {ARCH_STAGE_NAMES[effective_failed]}"
        final_status_label, prog_cls, dot_cls = "FAILED", "prog-failed", "failed"
    elif is_compile_only:
        completed_stages = 6
        progress_pct = round((6 / 7) * 100)
        current_stage_label = "Compiled (Stage 07 Pending)"
        final_status_label, prog_cls, dot_cls = "COMPILED", "prog-passed", "passed"
    elif last_done < 6:
        completed_stages = max(0, last_done + 1)
        progress_pct = round((completed_stages / 7) * 100)
        next_idx = last_done + 1
        current_stage_label = f"Stepped {completed_stages}/7 (Next: {ARCH_STAGE_NAMES[next_idx]})"
        final_status_label, prog_cls, dot_cls = "STEPPING", "prog-running", "running"
    else:
        completed_stages = 7
        progress_pct = 100
        exec_res = pipeline_res.get("execution_result")
        if exec_res is not None and exec_res.status == "ready":
            current_stage_label = "Verified (No Executable Rules)"
        else:
            current_stage_label = "All Stages Completed"
        final_status_label, prog_cls, dot_cls = "COMPLETED", "prog-passed", "passed"

    py_conv_state = st.session_state.get("rf_py_conv_result")
    has_pipeline_py = bool(
        pipeline_res is not None
        and pipeline_res.get("python_code") is not None
        and (effective_failed is None or effective_failed > 2)
    )
    has_studio_py = bool(
        py_conv_state is not None
        and py_conv_state.get("source_code") == source_text
        and py_conv_state.get("status") == "passed"
        and py_conv_state.get("python_code") is not None
    )
    py_ext_blocked = bool(
        (effective_failed is not None and effective_failed <= 2)
        or (
            py_conv_state is not None
            and py_conv_state.get("source_code") == source_text
            and py_conv_state.get("status") == "failed"
        )
    )
    if has_pipeline_py or has_studio_py:
        py_ext_pill_cls, py_ext_pill_txt = "rf-pill-passed", "✓ READY"
        py_ext_note = "Standalone .py source generated directly from verified AST (independent of TAC VM)"
    elif py_ext_blocked:
        py_ext_pill_cls, py_ext_pill_txt = "rf-pill-failed", "BLOCKED"
        py_ext_note = "Blocked until Lexical, Syntax, and Semantic checks pass"
    else:
        py_ext_pill_cls, py_ext_pill_txt = "rf-pill-pending", "IDLE"
        py_ext_note = "Available after Stage 03 (Semantics) passes or via 🐍 Python Conversion tab"

    nodes_str = "".join(parts)
    return (
        f'<div class="rf-arch-wrapper">'
        f'<div class="rf-arch-title-bar">'
        f'<div class="rf-arch-heading-group">'
        f'<span class="rf-arch-title-dot {dot_cls}"></span>'
        f'<span class="rf-arch-title-text">Compiler Pipeline Architecture</span>'
        f'<span class="rf-arch-subtitle-chip">9-Stage Interactive Workflow</span>'
        f'</div>'
        f'<div class="rf-arch-telemetry">'
        f'<span class="rf-telemetry-chip"><span class="rf-telemetry-label">Stages</span><span class="rf-telemetry-val">{completed_stages} / 7</span></span>'
        f'<span class="rf-telemetry-chip"><span class="rf-telemetry-label">Progress</span><span class="rf-telemetry-val">{progress_pct}%</span></span>'
        f'<span class="rf-telemetry-chip"><span class="rf-telemetry-label">Current</span><span class="rf-telemetry-val">{html.escape(current_stage_label)}</span></span>'
        f'<span class="rf-telemetry-chip"><span class="rf-telemetry-label">Status</span><span class="rf-telemetry-val">{final_status_label}</span></span>'
        f'</div>'
        f'</div>'
        f'<div class="rf-arch-pipeline">{nodes_str}</div>'
        f'<div class="rf-py-ext-bar">'
        f'<div class="rf-py-ext-left">'
        f'<span class="rf-py-ext-badge">STAGE 06 EXTENSION</span>'
        f'<span>🐍 Python Target Generator</span>'
        f'<span style="color: var(--text-secondary); font-weight: 400;">— {html.escape(py_ext_note)}</span>'
        f'</div>'
        f'<div><span class="rf-arch-node-pill {py_ext_pill_cls}"><span class="rf-pill-dot"></span>{py_ext_pill_txt}</span></div>'
        f'</div>'
        f'<div class="rf-arch-progress-footer">'
        f'<div class="rf-arch-progress-track"><div class="rf-arch-progress-fill {prog_cls}" style="width: {progress_pct}%;"></div></div>'
        f'<div class="rf-arch-progress-meta">'
        f'<span>Pipeline Execution Progress: <strong>{progress_pct}%</strong> ({completed_stages} of 7 compiler stages completed)</span>'
        f'<span>Stage: <strong>{html.escape(current_stage_label)}</strong> &nbsp;•&nbsp; Final Status: <strong>{final_status_label}</strong></span>'
        f'</div>'
        f'</div>'
        f'</div>'
    )


# -------------------------------------------------------------
# Workspace Management Helpers (Server-side Local Storage)
# -------------------------------------------------------------
def _get_workspace_manager() -> WorkspaceManager:
    """Return a WorkspaceManager pointing to RULEFLOW_WORKSPACE_DIR or local workspace/."""
    return WorkspaceManager()


def _invalidate_transient_results() -> None:
    """Clear compilation, conversion, test-run, benchmark, static analysis, and console outputs across switches."""
    st.session_state["pipeline_results"] = None
    st.session_state["rf_py_conv_result"] = None
    st.session_state["rf_py_copy_confirmed"] = False
    st.session_state["rf_py_download_prepared"] = None
    st.session_state["rf_test_suite_result"] = None
    st.session_state["rf_benchmark_result"] = None
    st.session_state["rf_static_analysis_result"] = None
    st.session_state["rf_test_confirm_delete_id"] = None
    st.session_state["rf_editor_target_line"] = None
    st.session_state["rf_editor_target_col"] = None
    st.session_state["rf_console_cleared"] = False


def _apply_workspace_project_load(manager: WorkspaceManager, project_id: str) -> None:
    """Open *project_id*, restore its active `.rf` source, inputs, and project tests."""
    manifest = manager.load_project(project_id, mark_opened=True)
    file_text = manager.read_source_file(manifest.project_id, manifest.active_file)
    project_tests = manager.load_project_tests(manifest.project_id)

    st.session_state["rf_active_project_id"] = manifest.project_id
    st.session_state["rf_active_project_name"] = manifest.name
    st.session_state["rf_active_project_file"] = manifest.active_file
    st.session_state["rf_saved_file_content"] = file_text
    st.session_state["_rf_apply_source_code"] = file_text
    st.session_state["rf_test_cases"] = [tc.to_dict() for tc in project_tests]

    selected_cfg = None
    if manifest.active_input_config_id:
        selected_cfg = next(
            (cfg for cfg in manifest.input_configs if cfg.id == manifest.active_input_config_id),
            None,
        )
    if selected_cfg is None and manifest.input_configs:
        selected_cfg = manifest.input_configs[0]

    if selected_cfg is not None:
        st.session_state["_rf_apply_inputs"] = (
            selected_cfg.raw_inputs_text,
            selected_cfg.raw_values_text,
        )
    else:
        st.session_state["_rf_apply_inputs"] = ("", "")

    st.session_state["rf_pending_nav"] = None
    st.session_state["rf_ws_confirm_delete_project_id"] = None
    st.session_state["rf_ws_confirm_delete_file"] = None
    _invalidate_transient_results()


def _switch_workspace_file(manager: WorkspaceManager, project_id: str, target_file: str) -> None:
    """Switch active `.rf` file within the active project and restore disk content."""
    manifest = manager.set_active_file(project_id, target_file)
    file_text = manager.read_source_file(project_id, manifest.active_file)
    st.session_state["rf_active_project_file"] = manifest.active_file
    st.session_state["rf_saved_file_content"] = file_text
    st.session_state["_rf_apply_source_code"] = file_text
    st.session_state["rf_pending_nav"] = None
    st.session_state["rf_ws_confirm_delete_file"] = None
    _invalidate_transient_results()


def _detach_workspace_project() -> None:
    """Leave active project mode back to standalone example/scratch mode."""
    st.session_state["rf_active_project_id"] = None
    st.session_state["rf_active_project_name"] = None
    st.session_state["rf_active_project_file"] = None
    st.session_state["rf_saved_file_content"] = None
    st.session_state["rf_pending_nav"] = None
    st.session_state["rf_ws_confirm_delete_project_id"] = None
    st.session_state["rf_ws_confirm_delete_file"] = None
    st.session_state["rf_test_cases"] = []
    _invalidate_transient_results()


def _sync_tests_to_active_project() -> None:
    """Persist current session `rf_test_cases` into active project's tests.json if open."""
    active_pid = st.session_state.get("rf_active_project_id")
    if not active_pid:
        return
    try:
        manager = _get_workspace_manager()
        cases = [TestCase.from_dict(item) for item in st.session_state.get("rf_test_cases", [])]
        manager.save_project_tests(active_pid, cases)
    except WorkspaceError as exc:
        st.session_state["rf_ws_notice"] = ("warning", f"Could not persist project test cases: {exc}")


# -------------------------------------------------------------
# Session State Initialization & Sidebar
# -------------------------------------------------------------
if "pipeline_results" not in st.session_state:
    st.session_state["pipeline_results"] = None
if "rf_py_conv_result" not in st.session_state:
    st.session_state["rf_py_conv_result"] = None
if "rf_py_copy_confirmed" not in st.session_state:
    st.session_state["rf_py_copy_confirmed"] = False
if "rf_py_download_prepared" not in st.session_state:
    st.session_state["rf_py_download_prepared"] = None
if "rf_test_cases" not in st.session_state:
    st.session_state["rf_test_cases"] = []
if "rf_test_suite_result" not in st.session_state:
    st.session_state["rf_test_suite_result"] = None
if "rf_test_confirm_delete_id" not in st.session_state:
    st.session_state["rf_test_confirm_delete_id"] = None
if "rf_benchmark_result" not in st.session_state:
    st.session_state["rf_benchmark_result"] = None
if "rf_benchmark_history" not in st.session_state:
    st.session_state["rf_benchmark_history"] = []
if "rf_bench_selected_history_id" not in st.session_state:
    st.session_state["rf_bench_selected_history_id"] = None
if "rf_bench_confirm_clear_hist" not in st.session_state:
    st.session_state["rf_bench_confirm_clear_hist"] = False
if "rf_static_analysis_result" not in st.session_state:
    st.session_state["rf_static_analysis_result"] = None
if "rf_static_analysis_history" not in st.session_state:
    st.session_state["rf_static_analysis_history"] = []
if "rf_sa_confirm_clear_hist" not in st.session_state:
    st.session_state["rf_sa_confirm_clear_hist"] = False
if "rf_selected_stage" not in st.session_state:
    st.session_state["rf_selected_stage"] = "source"
if st.session_state["rf_selected_stage"] not in PIPELINE_STAGE_BY_ID:
    st.session_state["rf_selected_stage"] = "source"
if "rf_active_project_id" not in st.session_state:
    st.session_state["rf_active_project_id"] = None
if "rf_active_project_name" not in st.session_state:
    st.session_state["rf_active_project_name"] = None
if "rf_active_project_file" not in st.session_state:
    st.session_state["rf_active_project_file"] = None
if "rf_saved_file_content" not in st.session_state:
    st.session_state["rf_saved_file_content"] = None
if "rf_pending_nav" not in st.session_state:
    st.session_state["rf_pending_nav"] = None
if "rf_ws_confirm_delete_project_id" not in st.session_state:
    st.session_state["rf_ws_confirm_delete_project_id"] = None
if "rf_ws_confirm_delete_file" not in st.session_state:
    st.session_state["rf_ws_confirm_delete_file"] = None
if "rf_ws_notice" not in st.session_state:
    st.session_state["rf_ws_notice"] = None
if "rf_editor_target_line" not in st.session_state:
    st.session_state["rf_editor_target_line"] = None
if "rf_editor_target_col" not in st.session_state:
    st.session_state["rf_editor_target_col"] = None
if "rf_editor_jump_nonce" not in st.session_state:
    st.session_state["rf_editor_jump_nonce"] = 0
if "rf_find_query" not in st.session_state:
    st.session_state["rf_find_query"] = ""
if "rf_replace_query" not in st.session_state:
    st.session_state["rf_replace_query"] = ""
if "rf_find_case_sensitive" not in st.session_state:
    st.session_state["rf_find_case_sensitive"] = False
if "rf_find_whole_word" not in st.session_state:
    st.session_state["rf_find_whole_word"] = False
if "rf_find_match_idx" not in st.session_state:
    st.session_state["rf_find_match_idx"] = 0
if "rf_find_open" not in st.session_state:
    st.session_state["rf_find_open"] = False
if "rf_ide_notice" not in st.session_state:
    st.session_state["rf_ide_notice"] = None
if "rf_console_cleared" not in st.session_state:
    st.session_state["rf_console_cleared"] = False

with st.sidebar:
    render_html(
        """
        <div class="rf-side-project-card">
            <div class="rf-side-project-title">
                <span>⚡ RuleFlow Studio</span>
                <span class="rf-side-project-version">v1.0.0</span>
            </div>
            <div class="rf-side-project-meta">RuleFlow DSL • 7-Stage Compiler &amp; VM</div>
        </div>
        <div class="rf-side-label">WORKSPACE &amp; EXAMPLES</div>
        """
    )

examples_dir = Path(__file__).parent / "examples"
example_files = list(examples_dir.glob("*.rf")) if examples_dir.exists() else []

core_examples = []
diag_examples = []
for f in example_files:
    if "_error" in f.name or "recovery" in f.name:
        diag_examples.append(f.name)
    else:
        core_examples.append(f.name)

example_options = ["Custom Program"] + sorted(core_examples) + sorted(diag_examples)

selected_example_name = st.sidebar.selectbox(
    "Select Program / Example",
    options=example_options,
    index=0,
    help="Choose a verified .rf demonstration program or edit custom RuleFlow code.",
)

# Clear stale results when switching between programs
example_changed = False
if "last_selected_example" not in st.session_state:
    st.session_state["last_selected_example"] = selected_example_name
elif st.session_state["last_selected_example"] != selected_example_name:
    st.session_state["last_selected_example"] = selected_example_name
    _detach_workspace_project()
    example_changed = True

default_code = (
    "// Write your RuleFlow code here\n"
    "RULE SampleRule:\n"
    "    IF score >= 80 THEN\n"
    '        status = "Approved"\n'
    "    ELSE\n"
    '        status = "Review Required"\n'
    "    END\n"
    "END\n"
)

if selected_example_name != "Custom Program":
    selected_path = examples_dir / selected_example_name
    if selected_path.exists():
        try:
            default_code = selected_path.read_text(encoding="utf-8")
        except Exception as e:
            st.sidebar.error(f"Error reading file: {e}")

if "rf_source_code" not in st.session_state or example_changed:
    st.session_state["rf_source_code"] = default_code

if "_rf_apply_source_code" in st.session_state:
    st.session_state["rf_source_code"] = st.session_state.pop("_rf_apply_source_code")

# Intelligent input defaults for parameterized examples
default_inputs = ""
default_values_text = ""

if "builtin_functions" in selected_example_name:
    default_inputs = "score: INTEGER\ntax_rate: DECIMAL\nstudent_name: STRING"
    default_values_text = 'score = 85\ntax_rate = 18.75\nstudent_name = "RuleFlow"'
elif "grade_evaluation" in selected_example_name:
    default_inputs = "marks: INTEGER"
    default_values_text = "marks = 82"
elif "student_eligibility" in selected_example_name:
    default_inputs = "gpa: DECIMAL\nattendance: INTEGER"
    default_values_text = "gpa = 3.8\nattendance = 85"
elif "discount_calculation" in selected_example_name:
    default_inputs = "cart_total: DECIMAL\ncustomer_tier: STRING"
    default_values_text = 'cart_total = 150.0\ncustomer_tier = "VIP"'
elif "hello_rule" in selected_example_name:
    default_inputs = "user_age: INTEGER"
    default_values_text = "user_age = 20"
elif "arithmetic_folding" in selected_example_name:
    default_inputs = ""
    default_values_text = ""
elif selected_example_name == "Custom Program":
    default_inputs = "score: INTEGER"
    default_values_text = "score = 90"

if "rf_inputs_text" not in st.session_state or example_changed:
    st.session_state["rf_inputs_text"] = default_inputs
if "rf_runtime_values_text" not in st.session_state or example_changed:
    st.session_state["rf_runtime_values_text"] = default_values_text
if "_rf_apply_inputs" in st.session_state:
    applied_in, applied_val = st.session_state.pop("_rf_apply_inputs")
    st.session_state["rf_inputs_text"] = applied_in
    st.session_state["rf_runtime_values_text"] = applied_val

with st.sidebar.expander(
    "🏷️ External Variable Types",
    expanded=bool(st.session_state.get("rf_inputs_text", "").strip()),
):
    st.caption("Declared input types (`name: TYPE`), one per line.")
    inputs_text = st.text_area(
        "Input Types",
        key="rf_inputs_text",
        height=78,
        label_visibility="collapsed",
        placeholder="e.g.:\ngpa: DECIMAL\nattendance: INTEGER",
    )

input_types: Dict[str, str] = {}
for line in inputs_text.strip().splitlines():
    if ":" in line:
        name, typ = line.split(":", 1)
        name = name.strip()
        typ = typ.strip().upper()
        if name and typ:
            input_types[name] = typ

with st.sidebar.expander(
    "🎮 Runtime Input Values",
    expanded=bool(st.session_state.get("rf_runtime_values_text", "").strip()),
):
    st.caption("Injected values for VM (`name = value`), one per line.")
    runtime_values_input = st.text_area(
        "Runtime Values",
        key="rf_runtime_values_text",
        height=78,
        label_visibility="collapsed",
        placeholder='e.g.:\ngpa = 3.8\nattendance = 85',
    )

runtime_inputs: Dict[str, Any] = {}
for line in runtime_values_input.strip().splitlines():
    line = line.strip()
    if not line or line.startswith("//") or line.startswith("#"):
        continue
    if "=" in line:
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip()
        if (v.startswith('"') and v.endswith('"')) or (v.startswith("'") and v.endswith("'")):
            runtime_inputs[k] = v[1:-1]
        elif v.lower() == "true":
            runtime_inputs[k] = True
        elif v.lower() == "false":
            runtime_inputs[k] = False
        else:
            try:
                if "." in v:
                    runtime_inputs[k] = float(v)
                else:
                    runtime_inputs[k] = int(v)
            except ValueError:
                runtime_inputs[k] = v

st.sidebar.markdown("---")
pipeline_results = st.session_state.get("pipeline_results")
failed_stage_idx = _get_effective_failed_stage(pipeline_results)
last_completed_idx = _get_last_completed_stage(pipeline_results)

compile_only_flag = (
    pipeline_results is not None
    and failed_stage_idx is None
    and pipeline_results.get("execution_result") is None
    and pipeline_results.get("target_code") is not None
    and pipeline_results.get("mode") != "step"
)

step_in_progress_flag = (
    pipeline_results is not None
    and failed_stage_idx is None
    and pipeline_results.get("mode") == "step"
    and last_completed_idx < 6
)

# Sidebar Pipeline Stage Overview
side_stages_html = ['<div class="rf-side-label">PIPELINE STAGES</div><div class="rf-side-stage-list">']
for idx, s_name in enumerate(STAGE_SHORT_NAMES):
    if pipeline_results is None:
        item_cls, dot_cls, state_lbl = "", "", "Idle"
    elif failed_stage_idx is not None:
        if idx < failed_stage_idx:
            item_cls, dot_cls, state_lbl = "is-passed", "passed", "Pass"
        elif idx == failed_stage_idx:
            item_cls, dot_cls, state_lbl = "is-failed", "failed", "Fail"
        else:
            item_cls, dot_cls, state_lbl = "is-skipped", "", "Skip"
    elif idx <= last_completed_idx:
        item_cls, dot_cls, state_lbl = "is-passed", "passed", "Pass"
    elif compile_only_flag and idx == 6:
        item_cls, dot_cls, state_lbl = "", "pending", "Pending"
    elif step_in_progress_flag and idx == last_completed_idx + 1:
        item_cls, dot_cls, state_lbl = "", "pending", "Next"
    else:
        item_cls, dot_cls, state_lbl = "", "", "Idle"

    side_stages_html.append(
        f'<div class="rf-side-stage-item {item_cls}">'
        f'<span>{STAGE_ICONS[idx]} 0{idx + 1}. {html.escape(s_name)}</span>'
        f'<span style="display:inline-flex;align-items:center;gap:0.3rem;font-size:0.68rem;">'
        f'<span class="rf-side-dot {dot_cls}"></span>{state_lbl}</span>'
        f'</div>'
    )
side_stages_html.append("</div>")
with st.sidebar:
    render_html("".join(side_stages_html))

st.sidebar.markdown("---")
with st.sidebar.expander("📘 RuleFlow Reference & Docs", expanded=False):
    st.markdown(
        """
**Keywords:** `RULE`, `IF`, `THEN`, `ELSE IF`, `ELSE`, `END`, `WHILE`, `DO`, `FUNCTION`, `RETURNS`, `RETURN`, `AND`, `OR`, `NOT`

**Types:** `INTEGER`, `DECIMAL`, `STRING`, `BOOLEAN`

**Built-ins:** `ABS`, `MIN`, `MAX`, `ROUND`, `LENGTH`

**Docs (`docs/`):**
- `ARCHITECTURE.md`
- `LANGUAGE_SPECIFICATION.md`
- `COMPILER_MODULES.md`
- `INSTALLATION.md`
- `TESTING.md`
"""
    )

with st.sidebar:
    _sb_pid = st.session_state.get("rf_active_project_id")
    if _sb_pid:
        _sb_pname = html.escape(st.session_state.get("rf_active_project_name") or "Project")
        _sb_pfile = html.escape(st.session_state.get("rf_active_project_file") or "main.rf")
        _sb_dirty = st.session_state.get("rf_source_code", "") != st.session_state.get("rf_saved_file_content", "")
        _sb_state_badge = "UNSAVED" if _sb_dirty else "SAVED"
        _sb_state_color = "var(--status-warning)" if _sb_dirty else "var(--status-success)"
        render_html(
            f"""
            <div class="rf-side-project-card" style="margin-top: 0.55rem;">
                <div class="rf-side-project-title">
                    <span>🗂️ {_sb_pname}</span>
                    <span class="rf-side-project-version" style="color:{_sb_state_color};">{_sb_state_badge}</span>
                </div>
                <div class="rf-side-project-meta">File: {_sb_pfile} • Server workspace/</div>
            </div>
            """
        )
    else:
        render_html(
            """
            <div class="rf-side-project-card" style="margin-top: 0.55rem;">
                <div class="rf-side-project-title">
                    <span>📄 Standalone Buffer</span>
                    <span class="rf-side-project-version">SESSION</span>
                </div>
                <div class="rf-side-project-meta">Open <b>Project Workspace</b> tab to persist files &amp; tests.</div>
            </div>
            """
        )

# -------------------------------------------------------------
# Top IDE Header (Separate Compile & Execution Status Indicators)
# -------------------------------------------------------------
compile_badge_html = '<span class="rf-badge rf-badge-status-idle">● COMPILE: IDLE</span>'
exec_badge_html = '<span class="rf-badge rf-badge-status-idle">○ VM: NOT RUN</span>'
status_text = "IDLE"
if pipeline_results is not None:
    if failed_stage_idx is not None:
        if failed_stage_idx < 6:
            compile_badge_html = f'<span class="rf-badge rf-badge-status-fail">✕ COMPILE: FAIL (S0{failed_stage_idx + 1})</span>'
            exec_badge_html = '<span class="rf-badge rf-badge-status-idle">— VM: BLOCKED</span>'
        else:
            compile_badge_html = '<span class="rf-badge rf-badge-status-pass">✓ COMPILE: PASS (01–06)</span>'
            exec_badge_html = '<span class="rf-badge rf-badge-status-fail">✕ VM: RUNTIME ERROR</span>'
        status_text = f"FAILED: {STAGE_NAMES[failed_stage_idx]}"
    elif pipeline_results.get("execution_result") is not None:
        exec_res = pipeline_results["execution_result"]
        compile_badge_html = '<span class="rf-badge rf-badge-status-pass">✓ COMPILE: PASS (01–06)</span>'
        if exec_res.status == "success":
            exec_badge_html = '<span class="rf-badge rf-badge-status-pass">✓ VM: EXECUTED</span>'
            status_text = "EXECUTION SUCCESS"
        elif exec_res.status == "ready":
            exec_badge_html = '<span class="rf-badge rf-badge-status-warn">● VM: READY (NO RULES)</span>'
            status_text = "READY"
        else:
            exec_badge_html = '<span class="rf-badge rf-badge-status-fail">✕ VM: RUNTIME ERROR</span>'
            status_text = "RUNTIME ERROR"
    elif step_in_progress_flag:
        if last_completed_idx >= 5:
            compile_badge_html = '<span class="rf-badge rf-badge-status-pass">✓ COMPILE: PASS (01–06)</span>'
        else:
            compile_badge_html = f'<span class="rf-badge rf-badge-status-warn">◷ COMPILE: STEP 0{last_completed_idx + 1}/06</span>'
        exec_badge_html = '<span class="rf-badge rf-badge-status-idle">○ VM: NOT RUN</span>'
        status_text = "STEPPING"
    else:
        compile_badge_html = '<span class="rf-badge rf-badge-status-pass">✓ COMPILE: PASS (01–06)</span>'
        exec_badge_html = '<span class="rf-badge rf-badge-status-warn">◷ VM: PENDING RUN</span>'
        status_text = "COMPILED"

hdr_main_col, hdr_theme_col = st.columns([8.2, 1.8])
active_theme_badge = f'<span class="rf-badge rf-badge-theme">{html.escape(THEME_DISPLAY_NAMES[active_theme])}</span>'
with hdr_main_col:
    render_html(
        f"""
        <div class="rf-header-container">
            <div class="rf-header-left">
                <div class="rf-logo-badge">RF</div>
                <div>
                    <h1 class="rf-title">RuleFlow Compiler Studio</h1>
                    <p class="rf-subtitle">Rule-Based Language Development Environment</p>
                </div>
            </div>
            <div class="rf-header-badges">
                {compile_badge_html}
                {exec_badge_html}
                {active_theme_badge}
                <span class="rf-badge rf-badge-version">v1.0.0-PRO</span>
                <a href="https://github.com/Abhayyrg0906/RuleFlow-Compiler" target="_blank" class="rf-github-link">
                    <svg height="13" width="13" viewBox="0 0 16 16" fill="currentColor">
                        <path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0016 8c0-4.42-3.58-8-8-8z"/>
                    </svg>
                    GitHub
                </a>
            </div>
        </div>
        """
    )
with hdr_theme_col:
    render_html('<div class="rf-theme-switch-label">THEME MODE</div>')
    st.segmented_control(
        "Theme Switcher",
        options=THEME_SELECTOR_OPTIONS,
        selection_mode="single",
        key="rf_theme_selector",
        on_change=_on_theme_change,
        label_visibility="collapsed",
        help="Switch seamlessly between Midnight Indigo (Dark) and Arctic Professional (Light).",
    )
render_html('<div class="rf-divider"></div>')

# -------------------------------------------------------------
# Compiler Metrics / KPI Overview Cards (Real Computed Values Only)
# -------------------------------------------------------------
active_source_text = (
    pipeline_results["source_code"]
    if pipeline_results and "source_code" in pipeline_results
    else st.session_state.get("rf_source_code", default_code)
)
source_lines_count = len(active_source_text.strip().splitlines()) if active_source_text.strip() else 0
_active_proj_id = st.session_state.get("rf_active_project_id")
_active_proj_name = st.session_state.get("rf_active_project_name")
_active_proj_file = st.session_state.get("rf_active_project_file")
if _active_proj_id and _active_proj_file:
    active_file_label = _active_proj_file
    active_editor_tab_label = f"{_active_proj_name} / {_active_proj_file}"
    baseline_code = st.session_state.get("rf_saved_file_content", default_code)
else:
    active_file_label = selected_example_name if selected_example_name != "Custom Program" else "custom_rule.rf"
    active_editor_tab_label = active_file_label
    baseline_code = default_code

tokens_count = len(pipeline_results["tokens"]) if pipeline_results and pipeline_results.get("tokens") else 0
ast_nodes_count = _count_ast_nodes(pipeline_results.get("ast")) if pipeline_results else 0
opt_changes_count = (
    len(pipeline_results.get("optimization_log", []))
    if pipeline_results and pipeline_results.get("optimized_ir") is not None
    else 0
)

if pipeline_results is None:
    completed_kpi_stages = 0
elif failed_stage_idx is not None:
    completed_kpi_stages = failed_stage_idx
elif compile_only_flag:
    completed_kpi_stages = 6
elif step_in_progress_flag:
    completed_kpi_stages = max(0, last_completed_idx + 1)
else:
    completed_kpi_stages = 7

exec_steps = (
    pipeline_results["execution_result"].steps
    if pipeline_results and pipeline_results.get("execution_result")
    else 0
)

kpi_html = f"""
<div class="rf-kpi-grid">
    <div class="rf-kpi-card">
        <div class="rf-kpi-top"><span class="rf-kpi-label">Source Lines</span><span class="rf-kpi-icon">{ARCH_SVG_ICONS["input"]}</span></div>
        <div class="rf-kpi-value">{source_lines_count}</div>
        <div class="rf-kpi-sub" title="{html.escape(active_file_label, quote=True)}">{html.escape(active_file_label)}</div>
    </div>
    <div class="rf-kpi-card">
        <div class="rf-kpi-top"><span class="rf-kpi-label">Tokens</span><span class="rf-kpi-icon">{ARCH_SVG_ICONS[0]}</span></div>
        <div class="rf-kpi-value">{tokens_count}</div>
        <div class="rf-kpi-sub">{"Lexemes emitted" if tokens_count else "Awaiting lexer"}</div>
    </div>
    <div class="rf-kpi-card">
        <div class="rf-kpi-top"><span class="rf-kpi-label">AST Nodes</span><span class="rf-kpi-icon">{ARCH_SVG_ICONS[1]}</span></div>
        <div class="rf-kpi-value">{ast_nodes_count}</div>
        <div class="rf-kpi-sub">{"Syntax tree built" if ast_nodes_count else "Awaiting parser"}</div>
    </div>
    <div class="rf-kpi-card">
        <div class="rf-kpi-top"><span class="rf-kpi-label">Opt Passes</span><span class="rf-kpi-icon">{ARCH_SVG_ICONS[4]}</span></div>
        <div class="rf-kpi-value">{opt_changes_count}</div>
        <div class="rf-kpi-sub">{"IR rewrites logged" if pipeline_results and pipeline_results.get("optimized_ir") is not None else "Awaiting optimizer"}</div>
    </div>
    <div class="rf-kpi-card">
        <div class="rf-kpi-top"><span class="rf-kpi-label">Stages Passed</span><span class="rf-kpi-icon">{ARCH_SVG_ICONS[2]}</span></div>
        <div class="rf-kpi-value">{completed_kpi_stages} / 7</div>
        <div class="rf-kpi-sub">{html.escape(status_text.split(":")[0])}</div>
    </div>
    <div class="rf-kpi-card">
        <div class="rf-kpi-top"><span class="rf-kpi-label">VM Steps</span><span class="rf-kpi-icon">{ARCH_SVG_ICONS[6]}</span></div>
        <div class="rf-kpi-value">{exec_steps}</div>
        <div class="rf-kpi-sub">{"Instructions executed" if exec_steps else "Awaiting execution"}</div>
    </div>
</div>
"""
render_html(kpi_html)

# -------------------------------------------------------------
# Source Code Editor Workspace
# -------------------------------------------------------------
ws_col_title, ws_col_mode, ws_col_tools = st.columns([3.8, 4.0, 2.2])
with ws_col_title:
    render_html(
        """
        <div style="padding-top: 0.25rem;">
            <span style="font-size: 0.88rem; font-weight: 700; color: var(--text-primary); letter-spacing: 0.04em;">SOURCE CODE EDITOR</span>
            <span style="font-size: 0.75rem; color: var(--text-secondary); margin-left: 0.5rem;">Write or inspect RuleFlow DSL</span>
        </div>
        """
    )
with ws_col_mode:
    editor_view_mode = st.radio(
        "Workspace View Mode",
        options=["✏️ Interactive Editor", "🔀 Split View", "✨ Syntax View"],
        index=0,
        horizontal=True,
        label_visibility="collapsed",
    )
with ws_col_tools:
    t_col1, t_col2, t_col3 = st.columns([1.0, 1.0, 1.1])
    with t_col1:
        expand_editor = st.toggle(
            "Expand Editor",
            value=False,
            key="rf_expand_editor",
            help="Toggle expanded editor height (240px / 460px).",
        )
    with t_col2:
        expand_output = st.toggle(
            "Expand Output",
            value=False,
            key="rf_expand_output",
            help="Toggle expanded output console and table height.",
        )
    with t_col3:
        copy_popover = st.popover("📋 Copy Source", help="Open one-click copyable source view.")

editor_height = 460 if expand_editor else 250
chrome_placeholder = st.empty()

_cur_buf_preview = st.session_state.get("rf_source_code", default_code)
_find_q_cur = st.session_state.get("rf_find_query", "")
_find_cs_cur = bool(st.session_state.get("rf_find_case_sensitive", False))
_find_ww_cur = bool(st.session_state.get("rf_find_whole_word", False))
_pre_matches = find_matches(_cur_buf_preview, _find_q_cur, case_sensitive=_find_cs_cur, whole_word=_find_ww_cur)
_match_idx_cur = st.session_state.get("rf_find_match_idx", 0)
if _pre_matches:
    _match_idx_cur = max(0, min(_match_idx_cur, len(_pre_matches) - 1))
    _active_span_cur = (_pre_matches[_match_idx_cur].start, _pre_matches[_match_idx_cur].end)
else:
    _match_idx_cur = 0
    _active_span_cur = None
_target_line_cur = st.session_state.get("rf_editor_target_line")
_target_col_cur = st.session_state.get("rf_editor_target_col")

if editor_view_mode == "✏️ Interactive Editor":
    source_code = st.text_area(
        "RuleFlow DSL Source Code",
        height=editor_height,
        key="rf_source_code",
        label_visibility="collapsed",
        help="Enter RuleFlow DSL code (supports Tab/Auto-Indent, Ctrl+S, Ctrl+Enter, Ctrl+F, Ctrl+H, Ctrl+Z/Y).",
    )
    if _target_line_cur or _find_q_cur:
        st.caption("🔢 Line-Numbered Highlighted View (Target Line / Search Matches)")
        render_html(
            highlight_ruleflow_html(
                source_code,
                max_height=min(240, editor_height),
                theme=active_theme,
                highlight_line=_target_line_cur,
                search_query=_find_q_cur,
                search_case_sensitive=_find_cs_cur,
                search_whole_word=_find_ww_cur,
                active_match_span=_active_span_cur,
            )
        )
elif editor_view_mode == "🔀 Split View":
    col_edit, col_prev = st.columns(2)
    with col_edit:
        st.caption("✏️ Live Editor (Editable)")
        source_code = st.text_area(
            "RuleFlow DSL Source Code",
            height=editor_height,
            key="rf_source_code",
            label_visibility="collapsed",
            help="Enter RuleFlow DSL code (supports Tab/Auto-Indent, Ctrl+S, Ctrl+Enter, Ctrl+F, Ctrl+H, Ctrl+Z/Y).",
        )
    with col_prev:
        st.caption("✨ Syntax Highlighting & Line Numbers")
        render_html(
            highlight_ruleflow_html(
                source_code,
                max_height=editor_height,
                min_height=editor_height,
                theme=active_theme,
                highlight_line=_target_line_cur,
                search_query=_find_q_cur,
                search_case_sensitive=_find_cs_cur,
                search_whole_word=_find_ww_cur,
                active_match_span=_active_span_cur,
            )
        )
else:  # Syntax View
    render_html(
        highlight_ruleflow_html(
            st.session_state.get("rf_source_code", default_code),
            max_height=editor_height,
            theme=active_theme,
            highlight_line=_target_line_cur,
            search_query=_find_q_cur,
            search_case_sensitive=_find_cs_cur,
            search_whole_word=_find_ww_cur,
            active_match_span=_active_span_cur,
        )
    )
    with st.expander("✏️ Open Editable Plain-Text Input"):
        source_code = st.text_area(
            "RuleFlow DSL Source Code",
            height=max(180, editor_height - 70),
            key="rf_source_code",
            label_visibility="collapsed",
        )

is_source_modified = source_code != baseline_code
editor_line_count = len(source_code.splitlines()) if source_code else 0
editor_char_count = len(source_code)
_bracket_status = check_bracket_balance(source_code)
_bracket_pill_html = (
    ""
    if _bracket_status.balanced
    else (
        f'<span class="rf-bracket-warn-pill">Unmatched Paren: '
        f'L{(_bracket_status.unclosed_openings or _bracket_status.unexpected_closings)[0].line}:'
        f'C{(_bracket_status.unclosed_openings or _bracket_status.unexpected_closings)[0].column}</span>'
    )
)
_target_pill_html = (
    f'<span class="rf-editor-target-pill">Target: Line {_target_line_cur}'
    + (f", Col {_target_col_cur}" if _target_col_cur else "")
    + "</span>"
    if _target_line_cur
    else ""
)
modified_pill_html = (
    '<span class="rf-editor-dirty-pill">Unsaved Changes</span>'
    if (is_source_modified and _active_proj_id)
    else ('<span class="rf-editor-dirty-pill">Modified</span>' if is_source_modified else "")
)
render_html_into(
    chrome_placeholder,
    f"""
    <div class="rf-editor-chrome">
        <div class="rf-editor-tab-active">
            <span class="rf-editor-dot"></span>
            <span>{html.escape(active_editor_tab_label)}</span>
            {modified_pill_html}
            {_target_pill_html}
            {_bracket_pill_html}
        </div>
        <div class="rf-editor-meta">RuleFlow DSL • UTF-8 • {editor_line_count} line(s) • {editor_char_count} chars • () {"OK" if _bracket_status.balanced else "Unbalanced"} • {editor_height}px</div>
    </div>
    """,
)

with copy_popover:
    st.caption(f"Copyable buffer for `{active_file_label}` ({editor_line_count} lines, {editor_char_count} chars)")
    st.code(source_code, language="text")

# -------------------------------------------------------------
# Compiler Action Controls
# Preserve button[0]=Run Pipeline, button[1]=Reset State, button[2]=Compile Only, button[3]=Reset Editor for UI tests
# -------------------------------------------------------------
btn_col1, btn_col2, btn_col3, btn_col4, btn_col5, btn_spacer = st.columns([2.2, 1.4, 1.7, 1.6, 1.5, 1.6])
with btn_col1:
    compile_and_run_btn = st.button(
        "⚡ Run Compiler Pipeline",
        type="primary",
        width="stretch",
        help="Compile Stages 01–06 and execute on the RuleFlow TAC VM (Stage 07).",
    )
with btn_col2:
    clear_btn = st.button(
        "🔄 Reset State",
        type="secondary",
        disabled=(pipeline_results is None),
        width="stretch",
        help="Clear current compilation results and reset pipeline to IDLE.",
    )
with btn_col3:
    compile_only_btn = st.button(
        "🛠️ Compile Only",
        type="secondary",
        width="stretch",
        help="Run Stages 01–06 (Lexer through Code Generation) without executing the VM.",
    )
def _reset_editor_callback(reset_text: str) -> None:
    """Restore editor source buffer and clear stale compilation results before widget instantiation."""
    st.session_state["rf_source_code"] = reset_text
    st.session_state["pipeline_results"] = None
    st.session_state["rf_py_conv_result"] = None
    st.session_state["rf_py_copy_confirmed"] = False
    st.session_state["rf_py_download_prepared"] = None
    st.session_state["rf_test_suite_result"] = None
    st.session_state["rf_benchmark_result"] = None


with btn_col4:
    st.button(
        "↩️ Reset Editor",
        type="secondary",
        disabled=(not is_source_modified and pipeline_results is None),
        width="stretch",
        on_click=_reset_editor_callback,
        args=(baseline_code,),
        help="Reset editor back to the saved project file or selected example template.",
    )
with btn_col5:
    st.button(
        "🗑️ Clear Editor",
        key="rf_clear_editor_btn",
        type="secondary",
        disabled=(
            not source_code
            and pipeline_results is None
            and st.session_state.get("rf_py_conv_result") is None
        ),
        width="stretch",
        on_click=_reset_editor_callback,
        args=("",),
        help="Clear all RuleFlow source code from the editor and invalidate previous outputs.",
    )

if clear_btn:
    st.session_state["pipeline_results"] = None
    st.session_state["rf_py_conv_result"] = None
    st.session_state["rf_py_copy_confirmed"] = False
    st.session_state["rf_py_download_prepared"] = None
    st.session_state["rf_test_suite_result"] = None
    st.session_state["rf_benchmark_result"] = None
    st.session_state["rf_editor_target_line"] = None
    st.session_state["rf_editor_target_col"] = None
    st.session_state["rf_console_cleared"] = False
    st.rerun()

# -------------------------------------------------------------
# Phase 9: IDE Editing Toolbar, Find & Replace, and Shortcut Bridge
# (Placed after btn_col1..5 so button[0..4] indices remain unchanged)
# -------------------------------------------------------------
_ide_notice = st.session_state.pop("rf_ide_notice", None)
if _ide_notice:
    _n_kind, _n_text = _ide_notice
    if _n_kind == "success":
        st.success(_n_text)
    elif _n_kind == "warning":
        st.warning(_n_text)
    elif _n_kind == "error":
        st.error(_n_text)
    else:
        st.info(_n_text)

ide_tb1, ide_tb2, ide_tb3, ide_tb4 = st.columns([1.9, 1.9, 2.0, 4.2])
with ide_tb1:
    if st.button(
        "💾 Save Active File",
        key="rf_ide_save_btn",
        type="secondary",
        disabled=(not bool(_active_proj_id and _active_proj_file)),
        width="stretch",
        help="Save active .rf file to workspace/ disk (Ctrl+S in active project).",
    ):
        try:
            _get_workspace_manager().save_source_file(
                _active_proj_id,
                _active_proj_file,
                source_code,
                set_active=True,
            )
            st.session_state["rf_saved_file_content"] = source_code
            st.session_state["rf_ide_notice"] = ("success", f"Saved '{_active_proj_file}' to workspace/.")
            st.rerun()
        except WorkspaceError as exc:
            st.error(f"Could not save file: {exc}")
with ide_tb2:
    if st.button(
        "📐 Format Indent",
        key="rf_ide_format_btn",
        type="secondary",
        disabled=(not source_code.strip()),
        width="stretch",
        help="Re-indent RuleFlow blocks (RULE, FUNCTION, IF/ELSE IF/ELSE, WHILE, END).",
    ):
        formatted_code = format_ruleflow_indentation(source_code)
        if formatted_code != source_code:
            st.session_state["_rf_apply_source_code"] = formatted_code
            st.session_state["rf_ide_notice"] = ("success", "Applied RuleFlow block indentation.")
            st.rerun()
        else:
            st.info("Source indentation is already aligned with RuleFlow blocks.")
with ide_tb3:
    if st.button(
        "🧹 Clear Highlight" if _target_line_cur else "🔍 Toggle Find",
        key="rf_ide_quick_action_btn",
        type="secondary",
        width="stretch",
        help="Clear active line target highlight or toggle Find & Replace panel.",
    ):
        if _target_line_cur:
            st.session_state["rf_editor_target_line"] = None
            st.session_state["rf_editor_target_col"] = None
        else:
            st.session_state["rf_find_open"] = not bool(st.session_state.get("rf_find_open", False))
        st.rerun()
with ide_tb4:
    st.caption(
        "Shortcuts: `Tab`/`Enter` Auto-Indent • `Ctrl+Enter` Run • `Ctrl+S` Save Project File • "
        "`Ctrl+F` Find • `Ctrl+H` Replace • `Ctrl+Z/Y` Undo/Redo"
    )

with st.expander("🔍 Find & Replace in Active File", expanded=bool(st.session_state.get("rf_find_open", False) or _find_q_cur)):
    fr_c1, fr_c2, fr_c3, fr_c4 = st.columns([3.0, 3.0, 1.8, 2.2])
    with fr_c1:
        find_query_val = st.text_input(
            "Find Text",
            key="rf_find_query",
            placeholder="Search active .rf buffer...",
        )
    with fr_c2:
        replace_query_val = st.text_input(
            "Replace With",
            key="rf_replace_query",
            placeholder="Replacement text...",
        )
    with fr_c3:
        st.markdown("<div style='height:0.35rem;'></div>", unsafe_allow_html=True)
        find_case_val = st.checkbox("Case Sensitive", key="rf_find_case_sensitive")
        find_word_val = st.checkbox("Whole Word", key="rf_find_whole_word")

    active_matches = find_matches(
        source_code,
        find_query_val,
        case_sensitive=find_case_val,
        whole_word=find_word_val,
    )
    match_count = len(active_matches)
    cur_match_idx = st.session_state.get("rf_find_match_idx", 0)
    if match_count > 0:
        cur_match_idx = max(0, min(cur_match_idx, match_count - 1))
        st.session_state["rf_find_match_idx"] = cur_match_idx
        cur_match = active_matches[cur_match_idx]
        match_status_str = f"Match {cur_match_idx + 1} of {match_count} (Line {cur_match.line}, Col {cur_match.column})"
    elif find_query_val:
        st.session_state["rf_find_match_idx"] = 0
        match_status_str = "0 matches found"
    else:
        st.session_state["rf_find_match_idx"] = 0
        match_status_str = "Enter text to search active file"

    with fr_c4:
        st.markdown("<div style='height:1.55rem;'></div>", unsafe_allow_html=True)
        st.caption(f"🔎 {match_status_str}")

    fb1, fb2, fb3, fb4, fb5 = st.columns([1.4, 1.4, 2.0, 2.0, 3.2])
    with fb1:
        if st.button(
            "◀ Prev Match",
            key="rf_find_prev_btn",
            type="secondary",
            disabled=(match_count == 0),
            width="stretch",
        ):
            new_idx = (cur_match_idx - 1) % match_count
            chosen = active_matches[new_idx]
            st.session_state["rf_find_match_idx"] = new_idx
            st.session_state["rf_editor_target_line"] = chosen.line
            st.session_state["rf_editor_target_col"] = chosen.column
            st.session_state["rf_editor_jump_nonce"] = st.session_state.get("rf_editor_jump_nonce", 0) + 1
            st.session_state["rf_find_open"] = True
            st.rerun()
    with fb2:
        if st.button(
            "▶ Next Match",
            key="rf_find_next_btn",
            type="secondary",
            disabled=(match_count == 0),
            width="stretch",
        ):
            new_idx = (cur_match_idx + 1) % match_count
            chosen = active_matches[new_idx]
            st.session_state["rf_find_match_idx"] = new_idx
            st.session_state["rf_editor_target_line"] = chosen.line
            st.session_state["rf_editor_target_col"] = chosen.column
            st.session_state["rf_editor_jump_nonce"] = st.session_state.get("rf_editor_jump_nonce", 0) + 1
            st.session_state["rf_find_open"] = True
            st.rerun()
    with fb3:
        if st.button(
            "🔄 Replace Current",
            key="rf_replace_one_btn",
            type="secondary",
            disabled=(match_count == 0 or not find_query_val),
            width="stretch",
        ):
            updated_src, replaced_cnt = replace_single_match(
                source_code,
                active_matches,
                cur_match_idx,
                replace_query_val,
            )
            if replaced_cnt > 0:
                st.session_state["_rf_apply_source_code"] = updated_src
                st.session_state["rf_find_open"] = True
                st.session_state["rf_ide_notice"] = ("success", f"Replaced 1 occurrence in '{active_file_label}'.")
                st.rerun()
    with fb4:
        if st.button(
            "🔁 Replace All",
            key="rf_replace_all_btn",
            type="secondary",
            disabled=(match_count == 0 or not find_query_val),
            width="stretch",
        ):
            updated_src, replaced_cnt = replace_all_matches(
                source_code,
                find_query_val,
                replace_query_val,
                case_sensitive=find_case_val,
                whole_word=find_word_val,
            )
            if replaced_cnt > 0:
                st.session_state["_rf_apply_source_code"] = updated_src
                st.session_state["rf_find_match_idx"] = 0
                st.session_state["rf_find_open"] = True
                st.session_state["rf_ide_notice"] = (
                    "success",
                    f"Replaced {replaced_cnt} occurrence(s) in '{active_file_label}'.",
                )
                st.rerun()
    with fb5:
        if match_count > 0:
            cur_m = active_matches[cur_match_idx]
            st.caption(f"Line preview: `{cur_m.line_preview.strip()[:60]}`")

# Safe client-side keyboard shortcut, auto-indent, bracket-close & line-jump bridge
_jump_offset_start = (
    line_col_to_char_offset(source_code, int(_target_line_cur), _target_col_cur)
    if _target_line_cur
    else -1
)
_jump_offset_end = (
    line_col_to_char_offset(source_code, int(_target_line_cur), 99999)
    if _target_line_cur
    else -1
)
_jump_nonce = int(st.session_state.get("rf_editor_jump_nonce", 0))
_ide_bridge_html = f"""
    <script>
    (function() {{
        try {{
            const doc = window.parent.document;
            if (!doc) return;
            const findTa = () => doc.querySelector('textarea[aria-label="RuleFlow DSL Source Code"]');
            const setNativeValue = (el, val) => {{
                const proto = Object.getOwnPropertyDescriptor(window.parent.HTMLTextAreaElement.prototype, 'value');
                if (proto && proto.set) {{
                    proto.set.call(el, val);
                }} else {{
                    el.value = val;
                }}
                el.dispatchEvent(new Event('input', {{ bubbles: true }}));
            }};
            const clickButtonByText = (substr) => {{
                const btns = Array.from(doc.querySelectorAll('button'));
                const target = btns.find(b => !b.disabled && (b.innerText || '').includes(substr));
                if (target) {{ target.click(); return true; }}
                return false;
            }};
            const focusInputByLabel = (ariaLbl) => {{
                let inp = doc.querySelector('input[aria-label="' + ariaLbl + '"]');
                if (!inp) {{
                    const exp = Array.from(doc.querySelectorAll('summary')).find(s => (s.innerText || '').includes('Find & Replace'));
                    if (exp) exp.click();
                    setTimeout(() => {{
                        const delayed = doc.querySelector('input[aria-label="' + ariaLbl + '"]');
                        if (delayed) {{ delayed.focus(); delayed.select(); }}
                    }}, 80);
                }} else {{
                    inp.focus();
                    inp.select();
                }}
            }};

            const bindEditor = () => {{
                const ta = findTa();
                if (!ta || ta.dataset.rfIdeBound === '1') return;
                ta.dataset.rfIdeBound = '1';
                ta.addEventListener('keydown', function(e) {{
                    const mod = e.ctrlKey || e.metaKey;
                    if (mod && !e.shiftKey && !e.altKey) {{
                        const k = e.key.toLowerCase();
                        if (k === 's') {{
                            e.preventDefault();
                            clickButtonByText('Save Active File');
                            return;
                        }}
                        if (e.key === 'Enter') {{
                            e.preventDefault();
                            clickButtonByText('Run Compiler Pipeline');
                            return;
                        }}
                        if (k === 'f') {{
                            e.preventDefault();
                            focusInputByLabel('Find Text');
                            return;
                        }}
                        if (k === 'h') {{
                            e.preventDefault();
                            focusInputByLabel('Replace With');
                            return;
                        }}
                    }}
                    if (e.key === 'Tab' && !e.ctrlKey && !e.metaKey && !e.altKey) {{
                        e.preventDefault();
                        const s = ta.selectionStart, end = ta.selectionEnd;
                        const val = ta.value;
                        const indent = '    ';
                        const nextVal = val.slice(0, s) + indent + val.slice(end);
                        setNativeValue(ta, nextVal);
                        ta.selectionStart = ta.selectionEnd = s + indent.length;
                        return;
                    }}
                    if (e.key === 'Enter' && !e.ctrlKey && !e.metaKey && !e.altKey) {{
                        const s = ta.selectionStart, end = ta.selectionEnd;
                        const before = ta.value.slice(0, s);
                        const lastNl = before.lastIndexOf('\\n');
                        const curLine = before.slice(lastNl + 1);
                        const wsMatch = curLine.match(/^([ \\t]*)/);
                        let indent = wsMatch ? wsMatch[1] : '';
                        const trimmed = curLine.trim();
                        if (/^(RULE\\b.*:|FUNCTION\\b.*:|IF\\b.*\\bTHEN\\b|ELSE\\s+IF\\b.*\\bTHEN\\b|ELSE\\b|WHILE\\b.*\\bDO\\b)/i.test(trimmed)) {{
                            indent += '    ';
                        }} else if (/^END\\b/i.test(trimmed) && indent.length >= 4) {{
                            indent = indent.slice(0, -4);
                        }}
                        if (indent.length > 0) {{
                            e.preventDefault();
                            const nextVal = ta.value.slice(0, s) + '\\n' + indent + ta.value.slice(end);
                            setNativeValue(ta, nextVal);
                            const cursor = s + 1 + indent.length;
                            ta.selectionStart = ta.selectionEnd = cursor;
                        }}
                        return;
                    }}
                    if ((e.key === '(' || e.key === '"') && !e.ctrlKey && !e.metaKey && !e.altKey) {{
                        const s = ta.selectionStart, end = ta.selectionEnd;
                        if (s === end) {{
                            const pair = e.key === '(' ? ')' : '"';
                            e.preventDefault();
                            const nextVal = ta.value.slice(0, s) + e.key + pair + ta.value.slice(end);
                            setNativeValue(ta, nextVal);
                            ta.selectionStart = ta.selectionEnd = s + 1;
                        }}
                    }}
                }});
            }};
            bindEditor();
            setTimeout(bindEditor, 180);

            const jumpStart = {_jump_offset_start};
            const jumpEnd = {_jump_offset_end};
            const jumpNonce = {_jump_nonce};
            if (jumpStart >= 0 && window.parent.__rfLastJumpNonce !== jumpNonce) {{
                window.parent.__rfLastJumpNonce = jumpNonce;
                const ta = findTa();
                if (ta) {{
                    ta.focus();
                    ta.setSelectionRange(jumpStart, Math.max(jumpStart, jumpEnd));
                    const lineNum = Math.max(1, {_target_line_cur or 1});
                    ta.scrollTop = Math.max(0, (lineNum - 3) * 21);
                }}
                const targetPreview = doc.querySelector('.rf-code-line-target');
                if (targetPreview) {{
                    targetPreview.scrollIntoView({{ block: 'center', behavior: 'smooth' }});
                }}
            }}
        }} catch (err) {{}}
    }})();
    </script>
    """
if hasattr(st, "iframe"):
    st.iframe(_ide_bridge_html, width=1, height=1)

# Distinct Compile vs Execution Workflow Banner
if pipeline_results is None:
    banner_cls = ""
    banner_left = '<span class="rf-workflow-banner-strong">Workflow Ready</span> — Choose <b>Compile Only</b> (Stages 01–06) to inspect generated IR/target code, or <b>Run Compiler Pipeline</b> (Stages 01–07) to also execute on the VM.'
    banner_right = "Compile: Idle • Execution: Not Run"
elif failed_stage_idx is not None:
    banner_cls = "is-failed"
    banner_left = f'<span class="rf-workflow-banner-strong">Halted at Stage 0{failed_stage_idx + 1} ({html.escape(STAGE_NAMES[failed_stage_idx])})</span> — Inspect Diagnostics below for error code and suggested fix.'
    banner_right = f"Compile: {'Failed' if failed_stage_idx < 6 else 'Passed'} • Execution: {'Blocked' if failed_stage_idx < 6 else 'Failed'}"
elif compile_only_flag:
    banner_cls = "is-compiled"
    banner_left = '<span class="rf-workflow-banner-strong">Compilation Complete (Stages 01–06)</span> — Target TAC generated. Click <b>Run Compiler Pipeline</b> when ready to execute Stage 07.'
    banner_right = "Compile: Passed • Execution: Pending Run"
elif step_in_progress_flag:
    next_s_idx = last_completed_idx + 1
    banner_cls = "is-compiled"
    banner_left = f'<span class="rf-workflow-banner-strong">Step-by-Step Active ({last_completed_idx + 1} / 7 Completed)</span> — Next available stage: <b>Stage 0{next_s_idx + 1} ({html.escape(STAGE_NAMES[next_s_idx])})</b>.'
    banner_right = f"Compile: Step {last_completed_idx + 1}/6 • Execution: {'Pending' if next_s_idx == 6 else 'Not Run'}"
else:
    exec_res = pipeline_results.get("execution_result")
    exec_label = exec_res.status.upper() if exec_res else "DONE"
    steps_val = exec_res.steps if exec_res else 0
    banner_cls = "is-executed"
    banner_left = f'<span class="rf-workflow-banner-strong">Compile &amp; Execute Complete (Stages 01–07)</span> — VM status <b>{html.escape(exec_label)}</b> in <b>{steps_val}</b> step(s).'
    banner_right = f"Compile: Passed • Execution: {html.escape(exec_label)}"

render_html(
    f"""
    <div class="rf-workflow-banner {banner_cls}">
        <div>{banner_left}</div>
        <div style="font-family: var(--font-mono); font-size: 0.72rem;">{banner_right}</div>
    </div>
    """
)

# -------------------------------------------------------------
# Compiler Pipeline Visualization Placeholder
# -------------------------------------------------------------
render_html("<div style='margin-top: 0.65rem;'></div>")
selected_stage_id = st.session_state.get("rf_selected_stage", "source")
arch_placeholder = st.empty()
render_html_into(
    arch_placeholder,
    build_architecture_pipeline_html(
        pipeline_results,
        active_source_text,
        selected_stage_id=selected_stage_id,
    ),
)

# -------------------------------------------------------------
# Interactive Step-by-Step Controls & Clickable Stage Selector
# -------------------------------------------------------------
def _select_stage_callback(stage_id: str) -> None:
    if stage_id in PIPELINE_STAGE_BY_ID:
        st.session_state["rf_selected_stage"] = stage_id


def _navigate_stage_callback(delta: int) -> None:
    cur_id = st.session_state.get("rf_selected_stage", "source")
    cur_idx = PIPELINE_STAGE_ORDER.index(cur_id) if cur_id in PIPELINE_STAGE_ORDER else 0
    new_idx = max(0, min(len(PIPELINE_STAGE_ORDER) - 1, cur_idx + delta))
    st.session_state["rf_selected_stage"] = PIPELINE_STAGE_ORDER[new_idx]


step_col1, step_col2, step_col3 = st.columns([2.2, 2.2, 5.6])
with step_col1:
    start_step_btn = st.button(
        "▶ Start Step-by-Step",
        type="secondary",
        width="stretch",
        help="Begin interactive stage-by-stage compilation starting at Stage 01 (Lexer).",
    )
with step_col2:
    can_step_next = (
        pipeline_results is not None
        and failed_stage_idx is None
        and last_completed_idx >= 0
        and last_completed_idx < 6
    )
    next_step_label = (
        f"⏭️ Step Stage 0{last_completed_idx + 2}"
        if can_step_next
        else "⏭️ Step Next Stage"
    )
    step_next_btn = st.button(
        next_step_label,
        type="secondary",
        disabled=(not can_step_next),
        width="stretch",
        help="Execute the next pending compiler stage using actual intermediate outputs.",
    )
with step_col3:
    if can_step_next:
        next_stage_name = STAGE_NAMES[last_completed_idx + 1]
        step_hint = f"Next stage ready: Stage 0{last_completed_idx + 2} — {next_stage_name}"
    elif failed_stage_idx is not None:
        step_hint = f"Halted at Stage 0{failed_stage_idx + 1} ({STAGE_NAMES[failed_stage_idx]}) — click failed node to inspect."
    elif pipeline_results is not None and last_completed_idx == 6:
        step_hint = "All 7 compiler/VM stages finished. Click any stage below or restart step mode."
    else:
        step_hint = "Click any stage below to inspect its role, or use Start Step-by-Step to execute stage by stage."
    st.caption(f"Interactive Control: {step_hint}")

# Invalidate stale compilation/step, Python conversion, test, and benchmark results when editor/inputs changed
_current_source_fp = compute_source_fingerprint(source_code, input_types)
_any_compile_or_convert_action = bool(
    compile_and_run_btn
    or compile_only_btn
    or start_step_btn
    or step_next_btn
    or st.session_state.get("rf_py_convert_btn")
    or st.session_state.get("rf_run_all_tests_btn")
    or st.session_state.get("rf_run_sel_test_btn")
    or st.session_state.get("rf_bench_run_btn")
    or st.session_state.get("rf_sa_run_btn")
)
_py_conv_existing = st.session_state.get("rf_py_conv_result")
_py_conv_stale = bool(
    _py_conv_existing is not None
    and (
        _py_conv_existing.get("source_code") != source_code
        or _py_conv_existing.get("input_types") != input_types
    )
)
_pipeline_stale = bool(
    pipeline_results is not None
    and pipeline_results.get("source_code") != source_code
)
_test_res_existing = st.session_state.get("rf_test_suite_result")
_test_res_stale = bool(
    _test_res_existing is not None
    and getattr(_test_res_existing, "source_fingerprint", None) != _current_source_fp
)
_bench_res_existing = st.session_state.get("rf_benchmark_result")
_bench_res_stale = bool(
    _bench_res_existing is not None
    and getattr(_bench_res_existing, "source_fingerprint", None) != _current_source_fp
)
_sa_res_existing = st.session_state.get("rf_static_analysis_result")
_sa_res_stale = bool(
    _sa_res_existing is not None
    and getattr(_sa_res_existing, "source_fingerprint", None) != _current_source_fp
)

if (not _any_compile_or_convert_action) and (
    _pipeline_stale or _py_conv_stale or _test_res_stale or _bench_res_stale or _sa_res_stale
):
    if _pipeline_stale:
        st.session_state["pipeline_results"] = None
        st.session_state["rf_editor_target_line"] = None
        st.session_state["rf_editor_target_col"] = None
        st.session_state["rf_console_cleared"] = False
    if _py_conv_stale:
        st.session_state["rf_py_conv_result"] = None
        st.session_state["rf_py_copy_confirmed"] = False
        st.session_state["rf_py_download_prepared"] = None
    if _test_res_stale:
        st.session_state["rf_test_suite_result"] = None
    if _bench_res_stale:
        st.session_state["rf_benchmark_result"] = None
    if _sa_res_stale:
        st.session_state["rf_static_analysis_result"] = None
    st.rerun()

# -------------------------------------------------------------
# Compiler Execution Logic (Full / Compile-Only / Step-by-Step)
# -------------------------------------------------------------
if compile_and_run_btn or compile_only_btn or start_step_btn:
    mode_name = "step" if start_step_btn else ("full" if compile_and_run_btn else "compile_only")
    target_end_stage = 0 if start_step_btn else (6 if compile_and_run_btn else 5)
    st.session_state["rf_console_cleared"] = False
    results: Dict[str, Any] = {
        "source_code": source_code,
        "source_filename": active_file_label,
        "project_id": _active_proj_id,
        "mode": mode_name,
        "last_completed_stage": -1,
        "failed_stage": None,
        "error_message": None,
        "diagnostics": [],
        "tokens": None,
        "ast": None,
        "symbol_tables": {},
        "symbol_table": {},
        "ir_instructions": None,
        "optimized_ir": None,
        "optimization_log": [],
        "optimization_warnings": [],
        "target_code": None,
        "python_code": None,
        "python_codegen_error": None,
        "execution_result": None,
        "compile_duration_ms": None,
        "execution_duration_ms": None,
    }

    spinner_msg = (
        "Executing Stage 01 (Lexical Analysis)..."
        if start_step_btn
        else "Running RuleFlow compilation pipeline..."
    )
    _comp_t0 = time.perf_counter()
    with st.spinner(spinner_msg):
        for s_idx in range(target_end_stage + 1):
            render_html_into(
                arch_placeholder,
                build_architecture_pipeline_html(
                    results,
                    source_code,
                    active_stage=s_idx,
                    selected_stage_id=PIPELINE_STAGE_ORDER[s_idx + 1] if start_step_btn else selected_stage_id,
                ),
            )
            if s_idx == 6:
                results["compile_duration_ms"] = (time.perf_counter() - _comp_t0) * 1000.0
            ok = _run_single_stage(s_idx, results, input_types, runtime_inputs)
            if not ok:
                if s_idx < 6:
                    results["compile_duration_ms"] = (time.perf_counter() - _comp_t0) * 1000.0
                st.session_state["rf_selected_stage"] = PIPELINE_STAGE_ORDER[s_idx + 1]
                break
        else:
            if results.get("compile_duration_ms") is None:
                results["compile_duration_ms"] = (time.perf_counter() - _comp_t0) * 1000.0
            if start_step_btn:
                st.session_state["rf_selected_stage"] = PIPELINE_STAGE_ORDER[1]  # "lexer"

    render_html_into(
        arch_placeholder,
        build_architecture_pipeline_html(
            results,
            source_code,
            selected_stage_id=st.session_state.get("rf_selected_stage", "source"),
        ),
    )
    st.session_state["pipeline_results"] = results
    synced_py = _sync_py_result_from_pipeline(results, input_types, active_file_label)
    if synced_py is not None:
        st.session_state["rf_py_conv_result"] = synced_py
    elif not start_step_btn:
        st.session_state["rf_py_conv_result"] = None
    st.session_state["rf_py_copy_confirmed"] = False
    st.session_state["rf_py_download_prepared"] = None
    st.rerun()

elif step_next_btn and pipeline_results is not None:
    next_idx = _get_last_completed_stage(pipeline_results) + 1
    if 0 <= next_idx <= 6 and _get_effective_failed_stage(pipeline_results) is None:
        results = dict(pipeline_results)
        results["mode"] = "step"
        with st.spinner(f"Executing Stage 0{next_idx + 1} ({STAGE_NAMES[next_idx]})..."):
            render_html_into(
                arch_placeholder,
                build_architecture_pipeline_html(
                    results,
                    results["source_code"],
                    active_stage=next_idx,
                    selected_stage_id=PIPELINE_STAGE_ORDER[next_idx + 1],
                ),
            )
            _run_single_stage(next_idx, results, input_types, runtime_inputs)
            st.session_state["rf_selected_stage"] = PIPELINE_STAGE_ORDER[next_idx + 1]
        st.session_state["pipeline_results"] = results
        synced_py = _sync_py_result_from_pipeline(results, input_types, active_file_label)
        if synced_py is not None:
            st.session_state["rf_py_conv_result"] = synced_py
        st.rerun()

# -------------------------------------------------------------
# Clickable 9-Stage Selector Strip, Overview Strip & Detail Panel
# -------------------------------------------------------------
render_html(
    """
    <div class="rf-pipeline-selector-caption">
        <span>SELECT ANY PIPELINE STAGE TO INSPECT ITS INPUTS, OUTPUTS &amp; DIAGNOSTICS</span>
    </div>
    """
)
sel_cols = st.columns(9)
for col_obj, spec in zip(sel_cols, PIPELINE_STAGES):
    s_id = spec["id"]
    is_sel = s_id == selected_stage_id
    _, _, pill_lbl, s_summary = _get_stage_status_meta(spec, pipeline_results, active_source_text)
    with col_obj:
        st.button(
            f"{spec['icon']} {spec['short']}",
            key=f"rf_stage_btn_{s_id}",
            type="primary" if is_sel else "secondary",
            width="stretch",
            on_click=_select_stage_callback,
            args=(s_id,),
            help=f"{spec['badge']} — {spec['name']} ({s_summary})",
        )

# Compact Pipeline Overview Metrics
cur_spec = PIPELINE_STAGE_BY_ID[selected_stage_id]
cur_pos = PIPELINE_STAGE_ORDER.index(selected_stage_id)
failed_count_val = 1 if failed_stage_idx is not None else 0
if pipeline_results is None:
    comp_overview_lbl = "IDLE"
    exec_overview_lbl = "NOT RUN"
elif failed_stage_idx is not None:
    comp_overview_lbl = f"FAIL S0{failed_stage_idx + 1}" if failed_stage_idx < 6 else "PASSED"
    exec_overview_lbl = "BLOCKED" if failed_stage_idx < 6 else "ERROR"
elif step_in_progress_flag:
    comp_overview_lbl = "PASSED" if last_completed_idx >= 5 else f"STEP {last_completed_idx + 1}/6"
    exec_overview_lbl = "NOT RUN"
elif compile_only_flag:
    comp_overview_lbl = "PASSED (01–06)"
    exec_overview_lbl = "PENDING RUN"
else:
    exec_r = pipeline_results.get("execution_result")
    comp_overview_lbl = "PASSED (01–06)"
    exec_overview_lbl = exec_r.status.upper() if exec_r else "DONE"

render_html(
    f"""
    <div class="rf-overview-grid">
        <div class="rf-overview-item">
            <div class="rf-overview-label">Total Stages</div>
            <div class="rf-overview-val">9 Nodes (7 Phases)</div>
        </div>
        <div class="rf-overview-item">
            <div class="rf-overview-label">Completed</div>
            <div class="rf-overview-val">{completed_kpi_stages} / 7</div>
        </div>
        <div class="rf-overview-item">
            <div class="rf-overview-label">Failed Stages</div>
            <div class="rf-overview-val">{failed_count_val}</div>
        </div>
        <div class="rf-overview-item">
            <div class="rf-overview-label">Inspected Stage</div>
            <div class="rf-overview-val" title="{html.escape(cur_spec['name'], quote=True)}">{html.escape(cur_spec['badge'])} • {html.escape(cur_spec['short'])}</div>
        </div>
        <div class="rf-overview-item">
            <div class="rf-overview-label">Compile Status</div>
            <div class="rf-overview-val">{html.escape(comp_overview_lbl)}</div>
        </div>
        <div class="rf-overview-item">
            <div class="rf-overview-label">Execution Status</div>
            <div class="rf-overview-val">{html.escape(exec_overview_lbl)}</div>
        </div>
    </div>
    """
)

error_message = pipeline_results.get("error_message") if pipeline_results else None
failed_stage = failed_stage_idx
output_df_height = 420 if expand_output else 240


def render_skipped(stage_idx: int) -> None:
    blocker_idx = failed_stage_idx if failed_stage_idx is not None else 0
    render_html(
        f"""
        <div class="rf-skipped-state">
            <p style="color: var(--text-secondary); font-size: 0.86rem; margin: 0;">
                ⚠️ <b>Stage Skipped:</b> <b>{html.escape(STAGE_NAMES[stage_idx])}</b> was not executed because <b>{html.escape(STAGE_NAMES[blocker_idx])}</b> encountered an error.
            </p>
        </div>
        """
    )


def render_empty_stage(icon: str, title: str, description: str) -> None:
    render_html(
        f"""
        <div class="rf-empty-state">
            <div class="rf-empty-state-icon">{icon}</div>
            <div>
                <div class="rf-empty-state-title">{html.escape(title)}</div>
                <div class="rf-empty-state-desc">{description}</div>
            </div>
        </div>
        """
    )


def render_stage_header(stage_idx: int, badge_text: str = "PASS", is_error: bool = False) -> None:
    pill_cls = "rf-pill-failed" if is_error else "rf-pill-passed"
    render_html(
        f"""
        <div class="rf-stage-header">
            <div class="rf-stage-title-wrap">
                <span class="rf-stage-chip">STAGE 0{stage_idx + 1}</span>
                <div>
                    <h3 class="rf-stage-heading">{STAGE_ICONS[stage_idx]} {html.escape(STAGE_NAMES[stage_idx])}</h3>
                    <p class="rf-stage-desc">{html.escape(STAGE_DESCRIPTIONS[stage_idx])}</p>
                </div>
            </div>
            <div>
                <span class="rf-arch-node-pill {pill_cls}">{html.escape(badge_text)}</span>
            </div>
        </div>
        """
    )


def _clear_token_filters_cb(key_prefix: str) -> None:
    """Reset token inspector search query and category filters."""
    st.session_state[f"{key_prefix}_search"] = ""
    st.session_state[f"{key_prefix}_cats"] = list(TOKEN_CATEGORIES)


def _render_interactive_token_inspector(
    tokens: Optional[List[Any]],
    source_text: str,
    diagnostics: List[Any],
    is_failed: bool,
    err_msg: Optional[str],
    key_prefix: str,
    table_height: int = 230,
) -> None:
    """Render searchable, filterable Lexer Token Inspector with source-location details."""
    lex_diags = [
        d for d in (diagnostics or []) if str(getattr(d, "code", "")).startswith("LEX")
    ]
    if is_failed or lex_diags:
        render_html('<div class="rf-io-header">Lexical Errors Detected</div>')
        if lex_diags:
            for d in lex_diags:
                line_s = f"Line {d.line}" if d.line is not None else "Line ?"
                col_s = f"Col {d.column}" if d.column is not None else "Col ?"
                sug_s = html.escape(str(d.suggestion)) if d.suggestion else ""
                render_html(
                    f"""
                    <div class="rf-diag-card">
                        <div class="rf-diag-header">
                            <span class="rf-diag-code">[{html.escape(str(d.code))}]</span>
                            <span class="rf-diag-loc">Lexical Error • {html.escape(line_s)}, {html.escape(col_s)}</span>
                        </div>
                        <div class="rf-diag-msg">{html.escape(str(d.message))}</div>
                        {"<div class='rf-diag-suggestion'>💡 <b>Suggestion:</b> " + sug_s + "</div>" if sug_s else ""}
                    </div>
                    """
                )
        else:
            st.error(err_msg or "Lexical analysis halted with an error.")

    if tokens is None:
        if not is_failed:
            render_empty_stage(
                "🔤",
                "No Token Output Available",
                "Click Run Compiler Pipeline, Compile Only, or Start Step-by-Step to inspect emitted tokens.",
            )
        return

    all_records = build_token_records(tokens)
    total_count = len(all_records)
    non_eof_count = sum(1 for r in all_records if r["type"] != "EOF")

    if f"{key_prefix}_search" not in st.session_state:
        st.session_state[f"{key_prefix}_search"] = ""
    if f"{key_prefix}_cats" not in st.session_state:
        st.session_state[f"{key_prefix}_cats"] = list(TOKEN_CATEGORIES)

    f_col1, f_col2, f_col3 = st.columns([3.2, 5.2, 1.6])
    with f_col1:
        search_q = st.text_input(
            "Search Tokens",
            key=f"{key_prefix}_search",
            placeholder="Search type, lexeme, line...",
        )
    with f_col2:
        selected_cats = st.multiselect(
            "Filter Token Categories",
            options=TOKEN_CATEGORIES,
            key=f"{key_prefix}_cats",
        )
    with f_col3:
        render_html("<div style='height: 1.65rem;'></div>")
        st.button(
            "🧹 Clear Filters",
            key=f"{key_prefix}_clear",
            type="secondary",
            width="stretch",
            on_click=_clear_token_filters_cb,
            args=(key_prefix,),
            help="Reset token search query and re-select all token categories.",
        )

    filtered_records = filter_token_records(all_records, search_q, selected_cats)
    filtered_count = len(filtered_records)

    st.caption(
        f"Showing **{filtered_count}** of **{total_count}** total token(s) "
        f"({non_eof_count} lexical token(s) + {total_count - non_eof_count} EOF)"
    )

    if total_count == 0 or non_eof_count == 0:
        render_empty_stage(
            "🔤",
            "Empty Token Stream",
            "No lexical tokens were emitted (source code is empty or contains only comments/whitespace).",
        )
        return

    if not filtered_records:
        render_empty_stage(
            "🔍",
            "No Matching Tokens",
            "No tokens match your active search query or category filter. Click <b>Clear Filters</b> to restore all tokens.",
        )
        return

    table_rows = [
        {
            "#": r["index"],
            "Token Type": r["type"],
            "Category": r["category"],
            "Lexeme": r["lexeme"] if r["lexeme"] != "" else "<EOF>",
            "Line": r["line"],
            "Column": r["column"],
        }
        for r in filtered_records
    ]
    st.dataframe(table_rows, width="stretch", height=table_height)

    # Token Detail Panel + Source Location Highlighter
    st.markdown("**Inspect Selected Token:**")
    sel_options = list(range(len(filtered_records)))
    sel_pos = st.selectbox(
        "Select Token for Inspection",
        options=sel_options,
        key=f"{key_prefix}_sel",
        format_func=lambda idx: (
            f"#{filtered_records[idx]['index']} [{filtered_records[idx]['type']}] "
            f"{repr(filtered_records[idx]['lexeme'] or '<EOF>')} "
            f"(Line {filtered_records[idx]['line']}, Col {filtered_records[idx]['column']})"
        ),
        label_visibility="collapsed",
    )
    tok = filtered_records[sel_pos]
    lex_display = html.escape(tok["lexeme"]) if tok["lexeme"] != "" else "&lt;EOF&gt;"
    render_html(
        f"""
        <div class="rf-sub-detail-card">
            <div class="rf-detail-kv-grid">
                <div class="rf-detail-kv"><div class="rf-detail-k">Stream Index</div><div class="rf-detail-v">#{tok['index']}</div></div>
                <div class="rf-detail-kv"><div class="rf-detail-k">Token Type</div><div class="rf-detail-v">{html.escape(tok['type'])}</div></div>
                <div class="rf-detail-kv"><div class="rf-detail-k">Category</div><div class="rf-detail-v">{html.escape(tok['category'])}</div></div>
                <div class="rf-detail-kv"><div class="rf-detail-k">Lexeme</div><div class="rf-detail-v">{lex_display}</div></div>
                <div class="rf-detail-kv"><div class="rf-detail-k">Source Location</div><div class="rf-detail-v">Line {tok['line']}, Col {tok['column']}</div></div>
            </div>
        </div>
        """
    )
    span_len = max(1, len(tok["lexeme"])) if tok["type"] != "EOF" else 1
    snippet = format_source_location_snippet(source_text, tok["line"], tok["column"], span_len=span_len)
    st.caption(f"Source Context at Line {tok['line']}, Column {tok['column']}:")
    st.code(snippet, language="text")


def _ast_expand_all_cb(key_prefix: str, branch_ids: List[str]) -> None:
    st.session_state[f"{key_prefix}_expanded"] = set(branch_ids)


def _ast_collapse_all_cb(key_prefix: str) -> None:
    st.session_state[f"{key_prefix}_expanded"] = {"root"}


def _ast_toggle_node_cb(key_prefix: str, node_id: str) -> None:
    cur = set(st.session_state.get(f"{key_prefix}_expanded", {"root"}))
    if node_id in cur:
        cur.discard(node_id)
    else:
        cur.add(node_id)
    st.session_state[f"{key_prefix}_expanded"] = cur


def _ast_jump_node_cb(key_prefix: str, target_id: str, ancestor_ids: List[str]) -> None:
    cur = set(st.session_state.get(f"{key_prefix}_expanded", {"root"}))
    cur.update(ancestor_ids)
    st.session_state[f"{key_prefix}_expanded"] = cur
    st.session_state[f"{key_prefix}_selected"] = target_id


def _render_interactive_ast_explorer(
    ast_root: Any,
    source_text: str,
    diagnostics: List[Any],
    is_failed: bool,
    err_msg: Optional[str],
    key_prefix: str,
) -> None:
    """Render expandable hierarchical AST explorer with parent/child inspection and fallback text tree."""
    syn_diags = [
        d for d in (diagnostics or []) if str(getattr(d, "code", "")).startswith("SYN")
    ]
    if is_failed or syn_diags:
        render_html('<div class="rf-io-header">Syntax Errors Detected</div>')
        if syn_diags:
            for d in syn_diags:
                line_s = f"Line {d.line}" if d.line is not None else "Line ?"
                col_s = f"Col {d.column}" if d.column is not None else "Col ?"
                sug_s = html.escape(str(d.suggestion)) if d.suggestion else ""
                render_html(
                    f"""
                    <div class="rf-diag-card">
                        <div class="rf-diag-header">
                            <span class="rf-diag-code">[{html.escape(str(d.code))}]</span>
                            <span class="rf-diag-loc">Syntax Error • {html.escape(line_s)}, {html.escape(col_s)}</span>
                        </div>
                        <div class="rf-diag-msg">{html.escape(str(d.message))}</div>
                        {"<div class='rf-diag-suggestion'>💡 <b>Suggestion:</b> " + sug_s + "</div>" if sug_s else ""}
                    </div>
                    """
                )
        else:
            st.error(err_msg or "Syntax parsing halted with an error.")

    if ast_root is None:
        if not is_failed:
            render_empty_stage(
                "🌳",
                "Abstract Syntax Tree Not Available",
                "Run or step through Stage 02 (Syntax Analysis) to inspect the hierarchical AST.",
            )
        else:
            render_empty_stage(
                "🌳",
                "AST Not Built Due to Syntax Errors",
                "Resolve the syntax diagnostics listed above and recompile to explore the AST.",
            )
        return

    entries, was_truncated = flatten_ast_tree(ast_root)
    if not entries:
        render_empty_stage("🌳", "Empty AST", "Parser returned an empty AST node.")
        return

    by_id = {e["node_id"]: e for e in entries}
    branch_ids = [e["node_id"] for e in entries if e["children_ids"]]
    ast_sig = id(ast_root)

    if st.session_state.get(f"{key_prefix}_sig") != ast_sig:
        st.session_state[f"{key_prefix}_sig"] = ast_sig
        st.session_state[f"{key_prefix}_expanded"] = {
            e["node_id"] for e in entries if e["depth"] <= 1 and e["children_ids"]
        }
        st.session_state[f"{key_prefix}_selected"] = entries[0]["node_id"]

    if st.session_state.get(f"{key_prefix}_selected") not in by_id:
        st.session_state[f"{key_prefix}_selected"] = entries[0]["node_id"]

    expanded_set = set(st.session_state.get(f"{key_prefix}_expanded", {"root"}))
    selected_id = st.session_state[f"{key_prefix}_selected"]
    cur_entry = by_id[selected_id]

    if was_truncated:
        st.warning("AST display was safely bounded (max depth/node limit reached) to keep the UI responsive.")

    # Hierarchy Toolbar: Expand All / Collapse All / Toggle Selected Branch
    tb_col1, tb_col2, tb_col3, tb_col4 = st.columns([1.8, 1.9, 2.3, 4.0])
    with tb_col1:
        st.button(
            "➕ Expand All",
            key=f"{key_prefix}_exp_all",
            type="secondary",
            width="stretch",
            on_click=_ast_expand_all_cb,
            args=(key_prefix, branch_ids),
        )
    with tb_col2:
        st.button(
            "➖ Collapse Root",
            key=f"{key_prefix}_col_all",
            type="secondary",
            width="stretch",
            on_click=_ast_collapse_all_cb,
            args=(key_prefix,),
        )
    with tb_col3:
        has_children = bool(cur_entry["children_ids"])
        toggle_lbl = (
            "▾ Collapse Branch" if selected_id in expanded_set else "▸ Expand Branch"
        ) if has_children else "• Leaf Node"
        st.button(
            toggle_lbl,
            key=f"{key_prefix}_tog_sel",
            type="secondary",
            disabled=(not has_children),
            width="stretch",
            on_click=_ast_toggle_node_cb,
            args=(key_prefix, selected_id),
        )
    with tb_col4:
        selected_id = st.selectbox(
            "Select AST Node",
            options=[e["node_id"] for e in entries],
            key=f"{key_prefix}_selected",
            format_func=lambda nid: (
                f"{'  ' * min(by_id[nid]['depth'], 8)}[{by_id[nid]['node_type']}] "
                f"{by_id[nid]['value']} (L{by_id[nid]['line'] or '?'}:C{by_id[nid]['column'] or '?'})"
            ),
            label_visibility="collapsed",
        )

    cur_entry = by_id[selected_id]

    def _is_visible(entry_item: Dict[str, Any]) -> bool:
        pid = entry_item["parent_id"]
        while pid is not None:
            if pid not in expanded_set:
                return False
            parent_obj = by_id.get(pid)
            pid = parent_obj["parent_id"] if parent_obj else None
        return True

    visible_entries = [e for e in entries if _is_visible(e)]
    st.caption(
        f"Displaying **{len(visible_entries)}** of **{len(entries)}** AST node(s) • "
        f"Selected: `{cur_entry['node_type']}` (Depth {cur_entry['depth']})"
    )

    tree_col, detail_col = st.columns([5.3, 4.7])
    with tree_col:
        render_html('<div class="rf-io-header">Hierarchical AST Tree</div>')
        tree_rows_html: List[str] = ['<div class="rf-ast-tree-box">']
        for e in visible_entries:
            indent_px = min(e["depth"], 10) * 16
            sel_cls = " is-selected" if e["node_id"] == selected_id else ""
            if e["children_ids"]:
                glyph = "▾" if e["node_id"] in expanded_set else "▸"
            else:
                glyph = "•"
            loc_lbl = f"L{e['line']}:C{e['column']}" if e["line"] is not None else "—"
            val_html = html.escape(e["value"]) if e["value"] else ""
            tree_rows_html.append(
                f'<div class="rf-ast-row{sel_cls}" style="padding-left: {indent_px + 6}px;">'
                f'<span class="rf-ast-toggle-icon">{glyph}</span>'
                f'<span class="rf-ast-role-pill">{html.escape(e["role"])}</span>'
                f'<span class="rf-ast-type-pill">{html.escape(e["node_type"])}</span>'
                f'<span class="rf-ast-val">{val_html}</span>'
                f'<span class="rf-ast-loc">{html.escape(loc_lbl)}</span>'
                f'</div>'
            )
        tree_rows_html.append("</div>")
        render_html("".join(tree_rows_html))

    with detail_col:
        render_html('<div class="rf-io-header">Selected AST Node Details</div>')
        parent_entry = by_id.get(cur_entry["parent_id"]) if cur_entry["parent_id"] else None
        parent_str = (
            f"{parent_entry['node_type']} ({parent_entry['value']})"
            if parent_entry
            else "Root Node (None)"
        )
        loc_str = (
            f"Line {cur_entry['line']}, Col {cur_entry['column']}"
            if cur_entry["line"] is not None
            else "Unavailable"
        )
        children_cnt = len(cur_entry["children_summary"])
        render_html(
            f"""
            <div class="rf-sub-detail-card">
                <div class="rf-detail-kv-grid">
                    <div class="rf-detail-kv"><div class="rf-detail-k">Node Type</div><div class="rf-detail-v">{html.escape(cur_entry['node_type'])}</div></div>
                    <div class="rf-detail-kv"><div class="rf-detail-k">Value / Summary</div><div class="rf-detail-v">{html.escape(cur_entry['value'] or '—')}</div></div>
                    <div class="rf-detail-kv"><div class="rf-detail-k">Edge Role</div><div class="rf-detail-v">{html.escape(cur_entry['role'])}</div></div>
                    <div class="rf-detail-kv"><div class="rf-detail-k">Source Location</div><div class="rf-detail-v">{html.escape(loc_str)}</div></div>
                    <div class="rf-detail-kv"><div class="rf-detail-k">Parent Node</div><div class="rf-detail-v">{html.escape(parent_str)}</div></div>
                    <div class="rf-detail-kv"><div class="rf-detail-k">Direct Children</div><div class="rf-detail-v">{children_cnt}</div></div>
                </div>
            </div>
            """
        )

        # Parent / Child Interactive Drill-Down Navigation
        def _ancestors_for(nid: str) -> List[str]:
            anc: List[str] = []
            cur_p = by_id[nid]["parent_id"]
            while cur_p is not None and cur_p in by_id:
                anc.append(cur_p)
                cur_p = by_id[cur_p]["parent_id"]
            return anc

        if parent_entry is not None:
            st.button(
                f"↑ Parent: {parent_entry['node_type']}",
                key=f"{key_prefix}_up_{selected_id}",
                type="secondary",
                on_click=_ast_jump_node_cb,
                args=(key_prefix, parent_entry["node_id"], _ancestors_for(parent_entry["node_id"])),
            )

        if cur_entry["children_summary"]:
            st.caption("Direct Children (click to inspect):")
            anc_for_child = _ancestors_for(selected_id) + [selected_id]
            child_cols = st.columns(min(2, len(cur_entry["children_summary"])))
            for c_i, child_meta in enumerate(cur_entry["children_summary"][:8]):
                with child_cols[c_i % len(child_cols)]:
                    st.button(
                        f"↳ {child_meta['role']}: {child_meta['node_type']}",
                        key=f"{key_prefix}_ch_{selected_id}_{c_i}",
                        type="secondary",
                        width="stretch",
                        on_click=_ast_jump_node_cb,
                        args=(key_prefix, child_meta["node_id"], anc_for_child),
                    )

        snippet = format_source_location_snippet(source_text, cur_entry["line"], cur_entry["column"], span_len=1)
        st.caption(f"Source Context ({loc_str}):")
        st.code(snippet, language="text")

    with st.expander("📜 Textual AST Representation (Fallback Pretty Tree)", expanded=False):
        st.code(ast_root.pretty(), language="text")
    with st.expander("🧬 Complete Abstract Syntax Tree (JSON Serialization)", expanded=False):
        st.json(ast_root.to_dict())


# Dedicated IDE Stage Detail Inspector Panel
def _render_stage_inspector(spec: Dict[str, Any]) -> None:
    s_id = spec["id"]
    c_idx = spec["compiler_idx"]
    _, pill_cls, pill_text, status_summary = _get_stage_status_meta(
        spec, pipeline_results, active_source_text
    )
    diag_list = pipeline_results.get("diagnostics", []) if pipeline_results else []
    opt_warnings = pipeline_results.get("optimization_warnings", []) if pipeline_results else []
    stage_has_failure = failed_stage_idx is not None and c_idx == failed_stage_idx
    diag_suffix = ""
    if stage_has_failure:
        cnt = len(diag_list) if diag_list else 1
        diag_suffix = f" • {cnt} Diagnostic(s)"

    render_html(
        f"""
        <div class="rf-inspector-card">
            <div class="rf-inspector-top">
                <div>
                    <div class="rf-inspector-title-row">
                        <span class="rf-stage-chip">{html.escape(spec['badge'])} • {cur_pos + 1} OF 9</span>
                        <h3 class="rf-inspector-title">{spec['icon']} {html.escape(spec['name'])}</h3>
                        <span class="rf-arch-node-pill {pill_cls}"><span class="rf-pill-dot"></span>{html.escape(pill_text)}{html.escape(diag_suffix)}</span>
                    </div>
                    <p class="rf-inspector-purpose">{html.escape(spec['purpose'])}</p>
                </div>
                <div style="font-family: var(--font-mono); font-size: 0.74rem; color: var(--text-secondary);">
                    Status: <b style="color: var(--text-primary);">{html.escape(status_summary)}</b>
                </div>
            </div>
            <div class="rf-algo-box">
                <div class="rf-algo-label">Algorithm &amp; Processing Mechanism</div>
                <div>{html.escape(spec['algorithm'])}</div>
            </div>
        </div>
        """
    )

    nav_prev_col, nav_mid_col, nav_next_col = st.columns([2.0, 6.0, 2.0])
    with nav_prev_col:
        st.button(
            "← Previous Stage",
            key="rf_inspector_prev_btn",
            type="secondary",
            disabled=(cur_pos == 0),
            width="stretch",
            on_click=_navigate_stage_callback,
            args=(-1,),
            help="Navigate to the previous pipeline stage.",
        )
    with nav_mid_col:
        prev_lbl = PIPELINE_STAGES[cur_pos - 1]["name"] if cur_pos > 0 else "Start"
        next_lbl = PIPELINE_STAGES[cur_pos + 1]["name"] if cur_pos < len(PIPELINE_STAGES) - 1 else "End"
        st.caption(f"Stage {cur_pos + 1} of 9  •  Previous: {prev_lbl}  •  Next: {next_lbl}")
    with nav_next_col:
        st.button(
            "Next Stage →",
            key="rf_inspector_next_btn",
            type="secondary",
            disabled=(cur_pos >= len(PIPELINE_STAGES) - 1),
            width="stretch",
            on_click=_navigate_stage_callback,
            args=(1,),
            help="Navigate to the next pipeline stage.",
        )

    io_in_col, io_out_col = st.columns(2)

    if s_id == "source":
        with io_in_col:
            render_html('<div class="rf-io-header">Stage Input • Editor &amp; Environment Config</div>')
            st.markdown(f"- **Active Program:** `{active_file_label}`\n- **Source Size:** `{source_lines_count}` lines, `{len(active_source_text)}` chars\n- **External Types Declared:** `{len(input_types)}`\n- **Runtime Values Supplied:** `{len(runtime_inputs)}`")
            if input_types:
                st.code("\n".join(f"{k}: {v}" for k, v in input_types.items()), language="text")
        with io_out_col:
            render_html('<div class="rf-io-header">Stage Output • Source Text Passed to Lexer</div>')
            if active_source_text.strip():
                st.code(active_source_text, language="text")
            else:
                render_empty_stage("📄", "Empty Source Buffer", "Type or select an example RuleFlow program in the editor above.")

    elif s_id == "lexer":
        render_html('<div class="rf-io-header">Stage Input • Raw Source Stream</div>')
        with st.expander(f"📄 View Source Input ({source_lines_count} lines, {len(active_source_text)} chars)", expanded=False):
            st.code(active_source_text if active_source_text.strip() else "// Empty source", language="text")
        render_html('<div class="rf-io-header" style="margin-top: 0.45rem;">Stage Output • Interactive Token Inspector</div>')
        _render_interactive_token_inspector(
            tokens=pipeline_results.get("tokens") if pipeline_results else None,
            source_text=active_source_text,
            diagnostics=diag_list,
            is_failed=stage_has_failure,
            err_msg=error_message,
            key_prefix="insp_tok",
            table_height=220,
        )

    elif s_id == "parser":
        render_html('<div class="rf-io-header">Stage Input • Token Stream From Lexer</div>')
        if pipeline_results and pipeline_results.get("tokens") is not None:
            toks = pipeline_results["tokens"]
            with st.expander(f"🔤 Received {len(toks)} Token(s) from Lexical Analysis", expanded=False):
                st.code("\n".join(repr(t) for t in toks[:40]) + ("\n..." if len(toks) > 40 else ""), language="text")
        else:
            render_empty_stage("🌳", "Token Input Unavailable", "Stage 01 (Lexical Analysis) must complete before parsing tokens into an AST.")

        render_html('<div class="rf-io-header" style="margin-top: 0.45rem;">Stage Output • Interactive AST Explorer</div>')
        if pipeline_results is not None and failed_stage_idx is not None and failed_stage_idx < 1:
            render_skipped(1)
        elif pipeline_results is None or (failed_stage_idx is None and last_completed_idx < 1):
            render_empty_stage("🌳", "AST Not Built Yet", "Run or step through Stage 02 (Syntax Analysis) to explore the AST.")
        else:
            _render_interactive_ast_explorer(
                ast_root=pipeline_results.get("ast") if pipeline_results else None,
                source_text=active_source_text,
                diagnostics=diag_list,
                is_failed=stage_has_failure,
                err_msg=error_message,
                key_prefix="insp_ast",
            )

    elif s_id == "semantic":
        with io_in_col:
            render_html('<div class="rf-io-header">Stage Input • AST &amp; Input Type Declarations</div>')
            if pipeline_results and pipeline_results.get("ast") is not None:
                st.caption(f"Received AST with {ast_nodes_count} nodes and {len(input_types)} declared external type(s).")
                st.code(pipeline_results["ast"].pretty(), language="text")
            else:
                render_empty_stage("🛡️", "AST Input Unavailable", "Stage 02 (Syntax Analysis) must succeed before semantic type checking runs.")
        with io_out_col:
            render_html('<div class="rf-io-header">Stage Output • Scoped Symbol Tables</div>')
            if pipeline_results is None or (failed_stage_idx is None and last_completed_idx < 2):
                render_empty_stage("🛡️", "Symbol Tables Not Generated", "Run or step through Stage 03 (Semantic Analysis) to inspect scopes and types.")
            elif failed_stage_idx is not None and failed_stage_idx < 2:
                render_skipped(2)
            elif stage_has_failure:
                st.error(f"Semantic Analysis failed: {error_message}")
            else:
                sym_tables = pipeline_results.get("symbol_tables", {})
                if sym_tables:
                    scope_keys = list(sym_tables.keys())
                    chosen_scope = st.selectbox("Inspect Scope", options=scope_keys, key="rf_inspector_scope") if len(scope_keys) > 1 else scope_keys[0]
                    tbl_rows = list(sym_tables[chosen_scope].values())
                    if tbl_rows:
                        st.dataframe(tbl_rows, width="stretch", height=220)
                    else:
                        st.info(f"Scope `{chosen_scope}` has no symbol entries.")
                else:
                    render_empty_stage("🛡️", "Empty Symbol Table", "No symbols recorded for this program.")

    elif s_id == "ir":
        with io_in_col:
            render_html('<div class="rf-io-header">Stage Input • Verified AST &amp; Scopes</div>')
            if pipeline_results and pipeline_results.get("ast") is not None and (failed_stage_idx is None or failed_stage_idx > 2) and last_completed_idx >= 2:
                st.caption(f"Verified `{ast_nodes_count}` AST nodes across `{len(pipeline_results.get('symbol_tables', {}))}` scope(s).")
                st.code(pipeline_results["ast"].pretty(), language="text")
            else:
                render_empty_stage("⚙️", "Verified AST Unavailable", "Stages 01–03 must succeed before Three-Address Code generation.")
        with io_out_col:
            render_html('<div class="rf-io-header">Stage Output • Raw Three-Address Code (TAC)</div>')
            if pipeline_results is None or (failed_stage_idx is None and last_completed_idx < 3):
                render_empty_stage("⚙️", "IR Not Generated Yet", "Run or step through Stage 04 to view linear Three-Address Code.")
            elif failed_stage_idx is not None and failed_stage_idx < 3:
                render_skipped(3)
            elif stage_has_failure:
                st.error(f"IR Generation failed: {error_message}")
            elif pipeline_results.get("ir_instructions") is not None:
                ir_insts = pipeline_results["ir_instructions"]
                st.caption(f"Emitted {len(ir_insts)} linear TAC instructions.")
                st.code("\n".join(str(i) for i in ir_insts) if ir_insts else "// No TAC instructions emitted", language="text")

    elif s_id == "optimizer":
        with io_in_col:
            render_html('<div class="rf-io-header">Stage Input • Original Unoptimized TAC</div>')
            if pipeline_results and pipeline_results.get("ir_instructions") is not None and (failed_stage_idx is None or failed_stage_idx > 3) and last_completed_idx >= 3:
                raw_ir = pipeline_results["ir_instructions"]
                st.caption(f"{len(raw_ir)} original TAC instruction(s).")
                st.code("\n".join(str(i) for i in raw_ir) if raw_ir else "// Empty IR stream", language="text")
            else:
                render_empty_stage("⚡", "Original TAC Unavailable", "Stage 04 (IR Generation) must complete first.")
        with io_out_col:
            render_html('<div class="rf-io-header">Stage Output • Optimized TAC &amp; Pass Log</div>')
            if pipeline_results is None or (failed_stage_idx is None and last_completed_idx < 4):
                render_empty_stage("⚡", "Optimized IR Not Available", "Run or step through Stage 05 (Code Optimization) to compare instructions.")
            elif failed_stage_idx is not None and failed_stage_idx < 4:
                render_skipped(4)
            elif stage_has_failure:
                st.error(f"Optimization failed: {error_message}")
            elif pipeline_results.get("optimized_ir") is not None:
                opt_ir = pipeline_results["optimized_ir"]
                log_items = pipeline_results.get("optimization_log", [])
                st.caption(f"{len(opt_ir)} optimized instruction(s) • {len(log_items)} rewrite transformation(s).")
                st.code("\n".join(str(i) for i in opt_ir) if opt_ir else "// Empty optimized IR stream", language="text")
                if log_items:
                    with st.expander(f"Applied Optimization Passes ({len(log_items)})"):
                        st.code("\n".join(log_items), language="text")

    elif s_id == "codegen":
        with io_in_col:
            render_html('<div class="rf-io-header">Stage Input • Optimized TAC Stream</div>')
            if pipeline_results and pipeline_results.get("optimized_ir") is not None and (failed_stage_idx is None or failed_stage_idx > 4) and last_completed_idx >= 4:
                opt_ir = pipeline_results["optimized_ir"]
                st.caption(f"Received {len(opt_ir)} optimized TAC instruction(s).")
                st.code("\n".join(str(i) for i in opt_ir) if opt_ir else "// Empty optimized IR", language="text")
            else:
                render_empty_stage("📦", "Optimized IR Unavailable", "Stage 05 (Code Optimization) must complete before Code Generation.")
        with io_out_col:
            render_html('<div class="rf-io-header">Stage Output • Executable Target Code &amp; Python</div>')
            if pipeline_results is None or (failed_stage_idx is None and last_completed_idx < 5):
                render_empty_stage("📦", "Target Code Not Generated", "Run compilation or step through Stage 06 to emit target instructions.")
            elif failed_stage_idx is not None and failed_stage_idx < 5:
                render_skipped(5)
            elif stage_has_failure:
                st.error(f"Code Generation failed: {error_message}")
            elif pipeline_results.get("target_code") is not None:
                tgt = pipeline_results["target_code"]
                st.caption(f"Emitted {len(tgt)} executable VM instruction(s).")
                st.code("\n".join(str(i) for i in tgt) if tgt else "// Empty target stream (no executable rules)", language="text")
                py_code = pipeline_results.get("python_code")
                py_err = pipeline_results.get("python_codegen_error")
                if py_code is not None:
                    with st.expander(f"🐍 Generated Python Source ({len(py_code.splitlines())} lines)", expanded=True):
                        st.code(py_code, language="python")
                elif py_err:
                    st.error(f"Python Code Generation failed: {py_err}")

    elif s_id == "execution":
        with io_in_col:
            render_html('<div class="rf-io-header">Stage Input • Target Code &amp; Runtime Inputs</div>')
            if pipeline_results and pipeline_results.get("target_code") is not None and (failed_stage_idx is None or failed_stage_idx > 5) and last_completed_idx >= 5:
                tgt = pipeline_results["target_code"]
                st.caption(f"{len(tgt)} executable instruction(s) • {len(runtime_inputs)} injected variable(s).")
                st.code("\n".join(str(i) for i in tgt) if tgt else "// No executable target instructions", language="text")
                if runtime_inputs:
                    st.code("\n".join(f"{k} = {repr(v)}" for k, v in runtime_inputs.items()), language="text")
            else:
                render_empty_stage("🚀", "Target Code Unavailable", "Stage 06 (Code Generation) must succeed before VM execution.")
        with io_out_col:
            render_html('<div class="rf-io-header">Stage Output • VM Trace &amp; Step Metrics</div>')
            if pipeline_results is None or (failed_stage_idx is None and last_completed_idx < 6 and pipeline_results.get("execution_result") is None):
                render_empty_stage("🚀", "VM Not Executed Yet", "Click Run Compiler Pipeline or step into Stage 07 to run target code on the VM.")
            elif failed_stage_idx is not None and failed_stage_idx < 6:
                render_skipped(6)
            elif pipeline_results.get("execution_result") is not None:
                ex = pipeline_results["execution_result"]
                if ex.status in ("success", "ready"):
                    st.caption(f"VM Status: `{ex.status.upper()}` • Steps Executed: `{ex.steps}`")
                    trace_lines = ex.trace or ["[No instruction steps logged]"]
                    st.code("\n".join(str(line) for line in trace_lines), language="text")
                else:
                    st.error(f"Runtime Execution failed: {ex.error or ex.message}")
            elif stage_has_failure:
                st.error(f"Runtime Execution failed: {error_message}")

    elif s_id == "output":
        with io_in_col:
            render_html('<div class="rf-io-header">Stage Input • VM Execution Snapshot</div>')
            if pipeline_results and pipeline_results.get("execution_result") is not None:
                ex = pipeline_results["execution_result"]
                st.caption(f"VM status `{ex.status.upper()}` after `{ex.steps}` step(s).")
                if ex.environment:
                    st.json({k: str(v) for k, v in ex.environment.items()})
                else:
                    st.info("Runtime environment is empty.")
            elif failed_stage_idx is not None:
                render_empty_stage("📊", "Execution Blocked Upstream", f"Output cannot be produced because Stage 0{failed_stage_idx + 1} ({STAGE_NAMES[failed_stage_idx]}) failed.")
            else:
                render_empty_stage("📊", "Awaiting VM Completion", "Final Output becomes available once Stage 07 (Rule Execution) completes.")
        with io_out_col:
            render_html('<div class="rf-io-header">Stage Output • Evaluated Final Output Variables</div>')
            if pipeline_results is None or (failed_stage_idx is None and pipeline_results.get("execution_result") is None):
                render_empty_stage("📊", "Final Output Unavailable", "Run full execution or complete Step-by-Step through Stage 07 to inspect final results.")
            elif failed_stage_idx is not None:
                render_empty_stage("⛔", "Final Output Blocked", f"Blocked due to failure in Stage 0{failed_stage_idx + 1} ({STAGE_NAMES[failed_stage_idx]}).")
            else:
                ex = pipeline_results["execution_result"]
                if ex.status == "success" and ex.outputs:
                    out_rows = [
                        {"Variable": k, "Value": str(v), "Type": type(v).__name__}
                        for k, v in ex.outputs.items()
                    ]
                    st.dataframe(out_rows, width="stretch", height=min(240, max(120, len(out_rows) * 38 + 42)))
                elif ex.status == "ready":
                    st.info("Program verified cleanly (READY), with zero executable rules.")
                elif ex.status == "success":
                    st.info("Execution succeeded with zero user-visible output variables.")
                else:
                    st.error(f"Execution failed: {ex.error or ex.message}")

    # Stage-Specific Diagnostics inside Inspector
    if stage_has_failure:
        render_html('<div class="rf-io-header" style="margin-top: 0.65rem;">Stage Diagnostics &amp; Suggestions</div>')
        if diag_list:
            for d_idx, diag in enumerate(diag_list, start=1):
                line_s = f"Line {diag.line}" if diag.line is not None else "Line ?"
                col_s = f"Col {diag.column}" if diag.column is not None else "Col ?"
                cat_s = diag.category.value if diag.category else "Compiler Diagnostic"
                sug_s = html.escape(str(diag.suggestion)) if diag.suggestion else ""
                render_html(
                    f"""
                    <div class="rf-diag-card">
                        <div class="rf-diag-header">
                            <span class="rf-diag-code">[{html.escape(str(diag.code))}]</span>
                            <span class="rf-diag-loc">{html.escape(str(cat_s))} • {html.escape(line_s)}, {html.escape(col_s)} • {html.escape(str(diag.severity.value))}</span>
                        </div>
                        <div class="rf-diag-msg">{html.escape(str(diag.message))}</div>
                        {"<div class='rf-diag-suggestion'>💡 <b>Suggestion:</b> " + sug_s + "</div>" if sug_s else ""}
                    </div>
                    """
                )
        else:
            st.error(error_message or f"Stage {spec['name']} encountered an error.")
    elif s_id == "optimizer" and opt_warnings:
        render_html('<div class="rf-io-header" style="margin-top: 0.65rem;">Optimizer Warnings</div>')
        for w in opt_warnings:
            st.warning(f"[{w.code}] Line {w.line or '?'} — {w.message}")


_render_stage_inspector(cur_spec)

# -------------------------------------------------------------
# Phase 9: Diagnostics Navigator & Dedicated Execution Console
# -------------------------------------------------------------
def _navigate_to_diagnostic_target(
    target_filename: str,
    target_line: Optional[int],
    target_col: Optional[int],
    stage_id: str,
) -> None:
    """Jump editor focus/highlight to a diagnostic location, switching `.rf` files safely."""
    st.session_state["rf_selected_stage"] = stage_id if stage_id in PIPELINE_STAGE_BY_ID else "source"
    cur_pid = st.session_state.get("rf_active_project_id")
    cur_pfile = st.session_state.get("rf_active_project_file")
    cur_dirty = bool(
        cur_pid
        and cur_pfile
        and st.session_state.get("rf_source_code", "") != st.session_state.get("rf_saved_file_content", "")
    )
    if cur_pid and target_filename and cur_pfile and target_filename != cur_pfile:
        mgr = _get_workspace_manager()
        try:
            proj_manifest = mgr.load_project(cur_pid, mark_opened=False)
            if target_filename in proj_manifest.source_files:
                if cur_dirty:
                    st.session_state["rf_pending_nav"] = {
                        "action": "switch_file",
                        "target": target_filename,
                        "label": target_filename,
                        "target_line": target_line,
                        "target_col": target_col,
                    }
                    st.session_state["rf_ide_notice"] = (
                        "warning",
                        f"Diagnostic is inside '{target_filename}'. Save or discard unsaved changes in Project Workspace to switch safely.",
                    )
                    return
                _switch_workspace_file(mgr, cur_pid, target_filename)
        except WorkspaceError:
            pass

    st.session_state["rf_editor_target_line"] = target_line
    st.session_state["rf_editor_target_col"] = target_col
    st.session_state["rf_editor_jump_nonce"] = st.session_state.get("rf_editor_jump_nonce", 0) + 1


pipeline_results = st.session_state.get("pipeline_results")
diagnostics = pipeline_results.get("diagnostics", []) if pipeline_results else []
diag_targets = extract_diagnostic_targets(pipeline_results, active_filename=active_file_label)
failed_stage = pipeline_results.get("failed_stage") if pipeline_results else None
error_message = pipeline_results.get("error_message") if pipeline_results else None

diag_col, console_col = st.columns([1.0, 1.0])

with diag_col:
    if failed_stage is not None or diag_targets:
        total_errors = sum(1 for t in diag_targets if t.severity == "ERROR")
        total_warnings = sum(1 for t in diag_targets if t.severity == "WARNING")
        if total_errors == 0 and failed_stage is not None:
            total_errors = 1

        st.markdown(
            f"**⚠️ Compiler & Runtime Diagnostics:** `{total_errors} Error(s)` • `{total_warnings} Warning(s)`"
        )

        for t in diag_targets:
            safe_msg = html.escape(t.message)
            safe_sug = html.escape(t.suggestion) if t.suggestion else ""
            sev_badge = html.escape(t.severity)
            diag_card_html = f"""
            <div class="rf-diag-card">
                <div class="rf-diag-header">
                    <span class="rf-diag-code">[{html.escape(t.code)}]</span>
                    <span class="rf-diag-loc">{html.escape(t.category)} • {sev_badge} • {html.escape(t.location_label)}</span>
                </div>
                <div class="rf-diag-msg">{safe_msg}</div>
                {"<div class='rf-diag-suggestion'>💡 <b>Suggested Correction:</b> " + safe_sug + "</div>" if safe_sug else ""}
            </div>
            """
            render_html(diag_card_html)

            nav_c1, nav_c2 = st.columns([2.2, 3.8])
            with nav_c1:
                nav_lbl = (
                    f"📍 Go to Line {t.line}"
                    if t.has_location
                    else f"📍 Inspect {t.stage_label}"
                )
                if st.button(
                    nav_lbl,
                    key=f"rf_diag_nav_{t.index}",
                    type="secondary",
                    width="stretch",
                    help=f"Highlight {t.location_label} and focus {t.stage_label}.",
                ):
                    _navigate_to_diagnostic_target(t.filename, t.line, t.column, t.stage_id)
                    st.rerun()
            with nav_c2:
                st.caption(f"Stage: `{t.stage_label}` • `{t.location_label}`")

            # Construct temporary Diagnostic-like view or locate matching raw Diagnostic for caret preview
            raw_diags_all = (pipeline_results.get("diagnostics") or []) + (pipeline_results.get("optimization_warnings") or [])
            if 0 <= t.index < len(raw_diags_all):
                caret_text = DiagnosticFormatter.format(raw_diags_all[t.index], source_code=active_source_text)
                with st.expander(f"🔍 Source Context & Caret ([{t.code}] #{t.index + 1})", expanded=(t.index == 0)):
                    st.code(caret_text, language="text")

    elif pipeline_results is not None and failed_stage is None and not step_in_progress_flag:
        render_html(
            """
            <div class="rf-diag-clean-state">
                <span style="font-size: 1.25rem;">🛡️</span>
                <div>
                    <span style="font-weight: 700; color: var(--color-success); font-size: 0.86rem;">Clean Compilation — Zero Diagnostics</span>
                    <span style="color: var(--text-secondary); font-size: 0.77rem; margin-left: 0.5rem;">0 Errors • 0 Warnings • Verified tokens, AST, scopes, and types.</span>
                </div>
            </div>
            """
        )
    else:
        render_html(
            """
            <div class="rf-console-card">
                <div class="rf-console-header">
                    <span class="rf-console-title">⚠️ Problems &amp; Diagnostics Navigator</span>
                    <span class="rf-console-chip">IDLE</span>
                </div>
                <div style="font-size: 0.78rem; color: var(--text-secondary);">Compile or run the active <code>.rf</code> program to inspect lexical, syntax, semantic, or runtime diagnostics with line navigation.</div>
            </div>
            """
        )

with console_col:
    console_state = build_execution_console_state(
        pipeline_results,
        console_cleared=bool(st.session_state.get("rf_console_cleared", False)),
    )
    chip_cls_map = {
        "ready": "",
        "compiling": "status-compiling",
        "compile_success": "status-compile-success",
        "compile_failed": "status-compile-failed",
        "exec_success": "status-exec-success",
        "runtime_error": "status-runtime-error",
    }
    status_chip_cls = chip_cls_map.get(console_state.status_key, "")
    comp_time_str = (
        f"{console_state.compile_duration_ms:.1f} ms"
        if console_state.compile_duration_ms is not None
        else "—"
    )
    exec_time_str = (
        f"{console_state.execution_duration_ms:.1f} ms"
        if console_state.execution_duration_ms is not None
        else "—"
    )
    render_html(
        f"""
        <div class="rf-console-card">
            <div class="rf-console-header">
                <span class="rf-console-title">💻 IDE Execution Console</span>
                <span class="rf-console-chip {status_chip_cls}">{html.escape(console_state.status_label)}</span>
            </div>
            <div class="rf-console-metrics">
                <span>Compile: <b>{"PASS" if console_state.compile_ok else ("FAIL" if console_state.compile_ok is False else "READY")}</b> ({comp_time_str})</span>
                <span>•</span>
                <span>VM Exec: <b>{"PASS" if console_state.exec_ok else ("ERR" if console_state.exec_ok is False else "NOT RUN")}</b> ({exec_time_str})</span>
                <span>•</span>
                <span>Steps: <b>{console_state.steps}</b></span>
            </div>
            <div style="font-size: 0.76rem; color: var(--text-secondary); margin-top: 0.45rem;">{html.escape(console_state.summary_note)}</div>
        </div>
        """
    )

    con_b1, con_b2 = st.columns([2.0, 4.0])
    with con_b1:
        if st.button(
            "🧹 Clear Console Output",
            key="rf_console_clear_btn",
            type="secondary",
            disabled=(pipeline_results is None or console_state.status_key == "ready"),
            width="stretch",
        ):
            st.session_state["rf_console_cleared"] = True
            st.rerun()
    with con_b2:
        if st.session_state.get("rf_console_cleared", False) and pipeline_results is not None:
            if st.button("↩️ Restore Last Output", key="rf_console_restore_btn", type="secondary", width="stretch"):
                st.session_state["rf_console_cleared"] = False
                st.rerun()

    if console_state.stdout_lines:
        st.caption("📤 Standard Output (Evaluated Rule Variables)")
        render_html(
            '<div class="rf-console-stream">'
            + "<br>".join(html.escape(line) for line in console_state.stdout_lines)
            + "</div>"
        )
    if console_state.error_lines:
        st.caption("🛑 Error Stream")
        render_html(
            '<div class="rf-console-stream is-error">'
            + "<br>".join(html.escape(line) for line in console_state.error_lines)
            + "</div>"
        )
    if console_state.trace_lines:
        with st.expander(f"📜 VM Execution Trace ({len(console_state.trace_lines)} instruction(s))", expanded=False):
            st.code("\n".join(console_state.trace_lines), language="text")

# -------------------------------------------------------------
# Compiler Pipeline Stage Output Tabs
# -------------------------------------------------------------
def get_tab_title(stage_idx: int, icon: str, short_name: str) -> str:
    if pipeline_results is None:
        status_suffix = "○"
    elif failed_stage_idx is not None:
        if stage_idx < failed_stage_idx:
            status_suffix = "✓"
        elif stage_idx == failed_stage_idx:
            status_suffix = "✕"
        else:
            status_suffix = "—"
    elif stage_idx <= last_completed_idx:
        status_suffix = "✓"
    elif compile_only_flag and stage_idx == 6:
        status_suffix = "○"
    elif step_in_progress_flag:
        status_suffix = "◷" if stage_idx == last_completed_idx + 1 else "○"
    else:
        status_suffix = "○"
    return f"{icon} 0{stage_idx + 1}. {short_name}  {status_suffix}"


tab_labels = [
    get_tab_title(0, "🔤", "Lexer"),
    get_tab_title(1, "🌳", "Parser"),
    get_tab_title(2, "🛡️", "Semantics"),
    get_tab_title(3, "⚙️", "IR Gen"),
    get_tab_title(4, "⚡", "Optimizer"),
    get_tab_title(5, "📦", "Codegen"),
    get_tab_title(6, "🚀", "Execution"),
    "🐍 Python Conversion",
    "📦 Export Studio",
    "🧪 Testing Lab",
    "⏱️ Benchmark Studio",
    "🗂️ Project Workspace",
    "🔬 Static Analysis",
]

tabs = st.tabs(tab_labels)


# Tab 1: Lexical Analysis
with tabs[0]:
    if pipeline_results is None:
        render_stage_header(0, badge_text="READY")
        render_empty_stage(
            "🔤",
            "Token Stream Not Generated Yet",
            "Click <b>⚡ Run Compiler Pipeline</b> or <b>🛠️ Compile Only</b> above to scan source text into RuleFlow lexical tokens, line positions, and raw lexemes.",
        )
    elif failed_stage is not None and failed_stage == 0:
        render_stage_header(0, badge_text="FAILED", is_error=True)
        _render_interactive_token_inspector(
            tokens=pipeline_results.get("tokens"),
            source_text=active_source_text,
            diagnostics=diagnostics,
            is_failed=True,
            err_msg=error_message,
            key_prefix="tab_tok",
            table_height=output_df_height,
        )
    elif pipeline_results.get("tokens") is not None:
        tokens = pipeline_results["tokens"]
        render_stage_header(0, badge_text=f"{len(tokens)} TOKENS")

        unique_types = len(set(t.type for t in tokens))
        c1, c2, c3 = st.columns(3)
        with c1:
            st.metric("Total Tokens Emitted", len(tokens))
        with c2:
            st.metric("Distinct Token Types", unique_types)
        with c3:
            st.metric("Source Lines Tokenized", source_lines_count)

        _render_interactive_token_inspector(
            tokens=tokens,
            source_text=active_source_text,
            diagnostics=diagnostics,
            is_failed=False,
            err_msg=None,
            key_prefix="tab_tok",
            table_height=output_df_height,
        )

        with st.expander("View Raw Token Stream Representation"):
            st.code("\n".join(repr(t) for t in tokens), language="text")

# Tab 2: Syntax Analysis (Parser & AST)
with tabs[1]:
    if pipeline_results is None:
        render_stage_header(1, badge_text="READY")
        render_empty_stage(
            "🌳",
            "Abstract Syntax Tree Not Built Yet",
            "Run compilation above to parse declarations, rules, loops, and expressions into a hierarchical AST.",
        )
    elif failed_stage is not None and failed_stage < 1:
        render_skipped(1)
    elif failed_stage is not None and failed_stage == 1:
        render_stage_header(1, badge_text="FAILED", is_error=True)
        _render_interactive_ast_explorer(
            ast_root=pipeline_results.get("ast"),
            source_text=active_source_text,
            diagnostics=diagnostics,
            is_failed=True,
            err_msg=error_message,
            key_prefix="tab_ast",
        )
    elif pipeline_results.get("ast") is not None:
        ast = pipeline_results["ast"]
        render_stage_header(1, badge_text="AST GENERATED")

        stmts = getattr(ast, "statements", [])
        rules_count = sum(1 for s in stmts if s.__class__.__name__ == "RuleDeclarationNode")
        funcs_count = sum(1 for s in stmts if s.__class__.__name__ == "FunctionDeclarationNode")

        c1, c2, c3, c4 = st.columns(4)
        with c1:
            st.metric("Root AST Node", type(ast).__name__)
        with c2:
            st.metric("Total AST Nodes", ast_nodes_count)
        with c3:
            st.metric("Rules Parsed", rules_count)
        with c4:
            st.metric("User Functions Parsed", funcs_count)

        _render_interactive_ast_explorer(
            ast_root=ast,
            source_text=active_source_text,
            diagnostics=diagnostics,
            is_failed=False,
            err_msg=None,
            key_prefix="tab_ast",
        )
    else:
        render_stage_header(1, badge_text="PENDING")
        render_empty_stage(
            "🌳",
            "Stage Not Reached Yet in Step-by-Step Mode",
            "Click Step Next Stage above to parse tokens into an Abstract Syntax Tree.",
        )

# Tab 3: Semantic Analysis & Type Checking
with tabs[2]:
    if pipeline_results is None:
        render_stage_header(2, badge_text="READY")
        render_empty_stage(
            "🛡️",
            "Symbol Tables & Type Checks Awaiting Compilation",
            "Compile the program above to inspect rule/function scopes, inferred variable types, and semantic validation.",
        )
    elif failed_stage is not None and failed_stage < 2:
        render_skipped(2)
    elif failed_stage is not None and failed_stage == 2:
        render_stage_header(2, badge_text="FAILED", is_error=True)
        st.error(f"Semantic validation error encountered:\n\n{error_message}")
    elif last_completed_idx < 2:
        render_stage_header(2, badge_text="PENDING")
        render_empty_stage(
            "🛡️",
            "Stage Not Reached Yet in Step-by-Step Mode",
            "Click Step Next Stage above to run Semantic Analysis once Lexer and Parser succeed.",
        )
    else:
        symbol_tables = pipeline_results.get("symbol_tables", {})
        render_stage_header(2, badge_text="TYPES VALIDATED")

        total_symbols = sum(len(tbl) for tbl in symbol_tables.values())
        c1, c2, c3 = st.columns(3)
        with c1:
            st.metric("Isolated Scopes", len(symbol_tables))
        with c2:
            st.metric("Total Symbols Recorded", total_symbols)
        with c3:
            st.metric("Type Safety Status", "VERIFIED")

        if symbol_tables:
            scope_names = list(symbol_tables.keys())
            if len(scope_names) > 1:
                selected_scope = st.selectbox(
                    "Inspect Symbol Table Scope:",
                    options=scope_names,
                    key="scope_selector_ui",
                    help="Each rule and function maintains an isolated symbol table.",
                )
            else:
                selected_scope = scope_names[0]

            active_table = symbol_tables[selected_scope]
            st.markdown(f"**Symbol Table Definitions (`{selected_scope}`):**")

            if active_table:
                st.dataframe(list(active_table.values()), width="stretch", height=output_df_height)
            else:
                st.info(f"No symbols defined in scope '{selected_scope}'.")

            with st.expander("View Raw Symbol Tables Hierarchy (JSON)"):
                st.json(symbol_tables)
        else:
            st.info("No symbol tables produced.")

# Tab 4: Intermediate Code Generation (Three-Address Code)
with tabs[3]:
    if pipeline_results is None:
        render_stage_header(3, badge_text="READY")
        render_empty_stage(
            "⚙️",
            "Intermediate Three-Address Code (TAC) Not Generated",
            "Run compilation above to lower the verified AST into linear Three-Address Code instructions.",
        )
    elif failed_stage is not None and failed_stage < 3:
        render_skipped(3)
    elif failed_stage is not None and failed_stage == 3:
        render_stage_header(3, badge_text="FAILED", is_error=True)
        st.error(f"IR Generation error encountered:\n\n{error_message}")
    elif pipeline_results.get("ir_instructions") is not None:
        ir_instructions = pipeline_results["ir_instructions"]
        render_stage_header(3, badge_text=f"{len(ir_instructions)} TAC INSTRUCTIONS")

        c1, c2 = st.columns(2)
        with c1:
            st.metric("Linear Instructions Emitted", len(ir_instructions))
        with c2:
            temp_count = sum(1 for inst in ir_instructions if getattr(inst, "target", "") and str(inst.target).startswith("t"))
            st.metric("Compiler Temporaries Generated", temp_count)

        st.markdown("**Linear Three-Address Code (TAC):**")
        tac_code = "\n".join(str(inst) for inst in ir_instructions)
        st.code(tac_code, language="text")

        with st.expander("View Structured Instruction Table"):
            st.dataframe([inst.to_dict() for inst in ir_instructions], width="stretch", height=output_df_height)
    else:
        render_stage_header(3, badge_text="PENDING")
        render_empty_stage(
            "⚙️",
            "Stage Not Reached Yet in Step-by-Step Mode",
            "Click Step Next Stage above after Semantic Analysis completes.",
        )

# Tab 5: Code Optimization
with tabs[4]:
    if pipeline_results is None:
        render_stage_header(4, badge_text="READY")
        render_empty_stage(
            "⚡",
            "Optimization Pass Comparison Unavailable",
            "Compile the program above to compare raw vs. optimized TAC across constant propagation, folding, and dead-code elimination.",
        )
    elif failed_stage is not None and failed_stage < 4:
        render_skipped(4)
    elif failed_stage is not None and failed_stage == 4:
        render_stage_header(4, badge_text="FAILED", is_error=True)
        st.error(f"Optimization error encountered:\n\n{error_message}")
    elif pipeline_results.get("optimized_ir") is not None:
        ir_instructions = pipeline_results["ir_instructions"]
        optimized_ir = pipeline_results["optimized_ir"]
        opt_log = pipeline_results.get("optimization_log", [])

        raw_count = len(ir_instructions)
        opt_count = len(optimized_ir)
        diff = raw_count - opt_count
        pct = round((diff / raw_count * 100), 1) if raw_count > 0 else 0.0

        render_stage_header(4, badge_text=f"{opt_count} OPTIMIZED INSTRUCTIONS")

        c1, c2, c3, c4 = st.columns(4)
        with c1:
            st.metric("Raw TAC Instructions", raw_count)
        with c2:
            st.metric("Optimized Instructions", opt_count)
        with c3:
            st.metric("Instructions Eliminated", diff)
        with c4:
            ratio_label = f"-{pct}%" if diff > 0 else "0% (Dynamic)"
            st.metric("Code Reduction Ratio", ratio_label)

        if diff > 0:
            st.success(f"⚡ **Active Optimization:** Eliminated **{diff}** instruction(s) (**{pct}%** reduction) via constant propagation, constant folding, and dead temporary removal.")
        else:
            st.info("ℹ️ **Dynamic Program:** Instructions depend on runtime inputs or control flow. Select **arithmetic_folding.rf** from the sidebar to demonstrate constant folding and dead-code elimination.")

        col_raw, col_opt = st.columns(2)
        with col_raw:
            st.markdown(f"**Original Three-Address Code ({raw_count}):**")
            st.code("\n".join(str(inst) for inst in ir_instructions), language="text")
        with col_opt:
            st.markdown(f"**Optimized Three-Address Code ({opt_count}):**")
            st.code("\n".join(str(inst) for inst in optimized_ir), language="text")

        st.markdown("**Applied Optimization Passes & Transformations:**")
        if opt_log:
            prop_passes = [e for e in opt_log if "Propagated" in e]
            fold_passes = [e for e in opt_log if "Constant folded" in e]
            dce_passes = [e for e in opt_log if "Removed" in e]

            col_p1, col_p2, col_p3 = st.columns(3)
            with col_p1:
                st.markdown(f"**🔄 Constant Propagation ({len(prop_passes)})**")
                for item in prop_passes:
                    st.caption(f"• `{item}`")
            with col_p2:
                st.markdown(f"**🧮 Constant Folding ({len(fold_passes)})**")
                for item in fold_passes:
                    st.caption(f"• `{item}`")
            with col_p3:
                st.markdown(f"**🧹 Dead Code Elimination ({len(dce_passes)})**")
                for item in dce_passes:
                    st.caption(f"• `{item}`")
        else:
            st.caption("No constant expressions or dead temporaries detected in this program.")

        with st.expander("View Optimized Instruction Breakdown Table"):
            st.dataframe([inst.to_dict() for inst in optimized_ir], width="stretch", height=output_df_height)
    else:
        render_stage_header(4, badge_text="PENDING")
        render_empty_stage(
            "⚡",
            "Stage Not Reached Yet in Step-by-Step Mode",
            "Click Step Next Stage above after IR Generation completes.",
        )

# Tab 6: Target Code Generation
with tabs[5]:
    if pipeline_results is None:
        render_stage_header(5, badge_text="READY")
        render_empty_stage(
            "📦",
            "Target Executable TAC Not Emitted",
            "Compile the program above to view the finalized executable target code stream ready for the RuleFlow VM.",
        )
    elif failed_stage is not None and failed_stage < 5:
        render_skipped(5)
    elif failed_stage is not None and failed_stage == 5:
        render_stage_header(5, badge_text="FAILED", is_error=True)
        st.error(f"Target Code Generation error:\n\n{error_message}")
    elif pipeline_results.get("target_code") is not None:
        target_code = pipeline_results["target_code"]
        py_code = pipeline_results.get("python_code")
        py_err = pipeline_results.get("python_codegen_error")
        render_stage_header(5, badge_text=f"{len(target_code)} TARGET INSTRUCTIONS")

        tac_subtab, py_subtab = st.tabs(["⚙️ Executable Target TAC", "🐍 Generated Python Code"])
        with tac_subtab:
            st.caption("Final executable TAC instruction stream dispatched to the virtual machine.")
            st.code("\n".join(str(inst) for inst in target_code), language="text")

            with st.expander("View Disassembled Target Instruction Details"):
                st.dataframe([inst.to_dict() for inst in target_code], width="stretch", height=output_df_height)

        with py_subtab:
            if py_code is not None:
                st.caption(
                    f"Readable Python code ({len(py_code.splitlines())} line(s)) generated directly from the verified RuleFlow AST."
                )
                st.code(py_code, language="python")
            elif py_err:
                st.error(f"Python Code Generation Error:\n\n{py_err}")
            else:
                render_empty_stage(
                    "🐍",
                    "Python Output Unavailable",
                    "Python code generation requires Lexical, Syntax, and Semantic Analysis to pass without errors.",
                )
    else:
        render_stage_header(5, badge_text="PENDING")
        render_empty_stage(
            "📦",
            "Stage Not Reached Yet in Step-by-Step Mode",
            "Click Step Next Stage above after Code Optimization completes.",
        )

# Tab 7: Execution Engine / Runtime VM
with tabs[6]:
    if pipeline_results is None:
        render_stage_header(6, badge_text="READY")
        render_empty_stage(
            "🚀",
            "Virtual Machine Execution Not Started",
            "Click <b>⚡ Run Compiler Pipeline</b> above to run Stages 01–07 and inspect computed output variables plus step-by-step VM execution traces.",
        )
    elif failed_stage is not None and failed_stage < 6:
        render_skipped(6)
    elif failed_stage is not None and failed_stage == 6:
        render_stage_header(6, badge_text="RUNTIME FAILED", is_error=True)
        st.error(f"Runtime execution error:\n\n{error_message}")
    elif pipeline_results.get("execution_result") is None:
        render_stage_header(6, badge_text="PENDING EXECUTION")
        if step_in_progress_flag:
            render_empty_stage(
                "◷",
                "Stage Not Reached Yet in Step-by-Step Mode",
                "Proceed through earlier stages via Step Next Stage to dispatch compiled target instructions on the RuleFlow VM.",
            )
        else:
            render_empty_stage(
                "◷",
                "Compiled Successfully — Virtual Machine Not Executed",
                "Stages 01–06 passed via <b>Compile Only</b>. Click <b>⚡ Run Compiler Pipeline</b> to dispatch target code on the RuleFlow TAC VM with your sidebar runtime inputs.",
            )
    else:
        execution_result = pipeline_results["execution_result"]
        render_stage_header(6, badge_text=f"STATUS: {execution_result.status.upper()}")

        if execution_result.status == "success":
            c1, c2, c3 = st.columns(3)
            with c1:
                st.metric("Execution Result", "SUCCESS")
            with c2:
                st.metric("Total VM Steps", execution_result.steps)
            with c3:
                st.metric("Visible Variables", len(execution_result.outputs))

            st.markdown("#### 📊 Final Output Variables")
            if execution_result.outputs:
                out_df = [
                    {"Variable": k, "Value": str(v), "Type": type(v).__name__}
                    for k, v in execution_result.outputs.items()
                ]
                st.dataframe(out_df, width="stretch", height=min(output_df_height, max(140, len(out_df) * 38 + 42)))
            else:
                st.info("Program completed with zero user-visible output variables.")

            st.markdown("#### 💻 Virtual Machine Terminal Console")
            trace_items = execution_result.trace or []

            trace_lines_html = []
            for item in trace_items:
                parts = str(item).split("|")
                if len(parts) >= 3:
                    step_p = html.escape(parts[0].strip())
                    pc_p = html.escape(parts[1].strip())
                    inst_p = html.escape("|".join(parts[2:]).strip())
                    line_html = f'<div class="rf-trace-step"><span class="rf-trace-step-label">{step_p}</span> | <span class="rf-trace-pc">{pc_p}</span> | <span class="rf-trace-inst">{inst_p}</span></div>'
                else:
                    line_html = f'<div class="rf-trace-step">{html.escape(str(item))}</div>'
                trace_lines_html.append(line_html)

            term_body_cls = "rf-terminal-body is-expanded" if expand_output else "rf-terminal-body"
            terminal_html = f"""
            <div class="rf-terminal">
                <div class="rf-terminal-topbar">
                    <div class="rf-terminal-dots">
                        <span class="rf-dot rf-dot-red"></span>
                        <span class="rf-dot rf-dot-yellow"></span>
                        <span class="rf-dot rf-dot-green"></span>
                    </div>
                    <div class="rf-terminal-title">RuleFlow VM Instruction Disassembler &amp; Trace Console</div>
                    <div style="font-size: 0.7rem; color: var(--text-secondary);">STEPS: {execution_result.steps}</div>
                </div>
                <div class="{term_body_cls}">
                    {"".join(trace_lines_html) if trace_lines_html else "<div>[Virtual machine initialized. No instruction steps logged.]</div>"}
                </div>
            </div>
            """
            render_html(terminal_html)

            with st.expander("🌐 Complete Runtime Environment Memory Snapshot"):
                st.json({k: str(v) for k, v in execution_result.environment.items()})

        elif execution_result.status == "ready":
            st.info("Program parsed and verified successfully, but contains no executable rule instructions.")
            c1, c2 = st.columns(2)
            with c1:
                st.metric("Execution Status", "READY")
            with c2:
                st.metric("VM Steps Dispatched", 0)
        else:
            err_text = execution_result.error or execution_result.message or "Execution failed."
            st.error(f"❌ Execution Error: {err_text}")
            if execution_result.trace:
                with st.expander("📜 Step Trace Up to Runtime Failure"):
                    st.dataframe(execution_result.trace, width="stretch", height=output_df_height)


# Tab 8: Python Conversion Studio
def _on_py_copy_click() -> None:
    """Mark copy action confirmation in session state without mutating generated Python source."""
    st.session_state["rf_py_copy_confirmed"] = True


def _on_py_download_click(filename: str) -> None:
    """Record UTF-8 Python file download preparation in session state."""
    st.session_state["rf_py_download_prepared"] = filename


with tabs[7]:
    target_py_filename = _build_python_filename(active_file_label)
    py_conv_res = st.session_state.get("rf_py_conv_result")
    # Guard strictly against stale source or mismatched external input declarations
    if py_conv_res is not None and (
        py_conv_res.get("source_code") != active_source_text
        or py_conv_res.get("input_types") != input_types
    ):
        py_conv_res = None

    conv_status_text = "READY"
    conv_status_pill = "rf-pill-pending"
    conv_bar_cls = ""
    if py_conv_res is not None:
        if py_conv_res.get("status") == "passed" and py_conv_res.get("python_code") is not None:
            conv_status_text = "✓ CONVERTED"
            conv_status_pill = "rf-pill-passed"
            conv_bar_cls = "is-passed"
        else:
            conv_status_text = "✕ FAILED"
            conv_status_pill = "rf-pill-failed"
            conv_bar_cls = "is-failed"

    render_html(
        f"""
        <div class="rf-stage-header">
            <div class="rf-stage-title-wrap">
                <span class="rf-stage-chip">STAGE 06 EXTENSION</span>
                <div>
                    <h3 class="rf-stage-heading">🐍 Python Conversion Studio</h3>
                    <p class="rf-stage-desc">Generates clean, standalone Python source code directly from the validated RuleFlow AST—distinct from TAC VM target generation.</p>
                </div>
            </div>
            <div>
                <span class="rf-arch-node-pill {conv_status_pill}">{conv_status_text}</span>
            </div>
        </div>
        <div class="rf-py-status-bar {conv_bar_cls}">
            <div class="rf-py-meta-row">
                <span>Source File: <strong>{html.escape(active_file_label)}</strong></span>
                <span>Target Output: <strong>{html.escape(target_py_filename)}</strong></span>
                <span>Encoding: <strong>UTF-8</strong></span>
                <span>Declared Inputs: <strong>{len(input_types)}</strong></span>
            </div>
            <div class="rf-py-meta-row">
                <span>Pipeline Scope: <strong>Lexer → Parser → Semantics → PythonCodeGenerator</strong></span>
            </div>
        </div>
        """
    )

    py_code_output: Optional[str] = (
        py_conv_res.get("python_code")
        if py_conv_res is not None and py_conv_res.get("status") == "passed"
        else None
    )
    has_valid_py = py_code_output is not None

    ctrl_c1, ctrl_c2, ctrl_c3, ctrl_c4 = st.columns([2.1, 1.6, 1.9, 4.4])
    with ctrl_c1:
        convert_py_btn = st.button(
            "🐍 Convert to Python",
            key="rf_py_convert_btn",
            type="primary",
            width="stretch",
            help="Validate RuleFlow source through Lexical, Syntax, and Semantic checks and generate Python code.",
        )
    with ctrl_c2:
        copy_py_btn = st.button(
            "📋 Copy Code",
            key="rf_py_copy_btn",
            type="secondary",
            disabled=(not has_valid_py),
            width="stretch",
            on_click=_on_py_copy_click,
            help="Confirm and open the exact UTF-8 copy buffer for the generated Python code.",
        )
    with ctrl_c3:
        download_py_bytes = (py_code_output or "").encode("utf-8")
        st.download_button(
            label="⬇️ Download Python File",
            data=download_py_bytes,
            file_name=target_py_filename,
            mime="text/x-python",
            key="rf_py_download_btn",
            type="secondary",
            disabled=(not has_valid_py),
            width="stretch",
            on_click=_on_py_download_click,
            args=(target_py_filename,),
            help=f"Download generated Python source as {target_py_filename} (UTF-8).",
        )
    with ctrl_c4:
        py_view_mode = st.radio(
            "Python View Mode",
            options=["🐍 Python Output Only", "🔀 Side-by-Side Comparison"],
            index=0,
            horizontal=True,
            key="rf_py_view_mode",
            label_visibility="collapsed",
        )

    if convert_py_btn:
        with st.spinner("Validating RuleFlow DSL and generating Python source..."):
            new_py_res = _run_python_conversion_workflow(
                active_source_text, input_types, active_file_label
            )
        st.session_state["rf_py_conv_result"] = new_py_res
        st.session_state["rf_py_copy_confirmed"] = False
        st.session_state["rf_py_download_prepared"] = None
        st.rerun()

    py_viewer_height = 460 if expand_output else 320

    if py_conv_res is None:
        if py_view_mode == "🔀 Side-by-Side Comparison":
            col_dsl, col_py = st.columns(2)
            with col_dsl:
                st.caption(f"📄 Original RuleFlow DSL • `{active_file_label}`")
                render_html(
                    highlight_ruleflow_html(
                        active_source_text,
                        max_height=py_viewer_height,
                        min_height=py_viewer_height,
                        theme=active_theme,
                    )
                )
            with col_py:
                st.caption(f"🐍 Generated Python • `{target_py_filename}`")
                render_empty_stage(
                    "🐍",
                    "Ready to Convert RuleFlow to Python",
                    "Click <b>🐍 Convert to Python</b> above to validate the current RuleFlow source and view generated Python side-by-side.",
                )
        else:
            render_empty_stage(
                "🐍",
                "Ready to Convert RuleFlow to Python",
                "Click <b>🐍 Convert to Python</b> above to run Lexical, Syntax, and Semantic verification and generate standalone Python code.",
            )

    elif py_conv_res.get("status") != "passed" or py_code_output is None:
        fail_stage_label = py_conv_res.get("failed_stage_name") or "Compilation"
        py_err_msg = py_conv_res.get("error_message") or "Conversion blocked by compiler diagnostics."
        py_diags = py_conv_res.get("diagnostics") or []
        st.error(
            f"❌ Python conversion could not be completed because **{fail_stage_label}** failed. "
            "Fix the diagnostics below and click **🐍 Convert to Python** again."
        )

        def _render_py_failure_diagnostics() -> None:
            if py_diags:
                for d_item in py_diags:
                    line_s = f"Line {d_item.line}" if d_item.line is not None else "Line ?"
                    col_s = f"Col {d_item.column}" if d_item.column is not None else "Col ?"
                    cat_s = d_item.category.value if d_item.category else "Compiler Diagnostic"
                    sug_s = html.escape(str(d_item.suggestion)) if d_item.suggestion else ""
                    render_html(
                        f"""
                        <div class="rf-diag-card">
                            <div class="rf-diag-header">
                                <span class="rf-diag-code">[{html.escape(str(d_item.code))}]</span>
                                <span class="rf-diag-loc">{html.escape(str(cat_s))} • {html.escape(line_s)}, {html.escape(col_s)} • {html.escape(str(d_item.severity.value))}</span>
                            </div>
                            <div class="rf-diag-msg">{html.escape(str(d_item.message))}</div>
                            {"<div class='rf-diag-suggestion'>💡 <b>Suggestion:</b> " + sug_s + "</div>" if sug_s else ""}
                        </div>
                        """
                    )
                    ctx = DiagnosticFormatter.format(d_item, active_source_text)
                    st.code(ctx, language="text")
            else:
                st.code(py_err_msg, language="text")

        if py_view_mode == "🔀 Side-by-Side Comparison":
            col_dsl, col_py = st.columns(2)
            with col_dsl:
                st.caption(f"📄 Original RuleFlow DSL • `{active_file_label}`")
                render_html(
                    highlight_ruleflow_html(
                        active_source_text,
                        max_height=py_viewer_height,
                        min_height=py_viewer_height,
                        theme=active_theme,
                    )
                )
            with col_py:
                st.caption(f"🐍 Conversion Blocked • Diagnostics")
                _render_py_failure_diagnostics()
        else:
            _render_py_failure_diagnostics()

    else:
        py_lines = len(py_code_output.splitlines())
        py_bytes_len = len(py_code_output.encode("utf-8"))
        st.success(
            f"✅ Python conversion succeeded for `{active_file_label}` → `{target_py_filename}` "
            f"({py_lines} line(s), {py_bytes_len} UTF-8 bytes)."
        )

        if st.session_state.get("rf_py_copy_confirmed"):
            st.info(
                f"📋 **Copy Ready:** Exact Python output for `{target_py_filename}` ({py_lines} lines) — "
                "click the copy icon in the top-right corner of the Python viewer or copy directly from the raw UTF-8 box below."
            )
            st.text_area(
                "Copyable Python Buffer",
                value=py_code_output,
                height=140,
                key="rf_py_copy_buffer_view",
            )

        prepared_fname = st.session_state.get("rf_py_download_prepared")
        if prepared_fname:
            st.info(f"⬇️ Download prepared for `{prepared_fname}` ({py_bytes_len} UTF-8 bytes).")

        if py_view_mode == "🔀 Side-by-Side Comparison":
            col_dsl, col_py = st.columns(2)
            with col_dsl:
                st.caption(f"📄 Original RuleFlow DSL • `{active_file_label}`")
                render_html(
                    highlight_ruleflow_html(
                        active_source_text,
                        max_height=py_viewer_height,
                        min_height=py_viewer_height,
                        theme=active_theme,
                    )
                )
            with col_py:
                st.caption(f"🐍 Generated Python • `{target_py_filename}` ({py_lines} lines)")
                st.code(
                    py_code_output,
                    language="python",
                    line_numbers=True,
                    height=py_viewer_height,
                )
        else:
            st.caption(
                f"🐍 Generated Python Source (`{target_py_filename}` • {py_lines} line(s) • {py_bytes_len} bytes UTF-8)"
            )
            st.code(
                py_code_output,
                language="python",
                line_numbers=True,
                height=py_viewer_height,
            )


# Tab 9: Export Studio
def _on_export_download_click(artifact_label: str) -> None:
    """Record prepared UTF-8 export download feedback without modifying state."""
    st.session_state["rf_export_last_dl"] = artifact_label


with tabs[8]:
    export_bundle = collect_export_artifacts(
        source_text=active_source_text,
        source_label=active_file_label,
        input_types=input_types,
        pipeline_results=pipeline_results,
        py_conv_result=st.session_state.get("rf_py_conv_result"),
        test_suite_result=st.session_state.get("rf_test_suite_result"),
        benchmark_result=st.session_state.get("rf_benchmark_result"),
        static_analysis_result=st.session_state.get("rf_static_analysis_result"),
    )

    available_slots = [
        bool(export_bundle["source_text"] is not None),
        export_bundle["python_code"] is not None,
        export_bundle["original_tac_text"] is not None,
        export_bundle["optimized_tac_text"] is not None,
        export_bundle["diagnostics_text"] is not None,
        export_bundle["execution_text"] is not None,
        True,  # compilation summary report reflects current state cleanly
    ]
    ready_artifact_count = sum(1 for ok in available_slots if ok)

    render_html(
        f"""
        <div class="rf-stage-header">
            <div class="rf-stage-title-wrap">
                <span class="rf-stage-chip">EXPORT STUDIO</span>
                <div>
                    <h3 class="rf-stage-heading">📦 Export Studio &amp; Project Archive</h3>
                    <p class="rf-stage-desc">Download verified RuleFlow source, generated Python, TAC intermediate code, diagnostics, execution trace, or a complete project ZIP.</p>
                </div>
            </div>
            <div>
                <span class="rf-arch-node-pill rf-pill-passed">{ready_artifact_count} / 7 ARTIFACTS READY</span>
            </div>
        </div>
        <div class="rf-py-status-bar">
            <div class="rf-py-meta-row">
                <span>Active Program: <strong>{html.escape(active_file_label)}</strong></span>
                <span>Sanitized Base: <strong>{html.escape(export_bundle["stem"])}</strong></span>
                <span>Encoding: <strong>UTF-8</strong></span>
            </div>
            <div class="rf-py-meta-row">
                <span>Archive Entries: <strong>{len(export_bundle["zip_paths"])} file(s)</strong></span>
            </div>
        </div>
        """
    )

    last_dl_note = st.session_state.get("rf_export_last_dl")
    if last_dl_note:
        st.success(f"✅ Prepared download: `{last_dl_note}` (UTF-8).")

    # Primary Complete Project ZIP Card
    render_html(
        f"""
        <div class="rf-export-card">
            <div class="rf-export-card-top">
                <span class="rf-export-card-title">🗜️ Complete Project ZIP Archive</span>
                <span class="rf-export-file-chip">{html.escape(export_bundle["zip_filename"])}</span>
            </div>
            <div class="rf-export-card-desc">
                In-memory structured ZIP bundle containing only genuinely available artifacts under <code>RuleFlow_Export/</code> plus <code>README.txt</code>.
            </div>
        </div>
        """
    )
    zip_c1, zip_c2 = st.columns([3.0, 7.0])
    with zip_c1:
        st.download_button(
            label="🗜️ Download Complete Project (.zip)",
            data=export_bundle["zip_bytes"],
            file_name=export_bundle["zip_filename"],
            mime="application/zip",
            key="rf_export_zip_btn",
            type="primary",
            width="stretch",
            on_click=_on_export_download_click,
            args=(export_bundle["zip_filename"],),
            help=f"Download {export_bundle['zip_filename']} with verified non-stale compiler outputs.",
        )
    with zip_c2:
        with st.expander(f"📁 Inspect ZIP Contents ({len(export_bundle['zip_paths'])} included)", expanded=False):
            st.markdown("**Included Archive Paths:**")
            st.code("\n".join(export_bundle["zip_paths"]), language="text")
            if export_bundle["omitted_notes"]:
                st.markdown("**Excluded (Not Executed / Failed Upstream):**")
                st.code("\n".join(export_bundle["omitted_notes"]), language="text")

    # Individual Export Cards Grid (2 Columns)
    exp_col1, exp_col2 = st.columns(2)

    with exp_col1:
        # A. RuleFlow Source (.rf)
        rf_bytes = export_bundle["source_text"].encode("utf-8")
        render_html(
            f"""
            <div class="rf-export-card">
                <div class="rf-export-card-top">
                    <span class="rf-export-card-title">📄 RuleFlow Source</span>
                    <span class="rf-export-file-chip">{html.escape(export_bundle["rf_filename"])}</span>
                </div>
                <div class="rf-export-card-desc">Original editor RuleFlow DSL source preserved verbatim ({len(rf_bytes)} UTF-8 bytes).</div>
            </div>
            """
        )
        st.download_button(
            label="⬇️ Download Source (.rf)",
            data=rf_bytes,
            file_name=export_bundle["rf_filename"],
            mime="text/plain",
            key="rf_export_rf_btn",
            type="secondary",
            width="stretch",
            on_click=_on_export_download_click,
            args=(export_bundle["rf_filename"],),
        )

        # C. Intermediate Representation (Original TAC & Optimized TAC)
        has_raw_tac = export_bundle["original_tac_text"] is not None
        has_opt_tac = export_bundle["optimized_tac_text"] is not None
        render_html(
            f"""
            <div class="rf-export-card" style="margin-top: 0.55rem;">
                <div class="rf-export-card-top">
                    <span class="rf-export-card-title">⚙️ Intermediate Representation (TAC)</span>
                    <span class="rf-export-file-chip">{"READY" if has_raw_tac else "NOT AVAILABLE"}</span>
                </div>
                <div class="rf-export-card-desc">Separate exports for raw AST-lowered TAC and constant-folded optimized TAC.</div>
            </div>
            """
        )
        tac_dl1, tac_dl2 = st.columns(2)
        with tac_dl1:
            st.download_button(
                label="⬇️ Original TAC (.txt)",
                data=(export_bundle["original_tac_text"] or "").encode("utf-8"),
                file_name=export_bundle["original_tac_filename"],
                mime="text/plain",
                key="rf_export_raw_tac_btn",
                type="secondary",
                disabled=(not has_raw_tac),
                width="stretch",
                on_click=_on_export_download_click,
                args=(export_bundle["original_tac_filename"],),
            )
        with tac_dl2:
            st.download_button(
                label="⬇️ Optimized TAC (.txt)",
                data=(export_bundle["optimized_tac_text"] or "").encode("utf-8"),
                file_name=export_bundle["optimized_tac_filename"],
                mime="text/plain",
                key="rf_export_opt_tac_btn",
                type="secondary",
                disabled=(not has_opt_tac),
                width="stretch",
                on_click=_on_export_download_click,
                args=(export_bundle["optimized_tac_filename"],),
            )

        # E. Execution Report
        has_exec_rep = export_bundle["execution_text"] is not None
        render_html(
            f"""
            <div class="rf-export-card" style="margin-top: 0.55rem;">
                <div class="rf-export-card-top">
                    <span class="rf-export-card-title">🚀 Execution Report</span>
                    <span class="rf-export-file-chip">{"READY" if has_exec_rep else "NOT EXECUTED"}</span>
                </div>
                <div class="rf-export-card-desc">Final VM output variables, execution status, runtime errors, and step-by-step trace.</div>
            </div>
            """
        )
        st.download_button(
            label="⬇️ Download Execution Report (.txt)",
            data=(export_bundle["execution_text"] or "").encode("utf-8"),
            file_name=export_bundle["execution_filename"],
            mime="text/plain",
            key="rf_export_exec_btn",
            type="secondary",
            disabled=(not has_exec_rep),
            width="stretch",
            on_click=_on_export_download_click,
            args=(export_bundle["execution_filename"],),
        )

    with exp_col2:
        # B. Generated Python (.py)
        has_exp_py = export_bundle["python_code"] is not None
        render_html(
            f"""
            <div class="rf-export-card">
                <div class="rf-export-card-top">
                    <span class="rf-export-card-title">🐍 Generated Python</span>
                    <span class="rf-export-file-chip">{html.escape(export_bundle["py_filename"]) if has_exp_py else "UNAVAILABLE"}</span>
                </div>
                <div class="rf-export-card-desc">Standalone converted Python code (available only when Lexical, Syntax, and Semantic checks pass).</div>
            </div>
            """
        )
        st.download_button(
            label="⬇️ Download Python (.py)",
            data=(export_bundle["python_code"] or "").encode("utf-8"),
            file_name=export_bundle["py_filename"],
            mime="text/x-python",
            key="rf_export_py_btn",
            type="secondary",
            disabled=(not has_exp_py),
            width="stretch",
            on_click=_on_export_download_click,
            args=(export_bundle["py_filename"],),
        )

        # D. Compilation Diagnostics
        has_diag_rep = export_bundle["diagnostics_text"] is not None
        render_html(
            f"""
            <div class="rf-export-card" style="margin-top: 0.55rem;">
                <div class="rf-export-card-top">
                    <span class="rf-export-card-title">🛡️ Compilation Diagnostics</span>
                    <span class="rf-export-file-chip">{"READY" if has_diag_rep else "NOT EXECUTED"}</span>
                </div>
                <div class="rf-export-card-desc">Lexical, syntax, semantic, optimization, codegen, and runtime diagnostics with codes &amp; locations.</div>
            </div>
            """
        )
        st.download_button(
            label="⬇️ Download Diagnostics (.txt)",
            data=(export_bundle["diagnostics_text"] or "").encode("utf-8"),
            file_name=export_bundle["diagnostics_filename"],
            mime="text/plain",
            key="rf_export_diag_btn",
            type="secondary",
            disabled=(not has_diag_rep),
            width="stretch",
            on_click=_on_export_download_click,
            args=(export_bundle["diagnostics_filename"],),
        )

        # F. Compilation Summary Report
        render_html(
            f"""
            <div class="rf-export-card" style="margin-top: 0.55rem;">
                <div class="rf-export-card-top">
                    <span class="rf-export-card-title">📊 Compilation Summary Report</span>
                    <span class="rf-export-file-chip">{html.escape(export_bundle["compilation_report_filename"])}</span>
                </div>
                <div class="rf-export-card-desc">Comprehensive compiler telemetry summary reporting genuine metrics or Not Executed states.</div>
            </div>
            """
        )
        st.download_button(
            label="⬇️ Download Compilation Report (.txt)",
            data=export_bundle["compilation_report_text"].encode("utf-8"),
            file_name=export_bundle["compilation_report_filename"],
            mime="text/plain",
            key="rf_export_comp_btn",
            type="secondary",
            width="stretch",
            on_click=_on_export_download_click,
            args=(export_bundle["compilation_report_filename"],),
        )

    with st.expander("📄 Preview Compilation Summary Report", expanded=False):
        st.code(export_bundle["compilation_report_text"], language="text")

    if _active_proj_id:
        st.markdown("---")
        try:
            _proj_zip_name, _proj_zip_bytes = export_project_zip(_get_workspace_manager(), _active_proj_id)
            render_html(
                f"""
                <div class="rf-export-card">
                    <div class="rf-export-card-top">
                        <span class="rf-export-card-title">🗂️ Active Workspace Project Bundle (.zip)</span>
                        <span class="rf-export-file-chip">{html.escape(_proj_zip_name)}</span>
                    </div>
                    <div class="rf-export-card-desc">Full persisted RuleFlow project archive including all <code>.rf</code> files, project manifest, saved input configurations, and Testing Lab cases.</div>
                </div>
                """
            )
            st.download_button(
                label="⬇️ Download Workspace Project Archive (.zip)",
                data=_proj_zip_bytes,
                file_name=_proj_zip_name,
                mime="application/zip",
                key="rf_export_ws_project_zip_btn",
                type="secondary",
                width="stretch",
                on_click=_on_export_download_click,
                args=(_proj_zip_name,),
            )
        except WorkspaceError as exc:
            st.warning(f"Active workspace project archive unavailable: {exc}")


# Tab 10: Testing Lab (Test Case Manager & Batch Testing Engine)
with tabs[9]:
    lab_fp = compute_source_fingerprint(active_source_text, input_types)
    raw_stored_cases = st.session_state.get("rf_test_cases", [])
    test_cases_objs: List[TestCase] = [TestCase.from_dict(item) for item in raw_stored_cases]

    incompatible_cases = [tc for tc in test_cases_objs if tc.source_fingerprint != lab_fp]
    enabled_compatible = [
        tc for tc in test_cases_objs if tc.enabled and tc.source_fingerprint == lab_fp
    ]

    render_html(
        f"""
        <div class="rf-stage-header">
            <div class="rf-stage-title-wrap">
                <span class="rf-stage-chip">TESTING LAB</span>
                <div>
                    <h3 class="rf-stage-heading">🧪 Compiler Testing Lab &amp; Batch Runner</h3>
                    <p class="rf-stage-desc">Define typed input/expected-output test cases bound to the current RuleFlow source and execute isolated VM verification suites.</p>
                </div>
            </div>
            <div>
                <span class="rf-arch-node-pill rf-pill-passed">{len(test_cases_objs)} CASE(S) SAVED</span>
            </div>
        </div>
        <div class="rf-py-status-bar">
            <div class="rf-py-meta-row">
                <span>Program: <strong>{html.escape(active_file_label)}</strong></span>
                <span>Source Fingerprint: <strong>{lab_fp[:12]}</strong></span>
                <span>Configured Input Types: <strong>{len(input_types)}</strong></span>
            </div>
            <div class="rf-py-meta-row">
                <span>Ready Enabled Cases: <strong>{len(enabled_compatible)}</strong></span>
            </div>
        </div>
        """
    )

    if incompatible_cases:
        st.warning(
            f"⚠️ **{len(incompatible_cases)} test case(s)** were saved against an earlier program source or external input-type configuration "
            "and will NOT be run silently. Re-sync them explicitly or update/delete them below."
        )
        if st.button(
            "🔄 Re-sync Incompatible Cases to Current Source",
            key="rf_test_resync_btn",
            type="secondary",
        ):
            updated_list = []
            for tc in test_cases_objs:
                tc.source_fingerprint = lab_fp
                updated_list.append(tc.to_dict())
            st.session_state["rf_test_cases"] = updated_list
            st.session_state["rf_test_suite_result"] = None
            st.rerun()

    # A. Test Case Editor & Manager
    with st.expander("📝 Test Case Editor (Add / Edit / Duplicate / Delete)", expanded=True):
        manage_options = ["+ Create New Test Case"] + [
            f"Edit: {tc.name} [{tc.id}]" for tc in test_cases_objs
        ]
        chosen_manage = st.selectbox(
            "Select Test Case Action",
            options=manage_options,
            key="rf_tc_manage_mode",
        )
        editing_case: Optional[TestCase] = None
        if chosen_manage != "+ Create New Test Case":
            target_id = chosen_manage.rsplit("[", 1)[-1].rstrip("]")
            for tc in test_cases_objs:
                if tc.id == target_id:
                    editing_case = tc
                    break

        default_tc_name = editing_case.name if editing_case else f"Test Case {len(test_cases_objs) + 1}"
        default_tc_desc = editing_case.description if editing_case else ""
        default_tc_enabled = editing_case.enabled if editing_case else True
        default_tc_inputs = (
            editing_case.raw_inputs_text
            if (editing_case and editing_case.raw_inputs_text)
            else "\n".join(
                f"{k} = {repr(v) if isinstance(v, str) else ('true' if v is True else ('false' if v is False else v))}"
                for k, v in (editing_case.inputs.items() if editing_case else runtime_inputs.items())
            )
        )
        default_tc_expected = (
            editing_case.raw_expected_text
            if (editing_case and editing_case.raw_expected_text)
            else "\n".join(
                f"{k} = {repr(v) if isinstance(v, str) else ('true' if v is True else ('false' if v is False else v))}"
                for k, v in (editing_case.expected_outputs.items() if editing_case else [])
            )
        )

        # Sync editor form fields when manage mode changes
        prev_manage_key = st.session_state.get("rf_tc_last_manage_sel")
        if prev_manage_key != chosen_manage:
            st.session_state["rf_tc_last_manage_sel"] = chosen_manage
            st.session_state["rf_tc_name"] = default_tc_name
            st.session_state["rf_tc_desc"] = default_tc_desc
            st.session_state["rf_tc_enabled"] = default_tc_enabled
            st.session_state["rf_tc_inputs"] = default_tc_inputs
            st.session_state["rf_tc_expected"] = default_tc_expected

        tc_r1_c1, tc_r1_c2 = st.columns([6.5, 3.5])
        with tc_r1_c1:
            tc_name_val = st.text_input("Test Case Name", key="rf_tc_name")
        with tc_r1_c2:
            st.markdown("<div style='height: 1.55rem;'></div>", unsafe_allow_html=True)
            tc_enabled_val = st.checkbox("Enabled for Batch Runs", value=default_tc_enabled, key="rf_tc_enabled")

        tc_desc_val = st.text_input(
            "Optional Description",
            key="rf_tc_desc",
            placeholder="Describe scenario or edge case being verified...",
        )

        tc_c1, tc_c2 = st.columns(2)
        with tc_c1:
            types_hint_str = ", ".join(f"{k}: {v}" for k, v in input_types.items()) or "No declared external inputs"
            st.caption(f"External Inputs (`{types_hint_str}`)")
            tc_inputs_val = st.text_area(
                "External Input Values",
                height=110,
                key="rf_tc_inputs",
                placeholder="marks = 85\ngpa = 3.8",
            )
        with tc_c2:
            st.caption("Expected Output Values (`variable = expected_value`, one per line)")
            tc_expected_val = st.text_area(
                "Expected Output Values",
                height=110,
                key="rf_tc_expected",
                placeholder='grade = "B"\nstatus = "Approved"',
            )

        act_c1, act_c2, act_c3, act_c4 = st.columns([2.2, 2.0, 2.0, 3.8])
        with act_c1:
            save_lbl = "💾 Update Test Case" if editing_case else "➕ Add Test Case"
            save_tc_btn = st.button(save_lbl, key="rf_tc_save_btn", type="primary", width="stretch")
        with act_c2:
            dup_tc_btn = st.button(
                "📄 Duplicate",
                key="rf_tc_dup_btn",
                type="secondary",
                disabled=(editing_case is None),
                width="stretch",
            )
        with act_c3:
            del_tc_btn = st.button(
                "🗑️ Delete",
                key="rf_tc_del_btn",
                type="secondary",
                disabled=(editing_case is None),
                width="stretch",
            )

        if save_tc_btn:
            clean_name = tc_name_val.strip()
            if not clean_name:
                st.error("Test case name cannot be empty.")
            else:
                parsed_in, in_errs = parse_key_value_assignments(
                    tc_inputs_val,
                    type_hints=input_types,
                    strict_types=bool(input_types),
                )
                _, strict_errs = validate_inputs_against_types(parsed_in, input_types)
                parsed_exp, exp_errs = parse_key_value_assignments(tc_expected_val, strict_types=False)
                all_form_errs = [*in_errs, *strict_errs, *exp_errs]
                if all_form_errs:
                    st.error("Input/Expected output validation failed:\n\n- " + "\n- ".join(all_form_errs))
                else:
                    new_case = TestCase(
                        id=editing_case.id if editing_case else uuid.uuid4().hex[:8],
                        name=clean_name,
                        inputs=parsed_in,
                        expected_outputs=parsed_exp,
                        description=tc_desc_val.strip(),
                        enabled=bool(tc_enabled_val),
                        source_fingerprint=lab_fp,
                        raw_inputs_text=tc_inputs_val,
                        raw_expected_text=tc_expected_val,
                    )
                    updated_dicts = [tc.to_dict() for tc in test_cases_objs]
                    if editing_case:
                        updated_dicts = [
                            new_case.to_dict() if item["id"] == editing_case.id else item
                            for item in updated_dicts
                        ]
                    else:
                        updated_dicts.append(new_case.to_dict())
                    st.session_state["rf_test_cases"] = updated_dicts
                    st.session_state["rf_test_suite_result"] = None
                    _sync_tests_to_active_project()
                    st.session_state["rf_test_last_notice"] = f"Saved test case '{clean_name}'."
                    st.rerun()

        if dup_tc_btn and editing_case is not None:
            copy_case = TestCase(
                id=uuid.uuid4().hex[:8],
                name=f"{editing_case.name} (Copy)",
                inputs=dict(editing_case.inputs),
                expected_outputs=dict(editing_case.expected_outputs),
                description=editing_case.description,
                enabled=editing_case.enabled,
                source_fingerprint=lab_fp,
                raw_inputs_text=editing_case.raw_inputs_text,
                raw_expected_text=editing_case.raw_expected_text,
            )
            updated_dicts = [tc.to_dict() for tc in test_cases_objs] + [copy_case.to_dict()]
            st.session_state["rf_test_cases"] = updated_dicts
            st.session_state["rf_test_suite_result"] = None
            _sync_tests_to_active_project()
            st.session_state["rf_test_last_notice"] = f"Duplicated '{editing_case.name}'."
            st.rerun()

        if del_tc_btn and editing_case is not None:
            st.session_state["rf_test_confirm_delete_id"] = editing_case.id

        confirm_del_id = st.session_state.get("rf_test_confirm_delete_id")
        if confirm_del_id and editing_case and editing_case.id == confirm_del_id:
            st.warning(f"Confirm permanent deletion of test case **{editing_case.name}**?")
            cdel_1, cdel_2, _ = st.columns([2.2, 1.8, 6.0])
            with cdel_1:
                if st.button("Confirm Delete", key="rf_tc_confirm_del_btn", type="primary", width="stretch"):
                    st.session_state["rf_test_cases"] = [
                        tc.to_dict() for tc in test_cases_objs if tc.id != confirm_del_id
                    ]
                    st.session_state["rf_test_confirm_delete_id"] = None
                    st.session_state["rf_test_suite_result"] = None
                    st.session_state["rf_tc_last_manage_sel"] = None
                    _sync_tests_to_active_project()
                    st.rerun()
            with cdel_2:
                if st.button("Cancel", key="rf_tc_cancel_del_btn", type="secondary", width="stretch"):
                    st.session_state["rf_test_confirm_delete_id"] = None
                    st.rerun()

    if st.session_state.get("rf_test_last_notice"):
        st.success(st.session_state.pop("rf_test_last_notice"))

    # B. Batch & Individual Execution Controls
    run_c1, run_c2, run_c3, run_c4, run_c5 = st.columns([2.8, 2.0, 2.2, 1.6, 1.4])
    sel_labels = [f"{tc.name} [{tc.id}]" for tc in test_cases_objs]
    with run_c1:
        selected_run_label = st.selectbox(
            "Target Individual Test",
            options=sel_labels if sel_labels else ["No test cases saved"],
            disabled=(not sel_labels),
            key="rf_tc_run_select",
        )
    with run_c2:
        st.markdown("<div style='height: 1.55rem;'></div>", unsafe_allow_html=True)
        run_sel_btn = st.button(
            "▶️ Run Selected Test",
            key="rf_run_sel_test_btn",
            type="secondary",
            disabled=(not test_cases_objs),
            width="stretch",
        )
    with run_c3:
        st.markdown("<div style='height: 1.55rem;'></div>", unsafe_allow_html=True)
        run_all_btn = st.button(
            "⚡ Run All Enabled Tests",
            key="rf_run_all_tests_btn",
            type="primary",
            disabled=(not test_cases_objs),
            width="stretch",
        )
    with run_c4:
        st.markdown("<div style='height: 1.55rem;'></div>", unsafe_allow_html=True)
        stop_on_err_chk = st.checkbox("Stop on Error", value=False, key="rf_tc_stop_on_err")
    with run_c5:
        st.markdown("<div style='height: 1.55rem;'></div>", unsafe_allow_html=True)
        clear_res_btn = st.button(
            "🧹 Clear Results",
            key="rf_tc_clear_res_btn",
            type="secondary",
            disabled=(st.session_state.get("rf_test_suite_result") is None),
            width="stretch",
        )

    if clear_res_btn:
        st.session_state["rf_test_suite_result"] = None
        st.rerun()

    if run_sel_btn and test_cases_objs:
        chosen_id = selected_run_label.rsplit("[", 1)[-1].rstrip("]")
        chosen_cases = [tc for tc in test_cases_objs if tc.id == chosen_id]
        # Allow running even if currently disabled when explicitly chosen individually? If disabled, respect skipped status cleanly.
        suite_out = run_test_suite(
            source_code=active_source_text,
            source_filename=active_file_label,
            test_cases=chosen_cases,
            input_types=input_types,
            stop_on_error=bool(stop_on_err_chk),
        )
        st.session_state["rf_test_suite_result"] = suite_out
        st.rerun()

    if run_all_btn and test_cases_objs:
        suite_out = run_test_suite(
            source_code=active_source_text,
            source_filename=active_file_label,
            test_cases=test_cases_objs,
            input_types=input_types,
            stop_on_error=bool(stop_on_err_chk),
        )
        st.session_state["rf_test_suite_result"] = suite_out
        st.rerun()

    # C, D, E. Results Overview, Results Table, Distribution Chart & Detailed Inspector
    suite_res = st.session_state.get("rf_test_suite_result")
    if suite_res is not None and suite_res.source_fingerprint != lab_fp:
        suite_res = None

    if suite_res is None:
        render_empty_stage(
            "🧪",
            "No Test Results Yet",
            "Add one or more test cases above and click <b>⚡ Run All Enabled Tests</b> to verify outputs and inspect execution timings.",
        )
    else:
        ov_c1, ov_c2, ov_c3, ov_c4, ov_c5, ov_c6 = st.columns(6)
        with ov_c1:
            st.metric("Total Cases", suite_res.total)
        with ov_c2:
            st.metric("Passed", suite_res.passed)
        with ov_c3:
            st.metric("Failed", suite_res.failed)
        with ov_c4:
            st.metric("Errors", suite_res.errors)
        with ov_c5:
            st.metric("Skipped", suite_res.skipped)
        with ov_c6:
            st.metric("Pass Rate", f"{suite_res.pass_percentage:.1f}%")

        if suite_res.results:
            tbl_rows = [
                {
                    "Test Name": r.test_name,
                    "Inputs": ", ".join(f"{k}={repr(v)}" for k, v in r.inputs.items()) or "—",
                    "Expected Outputs": ", ".join(f"{k}={repr(v)}" for k, v in r.expected_outputs.items()) or "—",
                    "Actual Outputs": ", ".join(f"{k}={repr(v)}" for k, v in r.actual_outputs.items()) or "—",
                    "Status": r.status.value,
                    "Time (ms)": f"{r.execution_time_ms:.3f}",
                    "Error Summary": r.error_summary or "—",
                }
                for r in suite_res.results
            ]
            st.dataframe(tbl_rows, width="stretch", height=min(280, max(130, len(tbl_rows) * 38 + 42)))

            ch_col, dl_col = st.columns([7.0, 3.0])
            with ch_col:
                st.caption("Test Outcome Distribution")
                dist_rows = [
                    {"Outcome": "PASS", "Count": suite_res.passed},
                    {"Outcome": "FAIL", "Count": suite_res.failed},
                    {"Outcome": "ERROR", "Count": suite_res.errors},
                    {"Outcome": "SKIPPED", "Count": suite_res.skipped},
                ]
                st.bar_chart(dist_rows, x="Outcome", y="Count", sort=False, width="stretch", height=200)
            with dl_col:
                report_txt = build_test_report(suite_res)
                test_rep_fname = f"{sanitize_export_stem(active_file_label)}_test_report.txt"
                st.download_button(
                    label="⬇️ Download Test Report (.txt)",
                    data=report_txt.encode("utf-8"),
                    file_name=test_rep_fname,
                    mime="text/plain",
                    key="rf_tc_dl_report_btn",
                    type="secondary",
                    width="stretch",
                )

            # E. Detailed Result Inspector
            st.markdown("#### 🔍 Detailed Test Result Inspector")
            res_options = [f"{i + 1}. {r.test_name} [{r.status.value}]" for i, r in enumerate(suite_res.results)]
            chosen_res_str = st.selectbox("Inspect Test Result", options=res_options, key="rf_tc_inspect_select")
            chosen_idx = res_options.index(chosen_res_str)
            det = suite_res.results[chosen_idx]

            d1, d2 = st.columns(2)
            with d1:
                st.markdown(f"**Compilation Status:** `{det.compilation_status}`")
                st.markdown("**Inputs:**")
                st.json({k: repr(v) for k, v in det.inputs.items()})
                st.markdown("**Expected Outputs:**")
                st.json({k: f"{repr(v)} ({type(v).__name__})" for k, v in det.expected_outputs.items()})
            with d2:
                st.markdown(f"**Execution Status:** `{det.execution_status}` • `{det.execution_time_ms:.4f} ms`")
                st.markdown("**Actual Outputs:**")
                st.json({k: f"{repr(v)} ({type(v).__name__})" for k, v in det.actual_outputs.items()})
                if det.error_details:
                    st.error(f"**{det.error_category or 'Error'}:** {det.error_details}")
            if det.mismatches:
                st.dataframe(
                    [
                        {
                            "Variable": m["variable"],
                            "Expected": f"{repr(m['expected'])} ({m['expected_type']})",
                            "Actual": f"{repr(m['actual'])} ({m['actual_type']})",
                            "Reason": m["reason"],
                        }
                        for m in det.mismatches
                    ],
                    width="stretch",
                )
            if det.diagnostics:
                for diag_item in det.diagnostics:
                    st.code(DiagnosticFormatter.format(diag_item, active_source_text), language="text")


# Tab 11: Benchmark Studio & Optimization Analysis
def _reset_bench_cfg_cb() -> None:
    """Restore Benchmark Studio configuration controls to defaults."""
    st.session_state["rf_bench_warmup"] = 1
    st.session_state["rf_bench_reps"] = 5
    st.session_state["rf_bench_mode_label"] = "Compare Original vs. Optimized"


with tabs[10]:
    bench_proj_id = st.session_state.get("rf_active_project_id")
    bench_proj_name = st.session_state.get("rf_active_project_name") or "Standalone"
    bench_history: List[Any] = list(st.session_state.get("rf_benchmark_history", []))
    _alt_text = "#F5F5F5" if active_theme == "dark" else "#111827"
    _alt_grid = "#292929" if active_theme == "dark" else "#E2E8F0"

    # Build source target options (Active editor buffer + read-only persisted project files if open)
    bench_target_options = [f"Active Buffer ({active_file_label})"]
    if bench_proj_id:
        try:
            _b_manifest = _get_workspace_manager().load_project(bench_proj_id, mark_opened=False)
            for _pf in _b_manifest.source_files:
                if _pf != active_file_label:
                    bench_target_options.append(f"Project File: {_pf}")
        except WorkspaceError:
            pass

    render_html(
        f"""
        <div class="rf-stage-header">
            <div class="rf-stage-title-wrap">
                <span class="rf-stage-chip">BENCHMARK STUDIO</span>
                <div>
                    <h3 class="rf-stage-heading">⏱️ Compiler Benchmark &amp; Performance Platform</h3>
                    <p class="rf-stage-desc">Separates pure compiler stages (01–06) from VM execution (07), compares Original vs. Optimized TAC execution using <code>time.perf_counter()</code>, and tracks fingerprint-isolated session history.</p>
                </div>
            </div>
            <div>
                <span class="rf-arch-node-pill rf-pill-passed">PERF_COUNTER INSTRUMENTED</span>
            </div>
        </div>
        """
    )

    # 2. Benchmark Configuration Panel
    cfg_r1_c1, cfg_r1_c2, cfg_r1_c3, cfg_r1_c4 = st.columns([3.4, 1.8, 1.8, 3.0])
    with cfg_r1_c1:
        bench_target_choice = st.selectbox(
            "Benchmark Source Target",
            options=bench_target_options,
            key="rf_bench_target_choice",
            help="Benchmark the active editor buffer or a saved .rf file inside the open workspace project.",
        )
    with cfg_r1_c2:
        bench_warmup = st.number_input(
            "Warm-up Runs",
            min_value=0,
            max_value=MAX_WARMUP_RUNS,
            value=1,
            step=1,
            key="rf_bench_warmup",
        )
    with cfg_r1_c3:
        bench_reps = st.number_input(
            "Repetitions",
            min_value=1,
            max_value=MAX_REPETITIONS,
            value=5,
            step=1,
            key="rf_bench_reps",
        )
    with cfg_r1_c4:
        bench_mode_label = st.selectbox(
            "TAC Execution Comparison",
            options=[
                "Compare Original vs. Optimized",
                "Optimized TAC Only",
                "Original TAC Only",
            ],
            key="rf_bench_mode_label",
            help="Choose whether to time both Original and Optimized TAC VM runs under identical inputs.",
        )
    _mode_lookup = {
        "Compare Original vs. Optimized": "both",
        "Optimized TAC Only": "optimized",
        "Original TAC Only": "original",
    }
    bench_mode = _mode_lookup.get(bench_mode_label, "both")

    # Resolve effective source code & label for chosen benchmark target
    if bench_target_choice.startswith("Project File: ") and bench_proj_id:
        bench_target_file = bench_target_choice.replace("Project File: ", "", 1)
        try:
            bench_target_source = _get_workspace_manager().read_source_file(bench_proj_id, bench_target_file)
        except WorkspaceError:
            bench_target_file = active_file_label
            bench_target_source = active_source_text
    else:
        bench_target_file = active_file_label
        bench_target_source = active_source_text

    bench_fp = compute_source_fingerprint(bench_target_source, input_types)

    b_btn1, b_btn2, b_btn3 = st.columns([4.4, 2.8, 2.8])
    with b_btn1:
        run_bench_btn = st.button(
            "⚡ Run Benchmark & Optimization Analysis",
            key="rf_bench_run_btn",
            type="primary",
            width="stretch",
        )
    with b_btn2:
        st.button(
            "↩️ Reset Configuration",
            key="rf_bench_reset_cfg_btn",
            type="secondary",
            width="stretch",
            on_click=_reset_bench_cfg_cb,
        )
    with b_btn3:
        clear_bench_btn = st.button(
            "🧹 Clear Benchmark",
            key="rf_bench_clear_btn",
            type="secondary",
            disabled=(st.session_state.get("rf_benchmark_result") is None),
            width="stretch",
        )

    if clear_bench_btn:
        st.session_state["rf_benchmark_result"] = None
        st.session_state["rf_bench_selected_history_id"] = None
        st.rerun()

    if run_bench_btn:
        matched_hist = filter_benchmark_history(
            bench_history,
            source_fingerprint=bench_fp,
            only_current_fingerprint=True,
        )
        prev_matched_res = matched_hist[0].result if matched_hist else None
        with st.spinner("Running compiler & VM benchmark repetitions..."):
            bench_out = run_benchmark(
                source_code=bench_target_source,
                source_filename=bench_target_file,
                input_types=input_types,
                runtime_inputs=runtime_inputs,
                warmup_runs=int(bench_warmup),
                repetitions=int(bench_reps),
                comparison_mode=bench_mode,
                project_name=bench_proj_name,
                previous_result=prev_matched_res,
            )
        st.session_state["rf_benchmark_result"] = bench_out
        updated_hist = append_benchmark_history(
            bench_history,
            bench_out,
            project_id=bench_proj_id,
            project_name=bench_proj_name,
        )
        st.session_state["rf_benchmark_history"] = updated_hist
        st.session_state["rf_bench_selected_history_id"] = updated_hist[0].run_id
        st.rerun()

    # Determine active benchmark display result cleanly respecting fingerprint isolation
    bench_res = st.session_state.get("rf_benchmark_result")
    if bench_res is not None and bench_res.source_fingerprint != bench_fp:
        bench_res = None

    # Allow inspecting a matched historical run cleanly if selected
    matched_hist_runs = filter_benchmark_history(
        bench_history,
        source_fingerprint=bench_fp,
        only_current_fingerprint=True,
    )

    # 1. Professional Overview Strip (strictly computed from real matched session runs)
    completed_matched = [
        h.result
        for h in matched_hist_runs
        if h.result.status == "COMPLETED"
        and h.result.execution_stats is not None
        and h.result.execution_stats.samples_ms
    ]
    exec_means_hist = [r.execution_stats.mean_ms for r in completed_matched if r.execution_stats]
    eff_pcts_hist = [
        r.optimization_effectiveness.speedup_pct
        for r in completed_matched
        if r.optimization_effectiveness.comparable
        and r.optimization_effectiveness.speedup_pct is not None
    ]
    latest_for_overview = bench_res or (matched_hist_runs[0].result if matched_hist_runs else None)

    st.markdown("#### 📊 Benchmark Overview (Active Source Fingerprint)")
    ov_b1, ov_b2, ov_b3, ov_b4, ov_b5, ov_b6, ov_b7 = st.columns(7)
    with ov_b1:
        st.metric("Benchmark Runs", len(matched_hist_runs))
    with ov_b2:
        avg_all_ms = statistics.mean(exec_means_hist) if exec_means_hist else None
        st.metric("Avg VM Exec", format_duration_adaptive(avg_all_ms))
    with ov_b3:
        best_ms = min(exec_means_hist) if exec_means_hist else None
        st.metric("Best VM Exec", format_duration_adaptive(best_ms))
    with ov_b4:
        latest_ms = (
            latest_for_overview.execution_stats.mean_ms
            if latest_for_overview
            and latest_for_overview.execution_stats
            and latest_for_overview.execution_stats.samples_ms
            else None
        )
        st.metric("Latest VM Exec", format_duration_adaptive(latest_ms))
    with ov_b5:
        avg_imp_txt = f"{statistics.mean(eff_pcts_hist):+.2f}%" if eff_pcts_hist else "N/A"
        st.metric("Avg Opt Speedup", avg_imp_txt)
    with ov_b6:
        raw_cnt = (
            latest_for_overview.optimization_analysis.raw_instruction_count
            if latest_for_overview and latest_for_overview.optimization_analysis.available
            else "N/A"
        )
        st.metric("Original TAC", raw_cnt)
    with ov_b7:
        opt_cnt = (
            latest_for_overview.optimization_analysis.optimized_instruction_count
            if latest_for_overview and latest_for_overview.optimization_analysis.available
            else "N/A"
        )
        st.metric("Optimized TAC", opt_cnt)

    if bench_res is None:
        render_empty_stage(
            "⏱️",
            "No Active Benchmark Result for Current Source",
            "Configure warm-up runs, repetitions, and comparison mode above, then click <b>⚡ Run Benchmark &amp; Optimization Analysis</b> (or select a historical run below).",
        )
    else:
        if bench_res.status != "COMPLETED":
            st.error(
                f"⚠️ Benchmark ended with status **{bench_res.status}** at `{bench_res.failed_stage or 'Unknown'}`: "
                f"{bench_res.error_message or 'See details below.'}"
            )

        # Statistical Summary Table (adaptive units + raw ms precision)
        all_timing_entries = [*bench_res.stage_stats]
        if bench_res.compilation_total_stats:
            all_timing_entries.append(bench_res.compilation_total_stats)
        if bench_res.original_execution_stats and bench_res.comparison_mode == "both":
            all_timing_entries.append(bench_res.original_execution_stats)
        if bench_res.execution_stats:
            all_timing_entries.append(bench_res.execution_stats)

        timing_rows = [
            {
                "Operation": st_stat.stage_name,
                "Mean": format_duration_adaptive(st_stat.mean_ms) if st_stat.samples_ms else "N/A",
                "Median": format_duration_adaptive(st_stat.median_ms) if st_stat.samples_ms else "N/A",
                "Min": format_duration_adaptive(st_stat.min_ms) if st_stat.samples_ms else "N/A",
                "Max": format_duration_adaptive(st_stat.max_ms) if st_stat.samples_ms else "N/A",
                "Succeeded": st_stat.succeeded_runs,
                "Failed": st_stat.failed_runs,
            }
            for st_stat in all_timing_entries
        ]
        st.dataframe(timing_rows, width="stretch", height=320, hide_index=True)

        # 3. Performance Comparison Charts
        st.markdown("#### 📈 Performance Comparison Visuals")
        p_row1_c1, p_row1_c2 = st.columns(2)
        with p_row1_c1:
            st.caption("Mean vs. Median Execution & Stage Timings (ms)")
            mm_rows = []
            for st_stat in [*bench_res.stage_stats, *( [bench_res.execution_stats] if bench_res.execution_stats else [] )]:
                if st_stat.samples_ms:
                    mm_rows.append({"Stage": st_stat.stage_name, "Metric": "Mean (ms)", "TimeMs": st_stat.mean_ms})
                    mm_rows.append({"Stage": st_stat.stage_name, "Metric": "Median (ms)", "TimeMs": st_stat.median_ms})
            if mm_rows:
                mm_chart = (
                    alt.Chart(pd.DataFrame(mm_rows))
                    .mark_bar()
                    .encode(
                        x=alt.X("Stage:N", sort=None, title="Stage / Execution"),
                        y=alt.Y("TimeMs:Q", title="Time (ms)"),
                        color=alt.Color("Metric:N", scale=alt.Scale(range=["#8B5CF6", "#38BDF8"])),
                        xOffset="Metric:N",
                        tooltip=["Stage:N", "Metric:N", alt.Tooltip("TimeMs:Q", format=".4f", title="Time (ms)")],
                    )
                    .properties(height=250)
                    .configure_axis(labelColor=_alt_text, titleColor=_alt_text, gridColor=_alt_grid)
                    .configure_legend(labelColor=_alt_text, titleColor=_alt_text)
                )
                st.altair_chart(mm_chart, width="stretch")
            else:
                st.info("Insufficient timing samples to render Mean vs. Median chart.")

        with p_row1_c2:
            st.caption("Minimum vs. Maximum Timing Spread (ms)")
            rng_rows = [
                {
                    "Stage": st_stat.stage_name,
                    "MinMs": st_stat.min_ms,
                    "MaxMs": st_stat.max_ms,
                    "MeanMs": st_stat.mean_ms,
                }
                for st_stat in [*bench_res.stage_stats, *( [bench_res.execution_stats] if bench_res.execution_stats else [] )]
                if st_stat.samples_ms
            ]
            if rng_rows:
                base_rng = alt.Chart(pd.DataFrame(rng_rows))
                rule_layer = base_rng.mark_rule(strokeWidth=3, color="#38BDF8").encode(
                    x=alt.X("Stage:N", sort=None, title="Stage / Execution"),
                    y=alt.Y("MinMs:Q", title="Time (ms)"),
                    y2="MaxMs:Q",
                    tooltip=[
                        "Stage:N",
                        alt.Tooltip("MinMs:Q", format=".4f", title="Min (ms)"),
                        alt.Tooltip("MaxMs:Q", format=".4f", title="Max (ms)"),
                        alt.Tooltip("MeanMs:Q", format=".4f", title="Mean (ms)"),
                    ],
                )
                mean_pts = base_rng.mark_point(size=70, filled=True, color="#A78BFA").encode(
                    x=alt.X("Stage:N", sort=None),
                    y="MeanMs:Q",
                )
                spread_chart = (
                    (rule_layer + mean_pts)
                    .properties(height=250)
                    .configure_axis(labelColor=_alt_text, titleColor=_alt_text, gridColor=_alt_grid)
                )
                st.altair_chart(spread_chart, width="stretch")
            else:
                st.info("Insufficient samples to display Min–Max spread.")

        p_row2_c1, p_row2_c2 = st.columns(2)
        with p_row2_c1:
            st.caption("VM Execution Time Across Measured Repetitions (ms)")
            rep_rows = []
            if bench_res.execution_stats and bench_res.execution_stats.samples_ms:
                label_opt = "Original TAC" if bench_res.comparison_mode == "original" else "Optimized TAC"
                for idx_s, val_s in enumerate(bench_res.execution_stats.samples_ms, start=1):
                    rep_rows.append({"Run": idx_s, "Variant": label_opt, "TimeMs": val_s})
            if (
                bench_res.comparison_mode == "both"
                and bench_res.original_execution_stats
                and bench_res.original_execution_stats.samples_ms
            ):
                for idx_s, val_s in enumerate(bench_res.original_execution_stats.samples_ms, start=1):
                    rep_rows.append({"Run": idx_s, "Variant": "Original TAC", "TimeMs": val_s})
            if rep_rows:
                rep_chart = (
                    alt.Chart(pd.DataFrame(rep_rows))
                    .mark_line(point=True)
                    .encode(
                        x=alt.X("Run:Q", title="Repetition #", axis=alt.Axis(tickMinStep=1)),
                        y=alt.Y("TimeMs:Q", title="VM Execution Time (ms)"),
                        color=alt.Color("Variant:N", scale=alt.Scale(range=["#34D399", "#F59E0B"])),
                        tooltip=["Run:Q", "Variant:N", alt.Tooltip("TimeMs:Q", format=".4f", title="Time (ms)")],
                    )
                    .properties(height=240)
                    .configure_axis(labelColor=_alt_text, titleColor=_alt_text, gridColor=_alt_grid)
                    .configure_legend(labelColor=_alt_text, titleColor=_alt_text)
                )
                st.altair_chart(rep_chart, width="stretch")
            else:
                st.info("Execution timing timeline unavailable (Stage 07 did not execute).")

        with p_row2_c2:
            st.caption("Original vs. Optimized TAC Comparison")
            eff = bench_res.optimization_effectiveness
            opt_a = bench_res.optimization_analysis
            if eff.comparable and eff.original_mean_ms is not None and eff.optimized_mean_ms is not None:
                cmp_df = pd.DataFrame(
                    [
                        {"Variant": "Original TAC", "Metric": "Mean VM Exec (ms)", "Value": eff.original_mean_ms},
                        {"Variant": "Optimized TAC", "Metric": "Mean VM Exec (ms)", "Value": eff.optimized_mean_ms},
                    ]
                )
                cmp_chart = (
                    alt.Chart(cmp_df)
                    .mark_bar()
                    .encode(
                        x=alt.X("Variant:N", sort=None, title="IR Variant"),
                        y=alt.Y("Value:Q", title="Mean VM Time (ms)"),
                        color=alt.Color("Variant:N", scale=alt.Scale(range=["#F59E0B", "#34D399"]), legend=None),
                        tooltip=["Variant:N", alt.Tooltip("Value:Q", format=".4f", title="Mean (ms)")],
                    )
                    .properties(height=240)
                    .configure_axis(labelColor=_alt_text, titleColor=_alt_text, gridColor=_alt_grid)
                )
                st.altair_chart(cmp_chart, width="stretch")
            elif opt_a.available:
                tac_chart_df = pd.DataFrame(
                    [
                        {"IR Form": "Original TAC", "Instructions": opt_a.raw_instruction_count},
                        {"IR Form": "Optimized TAC", "Instructions": opt_a.optimized_instruction_count},
                    ]
                )
                tac_bar = (
                    alt.Chart(tac_chart_df)
                    .mark_bar()
                    .encode(
                        x=alt.X("IR Form:N", sort=None, title="TAC Representation"),
                        y=alt.Y("Instructions:Q", title="Instruction Count"),
                        color=alt.Color("IR Form:N", scale=alt.Scale(range=["#8B5CF6", "#38BDF8"]), legend=None),
                        tooltip=["IR Form:N", "Instructions:Q"],
                    )
                    .properties(height=240)
                    .configure_axis(labelColor=_alt_text, titleColor=_alt_text, gridColor=_alt_grid)
                )
                st.altair_chart(tac_bar, width="stretch")
            else:
                st.info("Optimization comparison unavailable because compilation halted before IR optimization.")

        # 4. Optimization Effectiveness & 6. Performance Insights
        st.markdown("#### ⚡ Optimization Effectiveness & Performance Insights")
        eff = bench_res.optimization_effectiveness
        opt_a = bench_res.optimization_analysis
        ef_c1, ef_c2, ef_c3, ef_c4 = st.columns(4)
        with ef_c1:
            st.metric("Runtime Verdict", eff.verdict)
        with ef_c2:
            delta_str = (
                f"{'+' if eff.time_delta_ms > 0 else ''}{format_duration_adaptive(eff.time_delta_ms)}"
                if eff.time_delta_ms is not None
                else "N/A"
            )
            st.metric("Exec Time Delta", delta_str)
        with ef_c3:
            sp_str = f"{eff.speedup_pct:+.2f}%" if eff.speedup_pct is not None else "N/A"
            st.metric("Speedup / Regression", sp_str)
        with ef_c4:
            if opt_a.available and opt_a.has_meaningful_ratio:
                ir_lbl = f"-{opt_a.instructions_removed} ({opt_a.reduction_percentage:.1f}%)"
            elif opt_a.available:
                ir_lbl = f"-{opt_a.instructions_removed} (0 orig)"
            else:
                ir_lbl = "N/A"
            st.metric("TAC Reduction", ir_lbl)

        st.caption(f"ℹ️ {eff.summary}")
        if bench_res.insights:
            for ins in bench_res.insights:
                st.markdown(f"- {ins}")

        if opt_a.available:
            with st.expander("📜 Inspect Original vs. Optimized TAC & Applied Transformations", expanded=False):
                tac_l_col, tac_r_col = st.columns(2)
                with tac_l_col:
                    st.caption(f"Original TAC ({opt_a.raw_instruction_count} instructions)")
                    st.code("\n".join(opt_a.original_tac_lines) or "// Empty", language="text")
                with tac_r_col:
                    st.caption(f"Optimized TAC ({opt_a.optimized_instruction_count} instructions)")
                    st.code("\n".join(opt_a.optimized_tac_lines) or "// Empty", language="text")
                if opt_a.transformations:
                    st.markdown(f"**Applied Transformations ({len(opt_a.transformations)}):**")
                    st.code("\n".join(opt_a.transformations), language="text")

        # 7. Benchmark Report Exports (TXT, JSON, Markdown, CSV)
        st.markdown("#### 📥 Benchmark Reports")
        b_stem = sanitize_export_stem(bench_res.source_filename)
        bench_txt = build_benchmark_report(bench_res)
        bench_json = build_benchmark_json(bench_res)
        bench_md = build_benchmark_markdown(bench_res)
        bench_csv = build_benchmark_csv(bench_res)

        dl_b1, dl_b2, dl_b3, dl_b4 = st.columns(4)
        with dl_b1:
            st.download_button(
                label="⬇️ Report (.txt)",
                data=bench_txt.encode("utf-8"),
                file_name=f"{b_stem}_benchmark_report.txt",
                mime="text/plain",
                key="rf_bench_dl_report_btn",
                type="secondary",
                width="stretch",
            )
        with dl_b2:
            st.download_button(
                label="⬇️ Report (.json)",
                data=bench_json.encode("utf-8"),
                file_name=f"{b_stem}_benchmark_report.json",
                mime="application/json",
                key="rf_bench_dl_json_btn",
                type="secondary",
                width="stretch",
            )
        with dl_b3:
            st.download_button(
                label="⬇️ Report (.md)",
                data=bench_md.encode("utf-8"),
                file_name=f"{b_stem}_benchmark_report.md",
                mime="text/markdown",
                key="rf_bench_dl_md_btn",
                type="secondary",
                width="stretch",
            )
        with dl_b4:
            st.download_button(
                label="⬇️ Metrics (.csv)",
                data=bench_csv.encode("utf-8"),
                file_name=f"{b_stem}_benchmark_metrics.csv",
                mime="text/csv",
                key="rf_bench_dl_csv_btn",
                type="secondary",
                width="stretch",
            )

    # 5. Session-Level Benchmark History (Fingerprint-Aware)
    st.markdown("#### 🕒 Session Benchmark History")
    if bench_history:
        bh_c1, bh_c2 = st.columns([3.0, 2.0])
        with bh_c1:
            only_curr_hist = st.checkbox(
                "Show Only Current Source Fingerprint",
                value=True,
                key="rf_bench_hist_only_curr",
            )
        shown_hist = filter_benchmark_history(
            bench_history,
            source_fingerprint=bench_fp,
            only_current_fingerprint=bool(only_curr_hist),
        )
        with bh_c2:
            if st.button(
                "🗑️ Clear Benchmark History",
                key="rf_bench_clear_hist_btn",
                type="secondary",
                width="stretch",
            ):
                st.session_state["rf_bench_confirm_clear_hist"] = True

        if st.session_state.get("rf_bench_confirm_clear_hist"):
            st.warning("Confirm clearing all session benchmark history records?")
            ch1, ch2, _ = st.columns([2.2, 1.8, 6.0])
            with ch1:
                if st.button("Confirm Clear History", key="rf_bench_confirm_clear_hist_btn", type="primary", width="stretch"):
                    st.session_state["rf_benchmark_history"] = []
                    st.session_state["rf_bench_confirm_clear_hist"] = False
                    st.session_state["rf_bench_selected_history_id"] = None
                    st.rerun()
            with ch2:
                if st.button("Cancel", key="rf_bench_cancel_clear_hist_btn", type="secondary", width="stretch"):
                    st.session_state["rf_bench_confirm_clear_hist"] = False
                    st.rerun()

        if shown_hist:
            hist_rows = [
                {
                    "Run ID": h.run_id,
                    "Project": h.project_name,
                    "File": h.source_filename,
                    "Timestamp": h.timestamp,
                    "Mode": h.comparison_mode,
                    "Reps": h.repetitions,
                    "Avg VM": (
                        format_duration_adaptive(h.result.execution_stats.mean_ms)
                        if h.result.execution_stats and h.result.execution_stats.samples_ms
                        else "N/A"
                    ),
                    "Verdict": h.result.optimization_effectiveness.verdict,
                    "Status": h.result.status,
                    "Fingerprint": h.source_fingerprint[:10],
                }
                for h in shown_hist
            ]
            st.dataframe(hist_rows, width="stretch", hide_index=True)

            # Inspect past matched run cleanly without letting stale mismatched code masquerade as active
            if matched_hist_runs:
                inspect_map = {
                    f"{h.run_id} • {h.timestamp} ({h.comparison_mode}, {h.repetitions} reps)": h
                    for h in matched_hist_runs
                }
                hi_1, hi_2 = st.columns([3.5, 1.5])
                with hi_1:
                    chosen_h_lbl = st.selectbox(
                        "Inspect Previous Run (Current Source)",
                        options=list(inspect_map.keys()),
                        key="rf_bench_hist_select",
                    )
                with hi_2:
                    st.markdown("<div style='height: 1.7rem;'></div>", unsafe_allow_html=True)
                    if st.button("📥 Load Selected Run", key="rf_bench_load_hist_btn", type="secondary", width="stretch"):
                        chosen_entry = inspect_map[chosen_h_lbl]
                        st.session_state["rf_benchmark_result"] = chosen_entry.result
                        st.session_state["rf_bench_selected_history_id"] = chosen_entry.run_id
                        st.rerun()
        else:
            st.info("No benchmark history runs match the current source fingerprint yet. Toggle off filter to view other files.")
    else:
        st.caption("Session benchmark history is empty (records remain isolated per project, file, and source fingerprint during this session).")



# Tab 12: Project Workspace & Persistent Management Studio
with tabs[11]:
    ws_manager = _get_workspace_manager()
    active_pid = st.session_state.get("rf_active_project_id")
    active_pfile = st.session_state.get("rf_active_project_file")
    saved_snapshot = st.session_state.get("rf_saved_file_content", "")
    has_unsaved = bool(active_pid and active_pfile and source_code != saved_snapshot)

    render_html(
        f"""
        <div class="rf-stage-header">
            <div class="rf-stage-title-group">
                <span class="rf-stage-num-pill">WORKSPACE</span>
                <h3 class="rf-stage-heading">🗂️ Compiler Project Management &amp; Workspace Studio</h3>
            </div>
            <span class="rf-status-pill {"rf-pill-warn" if has_unsaved else ("rf-pill-pass" if active_pid else "rf-pill-idle")}">{"UNSAVED CHANGES" if has_unsaved else ("ACTIVE PROJECT" if active_pid else "STANDALONE MODE")}</span>
        </div>
        """
    )
    st.caption(
        f"Server-side persistent local storage (`{ws_manager.root_dir.name}/`): "
        "manage multi-file `.rf` projects, named input configurations, persisted Testing Lab suites, "
        "and portable `.zip` project archives across restarts."
    )

    ws_notice = st.session_state.pop("rf_ws_notice", None)
    if ws_notice:
        n_level, n_msg = ws_notice
        if n_level == "success":
            st.success(n_msg)
        elif n_level == "warning":
            st.warning(n_msg)
        elif n_level == "error":
            st.error(n_msg)
        else:
            st.info(n_msg)

    # Unsaved Changes Navigation Gate
    pending_nav = st.session_state.get("rf_pending_nav")
    if pending_nav:
        p_action = pending_nav.get("action")
        p_target = pending_nav.get("target")
        p_label = pending_nav.get("label", p_target)
        st.warning(
            f"You have **unsaved changes** in `{active_pfile}`. "
            f"Choose whether to save or discard them before continuing to **{p_label}**."
        )
        pg_c1, pg_c2, pg_c3, _ = st.columns([2.2, 2.2, 1.5, 4.1])
        with pg_c1:
            if st.button("💾 Save & Continue", key="rf_ws_pending_save_btn", type="primary", width="stretch"):
                try:
                    ws_manager.save_source_file(active_pid, active_pfile, source_code, set_active=True)
                    st.session_state["rf_saved_file_content"] = source_code
                    if p_action == "switch_file":
                        _switch_workspace_file(ws_manager, active_pid, p_target)
                        if pending_nav.get("target_line"):
                            st.session_state["rf_editor_target_line"] = pending_nav.get("target_line")
                            st.session_state["rf_editor_target_col"] = pending_nav.get("target_col")
                            st.session_state["rf_editor_jump_nonce"] = st.session_state.get("rf_editor_jump_nonce", 0) + 1
                        st.session_state["rf_ws_notice"] = ("success", f"Saved '{active_pfile}' and switched to '{p_target}'.")
                    elif p_action == "open_project":
                        _apply_workspace_project_load(ws_manager, p_target)
                        st.session_state["rf_ws_notice"] = ("success", f"Saved '{active_pfile}' and opened project '{p_label}'.")
                    elif p_action == "close_project":
                        _detach_workspace_project()
                        st.session_state["rf_ws_notice"] = ("info", "Saved changes and closed active project.")
                    st.rerun()
                except WorkspaceError as exc:
                    st.error(f"Could not save changes: {exc}")
        with pg_c2:
            if st.button("🗑️ Discard & Continue", key="rf_ws_pending_discard_btn", type="secondary", width="stretch"):
                try:
                    if p_action == "switch_file":
                        _switch_workspace_file(ws_manager, active_pid, p_target)
                        if pending_nav.get("target_line"):
                            st.session_state["rf_editor_target_line"] = pending_nav.get("target_line")
                            st.session_state["rf_editor_target_col"] = pending_nav.get("target_col")
                            st.session_state["rf_editor_jump_nonce"] = st.session_state.get("rf_editor_jump_nonce", 0) + 1
                        st.session_state["rf_ws_notice"] = ("info", f"Discarded edits and switched to '{p_target}'.")
                    elif p_action == "open_project":
                        _apply_workspace_project_load(ws_manager, p_target)
                        st.session_state["rf_ws_notice"] = ("info", f"Discarded edits and opened project '{p_label}'.")
                    elif p_action == "close_project":
                        _detach_workspace_project()
                        st.session_state["rf_ws_notice"] = ("info", "Discarded changes and returned to Standalone Mode.")
                    st.rerun()
                except WorkspaceError as exc:
                    st.error(f"Navigation failed: {exc}")
        with pg_c3:
            if st.button("Cancel", key="rf_ws_pending_cancel_btn", type="secondary", width="stretch"):
                st.session_state["rf_pending_nav"] = None
                st.rerun()

    # Load all projects safely (flagging any corrupted directories without crashing)
    all_summaries = ws_manager.list_projects(include_corrupted=True)
    valid_summaries = [s for s in all_summaries if not s.is_corrupted]
    corrupted_summaries = [s for s in all_summaries if s.is_corrupted]
    recent_summaries = ws_manager.get_recent_projects(limit=5)

    active_manifest = None
    if active_pid:
        try:
            active_manifest = ws_manager.load_project(active_pid, mark_opened=False)
            st.session_state["rf_active_project_name"] = active_manifest.name
        except WorkspaceError as exc:
            st.error(f"Active project '{active_pid}' could not be loaded cleanly: {exc}")
            _detach_workspace_project()
            active_pid = None

    # Active Project Overview Bar
    if active_manifest is not None:
        _ap_tests = st.session_state.get("rf_test_cases", [])
        ap_c1, ap_c2, ap_c3, ap_c4, ap_c5, ap_c6 = st.columns([2.2, 1.5, 1.5, 1.4, 1.4, 2.0])
        with ap_c1:
            st.metric("Active Project", active_manifest.name)
        with ap_c2:
            st.metric("Active File", active_manifest.active_file)
        with ap_c3:
            st.metric("Files / Configs", f"{len(active_manifest.source_files)} / {len(active_manifest.input_configs)}")
        with ap_c4:
            st.metric("Saved Tests", len(_ap_tests))
        with ap_c5:
            st.metric("Buffer State", "UNSAVED" if has_unsaved else "SAVED")
        with ap_c6:
            if st.button("⏏️ Close Active Project", key="rf_ws_close_proj_btn", type="secondary", width="stretch"):
                if has_unsaved:
                    st.session_state["rf_pending_nav"] = {
                        "action": "close_project",
                        "target": "",
                        "label": "Standalone Mode",
                    }
                    st.rerun()
                else:
                    _detach_workspace_project()
                    st.session_state["rf_ws_notice"] = ("info", "Closed active project.")
                    st.rerun()
        st.caption(
            f"Project ID: `{active_manifest.project_id}` • Created: `{active_manifest.created_at}` • "
            f"Last Modified: `{active_manifest.last_modified}` • Description: {active_manifest.description or '—'}"
        )

    # Recent Projects Strip
    if recent_summaries:
        recent_chips = " &nbsp;•&nbsp; ".join(
            f"<b>{html.escape(r.name)}</b> (<code>{html.escape(r.active_file)}</code>, {r.file_count} file(s))"
            for r in recent_summaries
        )
        render_html(
            f'<div class="rf-workflow-banner"><div><strong>Recent Projects:</strong> {recent_chips}</div>'
            f'<div style="font-family:var(--font-mono);font-size:0.72rem;">{len(valid_summaries)} total project(s)</div></div>'
        )

    if corrupted_summaries:
        corrupt_lines = [f"- `{c.project_id}`: {c.error_message}" for c in corrupted_summaries]
        st.warning(
            "One or more directories in `workspace/` contain malformed or incomplete manifests and were isolated safely:\n\n"
            + "\n".join(corrupt_lines)
        )

    ws_left_col, ws_right_col = st.columns([1.05, 0.95])

    # Left Column: Project Directory, Open / Duplicate / Delete & Create New Project
    with ws_left_col:
        st.markdown("#### 📁 Workspace Projects")
        if valid_summaries:
            proj_rows = [
                {
                    "Name": s.name,
                    "Active File": s.active_file,
                    "Files": s.file_count,
                    "Tests": s.test_case_count,
                    "Configs": s.input_config_count,
                    "Last Modified": s.last_modified,
                    "Project ID": s.project_id,
                }
                for s in valid_summaries
            ]
            st.dataframe(proj_rows, width="stretch", hide_index=True)

            proj_options = [s.project_id for s in valid_summaries]
            proj_label_map = {s.project_id: f"{s.name} ({s.file_count} file(s), modified {s.last_modified})" for s in valid_summaries}
            default_proj_idx = proj_options.index(active_pid) if active_pid in proj_options else 0
            selected_proj_id = st.selectbox(
                "Select Persisted Project",
                options=proj_options,
                index=default_proj_idx,
                format_func=lambda pid: proj_label_map.get(pid, pid),
                key="rf_ws_project_select",
            )
            sel_summary = next((s for s in valid_summaries if s.project_id == selected_proj_id), None)

            pa1, pa2, pa3 = st.columns(3)
            with pa1:
                open_proj_btn = st.button("📂 Open Project", key="rf_ws_open_proj_btn", type="primary", width="stretch")
            with pa2:
                dup_proj_btn = st.button("📋 Duplicate Project", key="rf_ws_dup_proj_btn", type="secondary", width="stretch")
            with pa3:
                del_proj_btn = st.button("🗑️ Delete Project", key="rf_ws_del_proj_btn", type="secondary", width="stretch")

            if open_proj_btn:
                if active_pid == selected_proj_id and not has_unsaved:
                    st.info(f"Project '{sel_summary.name if sel_summary else selected_proj_id}' is already open.")
                elif has_unsaved and active_pid != selected_proj_id:
                    st.session_state["rf_pending_nav"] = {
                        "action": "open_project",
                        "target": selected_proj_id,
                        "label": sel_summary.name if sel_summary else selected_proj_id,
                    }
                    st.rerun()
                else:
                    try:
                        _apply_workspace_project_load(ws_manager, selected_proj_id)
                        st.session_state["rf_ws_notice"] = (
                            "success",
                            f"Opened project '{sel_summary.name if sel_summary else selected_proj_id}'.",
                        )
                        st.rerun()
                    except WorkspaceError as exc:
                        st.error(f"Could not open project: {exc}")

            if dup_proj_btn:
                try:
                    cloned = ws_manager.duplicate_project(selected_proj_id)
                    if not has_unsaved:
                        _apply_workspace_project_load(ws_manager, cloned.project_id)
                    st.session_state["rf_ws_notice"] = ("success", f"Duplicated project as '{cloned.name}'.")
                    st.rerun()
                except WorkspaceError as exc:
                    st.error(f"Could not duplicate project: {exc}")

            if del_proj_btn:
                st.session_state["rf_ws_confirm_delete_project_id"] = selected_proj_id

            confirm_del_pid = st.session_state.get("rf_ws_confirm_delete_project_id")
            if confirm_del_pid == selected_proj_id and sel_summary is not None:
                st.warning(
                    f"Confirm permanent deletion of project **{sel_summary.name}** (`{selected_proj_id}`)? "
                    "All `.rf` files, input configurations, and saved test cases inside it will be removed."
                )
                dp1, dp2, _ = st.columns([2.2, 1.8, 6.0])
                with dp1:
                    if st.button("Confirm Delete Project", key="rf_ws_confirm_del_proj_btn", type="primary", width="stretch"):
                        try:
                            ws_manager.delete_project(selected_proj_id)
                            if active_pid == selected_proj_id:
                                _detach_workspace_project()
                            st.session_state["rf_ws_confirm_delete_project_id"] = None
                            st.session_state["rf_ws_notice"] = ("info", f"Deleted project '{sel_summary.name}'.")
                            st.rerun()
                        except WorkspaceError as exc:
                            st.error(f"Could not delete project: {exc}")
                with dp2:
                    if st.button("Cancel", key="rf_ws_cancel_del_proj_btn", type="secondary", width="stretch"):
                        st.session_state["rf_ws_confirm_delete_project_id"] = None
                        st.rerun()
        else:
            st.info("No persisted projects exist in `workspace/` yet. Create one below or import a `.zip` archive.")

        with st.expander("➕ Create New Project", expanded=(active_manifest is None)):
            new_proj_name = st.text_input(
                "Project Name",
                key="rf_ws_new_proj_name",
                placeholder="e.g., Loan Eligibility Engine",
            )
            new_proj_desc = st.text_input(
                "Description (Optional)",
                key="rf_ws_new_proj_desc",
                placeholder="Short summary of the project rules and scope",
            )
            seed_choice = st.radio(
                "Initial Source Code",
                options=["Seed with Current Editor Buffer", "Use Clean Starter Template"],
                index=0,
                horizontal=True,
                key="rf_ws_new_proj_seed",
            )
            if st.button("✨ Create & Open Project", key="rf_ws_create_proj_btn", type="primary", width="stretch"):
                try:
                    use_current = seed_choice == "Seed with Current Editor Buffer" and bool(source_code.strip())
                    created = ws_manager.create_project(
                        name=new_proj_name,
                        description=new_proj_desc,
                        initial_filename="main.rf",
                        initial_source=source_code if use_current else DEFAULT_STARTER_SOURCE,
                        input_types=dict(input_types) if use_current else {},
                        runtime_values=dict(runtime_inputs) if use_current else {},
                        raw_inputs_text=inputs_text if use_current else "",
                        raw_values_text=runtime_values_input if use_current else "",
                    )
                    _apply_workspace_project_load(ws_manager, created.project_id)
                    st.session_state["rf_ws_notice"] = ("success", f"Created and opened project '{created.name}'.")
                    st.rerun()
                except WorkspaceError as exc:
                    st.error(f"Could not create project: {exc}")

        if active_manifest is not None:
            if st.session_state.get("rf_ws_meta_sync_pid") != active_manifest.project_id:
                st.session_state["rf_ws_meta_sync_pid"] = active_manifest.project_id
                st.session_state["rf_ws_edit_proj_name"] = active_manifest.name
                st.session_state["rf_ws_edit_proj_desc"] = active_manifest.description

            with st.expander("✏️ Rename / Update Active Project Metadata", expanded=False):
                edit_pname = st.text_input("Project Name", key="rf_ws_edit_proj_name")
                edit_pdesc = st.text_input("Project Description", key="rf_ws_edit_proj_desc")
                if st.button("💾 Update Project Metadata", key="rf_ws_update_proj_btn", type="secondary", width="stretch"):
                    try:
                        updated_m = ws_manager.update_project_metadata(
                            active_manifest.project_id,
                            name=edit_pname,
                            description=edit_pdesc,
                        )
                        st.session_state["rf_active_project_name"] = updated_m.name
                        st.session_state["rf_ws_notice"] = ("success", f"Updated metadata for '{updated_m.name}'.")
                        st.rerun()
                    except WorkspaceError as exc:
                        st.error(f"Metadata update failed: {exc}")

    # Right Column: Multi-File .rf Explorer, Saved Input Configs & ZIP Import/Export
    with ws_right_col:
        st.markdown("#### 📄 Project `.rf` Files")
        if active_manifest is not None:
            file_options = list(active_manifest.source_files)
            active_file_idx = file_options.index(active_manifest.active_file) if active_manifest.active_file in file_options else 0
            selected_file = st.selectbox(
                "Source File in Project",
                options=file_options,
                index=active_file_idx,
                key="rf_ws_file_select",
            )

            fa1, fa2, fa3 = st.columns(3)
            with fa1:
                if st.button("📂 Switch File", key="rf_ws_switch_file_btn", type="secondary", width="stretch"):
                    if selected_file == active_manifest.active_file:
                        st.info(f"'{selected_file}' is already open in the editor.")
                    elif has_unsaved:
                        st.session_state["rf_pending_nav"] = {
                            "action": "switch_file",
                            "target": selected_file,
                            "label": selected_file,
                        }
                        st.rerun()
                    else:
                        try:
                            _switch_workspace_file(ws_manager, active_manifest.project_id, selected_file)
                            st.session_state["rf_ws_notice"] = ("success", f"Switched editor to '{selected_file}'.")
                            st.rerun()
                        except WorkspaceError as exc:
                            st.error(f"Could not switch file: {exc}")
            with fa2:
                if st.button("💾 Save Active File", key="rf_ws_save_file_btn", type="primary", width="stretch"):
                    try:
                        ws_manager.save_source_file(
                            active_manifest.project_id,
                            active_manifest.active_file,
                            source_code,
                            set_active=True,
                        )
                        st.session_state["rf_saved_file_content"] = source_code
                        st.session_state["rf_ws_notice"] = (
                            "success",
                            f"Saved '{active_manifest.active_file}' ({len(source_code)} chars) to disk.",
                        )
                        st.rerun()
                    except WorkspaceError as exc:
                        st.error(f"Save failed: {exc}")
            with fa3:
                if st.button(
                    "🗑️ Delete File",
                    key="rf_ws_del_file_btn",
                    type="secondary",
                    disabled=(len(file_options) <= 1),
                    width="stretch",
                ):
                    st.session_state["rf_ws_confirm_delete_file"] = selected_file

            if st.session_state.get("rf_ws_confirm_delete_file") == selected_file:
                st.warning(f"Confirm permanent deletion of source file **{selected_file}**?")
                df1, df2, _ = st.columns([2.2, 1.8, 6.0])
                with df1:
                    if st.button("Confirm File Delete", key="rf_ws_confirm_del_file_btn", type="primary", width="stretch"):
                        try:
                            was_active = selected_file == active_manifest.active_file
                            updated_m = ws_manager.delete_source_file(active_manifest.project_id, selected_file)
                            if was_active:
                                new_text = ws_manager.read_source_file(updated_m.project_id, updated_m.active_file)
                                st.session_state["rf_active_project_file"] = updated_m.active_file
                                st.session_state["rf_saved_file_content"] = new_text
                                st.session_state["_rf_apply_source_code"] = new_text
                                _invalidate_transient_results()
                            st.session_state["rf_ws_confirm_delete_file"] = None
                            st.session_state["rf_ws_notice"] = ("info", f"Deleted file '{selected_file}'.")
                            st.rerun()
                        except WorkspaceError as exc:
                            st.error(f"Delete failed: {exc}")
                with df2:
                    if st.button("Cancel", key="rf_ws_cancel_del_file_btn", type="secondary", width="stretch"):
                        st.session_state["rf_ws_confirm_delete_file"] = None
                        st.rerun()

            nf_c1, nf_c2 = st.columns([2.4, 1.2])
            with nf_c1:
                new_fname = st.text_input(
                    "New .rf Filename",
                    key="rf_ws_new_file_name",
                    placeholder="e.g., helpers.rf",
                )
            with nf_c2:
                st.markdown("<div style='height:1.7rem;'></div>", unsafe_allow_html=True)
                if st.button("➕ Create File", key="rf_ws_create_file_btn", type="secondary", width="stretch"):
                    if has_unsaved:
                        st.warning(f"Please save or discard unsaved changes in '{active_manifest.active_file}' before switching to a new file.")
                    else:
                        try:
                            updated_m = ws_manager.create_source_file(active_manifest.project_id, new_fname)
                            new_text = ws_manager.read_source_file(updated_m.project_id, updated_m.active_file)
                            st.session_state["rf_active_project_file"] = updated_m.active_file
                            st.session_state["rf_saved_file_content"] = new_text
                            st.session_state["_rf_apply_source_code"] = new_text
                            _invalidate_transient_results()
                            st.session_state["rf_ws_notice"] = ("success", f"Created and opened '{updated_m.active_file}'.")
                            st.rerun()
                        except WorkspaceError as exc:
                            st.error(f"Create file failed: {exc}")

            rn_c1, rn_c2 = st.columns([2.4, 1.2])
            with rn_c1:
                rename_fname = st.text_input(
                    f"Rename '{selected_file}' to",
                    key="rf_ws_rename_file_name",
                    placeholder="e.g., rules_v2.rf",
                )
            with rn_c2:
                st.markdown("<div style='height:1.7rem;'></div>", unsafe_allow_html=True)
                if st.button("✏️ Rename File", key="rf_ws_rename_file_btn", type="secondary", width="stretch"):
                    try:
                        was_active = selected_file == active_manifest.active_file
                        updated_m = ws_manager.rename_source_file(active_manifest.project_id, selected_file, rename_fname)
                        if was_active:
                            st.session_state["rf_active_project_file"] = updated_m.active_file
                        st.session_state["rf_ws_notice"] = (
                            "success",
                            f"Renamed '{selected_file}' to '{updated_m.active_file if was_active else rename_fname}'.",
                        )
                        st.rerun()
                    except WorkspaceError as exc:
                        st.error(f"Rename failed: {exc}")
        else:
            st.info("Open or create a project on the left to manage multiple `.rf` files inside it.")

        # Named Input Configurations Section
        st.markdown("#### 🏷️ Saved Input Configurations")
        if active_manifest is not None:
            configs = list(active_manifest.input_configs)
            if configs:
                cfg_ids = [c.id for c in configs]
                cfg_labels = {
                    c.id: f"{c.name} ({len(c.input_types)} type(s), {len(c.runtime_values)} value(s))"
                    for c in configs
                }
                def_cfg_idx = (
                    cfg_ids.index(active_manifest.active_input_config_id)
                    if active_manifest.active_input_config_id in cfg_ids
                    else 0
                )
                sel_cfg_id = st.selectbox(
                    "Saved Input Profile",
                    options=cfg_ids,
                    index=def_cfg_idx,
                    format_func=lambda cid: cfg_labels.get(cid, cid),
                    key="rf_ws_cfg_select",
                )
                ca1, ca2 = st.columns(2)
                with ca1:
                    if st.button("▶️ Apply Config to Sidebar", key="rf_ws_apply_cfg_btn", type="secondary", width="stretch"):
                        try:
                            _, chosen_cfg = ws_manager.set_active_input_config(active_manifest.project_id, sel_cfg_id)
                            st.session_state["_rf_apply_inputs"] = (
                                chosen_cfg.raw_inputs_text,
                                chosen_cfg.raw_values_text,
                            )
                            _invalidate_transient_results()
                            st.session_state["rf_ws_notice"] = (
                                "success",
                                f"Applied input configuration '{chosen_cfg.name}' to sidebar.",
                            )
                            st.rerun()
                        except WorkspaceError as exc:
                            st.error(f"Could not apply config: {exc}")
                with ca2:
                    if st.button("🗑️ Delete Config", key="rf_ws_del_cfg_btn", type="secondary", width="stretch"):
                        try:
                            ws_manager.delete_input_config(active_manifest.project_id, sel_cfg_id)
                            st.session_state["rf_ws_notice"] = ("info", "Deleted saved input configuration.")
                            st.rerun()
                        except WorkspaceError as exc:
                            st.error(f"Could not delete config: {exc}")
            else:
                st.caption("No saved input profiles in this project yet.")

            sc1, sc2 = st.columns([2.2, 1.4])
            with sc1:
                cfg_name_input = st.text_input(
                    "Save Current Sidebar Inputs as",
                    key="rf_ws_new_cfg_name",
                    placeholder="e.g., VIP Checkout Case",
                )
            with sc2:
                st.markdown("<div style='height:1.7rem;'></div>", unsafe_allow_html=True)
                if st.button("💾 Save Input Profile", key="rf_ws_save_cfg_btn", type="secondary", width="stretch"):
                    try:
                        parsed_vals, parse_errs = parse_key_value_assignments(
                            runtime_values_input,
                            type_hints=input_types,
                            strict_types=bool(input_types),
                        )
                        _, type_errs = validate_inputs_against_types(parsed_vals, input_types)
                        if parse_errs or type_errs:
                            st.error("Input validation failed:\n\n- " + "\n- ".join([*parse_errs, *type_errs]))
                        else:
                            _, saved_cfg = ws_manager.save_input_config(
                                active_manifest.project_id,
                                name=cfg_name_input,
                                input_types=input_types,
                                runtime_values=parsed_vals,
                                raw_inputs_text=inputs_text,
                                raw_values_text=runtime_values_input,
                                set_active=True,
                            )
                            st.session_state["rf_ws_notice"] = (
                                "success",
                                f"Saved input profile '{saved_cfg.name}' to project.",
                            )
                            st.rerun()
                    except WorkspaceError as exc:
                        st.error(f"Could not save input config: {exc}")
        else:
            st.caption("Open a project to save and switch named input profiles.")

        # Project Archive Import / Export (.zip)
        st.markdown("#### 📦 Project Archive Import / Export (.zip)")
        if active_manifest is not None:
            try:
                ws_zip_name, ws_zip_bytes = export_project_zip(ws_manager, active_manifest.project_id)
                st.download_button(
                    label=f"⬇️ Export Active Project ({ws_zip_name})",
                    data=ws_zip_bytes,
                    file_name=ws_zip_name,
                    mime="application/zip",
                    key="rf_ws_export_zip_btn",
                    type="secondary",
                    width="stretch",
                )
            except WorkspaceError as exc:
                st.warning(f"Project ZIP export unavailable: {exc}")

        uploaded_zip = st.file_uploader(
            "Import RuleFlow Project Archive (.zip)",
            type=["zip"],
            key="rf_ws_import_zip_uploader",
            help="Upload a RuleFlow project .zip archive containing project.json and sources/*.rf.",
        )
        import_custom_name = st.text_input(
            "Imported Project Name Override (Optional)",
            key="rf_ws_import_custom_name",
            placeholder="Leave blank to keep archive name (auto-renamed on collision)",
        )
        if st.button(
            "📦 Import Project Archive",
            key="rf_ws_import_zip_btn",
            type="secondary",
            disabled=(uploaded_zip is None),
            width="stretch",
        ):
            if uploaded_zip is not None:
                try:
                    raw_zip_bytes = uploaded_zip.getvalue()
                    custom_arg = import_custom_name.strip() or None
                    imported_manifest = import_project_zip(
                        ws_manager,
                        raw_zip_bytes,
                        custom_name=custom_arg,
                        auto_rename_on_conflict=True,
                    )
                    if has_unsaved:
                        st.session_state["rf_ws_notice"] = (
                            "success",
                            f"Imported '{imported_manifest.name}' into workspace/. Save or discard current edits before opening it.",
                        )
                    else:
                        _apply_workspace_project_load(ws_manager, imported_manifest.project_id)
                        st.session_state["rf_ws_notice"] = (
                            "success",
                            f"Imported and opened project '{imported_manifest.name}'.",
                        )
                    st.rerun()
                except (ArchiveSecurityError, MalformedWorkspaceError, WorkspaceError) as exc:
                    st.error(f"Project archive import rejected: {exc}")



# Tab 13: Compiler Intelligence & Static Analysis Studio
with tabs[12]:
    sa_result = st.session_state.get("rf_static_analysis_result")
    if sa_result is not None and getattr(sa_result, "source_fingerprint", None) != _current_source_fp:
        sa_result = None
        st.session_state["rf_static_analysis_result"] = None

    sa_badge_txt = (
        f"PASSED • {len(sa_result.findings)} FINDING(S)"
        if (sa_result is not None and sa_result.status == "passed")
        else ("BLOCKED" if (sa_result is not None and sa_result.status == "blocked") else "READY")
    )
    sa_pill_cls = (
        "rf-pill-passed"
        if (sa_result is not None and sa_result.status == "passed")
        else ("rf-pill-failed" if sa_result is not None else "rf-pill-pending")
    )

    render_html(
        f"""
        <div class="rf-stage-header">
            <div class="rf-stage-title-wrap">
                <span class="rf-stage-chip">STATIC ANALYSIS STUDIO</span>
                <div>
                    <h3 class="rf-stage-heading">🔬 Compiler Intelligence &amp; Static Analysis Studio</h3>
                    <p class="rf-stage-desc">Non-executing AST inspection for unused symbols, unreachable/dead code, call relationships, control-flow graphs, cyclomatic complexity, and optimization advice.</p>
                </div>
            </div>
            <div>
                <span class="rf-arch-node-pill {sa_pill_cls}">{html.escape(sa_badge_txt)}</span>
            </div>
        </div>
        """
    )

    sa_c1, sa_c2, sa_c3, sa_c4 = st.columns([2.4, 2.0, 2.6, 3.0])
    with sa_c1:
        run_sa_btn = st.button(
            "🔬 Run Static Analysis",
            key="rf_sa_run_btn",
            type="primary",
            width="stretch",
            help="Analyze the current editor source (without executing the program).",
        )
    with sa_c2:
        clear_sa_btn = st.button(
            "🧹 Clear Analysis",
            key="rf_sa_clear_btn",
            type="secondary",
            disabled=(sa_result is None),
            width="stretch",
        )
    with sa_c3:
        sa_strict_sem = st.checkbox(
            "Validate Semantics First",
            value=True,
            key="rf_sa_strict_semantics",
            help="When enabled, static analysis reports semantic errors as blockers before AST inspection.",
        )
    with sa_c4:
        st.caption(
            f"Target File: `{active_editor_tab_label}` • Mode: Non-executing AST inspection"
        )

    sa_t1, sa_t2, sa_t3, sa_t4 = st.columns([1.8, 1.8, 1.8, 2.6])
    with sa_t1:
        sa_low_max = int(
            st.number_input(
                "Low Complexity Max",
                min_value=1,
                max_value=50,
                value=5,
                step=1,
                key="rf_sa_low_max",
                help="Project-defined threshold: score <= value is Low complexity.",
            )
        )
    with sa_t2:
        sa_mod_max = int(
            st.number_input(
                "Moderate Complexity Max",
                min_value=max(2, sa_low_max + 1),
                max_value=100,
                value=max(10, sa_low_max + 5),
                step=1,
                key="rf_sa_mod_max",
                help="Project-defined threshold: score <= value is Moderate complexity.",
            )
        )
    with sa_t3:
        sa_high_max = int(
            st.number_input(
                "High Complexity Max",
                min_value=max(3, sa_mod_max + 1),
                max_value=200,
                value=max(20, sa_mod_max + 10),
                step=1,
                key="rf_sa_high_max",
                help="Project-defined threshold: score <= value is High complexity; higher is Very High.",
            )
        )
    with sa_t4:
        st.markdown("<div style='height: 1.55rem;'></div>", unsafe_allow_html=True)
        sa_bool_ops = st.checkbox(
            "Count AND/OR in Complexity",
            value=False,
            key="rf_sa_bool_ops",
            help="Optionally include short-circuit boolean AND/OR operators alongside IF, ELSE IF, and WHILE.",
        )

    sa_proj_id = st.session_state.get("rf_active_project_id")
    sa_proj_name = st.session_state.get("rf_active_project_name") or "Standalone"
    sa_history = list(st.session_state.get("rf_static_analysis_history", []))
    _sa_alt_text = "#F5F5F5" if active_theme == "dark" else "#111827"
    _sa_alt_grid = "#292929" if active_theme == "dark" else "#E2E8F0"

    if clear_sa_btn:
        st.session_state["rf_static_analysis_result"] = None
        st.rerun()

    if run_sa_btn:
        sa_engine = StaticAnalyzerEngine(
            thresholds=ComplexityThresholds(
                low_max=sa_low_max,
                moderate_max=sa_mod_max,
                high_max=sa_high_max,
            ),
            include_boolean_operators_in_complexity=bool(sa_bool_ops),
        )
        with st.spinner("Running RuleFlow AST static analysis..."):
            sa_computed = sa_engine.analyze_source(
                source_code=source_code,
                input_types=input_types,
                source_filename=active_file_label,
                strict_semantics=bool(sa_strict_sem),
                project_name=sa_proj_name,
            )
        st.session_state["rf_static_analysis_result"] = sa_computed
        st.session_state["rf_static_analysis_history"] = append_analysis_history(
            sa_history,
            sa_computed,
            project_id=sa_proj_id,
            project_name=sa_proj_name,
        )
        st.rerun()

    sa_comparison_for_report = None

    if sa_result is None:
        render_empty_stage(
            "🔬",
            "Static Analysis Not Run Yet",
            "Click <b>🔬 Run Static Analysis</b> above to inspect unused variables/parameters, unreachable code, call graphs, CFGs, cyclomatic complexity, snapshot diffs, and non-mutating optimization advice for <code>"
            + html.escape(active_file_label)
            + "</code>.",
        )
    elif sa_result.status == "blocked":
        st.warning(
            f"Static analysis halted at **{sa_result.compile_error_stage or 'Compilation Gate'}**: "
            f"{sa_result.compile_error_message or 'Source contains errors.'}"
        )
        if sa_result.compile_diagnostics:
            with st.expander(f"🔍 Compiler Blocker Details ({len(sa_result.compile_diagnostics)})", expanded=True):
                for cd in sa_result.compile_diagnostics:
                    ln = cd.get("line")
                    col = cd.get("column")
                    loc = f"Line {ln}, Col {col}" if ln and col else (f"Line {ln}" if ln else "No location")
                    st.error(f"[{cd.get('code', 'ERR')}] ({loc}) {cd.get('message', '')}")
    else:
        # A. Code Quality Overview (genuine counts, no misleading aggregate score)
        st.markdown("#### 📊 A. Code Quality Overview")
        ov_r1 = st.columns(5)
        with ov_r1[0]:
            st.metric("Total Findings", len(sa_result.findings))
        with ov_r1[1]:
            st.metric("Errors", sa_result.error_count)
        with ov_r1[2]:
            st.metric("Warnings", sa_result.warning_count)
        with ov_r1[3]:
            st.metric("Info Notices", sa_result.info_count)
        with ov_r1[4]:
            st.metric("Analyzed Rules & Functions", sa_result.analyzed_units_count)

        ov_r2 = st.columns(5)
        with ov_r2[0]:
            st.metric("Unused Vars / Params", sa_result.unused_variable_count)
        with ov_r2[1]:
            st.metric("Unused Functions", sa_result.unused_function_count)
        with ov_r2[2]:
            st.metric("Unreachable / Dead", sa_result.unreachable_count)
        with ov_r2[3]:
            st.metric("High Complexity Units", sa_result.high_complexity_count)
        with ov_r2[4]:
            avg_c_str = f"{sa_result.average_complexity:.2f}" if sa_result.complexity_metrics else "N/A"
            st.metric("Avg Cyclomatic Complexity", avg_c_str)

        # B. Findings Explorer (Search, Facet Filters, Sorting, Detail View, Go to Line)
        st.markdown("#### 🔎 B. Findings Explorer")
        all_sa_findings = list(sa_result.findings)
        if all_sa_findings:
            sev_opts = sorted({f.severity.value for f in all_sa_findings})
            cat_opts = sorted({f.category.value for f in all_sa_findings})
            unit_opts = sorted({f.unit_name for f in all_sa_findings})

            def _reset_sa_filters_cb(s_opts: List[str], c_opts: List[str], u_opts: List[str]) -> None:
                st.session_state["rf_sa_filter_sev"] = list(s_opts)
                st.session_state["rf_sa_filter_cat"] = list(c_opts)
                st.session_state["rf_sa_filter_unit"] = list(u_opts)
                st.session_state["rf_sa_search"] = ""
                st.session_state["rf_sa_sort"] = "Line Ascending"

            _sa_sync_token = f"{sa_result.source_fingerprint}:{len(all_sa_findings)}"
            if st.session_state.get("_rf_sa_filter_token") != _sa_sync_token:
                st.session_state["_rf_sa_filter_token"] = _sa_sync_token
                _reset_sa_filters_cb(sev_opts, cat_opts, unit_opts)
            else:
                st.session_state["rf_sa_filter_sev"] = [
                    v for v in st.session_state.get("rf_sa_filter_sev", sev_opts) if v in sev_opts
                ]
                st.session_state["rf_sa_filter_cat"] = [
                    v for v in st.session_state.get("rf_sa_filter_cat", cat_opts) if v in cat_opts
                ]
                st.session_state["rf_sa_filter_unit"] = [
                    v for v in st.session_state.get("rf_sa_filter_unit", unit_opts) if v in unit_opts
                ]

            sf_c1, sf_c2, sf_c3 = st.columns([4.4, 3.2, 2.4])
            with sf_c1:
                sa_search_q = st.text_input(
                    "Search Findings",
                    key="rf_sa_search",
                    placeholder="Search title, description, symbol, category...",
                )
            with sf_c2:
                sa_sort_label = st.selectbox(
                    "Sort By",
                    options=["Line Ascending", "Severity (High -> Low)", "Line Descending"],
                    key="rf_sa_sort",
                )
            with sf_c3:
                st.markdown("<div style='height: 1.7rem;'></div>", unsafe_allow_html=True)
                st.button(
                    "🧹 Clear Filters",
                    key="rf_sa_clear_filters_btn",
                    type="secondary",
                    width="stretch",
                    on_click=_reset_sa_filters_cb,
                    args=(sev_opts, cat_opts, unit_opts),
                )

            fc1, fc2, fc3 = st.columns(3)
            with fc1:
                sel_sevs = st.multiselect("Filter Severity", options=sev_opts, key="rf_sa_filter_sev")
            with fc2:
                sel_cats = st.multiselect("Filter Category", options=cat_opts, key="rf_sa_filter_cat")
            with fc3:
                sel_units = st.multiselect("Filter Rule / Function", options=unit_opts, key="rf_sa_filter_unit")

            _sort_map = {
                "Line Ascending": "line_asc",
                "Severity (High -> Low)": "severity_desc",
                "Line Descending": "line_desc",
            }
            filtered_findings = filter_and_sort_findings(
                all_sa_findings,
                query=sa_search_q,
                severities=sel_sevs,
                categories=sel_cats,
                units=sel_units,
                sort_by=_sort_map.get(sa_sort_label, "line_asc"),
            )

            st.caption(f"Showing **{len(filtered_findings)}** of **{len(all_sa_findings)}** static analysis finding(s).")
            if filtered_findings:
                f_rows = [
                    {
                        "ID": f.finding_id,
                        "Severity": f.severity.value,
                        "Category": f.category.value,
                        "Unit": f.unit_name,
                        "Line": str(f.line) if f.line is not None else "—",
                        "Col": str(f.column) if f.column is not None else "—",
                        "Title": f.title,
                        "Suggestion": f.suggestion or "—",
                    }
                    for f in filtered_findings
                ]
                st.dataframe(f_rows, width="stretch", hide_index=True)

                # Finding Detail View + Reliable Go to Line Navigation
                detail_map = {
                    f"{f.finding_id}: {f.title}" + (f" (Line {f.line})" if f.line is not None else " (No Line)"): f
                    for f in filtered_findings
                }
                nv1, nv2 = st.columns([3.6, 1.4])
                with nv1:
                    chosen_f_lbl = st.selectbox(
                        "Inspect Finding Detail / Highlight Line",
                        options=list(detail_map.keys()),
                        key="rf_sa_jump_select",
                    )
                    chosen_f = detail_map[chosen_f_lbl]
                with nv2:
                    st.markdown("<div style='height: 1.7rem;'></div>", unsafe_allow_html=True)
                    if st.button(
                        "📍 Go to Line" if chosen_f.line is not None else "📍 Inspect Unit",
                        key="rf_sa_jump_btn",
                        type="secondary",
                        width="stretch",
                    ):
                        _navigate_to_diagnostic_target(
                            sa_result.source_filename,
                            chosen_f.line,
                            chosen_f.column,
                            "source",
                        )
                        st.rerun()

                loc_det = (
                    f"Line {chosen_f.line}, Col {chosen_f.column}"
                    if (chosen_f.line and chosen_f.column)
                    else (f"Line {chosen_f.line}" if chosen_f.line else "Location unavailable")
                )
                render_html(
                    f"""
                    <div class="rf-diag-card" style="border-left-color: var(--accent-primary); border-color: var(--border-color);">
                        <div class="rf-diag-header">
                            <span class="rf-diag-code">[{html.escape(chosen_f.finding_id)} • {html.escape(chosen_f.severity.value)}]</span>
                            <span class="rf-diag-loc">{html.escape(chosen_f.category.value)} • {html.escape(chosen_f.unit_name)} • {html.escape(loc_det)}</span>
                        </div>
                        <div class="rf-diag-msg">{html.escape(chosen_f.title)}</div>
                        <div style="font-size: 0.8rem; color: var(--text-secondary); margin-top: 0.2rem;">{html.escape(chosen_f.description)}</div>
                        {"<div class='rf-diag-suggestion'>💡 <b>Suggested Correction:</b> " + html.escape(chosen_f.suggestion) + "</div>" if chosen_f.suggestion else ""}
                    </div>
                    """
                )
            else:
                st.info("No findings match the selected search/filter criteria.")
        else:
            st.success("Clean Static Analysis — zero unused variables, unreachable code, unused functions, or elevated complexity warnings detected.")

        # C. Complexity Heatmap & Distribution
        st.markdown("#### 🔥 C. Cyclomatic Complexity Heatmap & Distribution")
        st.caption(
            f"Metric: Base `1` + `IF` + `ELSE IF` + `WHILE`"
            + (" + `AND`/`OR`" if sa_bool_ops else "")
            + f" • Project-Defined Thresholds: Low <= {sa_result.thresholds.low_max}, Moderate <= {sa_result.thresholds.moderate_max}, High <= {sa_result.thresholds.high_max}"
        )
        if sa_result.complexity_metrics:
            peak_c = sa_result.max_complexity
            comp_rows = [
                {
                    "Unit": f"★ {m.unit_name}" if (m.complexity == peak_c and peak_c > 1) else m.unit_name,
                    "Kind": m.unit_kind,
                    "Complexity": m.complexity,
                    "Classification": m.classification,
                    "Decisions": m.decision_points,
                    "IF": m.if_count,
                    "ELSE IF": m.elif_count,
                    "WHILE": m.while_count,
                    "AND/OR": m.boolean_operator_count,
                    "Max Nesting": m.max_nesting_depth,
                }
                for m in sorted(sa_result.complexity_metrics, key=lambda x: (-x.complexity, x.unit_name))
            ]
            st.dataframe(comp_rows, width="stretch", hide_index=True)

            hm_c1, hm_c2 = st.columns(2)
            with hm_c1:
                st.caption("Complexity Heatmap by Rule / Function")
                hm_df = pd.DataFrame(
                    [
                        {
                            "Unit": m.unit_name,
                            "Complexity": m.complexity,
                            "Decisions": m.decision_points,
                            "Classification": m.classification,
                        }
                        for m in sa_result.complexity_metrics
                    ]
                )
                hm_chart = (
                    alt.Chart(hm_df)
                    .mark_bar(cornerRadiusTopRight=4, cornerRadiusBottomRight=4)
                    .encode(
                        y=alt.Y("Unit:N", sort="-x", title="Rule / Function"),
                        x=alt.X("Complexity:Q", title="Cyclomatic Complexity"),
                        color=alt.Color(
                            "Classification:N",
                            scale=alt.Scale(
                                domain=["Low", "Moderate", "High", "Very High"],
                                range=["#34D399", "#38BDF8", "#FBBF24", "#F87171"],
                            ),
                        ),
                        tooltip=["Unit:N", "Complexity:Q", "Decisions:Q", "Classification:N"],
                    )
                    .properties(height=max(180, min(320, len(hm_df) * 34 + 50)))
                    .configure_axis(labelColor=_sa_alt_text, titleColor=_sa_alt_text, gridColor=_sa_alt_grid)
                    .configure_legend(labelColor=_sa_alt_text, titleColor=_sa_alt_text)
                )
                st.altair_chart(hm_chart, width="stretch")

            with hm_c2:
                st.caption("Complexity Band Distribution")
                band_order = ["Low", "Moderate", "High", "Very High"]
                band_counts = [
                    {
                        "Band": b_name,
                        "Units": sum(1 for m in sa_result.complexity_metrics if m.classification == b_name),
                    }
                    for b_name in band_order
                ]
                dist_chart = (
                    alt.Chart(pd.DataFrame(band_counts))
                    .mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4)
                    .encode(
                        x=alt.X("Band:N", sort=band_order, title="Project-Defined Classification"),
                        y=alt.Y("Units:Q", title="Analyzed Unit Count", axis=alt.Axis(tickMinStep=1)),
                        color=alt.Color(
                            "Band:N",
                            scale=alt.Scale(
                                domain=band_order,
                                range=["#34D399", "#38BDF8", "#FBBF24", "#F87171"],
                            ),
                            legend=None,
                        ),
                        tooltip=["Band:N", "Units:Q"],
                    )
                    .properties(height=230)
                    .configure_axis(labelColor=_sa_alt_text, titleColor=_sa_alt_text, gridColor=_sa_alt_grid)
                )
                st.altair_chart(dist_chart, width="stretch")
        else:
            st.info("No rules or functions found to compute complexity metrics.")

        # D. Function Dependency & Control-Flow Explorer
        st.markdown("#### 🔗 D. Function Dependency & Control-Flow Explorer")
        d_left, d_right = st.columns(2)
        with d_left:
            st.caption("Function Fan-In / Fan-Out Dependency Matrix")
            if sa_result.functions:
                hub_rows = compute_function_hub_metrics(sa_result.functions, sa_result.call_edges)
                fn_table_rows = [
                    {
                        "Function": r["name"],
                        "Line": str(r["line"]),
                        "Fan-In (Callers)": r["incoming_calls"],
                        "Fan-Out (Calls)": r["total_outgoing_targets"],
                        "Status": (
                            "Unused"
                            if r["is_unused"]
                            else ("High Callers" if r["high_fan_in"] else "Active")
                        ),
                        "Recursive": "Yes" if r["is_recursive"] else "No",
                        "Targets": ", ".join(r["outgoing_targets"]) if r["outgoing_targets"] else "None",
                    }
                    for r in hub_rows
                ]
                st.dataframe(fn_table_rows, width="stretch", hide_index=True)

                high_in = [r["name"] for r in hub_rows if r["high_fan_in"]]
                high_out = [r["name"] for r in hub_rows if r["high_fan_out"]]
                if high_in or high_out:
                    st.caption(
                        f"Hub Insights: High Fan-In (>=2 callers): `{', '.join(high_in) or 'None'}` • "
                        f"High Fan-Out (>=2 targets): `{', '.join(high_out) or 'None'}`"
                    )
            else:
                st.info("No user-defined functions declared in this program.")

            if sa_result.call_edges:
                st.caption("Directed Call Edges (User & Built-in)")
                edge_rows = [
                    {
                        "Caller": f"{e.caller_kind}:{e.caller_name}",
                        "Callee": e.callee_name,
                        "Kind": "Built-in" if e.is_builtin else "User Function",
                        "Line": str(e.line),
                    }
                    for e in sa_result.call_edges
                ]
                st.dataframe(edge_rows, width="stretch", hide_index=True)

        with d_right:
            st.caption("Control-Flow Graph (CFG) Explorer")
            if sa_result.cfgs:
                cfg_map = {f"{c.unit_kind}: {c.unit_name}": c for c in sa_result.cfgs}
                chosen_cfg_lbl = st.selectbox(
                    "Inspect Unit CFG",
                    options=list(cfg_map.keys()),
                    key="rf_sa_cfg_unit_select",
                )
                chosen_cfg = cfg_map[chosen_cfg_lbl]
                st.caption(
                    f"Decisions: **{chosen_cfg.decision_points}** • Loops: **{chosen_cfg.loop_count}** • "
                    f"Return Paths: **{chosen_cfg.return_paths}** • Max Nesting: **{chosen_cfg.max_nesting_depth}**"
                )
                cfg_html_str, cfg_was_trunc = render_cfg_flow_html(chosen_cfg)
                if cfg_was_trunc:
                    st.info(f"CFG graph view capped at {len(chosen_cfg.blocks[:24])} blocks for readability (full edge table below).")
                render_html(cfg_html_str)

                with st.expander(f"🧱 CFG Transitions & Basic Blocks ({len(chosen_cfg.blocks)} blocks, {len(chosen_cfg.edges)} edges)", expanded=False):
                    cfg_edge_rows = [
                        {"From": e.source_id, "Edge": e.label, "To": e.target_id}
                        for e in chosen_cfg.edges
                    ]
                    st.dataframe(cfg_edge_rows, width="stretch", hide_index=True)
                    block_rows = [
                        {
                            "Block": b.block_id,
                            "Kind": b.kind,
                            "Label": b.label,
                            "Line": str(b.line_start) if b.line_start is not None else "—",
                            "Stmts": b.statement_count,
                        }
                        for b in chosen_cfg.blocks
                    ]
                    st.dataframe(block_rows, width="stretch", hide_index=True)
                    mermaid_txt, _ = build_cfg_mermaid(chosen_cfg)
                    st.code(mermaid_txt, language="text")
            else:
                st.info("No control-flow units available.")

        # E. Optimization Suggestions Grouped by Category & Severity
        st.markdown("#### 💡 E. Optimization & Refactoring Suggestions (Grouped)")
        opt_suggestions = [
            f for f in all_sa_findings if f.category == FindingCategory.OPTIMIZATION_SUGGESTION
        ]
        if opt_suggestions:
            grouped_sugs: Dict[tuple[str, str], List[Any]] = {}
            for sug in opt_suggestions:
                grouped_sugs.setdefault((sug.category.value, sug.severity.value), []).append(sug)
            for (g_cat, g_sev), g_items in grouped_sugs.items():
                with st.expander(f"📌 {g_cat} • {g_sev} ({len(g_items)} item(s))", expanded=True):
                    for sug in g_items:
                        loc_str = (
                            f"Line {sug.line}, Col {sug.column}"
                            if (sug.line and sug.column)
                            else (f"Line {sug.line}" if sug.line else "General")
                        )
                        render_html(
                            f"""
                            <div class="rf-diag-card" style="border-left-color: var(--accent-secondary); border-color: var(--border-color);">
                                <div class="rf-diag-header">
                                    <span class="rf-diag-code" style="color: var(--accent-secondary); border-color: var(--accent-secondary); background: var(--accent-secondary-soft);">[{html.escape(sug.finding_id)} • {html.escape(g_sev)}]</span>
                                    <span class="rf-diag-loc">Unit: {html.escape(sug.unit_name)} • {html.escape(loc_str)}</span>
                                </div>
                                <div class="rf-diag-msg">{html.escape(sug.title)}</div>
                                <div style="font-size: 0.78rem; color: var(--text-secondary); margin-top: 0.25rem;">{html.escape(sug.description)}</div>
                                {"<div class='rf-diag-suggestion'>💡 <b>Consider:</b> " + html.escape(sug.suggestion) + "</div>" if sug.suggestion else ""}
                            </div>
                            """
                        )
        else:
            st.info("No optimization or control-flow refactoring suggestions were triggered for this file.")

        # F. Session Analysis History & Snapshot Comparison
        st.markdown("#### 🕒 F. Session Analysis History & Snapshot Comparison")
        passed_hist = [h for h in st.session_state.get("rf_static_analysis_history", []) if h.result.status == "passed"]
        if passed_hist:
            sh_c1, sh_c2 = st.columns([3.2, 1.8])
            with sh_c1:
                hist_sa_rows = [
                    {
                        "Run ID": h.run_id,
                        "Project": h.project_name,
                        "File": h.source_filename,
                        "Timestamp": h.timestamp,
                        "Findings": len(h.result.findings),
                        "Avg Complexity": h.result.average_complexity,
                        "Fingerprint": h.source_fingerprint[:10],
                    }
                    for h in passed_hist
                ]
                st.dataframe(hist_sa_rows, width="stretch", hide_index=True)
            with sh_c2:
                if st.button("🗑️ Clear Analysis History", key="rf_sa_clear_hist_btn", type="secondary", width="stretch"):
                    st.session_state["rf_sa_confirm_clear_hist"] = True

            if st.session_state.get("rf_sa_confirm_clear_hist"):
                st.warning("Confirm clearing all session static analysis history snapshots?")
                sch1, sch2, _ = st.columns([2.2, 1.8, 6.0])
                with sch1:
                    if st.button("Confirm Clear History", key="rf_sa_confirm_clear_hist_btn", type="primary", width="stretch"):
                        st.session_state["rf_static_analysis_history"] = []
                        st.session_state["rf_sa_confirm_clear_hist"] = False
                        st.rerun()
                with sch2:
                    if st.button("Cancel", key="rf_sa_cancel_clear_hist_btn", type="secondary", width="stretch"):
                        st.session_state["rf_sa_confirm_clear_hist"] = False
                        st.rerun()

            if len(passed_hist) >= 2:
                cmp_labels = {
                    f"{h.run_id} • {h.source_filename} ({h.timestamp}, {len(h.result.findings)} findings)": h
                    for h in passed_hist
                }
                label_keys = list(cmp_labels.keys())
                cp1, cp2, cp3 = st.columns([3.6, 3.6, 2.8])
                with cp1:
                    base_sel_lbl = st.selectbox("Baseline Snapshot", options=label_keys, index=1, key="rf_sa_cmp_base")
                with cp2:
                    cur_sel_lbl = st.selectbox("Target Snapshot", options=label_keys, index=0, key="rf_sa_cmp_cur")
                with cp3:
                    st.markdown("<div style='height: 1.7rem;'></div>", unsafe_allow_html=True)
                    allow_cross_file = st.checkbox("Allow Different File Diff", value=False, key="rf_sa_allow_cross_file")

                base_ent = cmp_labels[base_sel_lbl]
                cur_ent = cmp_labels[cur_sel_lbl]
                sa_comparison_for_report = compare_analysis_snapshots(
                    base_ent.result,
                    cur_ent.result,
                    baseline_id=base_ent.run_id,
                    current_id=cur_ent.run_id,
                    allow_cross_file_comparison=bool(allow_cross_file),
                )
                if sa_comparison_for_report.mismatch_warning:
                    st.warning(sa_comparison_for_report.mismatch_warning)
                if sa_comparison_for_report.comparable:
                    cd1, cd2, cd3 = st.columns(3)
                    with cd1:
                        st.metric("New Findings", len(sa_comparison_for_report.new_findings))
                    with cd2:
                        st.metric("Resolved Findings", len(sa_comparison_for_report.resolved_findings))
                    with cd3:
                        st.metric("Unchanged Findings", len(sa_comparison_for_report.unchanged_findings))
                    if sa_comparison_for_report.complexity_deltas:
                        delta_rows = [
                            {
                                "Unit": f"{d['unit_kind']}: {d['unit_name']}",
                                "Before": str(d["before"]) if d["before"] is not None else "—",
                                "After": str(d["after"]) if d["after"] is not None else "—",
                                "Delta": f"{d['delta']:+d}" if d["delta"] is not None else "New/Removed",
                            }
                            for d in sa_comparison_for_report.complexity_deltas
                        ]
                        st.dataframe(delta_rows, width="stretch", hide_index=True)
        else:
            st.caption("Session analysis history records runs for side-by-side comparison during this session.")

        # G. Detailed Reports (JSON & Markdown Downloads)
        st.markdown("#### 📥 G. Detailed Static Analysis Reports")
        sa_json_text = format_static_analysis_json(sa_result, comparison=sa_comparison_for_report)
        sa_md_text = format_static_analysis_markdown(sa_result, comparison=sa_comparison_for_report)
        sa_stem = sanitize_export_stem(sa_result.source_filename)

        dl1, dl2 = st.columns(2)
        with dl1:
            st.download_button(
                label="⬇️ Download JSON Report (.json)",
                data=sa_json_text.encode("utf-8"),
                file_name=f"{sa_stem}_static_analysis.json",
                mime="application/json",
                key="rf_sa_dl_json_btn",
                type="secondary",
                width="stretch",
            )
        with dl2:
            st.download_button(
                label="⬇️ Download Markdown Report (.md)",
                data=sa_md_text.encode("utf-8"),
                file_name=f"{sa_stem}_static_analysis.md",
                mime="text/markdown",
                key="rf_sa_dl_md_btn",
                type="secondary",
                width="stretch",
            )

        with st.expander("📄 Preview Static Analysis Markdown Report", expanded=False):
            st.code(sa_md_text, language="markdown")

"""Streamlit User Interface for RuleFlow Compiler Studio.

A sleek, dark IDE-inspired developer workbench for the RuleFlow Compiler,
visualizing the complete pipeline from source code to TAC virtual machine execution.
"""

import html
import json
import os
from pathlib import Path
from typing import Dict, Any, List, Optional
import streamlit as st

from ruleflow.lexer import Lexer, LexerError
from ruleflow.parser import Parser, ParserError
from ruleflow.semantic import SemanticAnalyzer, SemanticError
from ruleflow.ir import IRGenerator
from ruleflow.optimizer import Optimizer
from ruleflow.codegen import CodeGenerator
from ruleflow.execution import Executor, ExecutionError
from ruleflow.diagnostics import (
    DiagnosticFormatter,
    DiagnosticReporter,
    DiagnosticSeverity,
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

[data-testid="stCodeBlock"] pre code,
[data-testid="stCodeBlock"] pre *,
[data-testid="stCodeBlock"] .token {{
    background-color: transparent !important;
    color: var(--text-primary) !important;
    border: none !important;
}}

[data-testid="stCodeBlock"] pre code {{
    padding: 0 !important;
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
    transition: border-color 0.18s ease, transform 0.18s ease, background-color 0.2s ease;
}}

.rf-arch-node:hover {{
    transform: translateY(-2px);
    border-color: var(--border-strong);
}}

.rf-arch-node.state-passed {{
    border-color: var(--color-success-border);
    background: linear-gradient(180deg, var(--color-success-soft) 0%, var(--bg-secondary) 100%);
}}

.rf-arch-node.state-running,
.rf-arch-node.state-active {{
    border-color: var(--accent-secondary) !important;
    background: linear-gradient(180deg, var(--accent-secondary-soft) 0%, var(--bg-secondary) 100%);
    animation: rf-node-pulse 1.2s ease-in-out infinite;
}}

.rf-arch-node.state-failed {{
    border-color: var(--color-error-border);
    background: linear-gradient(180deg, var(--color-error-soft) 0%, var(--bg-secondary) 100%);
}}

.rf-arch-node.state-skipped {{
    opacity: 0.55;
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

/* 12. Responsive Breakpoints */
@media (max-width: 1180px) {{
    .rf-kpi-grid {{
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
    .rf-kpi-grid {{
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


def build_architecture_pipeline_html(
    pipeline_res: Optional[Dict[str, Any]],
    source_text: str,
    active_stage: Optional[int] = None,
) -> str:
    """Build the connected 9-node compiler architecture HTML and progress telemetry."""
    raw_failed = pipeline_res.get("failed_stage") if pipeline_res else None
    effective_failed = raw_failed
    if (
        effective_failed is None
        and pipeline_res is not None
        and pipeline_res.get("execution_result") is not None
        and pipeline_res["execution_result"].status not in ("success", "ready")
    ):
        effective_failed = 6

    compile_only_mode = (
        pipeline_res is not None
        and effective_failed is None
        and active_stage is None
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
        elif compile_only_mode:
            conn_cls = "conn-passed" if conn_idx < 6 else "conn-pending"
        else:
            conn_cls = "conn-passed"

        return (
            f'<div class="rf-arch-connector {conn_cls}">'
            f'<div class="rf-conn-track"><div class="rf-conn-fill"></div><div class="rf-conn-pulse"></div></div>'
            f'<div class="rf-conn-head"></div>'
            f'</div>'
        )

    def make_node(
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
        return (
            f'<div class="rf-arch-node {state_cls}" title="{safe_tip}">'
            f'<div class="rf-arch-icon-wrap">{icon_svg}</div>'
            f'<div class="rf-arch-node-num">{label_top}</div>'
            f'<div class="rf-arch-node-name">{safe_name}</div>'
            f'<div class="rf-arch-node-desc">{safe_desc}</div>'
            f'<div><span class="rf-arch-node-pill {pill_cls}"><span class="rf-pill-dot"></span>{pill_text}</span></div>'
            f'</div>'
        )

    parts: List[str] = []

    # Node 0: INPUT - Source Code
    has_src = bool(source_text and source_text.strip())
    src_state = "state-passed" if has_src else "state-skipped"
    src_pill_cls = "rf-pill-passed" if has_src else "rf-pill-skipped"
    src_pill_text = "READY" if has_src else "EMPTY"
    src_lines = len(source_text.strip().splitlines()) if has_src else 0
    parts.append(
        make_node(
            "INPUT",
            "Source Code",
            f"{src_lines} line(s) DSL" if has_src else "No code loaded",
            "Raw RuleFlow DSL source code passed into the compilation pipeline.",
            ARCH_SVG_ICONS["input"],
            src_state,
            src_pill_cls,
            src_pill_text,
        )
    )

    # Nodes 1..7: Stages 01..07
    for idx in range(7):
        parts.append(make_connector(idx))

        if active_stage is not None:
            if idx < active_stage:
                cls_state, pill_cls, pill_text = "state-passed", "rf-pill-passed", "✓ PASS"
            elif idx == active_stage:
                cls_state, pill_cls, pill_text = "state-running", "rf-pill-running", "RUNNING"
            else:
                cls_state, pill_cls, pill_text = "state-pending", "rf-pill-pending", "IDLE"
        elif pipeline_res is None:
            cls_state, pill_cls, pill_text = "state-pending", "rf-pill-pending", "IDLE"
        elif effective_failed is not None:
            if idx < effective_failed:
                cls_state, pill_cls, pill_text = "state-passed", "rf-pill-passed", "✓ PASS"
            elif idx == effective_failed:
                cls_state, pill_cls, pill_text = "state-failed", "rf-pill-failed", "✕ FAIL"
            else:
                cls_state, pill_cls, pill_text = "state-skipped", "rf-pill-skipped", "SKIPPED"
        elif compile_only_mode and idx == 6:
            cls_state, pill_cls, pill_text = "state-pending", "rf-pill-pending", "IDLE"
        else:
            cls_state, pill_cls, pill_text = "state-passed", "rf-pill-passed", "✓ PASS"

        parts.append(
            make_node(
                f"STAGE 0{idx + 1}",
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
    if active_stage is not None or pipeline_res is None or compile_only_mode:
        out_state, out_pill_cls, out_pill_text = "state-pending", "rf-pill-pending", "PENDING"
    elif effective_failed is not None:
        out_state, out_pill_cls, out_pill_text = "state-skipped", "rf-pill-failed", "BLOCKED"
    elif pipeline_res.get("execution_result") is not None:
        exec_res = pipeline_res["execution_result"]
        if exec_res.status in ("success", "ready"):
            out_state, out_pill_cls, out_pill_text = "state-passed", "rf-pill-passed", "✓ READY"
        else:
            out_state, out_pill_cls, out_pill_text = "state-failed", "rf-pill-failed", "✕ ERR"
    else:
        out_state, out_pill_cls, out_pill_text = "state-passed", "rf-pill-passed", "✓ READY"

    parts.append(
        make_node(
            "OUTPUT",
            "Final Output",
            "Result & VM trace",
            "Final evaluated rule outputs, runtime environment snapshot, and disassembled VM trace.",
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
    elif compile_only_mode:
        completed_stages = 6
        progress_pct = round((6 / 7) * 100)
        current_stage_label = "Compiled (Stage 07 Pending)"
        final_status_label, prog_cls, dot_cls = "COMPILED", "prog-passed", "passed"
    else:
        completed_stages = 7
        progress_pct = 100
        exec_res = pipeline_res.get("execution_result")
        if exec_res is not None and exec_res.status == "ready":
            current_stage_label = "Verified (No Executable Rules)"
        else:
            current_stage_label = "All Stages Completed"
        final_status_label, prog_cls, dot_cls = "COMPLETED", "prog-passed", "passed"

    nodes_str = "".join(parts)
    return (
        f'<div class="rf-arch-wrapper">'
        f'<div class="rf-arch-title-bar">'
        f'<div class="rf-arch-heading-group">'
        f'<span class="rf-arch-title-dot {dot_cls}"></span>'
        f'<span class="rf-arch-title-text">Compiler Pipeline Architecture</span>'
        f'<span class="rf-arch-subtitle-chip">9-Stage End-to-End Flow</span>'
        f'</div>'
        f'<div class="rf-arch-telemetry">'
        f'<span class="rf-telemetry-chip"><span class="rf-telemetry-label">Stages</span><span class="rf-telemetry-val">{completed_stages} / 7</span></span>'
        f'<span class="rf-telemetry-chip"><span class="rf-telemetry-label">Progress</span><span class="rf-telemetry-val">{progress_pct}%</span></span>'
        f'<span class="rf-telemetry-chip"><span class="rf-telemetry-label">Current</span><span class="rf-telemetry-val">{html.escape(current_stage_label)}</span></span>'
        f'<span class="rf-telemetry-chip"><span class="rf-telemetry-label">Status</span><span class="rf-telemetry-val">{final_status_label}</span></span>'
        f'</div>'
        f'</div>'
        f'<div class="rf-arch-pipeline">{nodes_str}</div>'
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
# Session State Initialization & Sidebar
# -------------------------------------------------------------
if "pipeline_results" not in st.session_state:
    st.session_state["pipeline_results"] = None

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
    st.session_state["pipeline_results"] = None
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

with st.sidebar.expander("🏷️ External Variable Types", expanded=bool(default_inputs)):
    st.caption("Declared input types (`name: TYPE`), one per line.")
    inputs_text = st.text_area(
        "Input Types",
        value=default_inputs,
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

with st.sidebar.expander("🎮 Runtime Input Values", expanded=bool(default_values_text)):
    st.caption("Injected values for VM (`name = value`), one per line.")
    runtime_values_input = st.text_area(
        "Runtime Values",
        value=default_values_text,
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
failed_stage_idx = pipeline_results.get("failed_stage") if pipeline_results else None
if (
    failed_stage_idx is None
    and pipeline_results is not None
    and pipeline_results.get("execution_result") is not None
    and pipeline_results["execution_result"].status not in ("success", "ready")
):
    failed_stage_idx = 6

compile_only_flag = (
    pipeline_results is not None
    and failed_stage_idx is None
    and pipeline_results.get("execution_result") is None
    and pipeline_results.get("target_code") is not None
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
    elif compile_only_flag and idx == 6:
        item_cls, dot_cls, state_lbl = "", "pending", "Pending"
    else:
        item_cls, dot_cls, state_lbl = "is-passed", "passed", "Pass"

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
active_file_label = selected_example_name if selected_example_name != "Custom Program" else "custom_rule.rf"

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

if editor_view_mode == "✏️ Interactive Editor":
    source_code = st.text_area(
        "RuleFlow DSL Source Code",
        height=editor_height,
        key="rf_source_code",
        label_visibility="collapsed",
        help="Enter RuleFlow DSL code to pass through the compiler pipeline.",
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
            help="Enter RuleFlow DSL code to pass through the compiler pipeline.",
        )
    with col_prev:
        st.caption("✨ Syntax Highlighting & Line Numbers")
        render_html(
            highlight_ruleflow_html(
                source_code,
                max_height=editor_height,
                min_height=editor_height,
                theme=active_theme,
            )
        )
else:  # Syntax View
    render_html(
        highlight_ruleflow_html(
            st.session_state.get("rf_source_code", default_code),
            max_height=editor_height,
            theme=active_theme,
        )
    )
    with st.expander("✏️ Open Editable Plain-Text Input"):
        source_code = st.text_area(
            "RuleFlow DSL Source Code",
            height=max(180, editor_height - 70),
            key="rf_source_code",
            label_visibility="collapsed",
        )

is_source_modified = source_code != default_code
editor_line_count = len(source_code.splitlines()) if source_code else 0
editor_char_count = len(source_code)
modified_pill_html = '<span class="rf-editor-dirty-pill">Modified</span>' if is_source_modified else ""
render_html_into(
    chrome_placeholder,
    f"""
    <div class="rf-editor-chrome">
        <div class="rf-editor-tab-active">
            <span class="rf-editor-dot"></span>
            <span>{html.escape(active_file_label)}</span>
            {modified_pill_html}
        </div>
        <div class="rf-editor-meta">RuleFlow DSL • UTF-8 • {editor_line_count} line(s) • {editor_char_count} chars • {editor_height}px</div>
    </div>
    """,
)

with copy_popover:
    st.caption(f"Copyable buffer for `{active_file_label}` ({editor_line_count} lines, {editor_char_count} chars)")
    st.code(source_code, language="text")

# -------------------------------------------------------------
# Compiler Action Controls
# Preserve button[0]=Run Pipeline, button[1]=Reset State, button[2]=Compile Only for UI tests
# -------------------------------------------------------------
btn_col1, btn_col2, btn_col3, btn_col4, btn_spacer = st.columns([2.3, 1.5, 1.9, 1.7, 2.6])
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


with btn_col4:
    st.button(
        "↩️ Reset Editor",
        type="secondary",
        disabled=(not is_source_modified and pipeline_results is None),
        width="stretch",
        on_click=_reset_editor_callback,
        args=(default_code,),
        help="Restore editor source code to the selected example default and clear stale results.",
    )

if clear_btn:
    st.session_state["pipeline_results"] = None
    st.rerun()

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
arch_placeholder = st.empty()
render_html_into(
    arch_placeholder,
    build_architecture_pipeline_html(pipeline_results, active_source_text),
)

# -------------------------------------------------------------
# Compiler Execution Logic
# -------------------------------------------------------------
if compile_and_run_btn or compile_only_btn:
    run_vm = bool(compile_and_run_btn)
    results: Dict[str, Any] = {
        "source_code": source_code,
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
        "execution_result": None,
    }

    with st.spinner("Running RuleFlow compilation pipeline..."):
        try:
            # Stage 0: Lexical Analysis
            try:
                render_html_into(arch_placeholder, build_architecture_pipeline_html(results, source_code, active_stage=0))
                lexer = Lexer(source_code)
                tokens = lexer.tokenize()
                results["tokens"] = tokens
            except LexerError as err:
                results["failed_stage"] = 0
                results["error_message"] = str(err)
                results["diagnostics"] = [err.diagnostic]
                raise

            # Stage 1: Syntax Analysis (Parser)
            try:
                render_html_into(arch_placeholder, build_architecture_pipeline_html(results, source_code, active_stage=1))
                parser = Parser(tokens, source_code=source_code, recovery=True)
                ast = parser.parse()
                results["ast"] = ast
            except ParserError as err:
                results["failed_stage"] = 1
                results["error_message"] = str(err)
                diags = getattr(err, "diagnostics", [err.diagnostic])
                results["diagnostics"] = diags
                raise

            # Stage 2: Semantic Analysis & Scoping
            try:
                render_html_into(arch_placeholder, build_architecture_pipeline_html(results, source_code, active_stage=2))
                analyzer = SemanticAnalyzer(
                    ast, input_types=input_types, source_code=source_code, recovery=True
                )
                analyzer.analyze()
                results["symbol_tables"] = {
                    name: table.to_dict() for name, table in analyzer.symbol_tables.items()
                }
                results["symbol_table"] = analyzer.symbol_table
            except SemanticError as err:
                results["failed_stage"] = 2
                results["error_message"] = str(err)
                diags = getattr(err, "diagnostics", [err.diagnostic])
                results["diagnostics"] = diags
                raise

            # Stage 3: Intermediate Code Generation
            try:
                render_html_into(arch_placeholder, build_architecture_pipeline_html(results, source_code, active_stage=3))
                ir_gen = IRGenerator(ast)
                ir_instructions = ir_gen.generate()
                results["ir_instructions"] = ir_instructions
            except Exception as err:
                results["failed_stage"] = 3
                results["error_message"] = str(err)
                raise

            # Stage 4: Code Optimization
            try:
                render_html_into(arch_placeholder, build_architecture_pipeline_html(results, source_code, active_stage=4))
                opt_reporter = DiagnosticReporter(source_code=source_code)
                optimizer = Optimizer(ir_instructions, reporter=opt_reporter)
                optimized_ir = optimizer.optimize()
                results["optimized_ir"] = optimized_ir
                results["optimization_log"] = optimizer.get_log()
                results["optimization_warnings"] = opt_reporter.get_warnings()
            except Exception as err:
                results["failed_stage"] = 4
                results["error_message"] = str(err)
                raise

            # Stage 5: Target Code Generation
            try:
                render_html_into(arch_placeholder, build_architecture_pipeline_html(results, source_code, active_stage=5))
                codegen = CodeGenerator(optimized_ir)
                target_code = codegen.generate()
                results["target_code"] = target_code
            except Exception as err:
                results["failed_stage"] = 5
                results["error_message"] = str(err)
                raise

            # Stage 6: Rule Execution (Skipped when Compile Only is clicked)
            if run_vm:
                try:
                    render_html_into(arch_placeholder, build_architecture_pipeline_html(results, source_code, active_stage=6))
                    executor = Executor(target_code, symbol_table=analyzer.symbol_table)
                    execution_result = executor.execute(runtime_inputs)
                    results["execution_result"] = execution_result
                    if execution_result.status == "failed" and execution_result.diagnostic:
                        results["failed_stage"] = 6
                        results["error_message"] = execution_result.error or str(execution_result.message)
                        results["diagnostics"] = [execution_result.diagnostic]
                except ExecutionError as err:
                    results["failed_stage"] = 6
                    results["error_message"] = str(err)
                    results["diagnostics"] = [err.diagnostic]
                    raise
                except Exception as err:
                    results["failed_stage"] = 6
                    results["error_message"] = str(err)
                    raise

        except Exception:
            pass

    render_html_into(arch_placeholder, build_architecture_pipeline_html(results, source_code))
    st.session_state["pipeline_results"] = results
    st.rerun()

# -------------------------------------------------------------
# Diagnostics Panel
# -------------------------------------------------------------
pipeline_results = st.session_state.get("pipeline_results")
diagnostics = pipeline_results.get("diagnostics", []) if pipeline_results else []
failed_stage = pipeline_results.get("failed_stage") if pipeline_results else None
error_message = pipeline_results.get("error_message") if pipeline_results else None

if failed_stage is not None or diagnostics:
    total_errors = sum(1 for d in diagnostics if d.severity == DiagnosticSeverity.ERROR)
    total_warnings = sum(1 for d in diagnostics if d.severity == DiagnosticSeverity.WARNING)
    if not diagnostics and failed_stage is not None:
        total_errors = 1

    st.markdown(
        f"**⚠️ Compiler Diagnostics:** `{total_errors} Error(s)` • `{total_warnings} Warning(s)`"
    )

    for idx, diag in enumerate(diagnostics, start=1):
        line_str = f"Line {diag.line}" if diag.line is not None else "Line ?"
        col_str = f"Col {diag.column}" if diag.column is not None else "Col ?"
        loc_str = f"{line_str}, {col_str}"
        cat_name = diag.category.value if diag.category else "Compiler Diagnostic"
        safe_msg = html.escape(str(diag.message))
        safe_sug = html.escape(str(diag.suggestion)) if diag.suggestion else ""

        diag_card_html = f"""
        <div class="rf-diag-card">
            <div class="rf-diag-header">
                <span class="rf-diag-code">[{html.escape(str(diag.code))}]</span>
                <span class="rf-diag-loc">{html.escape(str(cat_name))} • {html.escape(loc_str)} • {html.escape(str(diag.severity.value))}</span>
            </div>
            <div class="rf-diag-msg">{safe_msg}</div>
            {"<div class='rf-diag-suggestion'>💡 <b>Suggested Correction:</b> " + safe_sug + "</div>" if safe_sug else ""}
        </div>
        """
        render_html(diag_card_html)

        caret_text = DiagnosticFormatter.format(diag, source_code=active_source_text)
        with st.expander(f"🔍 Source Context & Caret Highlight ([{diag.code}] #{idx})", expanded=True):
            st.code(caret_text, language="text")

elif pipeline_results is not None and failed_stage is None:
    opt_warnings = pipeline_results.get("optimization_warnings", [])
    warn_suffix = f" • {len(opt_warnings)} Optimization Notice(s)" if opt_warnings else ""
    render_html(
        f"""
        <div class="rf-diag-clean-state">
            <span style="font-size: 1.25rem;">🛡️</span>
            <div>
                <span style="font-weight: 700; color: var(--color-success); font-size: 0.86rem;">Clean Compilation — Zero Diagnostics</span>
                <span style="color: var(--text-secondary); font-size: 0.77rem; margin-left: 0.5rem;">0 Errors • 0 Warnings{html.escape(warn_suffix)} • Verified tokens, syntax tree, scopes, and types.</span>
            </div>
        </div>
        """
    )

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
    elif compile_only_flag and stage_idx == 6:
        status_suffix = "○"
    else:
        status_suffix = "✓"
    return f"{icon} 0{stage_idx + 1}. {short_name}  {status_suffix}"


tab_labels = [
    get_tab_title(0, "🔤", "Lexer"),
    get_tab_title(1, "🌳", "Parser"),
    get_tab_title(2, "🛡️", "Semantics"),
    get_tab_title(3, "⚙️", "IR Gen"),
    get_tab_title(4, "⚡", "Optimizer"),
    get_tab_title(5, "📦", "Codegen"),
    get_tab_title(6, "🚀", "Execution"),
]

tabs = st.tabs(tab_labels)


def render_skipped(stage_idx: int) -> None:
    render_html(
        f"""
        <div class="rf-skipped-state">
            <p style="color: var(--text-secondary); font-size: 0.86rem; margin: 0;">
                ⚠️ <b>Stage Skipped:</b> <b>{html.escape(STAGE_NAMES[stage_idx])}</b> was not executed because <b>{html.escape(STAGE_NAMES[failed_stage])}</b> encountered an error.
            </p>
        </div>
        """
    )


output_df_height = 420 if expand_output else 240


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
        st.error(f"Lexical error encountered:\n\n{error_message}")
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

        st.markdown("**Token Stream Table:**")
        tokens_display = format_tokens_for_display(tokens)
        st.dataframe(tokens_display, width="stretch", height=output_df_height)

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
        st.error(f"Syntax parsing error encountered:\n\n{error_message}")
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

        st.markdown("**Indented Hierarchical AST Structure:**")
        st.code(ast.pretty(), language="text")

        with st.expander("View Complete Abstract Syntax Tree (JSON Serialization)"):
            st.json(ast.to_dict())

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
        render_stage_header(5, badge_text=f"{len(target_code)} TARGET INSTRUCTIONS")

        st.caption("Final executable TAC instruction stream dispatched to the virtual machine.")
        st.code("\n".join(str(inst) for inst in target_code), language="text")

        with st.expander("View Disassembled Target Instruction Details"):
            st.dataframe([inst.to_dict() for inst in target_code], width="stretch", height=output_df_height)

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

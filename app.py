"""Streamlit User Interface for RuleFlow Compiler.

A modern, professional dark IDE-inspired interface for the RuleFlow Compiler,
showcasing the complete 7-stage compilation pipeline from lexical analysis to VM execution.
"""

from pathlib import Path
import textwrap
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
    DiagnosticCategory,
    format_tokens_for_display,
    highlight_ruleflow_html,
    get_line_numbered_code,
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

def render_html(html_str: str) -> None:
    """Render HTML safely without markdown indentation issues."""
    cleaned = "\n".join(line.strip() for line in html_str.splitlines() if line.strip())
    st.markdown(cleaned, unsafe_allow_html=True)


# -------------------------------------------------------------
# Custom Theme & IDE Stylesheet
# -------------------------------------------------------------
CUSTOM_CSS = """
<style>
/* Base Theme & Palette */
:root {
    --bg-main: #0b0f19;
    --bg-card: #111827;
    --bg-card-hover: #162032;
    --bg-surface: #0f172a;
    --border-subtle: rgba(255, 255, 255, 0.08);
    --border-focus: #3b82f6;
    --accent-blue: #3b82f6;
    --accent-indigo: #6366f1;
    --accent-cyan: #06b6d4;
    --accent-emerald: #10b981;
    --accent-rose: #f43f5e;
    --accent-amber: #f59e0b;
    --text-primary: #f9fafb;
    --text-secondary: #9ca3af;
    --text-muted: #64748b;
}

/* Global App Container */
.stApp {
    background-color: var(--bg-main);
    color: var(--text-primary);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
}

.block-container {
    padding-top: 1.5rem !important;
    padding-bottom: 2rem !important;
    max-width: 98% !important;
}

/* Sidebar Styling */
[data-testid="stSidebar"] {
    background-color: #0d1322 !important;
    border-right: 1px solid var(--border-subtle) !important;
}

[data-testid="stSidebar"] hr {
    border-color: var(--border-subtle) !important;
    margin: 0.75rem 0 !important;
}

/* Top App Header */
.rf-header-container {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 1rem 1.25rem;
    background: linear-gradient(135deg, rgba(17, 24, 39, 0.95), rgba(15, 23, 42, 0.95));
    border: 1px solid var(--border-subtle);
    border-radius: 10px;
    margin-bottom: 0.85rem;
    box-shadow: 0 4px 16px rgba(0, 0, 0, 0.25);
}

.rf-header-left {
    display: flex;
    align-items: center;
    gap: 0.85rem;
}

.rf-logo-badge {
    background: linear-gradient(135deg, #3b82f6, #6366f1);
    color: #ffffff;
    font-size: 1.35rem;
    font-weight: 800;
    padding: 0.45rem 0.75rem;
    border-radius: 8px;
    box-shadow: 0 0 12px rgba(99, 102, 241, 0.4);
    letter-spacing: -0.5px;
}

.rf-title {
    font-size: 1.25rem;
    font-weight: 700;
    letter-spacing: 0.5px;
    color: #ffffff;
    margin: 0;
}

.rf-subtitle {
    font-size: 0.78rem;
    color: var(--text-secondary);
    margin: 0.15rem 0 0 0;
}

.rf-header-badges {
    display: flex;
    align-items: center;
    gap: 0.6rem;
}

.rf-badge {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
    padding: 0.3rem 0.65rem;
    font-size: 0.75rem;
    font-weight: 600;
    border-radius: 9999px;
    border: 1px solid transparent;
}

.rf-badge-status-idle {
    background: rgba(100, 116, 139, 0.15);
    color: #94a3b8;
    border-color: rgba(148, 163, 184, 0.2);
}

.rf-badge-status-pass {
    background: rgba(16, 185, 129, 0.15);
    color: #34d399;
    border-color: rgba(16, 185, 129, 0.3);
}

.rf-badge-status-fail {
    background: rgba(244, 63, 94, 0.15);
    color: #fb7185;
    border-color: rgba(244, 63, 94, 0.3);
}

.rf-badge-version {
    background: rgba(59, 130, 246, 0.12);
    color: #60a5fa;
    border-color: rgba(59, 130, 246, 0.25);
}

.rf-github-link {
    color: #94a3b8;
    text-decoration: none;
    font-size: 0.75rem;
    padding: 0.3rem 0.65rem;
    background: rgba(255, 255, 255, 0.05);
    border: 1px solid var(--border-subtle);
    border-radius: 9999px;
    transition: all 0.2s ease;
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
}
.rf-github-link:hover {
    color: #ffffff;
    background: rgba(255, 255, 255, 0.1);
    border-color: var(--accent-blue);
}

/* 9-Node Connected Architecture Visualization Ribbon */
.rf-arch-wrapper {
    background: #0d1322;
    border: 1px solid var(--border-subtle);
    border-radius: 10px;
    padding: 0.75rem 0.85rem;
    margin-bottom: 0.85rem;
}

.rf-arch-title-bar {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 0.6rem;
    font-size: 0.74rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.8px;
    color: var(--text-muted);
}

.rf-arch-pipeline {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.25rem;
    overflow-x: auto;
    padding-bottom: 0.2rem;
}

.rf-arch-node {
    flex: 1 1 0;
    min-width: 95px;
    background: var(--bg-card);
    border: 1px solid var(--border-subtle);
    border-radius: 7px;
    padding: 0.45rem 0.35rem;
    text-align: center;
    transition: all 0.2s ease;
}

.rf-arch-node.state-passed {
    border-color: rgba(16, 185, 129, 0.4);
    background: linear-gradient(180deg, rgba(16, 185, 129, 0.08) 0%, rgba(17, 24, 39, 0.9) 100%);
}

.rf-arch-node.state-failed {
    border-color: rgba(244, 63, 94, 0.5);
    background: linear-gradient(180deg, rgba(244, 63, 94, 0.12) 0%, rgba(17, 24, 39, 0.9) 100%);
    box-shadow: 0 0 10px rgba(244, 63, 94, 0.3);
}

.rf-arch-node.state-skipped {
    opacity: 0.45;
}

.rf-arch-node.state-active {
    border-color: #38bdf8 !important;
    box-shadow: 0 0 10px rgba(56, 189, 248, 0.3);
}

.rf-arch-node-num {
    font-size: 0.62rem;
    font-weight: 700;
    color: var(--text-muted);
    text-transform: uppercase;
    letter-spacing: 0.4px;
}

.rf-arch-node-name {
    font-size: 0.72rem;
    font-weight: 600;
    color: var(--text-primary);
    margin: 0.15rem 0;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}

.rf-arch-node-pill {
    font-size: 0.62rem;
    font-weight: 700;
    padding: 0.1rem 0.35rem;
    border-radius: 4px;
    display: inline-block;
}

.rf-arch-arrow {
    color: #475569;
    font-size: 0.85rem;
    font-weight: 700;
    user-select: none;
    padding: 0 0.1rem;
}

.rf-arch-arrow.active {
    color: #38bdf8;
}

/* KPI Summary Cards */
.rf-kpi-grid {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 0.65rem;
    margin-bottom: 0.85rem;
}

.rf-kpi-card {
    background: var(--bg-card);
    border: 1px solid var(--border-subtle);
    border-radius: 8px;
    padding: 0.75rem 0.9rem;
}

.rf-kpi-label {
    font-size: 0.68rem;
    font-weight: 600;
    text-transform: uppercase;
    color: var(--text-muted);
    letter-spacing: 0.5px;
    margin-bottom: 0.2rem;
}

.rf-kpi-value {
    font-size: 1.15rem;
    font-weight: 700;
    color: #ffffff;
}

.rf-kpi-sub {
    font-size: 0.72rem;
    color: var(--text-secondary);
    margin-top: 0.15rem;
}

/* Stage Section Container */
.rf-stage-header {
    background: linear-gradient(135deg, rgba(30, 41, 59, 0.6), rgba(15, 23, 42, 0.6));
    border: 1px solid var(--border-subtle);
    border-radius: 8px;
    padding: 0.85rem 1.1rem;
    margin-bottom: 1rem;
    display: flex;
    justify-content: space-between;
    align-items: center;
}

.rf-stage-title-wrap {
    display: flex;
    align-items: center;
    gap: 0.65rem;
}

.rf-stage-chip {
    background: rgba(59, 130, 246, 0.2);
    color: #60a5fa;
    border: 1px solid rgba(59, 130, 246, 0.4);
    font-size: 0.72rem;
    font-weight: 700;
    padding: 0.2rem 0.5rem;
    border-radius: 5px;
}

.rf-stage-heading {
    font-size: 1.05rem;
    font-weight: 700;
    color: #ffffff;
    margin: 0;
}

.rf-stage-desc {
    font-size: 0.76rem;
    color: var(--text-secondary);
    margin: 0.15rem 0 0 0;
}

/* Terminal Console Card */
.rf-terminal {
    background: #050811;
    border: 1px solid #1f293d;
    border-radius: 8px;
    overflow: hidden;
    font-family: "JetBrains Mono", Consolas, "Fira Code", monospace;
    box-shadow: 0 6px 24px rgba(0, 0, 0, 0.5);
    margin-top: 0.75rem;
}

.rf-terminal-topbar {
    background: #0f172a;
    padding: 0.45rem 0.85rem;
    display: flex;
    align-items: center;
    justify-content: space-between;
    border-bottom: 1px solid #1e293b;
}

.rf-terminal-dots {
    display: flex;
    gap: 0.35rem;
}

.rf-dot {
    width: 9px;
    height: 9px;
    border-radius: 50%;
}
.rf-dot-red { background: #ef4444; }
.rf-dot-yellow { background: #eab308; }
.rf-dot-green { background: #22c55e; }

.rf-terminal-title {
    color: #94a3b8;
    font-size: 0.72rem;
    font-weight: 600;
}

.rf-terminal-body {
    padding: 0.85rem 1rem;
    color: #e2e8f0;
    font-size: 0.82rem;
    line-height: 1.6;
    max-height: 360px;
    overflow-y: auto;
}

.rf-trace-step {
    padding: 0.15rem 0;
    border-bottom: 1px solid rgba(255, 255, 255, 0.03);
}

.rf-trace-pc {
    color: #60a5fa;
    font-weight: 600;
}

.rf-trace-inst {
    color: #f1f5f9;
}

/* Diagnostics Cards & Clean Empty State */
.rf-diag-card {
    background: rgba(244, 63, 94, 0.07);
    border: 1px solid rgba(244, 63, 94, 0.35);
    border-radius: 8px;
    padding: 1rem 1.15rem;
    margin-bottom: 0.85rem;
}

.rf-diag-header {
    display: flex;
    align-items: center;
    gap: 0.55rem;
    margin-bottom: 0.4rem;
}

.rf-diag-code {
    background: #f43f5e;
    color: #ffffff;
    font-weight: 800;
    font-size: 0.72rem;
    padding: 0.15rem 0.45rem;
    border-radius: 4px;
    letter-spacing: 0.5px;
}

.rf-diag-loc {
    color: #fda4af;
    font-size: 0.78rem;
    font-weight: 600;
}

.rf-diag-msg {
    color: #ffffff;
    font-size: 0.9rem;
    font-weight: 600;
    margin: 0.3rem 0;
}

.rf-diag-suggestion {
    background: rgba(59, 130, 246, 0.12);
    border-left: 3px solid #3b82f6;
    color: #bfdbfe;
    font-size: 0.8rem;
    padding: 0.45rem 0.75rem;
    border-radius: 0 5px 5px 0;
    margin-top: 0.5rem;
}

.rf-diag-clean-state {
    background: rgba(16, 185, 129, 0.06);
    border: 1px solid rgba(16, 185, 129, 0.25);
    border-radius: 8px;
    padding: 0.85rem 1.1rem;
    margin-bottom: 1rem;
    display: flex;
    align-items: center;
    gap: 0.85rem;
}

/* General Button Styling */
button[kind="primary"] {
    background: linear-gradient(135deg, #3b82f6 0%, #6366f1 100%) !important;
    border: none !important;
    font-weight: 700 !important;
    padding: 0.55rem 1.15rem !important;
    border-radius: 7px !important;
    box-shadow: 0 4px 12px rgba(59, 130, 246, 0.35) !important;
    transition: all 0.2s ease !important;
}
button[kind="primary"]:hover {
    box-shadow: 0 6px 18px rgba(59, 130, 246, 0.5) !important;
    transform: translateY(-1px) !important;
}

/* Streamlit Tabs Customization */
.stTabs [data-baseweb="tab-list"] {
    display: flex;
    gap: 0.3rem;
    background-color: #0d1322;
    padding: 0.3rem;
    border-radius: 8px;
    border: 1px solid var(--border-subtle);
    overflow-x: auto;
    white-space: nowrap;
}

.stTabs [data-baseweb="tab"] {
    border-radius: 6px;
    color: #94a3b8;
    font-weight: 600;
    font-size: 0.82rem;
    padding: 0.45rem 0.85rem;
    background-color: transparent;
    border: 1px solid transparent;
    transition: all 0.15s ease;
}

.stTabs [data-baseweb="tab"]:hover {
    color: #ffffff;
    background-color: rgba(255, 255, 255, 0.06);
}

.stTabs [aria-selected="true"] {
    background-color: #1e293b !important;
    color: #ffffff !important;
    border-color: rgba(56, 189, 248, 0.4) !important;
    box-shadow: 0 2px 8px rgba(0, 0, 0, 0.35);
}

/* Feature Pill Tags */
.rf-feature-tag {
    display: inline-block;
    background: rgba(255, 255, 255, 0.06);
    color: #cbd5e1;
    font-size: 0.7rem;
    font-weight: 600;
    padding: 0.18rem 0.5rem;
    border-radius: 4px;
    margin: 0.12rem;
    border: 1px solid rgba(255, 255, 255, 0.06);
}
</style>
"""
st.markdown(CUSTOM_CSS, unsafe_allow_html=True)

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

# -------------------------------------------------------------
# Sidebar: Workspace & Configuration
# -------------------------------------------------------------
render_html(
    """
    <div style="padding: 0.25rem 0 0.75rem 0;">
        <span style="font-size: 0.74rem; font-weight: 800; letter-spacing: 1.5px; color: #64748b;">WORKSPACE</span>
    </div>
    """
)

# Example program discovery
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
    help="Choose an existing test program or write your own custom RuleFlow rules.",
)

# Default program content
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

# Determine intelligent input defaults based on chosen example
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
    default_values_text = 'cart_total = 150.0\ncustomer_tier = "GOLD"'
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
        height=80,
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
        height=80,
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
render_html(
    """
    <div style="padding: 0.25rem 0 0.6rem 0;">
        <span style="font-size: 0.74rem; font-weight: 800; letter-spacing: 1.5px; color: #64748b;">COMPILER SPECS</span>
    </div>
    <div>
        <span class="rf-feature-tag">7-Stage Pipeline</span>
        <span class="rf-feature-tag">ELSE IF Branching</span>
        <span class="rf-feature-tag">WHILE Loops</span>
        <span class="rf-feature-tag">User Functions</span>
        <span class="rf-feature-tag">Built-in Math</span>
        <span class="rf-feature-tag">Constant Folding</span>
        <span class="rf-feature-tag">Dead Code Elim</span>
        <span class="rf-feature-tag">TAC Virtual Machine</span>
        <span class="rf-feature-tag">Caret Diagnostics</span>
    </div>
    """
)

# -------------------------------------------------------------
# Main Header
# -------------------------------------------------------------
if "pipeline_results" not in st.session_state:
    st.session_state["pipeline_results"] = None

pipeline_results = st.session_state.get("pipeline_results")

# Derive dynamic status
status_badge_html = '<span class="rf-badge rf-badge-status-idle">● SYSTEM IDLE</span>'
status_text = "IDLE"
if pipeline_results is not None:
    if pipeline_results.get("failed_stage") is not None:
        failed_stage_idx = pipeline_results["failed_stage"]
        status_badge_html = f'<span class="rf-badge rf-badge-status-fail">✕ FAILED AT STAGE {failed_stage_idx + 1}</span>'
        status_text = f"FAILED: {STAGE_NAMES[failed_stage_idx]}"
    elif pipeline_results.get("execution_result") is not None:
        exec_res = pipeline_results["execution_result"]
        if exec_res.status == "success":
            status_badge_html = '<span class="rf-badge rf-badge-status-pass">✓ ALL STAGES PASSED</span>'
            status_text = "EXECUTION SUCCESS"
        elif exec_res.status == "ready":
            status_badge_html = '<span class="rf-badge rf-badge-status-pass">✓ READY FOR EXECUTION</span>'
            status_text = "READY"
        else:
            status_badge_html = '<span class="rf-badge rf-badge-status-fail">✕ RUNTIME ERROR</span>'
            status_text = "RUNTIME ERROR"
    else:
        status_badge_html = '<span class="rf-badge rf-badge-status-pass">✓ COMPILED SUCCESSFULLY</span>'
        status_text = "COMPILED"

render_html(
    f"""
    <div class="rf-header-container">
        <div class="rf-header-left">
            <div class="rf-logo-badge">⚡ RF</div>
            <div>
                <h1 class="rf-title">RULEFLOW COMPILER STUDIO</h1>
                <p class="rf-subtitle">Rule-Based Domain Specific Language Development Environment & Execution Engine</p>
            </div>
        </div>
        <div class="rf-header-badges">
            {status_badge_html}
            <span class="rf-badge rf-badge-version">v1.0.0-PRO</span>
            <a href="https://github.com/Abhayyrg0906/RuleFlow-Compiler" target="_blank" class="rf-github-link">
                <svg height="14" width="14" viewBox="0 0 16 16" fill="currentColor">
                    <path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0016 8c0-4.42-3.58-8-8-8z"/>
                </svg>
                GitHub
            </a>
        </div>
    </div>
    """
)

# -------------------------------------------------------------
# 9-Node Connected Architecture Diagram
# -------------------------------------------------------------
failed_stage_idx = pipeline_results.get("failed_stage") if pipeline_results else None

# Node 0: Source Code
src_state = "state-passed" if default_code.strip() else "state-skipped"
src_pill = '<span class="rf-arch-node-pill" style="background: rgba(16, 185, 129, 0.2); color: #10b981;">READY</span>'

arch_nodes_html = [
    f'<div class="rf-arch-node {src_state}">'
    f'<div class="rf-arch-node-num">INPUT</div>'
    f'<div class="rf-arch-node-name" title="Source Code">Source Code</div>'
    f'<div>{src_pill}</div>'
    f'</div>'
]

for i in range(7):
    # Arrow
    arrow_cls = "active" if (pipeline_results and (failed_stage_idx is None or i <= failed_stage_idx)) else ""
    arch_nodes_html.append(f'<div class="rf-arch-arrow {arrow_cls}">→</div>')

    short_name = STAGE_SHORT_NAMES[i]
    if pipeline_results is None:
        cls_state = "state-pending"
        pill_html = '<span class="rf-arch-node-pill" style="background: rgba(100, 116, 139, 0.2); color: #94a3b8;">IDLE</span>'
    elif failed_stage_idx is not None:
        if i < failed_stage_idx:
            cls_state = "state-passed"
            pill_html = '<span class="rf-arch-node-pill" style="background: rgba(16, 185, 129, 0.2); color: #10b981;">✓ PASS</span>'
        elif i == failed_stage_idx:
            cls_state = "state-failed"
            pill_html = '<span class="rf-arch-node-pill" style="background: rgba(244, 63, 94, 0.2); color: #f43f5e;">✕ FAIL</span>'
        else:
            cls_state = "state-skipped"
            pill_html = '<span class="rf-arch-node-pill" style="background: rgba(100, 116, 139, 0.2); color: #94a3b8;">SKIP</span>'
    else:
        cls_state = "state-passed"
        pill_html = '<span class="rf-arch-node-pill" style="background: rgba(16, 185, 129, 0.2); color: #10b981;">✓ PASS</span>'

    stage_card = (
        f'<div class="rf-arch-node {cls_state}">'
        f'<div class="rf-arch-node-num">STAGE 0{i+1}</div>'
        f'<div class="rf-arch-node-name" title="{STAGE_NAMES[i]}">{STAGE_ICONS[i]} {short_name}</div>'
        f'<div>{pill_html}</div>'
        f'</div>'
    )
    arch_nodes_html.append(stage_card)

# Node 8: Final Output
final_arrow_cls = "active" if (pipeline_results and failed_stage_idx is None) else ""
arch_nodes_html.append(f'<div class="rf-arch-arrow {final_arrow_cls}">→</div>')

if pipeline_results is None:
    out_state = "state-pending"
    out_pill = '<span class="rf-arch-node-pill" style="background: rgba(100, 116, 139, 0.2); color: #94a3b8;">PENDING</span>'
elif failed_stage_idx is not None:
    out_state = "state-skipped"
    out_pill = '<span class="rf-arch-node-pill" style="background: rgba(244, 63, 94, 0.2); color: #f43f5e;">BLOCKED</span>'
elif pipeline_results.get("execution_result") is not None:
    exec_res = pipeline_results["execution_result"]
    if exec_res.status == "success":
        out_state = "state-passed"
        out_pill = '<span class="rf-arch-node-pill" style="background: rgba(16, 185, 129, 0.2); color: #10b981;">✓ READY</span>'
    elif exec_res.status == "ready":
        out_state = "state-passed"
        out_pill = '<span class="rf-arch-node-pill" style="background: rgba(6, 182, 212, 0.2); color: #06b6d4;">✓ READY</span>'
    else:
        out_state = "state-failed"
        out_pill = '<span class="rf-arch-node-pill" style="background: rgba(244, 63, 94, 0.2); color: #f43f5e;">✕ ERR</span>'
else:
    out_state = "state-passed"
    out_pill = '<span class="rf-arch-node-pill" style="background: rgba(16, 185, 129, 0.2); color: #10b981;">✓ PASS</span>'

arch_nodes_html.append(
    f'<div class="rf-arch-node {out_state}">'
    f'<div class="rf-arch-node-num">OUTPUT</div>'
    f'<div class="rf-arch-node-name" title="Final Execution Output">Final Output</div>'
    f'<div>{out_pill}</div>'
    f'</div>'
)

nodes_str = "".join(arch_nodes_html)

arch_container_html = (
    f'<div class="rf-arch-wrapper">'
    f'<div class="rf-arch-title-bar">'
    f'<span>⚡ Connected Compiler Architecture Pipeline</span>'
    f'<span>End-to-End Execution Flow</span>'
    f'</div>'
    f'<div class="rf-arch-pipeline">{nodes_str}</div>'
    f'</div>'
)
render_html(arch_container_html)

# -------------------------------------------------------------
# Dashboard KPI Overview Cards
# -------------------------------------------------------------
source_lines_count = len(default_code.strip().splitlines())
active_file_label = selected_example_name if selected_example_name != "Custom Program" else "Custom Code"

diag_count = len(pipeline_results.get("diagnostics", [])) if pipeline_results else 0
tokens_count = len(pipeline_results["tokens"]) if pipeline_results and pipeline_results.get("tokens") else 0
exec_steps = (
    pipeline_results["execution_result"].steps
    if pipeline_results and pipeline_results.get("execution_result")
    else 0
)

kpi_html = f"""
<div class="rf-kpi-grid">
    <div class="rf-kpi-card">
        <div class="rf-kpi-label">Active Source</div>
        <div class="rf-kpi-value">{active_file_label}</div>
        <div class="rf-kpi-sub">{source_lines_count} line(s) • RuleFlow DSL</div>
    </div>
    <div class="rf-kpi-card">
        <div class="rf-kpi-label">Pipeline Status</div>
        <div class="rf-kpi-value">{status_text.split(':')[0]}</div>
        <div class="rf-kpi-sub">7 Total Compiler Stages</div>
    </div>
    <div class="rf-kpi-card">
        <div class="rf-kpi-label">Diagnostics / Issues</div>
        <div class="rf-kpi-value">{diag_count}</div>
        <div class="rf-kpi-sub">{"Errors & warnings detected" if diag_count else "Zero compiler errors"}</div>
    </div>
    <div class="rf-kpi-card">
        <div class="rf-kpi-label">VM Execution Steps</div>
        <div class="rf-kpi-value">{exec_steps}</div>
        <div class="rf-kpi-sub">{"Instructions dispatched" if exec_steps else "Awaiting execution"}</div>
    </div>
</div>
"""
render_html(kpi_html)

# -------------------------------------------------------------
# Source Code Workspace
# -------------------------------------------------------------
ws_col_title, ws_col_mode = st.columns([6, 4])
with ws_col_title:
    render_html(
        """
        <div style="padding-top: 0.2rem;">
            <span style="font-size: 0.95rem; font-weight: 700; color: #ffffff;">SOURCE CODE WORKSPACE</span>
            <span style="font-size: 0.78rem; color: #94a3b8; margin-left: 0.5rem;">Edit or inspect RuleFlow DSL</span>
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

if editor_view_mode == "✏️ Interactive Editor":
    source_code = st.text_area(
        "RuleFlow DSL Source Code",
        value=default_code,
        height=200,
        label_visibility="collapsed",
        help="Enter rule-based code to pass through the compiler pipeline.",
    )
elif editor_view_mode == "🔀 Split View":
    col_edit, col_prev = st.columns(2)
    with col_edit:
        st.caption("✏️ Live Editor (Editable)")
        source_code = st.text_area(
            "RuleFlow DSL Source Code",
            value=default_code,
            height=240,
            label_visibility="collapsed",
            help="Enter rule-based code to pass through the compiler pipeline.",
        )
    with col_prev:
        st.caption("✨ Syntax Highlighting with Line Numbers")
        render_html(highlight_ruleflow_html(source_code))
else:  # Syntax View
    render_html(highlight_ruleflow_html(default_code))
    source_code = default_code
    with st.expander("✏️ Open Editable Plain-Text Fallback"):
        source_code = st.text_area(
            "RuleFlow DSL Source Code",
            value=default_code,
            height=160,
            label_visibility="collapsed",
        )

# Toolbar Actions
btn_col1, btn_col2, btn_col3 = st.columns([2.5, 1.2, 5.3])
with btn_col1:
    compile_btn = st.button("⚡ Run Compiler Pipeline", type="primary", width="stretch")
with btn_col2:
    clear_btn = st.button("🔄 Reset State", width="stretch")

if clear_btn:
    st.session_state["pipeline_results"] = None
    st.rerun()

# -------------------------------------------------------------
# Compiler Execution Logic
# -------------------------------------------------------------
if compile_btn:
    results: Dict[str, Any] = {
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

    try:
        # Stage 0: Lexical Analysis
        try:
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
            ir_gen = IRGenerator(ast)
            ir_instructions = ir_gen.generate()
            results["ir_instructions"] = ir_instructions
        except Exception as err:
            results["failed_stage"] = 3
            results["error_message"] = str(err)
            raise

        # Stage 4: Code Optimization
        try:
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
            codegen = CodeGenerator(optimized_ir)
            target_code = codegen.generate()
            results["target_code"] = target_code
        except Exception as err:
            results["failed_stage"] = 5
            results["error_message"] = str(err)
            raise

        # Stage 6: Rule Execution
        try:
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
    render_html("<div style='margin-top: 1rem;'></div>")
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

        diag_card_html = f"""
        <div class="rf-diag-card">
            <div class="rf-diag-header">
                <span class="rf-diag-code">[{diag.code}]</span>
                <span class="rf-diag-loc">{cat_name} • {loc_str} • {diag.severity.value}</span>
            </div>
            <div class="rf-diag-msg">{diag.message}</div>
            {"<div class='rf-diag-suggestion'>💡 <b>Suggested Correction:</b> " + diag.suggestion + "</div>" if diag.suggestion else ""}
        </div>
        """
        render_html(diag_card_html)

        caret_text = DiagnosticFormatter.format(diag, source_code=source_code)
        with st.expander(f"🔍 Source Context & Caret Highlight ([{diag.code}] #{idx})", expanded=True):
            st.code(caret_text, language="text")

elif pipeline_results is not None and failed_stage is None:
    # Clean Empty State
    render_html(
        """
        <div class="rf-diag-clean-state">
            <span style="font-size: 1.4rem;">🛡️</span>
            <div>
                <span style="font-weight: 700; color: #10b981; font-size: 0.88rem;">Clean Compilation — Zero Diagnostics</span>
                <span style="color: #94a3b8; font-size: 0.78rem; margin-left: 0.5rem;">0 Errors • 0 Warnings • Verified all tokens, syntax trees, variable scopes, and types.</span>
            </div>
        </div>
        """
    )

# -------------------------------------------------------------
# Compiler Pipeline Stage Tabs (Enhanced Navigation)
# -------------------------------------------------------------
render_html("<div style='margin-top: 1rem;'></div>")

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
        <div style="background: rgba(15, 23, 42, 0.6); border: 1px dashed rgba(255, 255, 255, 0.1); border-radius: 8px; padding: 1.5rem; text-align: center;">
            <p style="color: #94a3b8; font-size: 0.88rem; margin: 0;">
                ⚠️ <b>Stage Skipped:</b> <b>{STAGE_NAMES[stage_idx]}</b> was not executed because <b>{STAGE_NAMES[failed_stage]}</b> encountered an error.
            </p>
        </div>
        """
    )

def render_stage_header(stage_idx: int, badge_text: str = "PASS", is_error: bool = False):
    badge_cls = "background: rgba(244, 63, 94, 0.2); color: #f43f5e;" if is_error else "background: rgba(16, 185, 129, 0.2); color: #10b981;"
    render_html(
        f"""
        <div class="rf-stage-header">
            <div class="rf-stage-title-wrap">
                <span class="rf-stage-chip">STAGE 0{stage_idx + 1}</span>
                <div>
                    <h3 class="rf-stage-heading">{STAGE_ICONS[stage_idx]} {STAGE_NAMES[stage_idx]}</h3>
                    <p class="rf-stage-desc">{STAGE_DESCRIPTIONS[stage_idx]}</p>
                </div>
            </div>
            <div>
                <span class="rf-arch-node-pill" style="{badge_cls}">{badge_text}</span>
            </div>
        </div>
        """
    )

# Tab 1: Lexical Analysis
with tabs[0]:
    if pipeline_results is None:
        render_stage_header(0, badge_text="READY")
        st.info("Execute the compilation pipeline above to inspect the token stream.")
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
        st.dataframe(tokens_display, width="stretch")

        with st.expander("View Raw Token Stream Representation"):
            st.code("\n".join(repr(t) for t in tokens), language="text")

# Tab 2: Syntax Analysis (Parser & AST)
with tabs[1]:
    if pipeline_results is None:
        render_stage_header(1, badge_text="READY")
        st.info("Execute the compilation pipeline above to inspect the Abstract Syntax Tree.")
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

        c1, c2, c3 = st.columns(3)
        with c1:
            st.metric("Root AST Node", type(ast).__name__)
        with c2:
            st.metric("Rules Parsed", rules_count)
        with c3:
            st.metric("User Functions Parsed", funcs_count)

        st.markdown("**Indented Hierarchical AST Structure:**")
        st.code(ast.pretty(), language="text")

        with st.expander("View Complete Abstract Syntax Tree (JSON Serialization)"):
            st.json(ast.to_dict())

# Tab 3: Semantic Analysis & Type Checking
with tabs[2]:
    if pipeline_results is None:
        render_stage_header(2, badge_text="READY")
        st.info("Execute the compilation pipeline above to inspect Symbol Tables and Type Checks.")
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
                st.dataframe(list(active_table.values()), width="stretch")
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
        st.info("Execute the compilation pipeline above to inspect intermediate Three-Address Code.")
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
            st.dataframe([inst.to_dict() for inst in ir_instructions], width="stretch")

# Tab 5: Code Optimization
with tabs[4]:
    if pipeline_results is None:
        render_stage_header(4, badge_text="READY")
        st.info("Execute the compilation pipeline above to inspect compiler optimizations.")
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
            ratio_label = f"-{pct}%" if diff > 0 else "0% (Dynamic code)"
            st.metric("Code Reduction Ratio", ratio_label)

        if diff > 0:
            st.success(f"🎉 **Active Optimization:** The optimizer eliminated **{diff}** instructions (**{pct}%** code reduction) via constant propagation, compile-time arithmetic folding, and dead temporary removal.")
        else:
            st.info("ℹ️ **Dynamic Program:** All instructions in this program depend on runtime inputs or control branches. To see aggressive constant folding and dead code elimination, select **arithmetic_folding.rf** or click **'⚡ Load Optimization Showcase'** in the sidebar.")

        col_raw, col_opt = st.columns(2)
        with col_raw:
            st.markdown(f"**Original Three-Address Code ({raw_count} instructions):**")
            st.code("\n".join(str(inst) for inst in ir_instructions), language="text")
        with col_opt:
            st.markdown(f"**Optimized Three-Address Code ({opt_count} instructions):**")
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
            st.dataframe([inst.to_dict() for inst in optimized_ir], width="stretch")

# Tab 6: Target Code Generation
with tabs[5]:
    if pipeline_results is None:
        render_stage_header(5, badge_text="READY")
        st.info("Execute the compilation pipeline above to inspect emitted target instructions.")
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
            st.dataframe([inst.to_dict() for inst in target_code], width="stretch")

# Tab 7: Execution Engine / Runtime VM
with tabs[6]:
    if pipeline_results is None:
        render_stage_header(6, badge_text="READY")
        st.info("Execute the compilation pipeline above to run the program in the virtual machine.")
    elif failed_stage is not None and failed_stage < 6:
        render_skipped(6)
    elif failed_stage is not None and failed_stage == 6:
        render_stage_header(6, badge_text="RUNTIME FAILED", is_error=True)
        st.error(f"Runtime execution error:\n\n{error_message}")
    elif pipeline_results.get("execution_result") is not None:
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

            st.markdown("### 📊 Final Output Variables")
            if execution_result.outputs:
                out_df = [
                    {"Variable": k, "Value": str(v), "Type": type(v).__name__}
                    for k, v in execution_result.outputs.items()
                ]
                st.dataframe(out_df, width="stretch")
            else:
                st.info("Program completed with zero user-visible output variables.")

            # Developer Terminal Console View
            st.markdown("### 💻 Virtual Machine Terminal Console")
            trace_items = execution_result.trace or []

            trace_lines_html = []
            for item in trace_items:
                parts = str(item).split("|")
                if len(parts) >= 3:
                    step_p = parts[0].strip()
                    pc_p = parts[1].strip()
                    inst_p = "|".join(parts[2:]).strip()
                    line_html = f'<div class="rf-trace-step"><span style="color: #10b981;">{step_p}</span> | <span class="rf-trace-pc">{pc_p}</span> | <span class="rf-trace-inst">{inst_p}</span></div>'
                else:
                    line_html = f'<div class="rf-trace-step">{item}</div>'
                trace_lines_html.append(line_html)

            terminal_html = f"""
            <div class="rf-terminal">
                <div class="rf-terminal-topbar">
                    <div class="rf-terminal-dots">
                        <span class="rf-dot rf-dot-red"></span>
                        <span class="rf-dot rf-dot-yellow"></span>
                        <span class="rf-dot rf-dot-green"></span>
                    </div>
                    <div class="rf-terminal-title">RuleFlow VM Instruction Disassembler & Trace Console [64-bit]</div>
                    <div style="font-size: 0.7rem; color: #64748b;">TOTAL STEPS: {execution_result.steps}</div>
                </div>
                <div class="rf-terminal-body">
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
                    st.dataframe(execution_result.trace, width="stretch")

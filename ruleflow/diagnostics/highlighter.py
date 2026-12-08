"""RuleFlow Syntax Highlighter and Source Code Formatter.

Generates dark IDE syntax-highlighted HTML with line numbers for RuleFlow DSL source code.
Uses a single-pass regex scanner without mutating HTML tags. Zero external dependencies.
"""

import html
import re
from typing import List, Optional


# Ordered lexical token patterns for RuleFlow DSL
TOKEN_PATTERNS = [
    ("COMMENT", r"//.*"),
    ("STRING", r'("[^"]*"|\'[^\']*\')'),
    (
        "KEYWORD",
        r"\b(ELSE\s+IF|RULE|END|IF|THEN|ELSE|WHILE|DO|FUNCTION|RETURNS|RETURN|AND|OR|NOT)\b",
    ),
    ("TYPE", r"\b(INTEGER|DECIMAL|STRING|BOOLEAN)\b"),
    ("BUILTIN", r"\b(ABS|MIN|MAX|ROUND|LENGTH)\b"),
    ("BOOLEAN", r"\b(TRUE|FALSE)\b"),
    ("NUMBER", r"\b\d+(\.\d+)?\b"),
    ("OPERATOR", r"(>=|<=|==|!=|>|<|\+|-|\*|/|%|=)"),
    ("IDENTIFIER", r"\b[a-zA-Z_][a-zA-Z0-9_]*\b"),
    ("WHITESPACE", r"\s+"),
    ("OTHER", r"."),
]

SCANNER_RE = re.compile("|".join(f"(?P<{name}>{pattern})" for name, pattern in TOKEN_PATTERNS))


def get_line_numbered_code(code: str) -> str:
    """Format plain text code with left-padded line numbers."""
    lines = code.splitlines()
    if not lines:
        return ""
    width = max(2, len(str(len(lines))))
    return "\n".join(f"{idx:>{width}} | {line}" for idx, line in enumerate(lines, start=1))


SYNTAX_THEMES = {
    "dark": {
        "bg": "#0A0A0A",
        "border": "#292929",
        "text": "#F5F5F5",
        "gutter_text": "#71717A",
        "gutter_border": "#292929",
        "comment": "#64748b",
        "string": "#34d399",
        "keyword": "#818cf8",
        "type": "#fbbf24",
        "builtin": "#38bdf8",
        "boolean": "#a855f7",
        "number": "#fb923c",
        "operator": "#f472b6",
    },
    "light": {
        "bg": "#F8FAFC",
        "border": "#E2E8F0",
        "text": "#111827",
        "gutter_text": "#64748B",
        "gutter_border": "#E2E8F0",
        "comment": "#64748B",
        "string": "#059669",
        "keyword": "#6D4AFF",
        "type": "#B45309",
        "builtin": "#0284C7",
        "boolean": "#5935DC",
        "number": "#C2410C",
        "operator": "#BE185D",
    },
}


def highlight_ruleflow_html(
    code: str,
    max_height: int = 400,
    min_height: Optional[int] = None,
    theme: str = "dark",
) -> str:
    """Render RuleFlow DSL source code as syntax-highlighted HTML with line numbers.

    Supports both 'dark' (Midnight Indigo) and 'light' (Arctic Professional) palettes.
    """
    palette = SYNTAX_THEMES.get(theme, SYNTAX_THEMES["dark"])
    lines = code.splitlines()
    if not lines:
        return (
            f"<div class='rf-code-empty' style='background-color: {palette['bg']}; "
            f"color: {palette['gutter_text']}; border: 1px solid {palette['border']}; "
            f"border-radius: 8px; padding: 0.9rem; font-family: Consolas, monospace; "
            f"font-size: 0.84rem;'>// No source code provided</div>"
        )

    line_count = len(lines)
    gutter_width = max(28, len(str(line_count)) * 10 + 16)

    html_lines: List[str] = []

    for idx, raw_line in enumerate(lines, start=1):
        line_fragments: List[str] = []

        for match in SCANNER_RE.finditer(raw_line):
            kind = match.lastgroup
            val = match.group(0)
            esc_val = html.escape(val)

            if kind == "COMMENT":
                line_fragments.append(
                    f'<span style="color: {palette["comment"]}; font-style: italic;">{esc_val}</span>'
                )
            elif kind == "STRING":
                line_fragments.append(
                    f'<span style="color: {palette["string"]};">{esc_val}</span>'
                )
            elif kind == "KEYWORD":
                line_fragments.append(
                    f'<span style="color: {palette["keyword"]}; font-weight: 700;">{esc_val}</span>'
                )
            elif kind == "TYPE":
                line_fragments.append(
                    f'<span style="color: {palette["type"]}; font-weight: 600;">{esc_val}</span>'
                )
            elif kind == "BUILTIN":
                line_fragments.append(
                    f'<span style="color: {palette["builtin"]}; font-weight: 600;">{esc_val}</span>'
                )
            elif kind == "BOOLEAN":
                line_fragments.append(
                    f'<span style="color: {palette["boolean"]}; font-weight: 600;">{esc_val}</span>'
                )
            elif kind == "NUMBER":
                line_fragments.append(
                    f'<span style="color: {palette["number"]}; font-weight: 500;">{esc_val}</span>'
                )
            elif kind == "OPERATOR":
                line_fragments.append(
                    f'<span style="color: {palette["operator"]};">{esc_val}</span>'
                )
            else:
                line_fragments.append(
                    f'<span style="color: {palette["text"]};">{esc_val}</span>'
                )

        line_num_html = (
            f'<span style="display: inline-block; width: {gutter_width}px; '
            f'text-align: right; padding-right: 14px; margin-right: 12px; '
            f'color: {palette["gutter_text"]}; border-right: 1px solid {palette["gutter_border"]}; '
            f'user-select: none; font-size: 0.78rem;">{idx}</span>'
        )

        line_row = (
            f'<div style="font-family: Consolas, \'Fira Code\', monospace; '
            f'font-size: 0.85rem; line-height: 1.6; white-space: pre; color: {palette["text"]};">'
            f'{line_num_html}{"".join(line_fragments)}</div>'
        )
        html_lines.append(line_row)

    min_height_css = f"min-height: {int(min_height)}px; " if min_height else ""
    container_html = (
        f'<div class="rf-editor-preview" style="background-color: {palette["bg"]}; '
        f'color: {palette["text"]}; border: 1px solid {palette["border"]}; '
        'border-radius: 8px; padding: 0.75rem 0.5rem; overflow: auto; '
        f'{min_height_css}max-height: {int(max_height)}px;">'
        + "".join(html_lines)
        + "</div>"
    )
    return container_html

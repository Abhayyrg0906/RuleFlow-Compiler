"""RuleFlow Syntax Highlighter and Source Code Formatter.

Generates dark and light IDE syntax-highlighted HTML with line numbers,
active diagnostic/target line highlighting, and search match highlights
for RuleFlow DSL source code using zero external dependencies.
"""

import html
import re
from typing import Dict, List, Optional, Tuple


# Ordered lexical token patterns aligned with RuleFlow Lexer definitions
TOKEN_PATTERNS = [
    ("COMMENT", r"(?://|#).*"),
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
        "highlight_line_bg": "rgba(167, 139, 250, 0.16)",
        "highlight_gutter_bg": "rgba(167, 139, 250, 0.25)",
        "highlight_line_border": "#A78BFA",
        "match_bg": "rgba(251, 191, 36, 0.28)",
        "active_match_bg": "rgba(56, 189, 248, 0.36)",
        "active_match_border": "#38BDF8",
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
        "highlight_line_bg": "rgba(109, 74, 255, 0.11)",
        "highlight_gutter_bg": "rgba(109, 74, 255, 0.16)",
        "highlight_line_border": "#6D4AFF",
        "match_bg": "rgba(251, 191, 36, 0.35)",
        "active_match_bg": "rgba(2, 132, 199, 0.24)",
        "active_match_border": "#0284C7",
    },
}


def _compute_line_match_spans(
    raw_line: str,
    line_start_offset: int,
    search_query: str,
    case_sensitive: bool,
    whole_word: bool,
    active_match_span: Optional[Tuple[int, int]],
) -> List[Tuple[int, int, bool]]:
    """Return sorted (local_start, local_end, is_active) match spans within one source line."""
    if not search_query:
        return []
    flags = 0 if case_sensitive else re.IGNORECASE
    escaped = re.escape(search_query)
    pattern = rf"\b{escaped}\b" if whole_word else escaped
    spans: List[Tuple[int, int, bool]] = []
    for match in re.finditer(pattern, raw_line, flags=flags):
        s_local, e_local = match.start(), match.end()
        if e_local <= s_local:
            continue
        abs_span = (line_start_offset + s_local, line_start_offset + e_local)
        is_active = bool(active_match_span is not None and abs_span == active_match_span)
        spans.append((s_local, e_local, is_active))
    return spans


def _render_token_html(kind: Optional[str], val: str, palette: Dict[str, str]) -> str:
    """Wrap an individual lexeme in theme-aware syntax color styling."""
    esc_val = html.escape(val)
    if kind == "COMMENT":
        return f'<span style="color: {palette["comment"]}; font-style: italic;">{esc_val}</span>'
    if kind == "STRING":
        return f'<span style="color: {palette["string"]};">{esc_val}</span>'
    if kind == "KEYWORD":
        return f'<span style="color: {palette["keyword"]}; font-weight: 700;">{esc_val}</span>'
    if kind == "TYPE":
        return f'<span style="color: {palette["type"]}; font-weight: 600;">{esc_val}</span>'
    if kind == "BUILTIN":
        return f'<span style="color: {palette["builtin"]}; font-weight: 600;">{esc_val}</span>'
    if kind == "BOOLEAN":
        return f'<span style="color: {palette["boolean"]}; font-weight: 600;">{esc_val}</span>'
    if kind == "NUMBER":
        return f'<span style="color: {palette["number"]}; font-weight: 500;">{esc_val}</span>'
    if kind == "OPERATOR":
        return f'<span style="color: {palette["operator"]};">{esc_val}</span>'
    return f'<span style="color: {palette["text"]};">{esc_val}</span>'


def highlight_ruleflow_html(
    code: str,
    max_height: int = 400,
    min_height: Optional[int] = None,
    theme: str = "dark",
    highlight_line: Optional[int] = None,
    search_query: Optional[str] = None,
    search_case_sensitive: bool = False,
    search_whole_word: bool = False,
    active_match_span: Optional[Tuple[int, int]] = None,
) -> str:
    """Render RuleFlow DSL source code as syntax-highlighted HTML with line numbers.

    Optionally emphasizes *highlight_line* (1-based) for diagnostic navigation and
    highlights matching search spans from Find & Replace.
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

    running_offset = 0
    raw_lines_with_ends = code.splitlines(keepends=True)

    for idx, raw_line_full in enumerate(raw_lines_with_ends, start=1):
        raw_line = raw_line_full.rstrip("\r\n")
        line_matches = _compute_line_match_spans(
            raw_line,
            line_start_offset=running_offset,
            search_query=search_query or "",
            case_sensitive=search_case_sensitive,
            whole_word=search_whole_word,
            active_match_span=active_match_span,
        )
        running_offset += len(raw_line_full)

        # Build styled fragments while preserving both syntax colors and match highlights
        line_fragments: List[str] = []
        for match in SCANNER_RE.finditer(raw_line):
            kind = match.lastgroup
            tok_start, tok_end = match.start(), match.end()
            pos = tok_start
            for m_start, m_end, is_active in line_matches:
                if m_end <= pos or m_start >= tok_end:
                    continue
                if m_start > pos:
                    line_fragments.append(_render_token_html(kind, raw_line[pos:m_start], palette))
                ov_start = max(pos, m_start)
                ov_end = min(tok_end, m_end)
                bg_css = palette["active_match_bg"] if is_active else palette["match_bg"]
                outline_css = (
                    f"outline: 1px solid {palette['active_match_border']};"
                    if is_active
                    else ""
                )
                rendered_sub = _render_token_html(kind, raw_line[ov_start:ov_end], palette)
                line_fragments.append(
                    f'<mark class="{"rf-search-mark-active" if is_active else "rf-search-mark"}" '
                    f'style="background-color: {bg_css}; {outline_css} border-radius: 2px; padding: 0;">'
                    f"{rendered_sub}</mark>"
                )
                pos = ov_end
            if pos < tok_end:
                line_fragments.append(_render_token_html(kind, raw_line[pos:tok_end], palette))

        is_target_line = highlight_line is not None and idx == highlight_line
        row_bg_css = f"background-color: {palette['highlight_line_bg']}; border-left: 3px solid {palette['highlight_line_border']};" if is_target_line else "border-left: 3px solid transparent;"
        gutter_bg_css = f"background-color: {palette['highlight_gutter_bg']}; font-weight: 700; color: {palette['highlight_line_border']};" if is_target_line else f"color: {palette['gutter_text']};"

        line_num_html = (
            f'<span style="display: inline-block; width: {gutter_width}px; '
            f'text-align: right; padding-right: 12px; margin-right: 12px; '
            f'{gutter_bg_css} border-right: 1px solid {palette["gutter_border"]}; '
            f'user-select: none; font-size: 0.78rem;">{idx}</span>'
        )

        row_cls = "rf-code-line rf-code-line-target" if is_target_line else "rf-code-line"
        line_row = (
            f'<div class="{row_cls}" data-line="{idx}" style="font-family: Consolas, \'Fira Code\', monospace; '
            f'font-size: 0.85rem; line-height: 1.6; white-space: pre; color: {palette["text"]}; {row_bg_css}">'
            f'{line_num_html}{"".join(line_fragments)}</div>'
        )
        html_lines.append(line_row)

    min_height_css = f"min-height: {int(min_height)}px; " if min_height else ""
    container_html = (
        f'<div class="rf-editor-preview" style="background-color: {palette["bg"]}; '
        f'color: {palette["text"]}; border: 1px solid {palette["border"]}; '
        'border-radius: 8px; padding: 0.6rem 0.35rem; overflow: auto; '
        f'{min_height_css}max-height: {int(max_height)}px;">'
        + "".join(html_lines)
        + "</div>"
    )
    return container_html

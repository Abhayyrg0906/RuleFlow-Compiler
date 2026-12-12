"""RuleFlow-aware indentation formatter, line-offset helpers, and bracket checker."""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import List, Optional, Tuple


_OPENER_RE = re.compile(
    r"^(?:RULE\b.*:|FUNCTION\b.*:|IF\b.*\bTHEN\b|WHILE\b.*\bDO\b)",
    re.IGNORECASE,
)
_MID_BRANCH_RE = re.compile(r"^(?:ELSE\s+IF\b.*\bTHEN\b|ELSE\b)", re.IGNORECASE)
_CLOSER_RE = re.compile(r"^END\b", re.IGNORECASE)


@dataclass(frozen=True)
class BracketIssue:
    """Location of an unmatched parenthesis in source code."""

    line: int
    column: int
    char: str
    reason: str


@dataclass(frozen=True)
class BracketStatus:
    """Parenthesis balance report for RuleFlow expressions/calls."""

    balanced: bool
    unclosed_openings: List[BracketIssue] = field(default_factory=list)
    unexpected_closings: List[BracketIssue] = field(default_factory=list)


def _strip_comments_and_strings(line: str) -> str:
    """Mask string literals and comments from one line so keyword checks stay accurate."""
    out: List[str] = []
    i = 0
    n = len(line)
    in_quote: Optional[str] = None
    while i < n:
        ch = line[i]
        if in_quote is not None:
            if ch == "\\" and i + 1 < n:
                out.append("  ")
                i += 2
                continue
            if ch == in_quote:
                in_quote = None
            out.append(" ")
            i += 1
            continue
        if ch in ('"', "'"):
            in_quote = ch
            out.append(" ")
            i += 1
            continue
        if ch == "#" or (ch == "/" and i + 1 < n and line[i + 1] == "/"):
            break
        out.append(ch)
        i += 1
    return "".join(out).strip()


def format_ruleflow_indentation(source: str, indent_unit: str = "    ") -> str:
    """Format leading indentation strictly for RuleFlow blocks without altering tokens/expressions."""
    if not source:
        return source

    lines = source.splitlines()
    had_trailing_nl = source.endswith("\n")
    formatted: List[str] = []
    indent_level = 0

    for raw_line in lines:
        stripped = raw_line.strip()
        if not stripped:
            formatted.append("")
            continue

        code_only = _strip_comments_and_strings(stripped)
        if _CLOSER_RE.match(code_only):
            indent_level = max(0, indent_level - 1)
            formatted.append(f"{indent_unit * indent_level}{stripped}")
            continue

        if _MID_BRANCH_RE.match(code_only):
            branch_level = max(0, indent_level - 1)
            formatted.append(f"{indent_unit * branch_level}{stripped}")
            indent_level = branch_level + 1
            continue

        formatted.append(f"{indent_unit * indent_level}{stripped}")
        if _OPENER_RE.match(code_only):
            indent_level += 1

    result = "\n".join(formatted)
    if had_trailing_nl:
        result += "\n"
    return result


def compute_next_line_indent(preceding_source: str, indent_unit: str = "    ") -> str:
    """Compute indentation string for a new line immediately following *preceding_source*."""
    lines = preceding_source.splitlines()
    if not lines:
        return ""
    last_line = lines[-1]
    leading_ws_match = re.match(r"^[ \t]*", last_line)
    current_indent = leading_ws_match.group(0) if leading_ws_match else ""
    code_only = _strip_comments_and_strings(last_line.strip())

    if _OPENER_RE.match(code_only) or _MID_BRANCH_RE.match(code_only):
        return current_indent + indent_unit
    if _CLOSER_RE.match(code_only):
        if len(current_indent) >= len(indent_unit) and current_indent.endswith(indent_unit):
            return current_indent[: -len(indent_unit)]
    return current_indent


def check_bracket_balance(source: str) -> BracketStatus:
    """Check balanced parentheses '(' and ')' ignoring strings and comments."""
    stack: List[Tuple[int, int]] = []
    unexpected: List[BracketIssue] = []

    for line_num, line in enumerate(source.splitlines(), start=1):
        i = 0
        n = len(line)
        in_quote: Optional[str] = None
        while i < n:
            ch = line[i]
            if in_quote is not None:
                if ch == "\\" and i + 1 < n:
                    i += 2
                    continue
                if ch == in_quote:
                    in_quote = None
                i += 1
                continue
            if ch in ('"', "'"):
                in_quote = ch
            elif ch == "#" or (ch == "/" and i + 1 < n and line[i + 1] == "/"):
                break
            elif ch == "(":
                stack.append((line_num, i + 1))
            elif ch == ")":
                if not stack:
                    unexpected.append(
                        BracketIssue(
                            line=line_num,
                            column=i + 1,
                            char=")",
                            reason="Unmatched closing parenthesis ')'.",
                        )
                    )
                else:
                    stack.pop()
            i += 1

    unclosed = [
        BracketIssue(
            line=ln,
            column=col,
            char="(",
            reason="Unclosed opening parenthesis '('.",
        )
        for ln, col in stack
    ]
    balanced = not unclosed and not unexpected
    return BracketStatus(
        balanced=balanced,
        unclosed_openings=unclosed,
        unexpected_closings=unexpected,
    )


def line_col_to_char_offset(source: str, line: int, column: Optional[int] = 1) -> int:
    """Convert 1-based (line, column) into a clamped 0-based character index."""
    if not source or line <= 1:
        col_offset = max(0, (column or 1) - 1)
        first_line_len = len(source.splitlines()[0]) if source.splitlines() else 0
        return min(col_offset, first_line_len)

    lines = source.splitlines(keepends=True)
    target_idx = min(line - 1, max(0, len(lines) - 1))
    base = sum(len(l) for l in lines[:target_idx])
    line_text = lines[target_idx].rstrip("\r\n") if lines else ""
    col_offset = max(0, min((column or 1) - 1, len(line_text)))
    return base + col_offset

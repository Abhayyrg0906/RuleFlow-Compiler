"""IDE utilities for RuleFlow Compiler Studio: Find/Replace, indentation assist, and diagnostic navigation."""

from .editor_assist import (
    BracketIssue,
    BracketStatus,
    check_bracket_balance,
    compute_next_line_indent,
    format_ruleflow_indentation,
    line_col_to_char_offset,
)
from .find_replace import (
    TextMatch,
    find_matches,
    replace_all_matches,
    replace_single_match,
)
from .navigation import (
    DiagnosticNavTarget,
    ExecutionConsoleState,
    build_execution_console_state,
    extract_diagnostic_targets,
)

__all__ = [
    "BracketIssue",
    "BracketStatus",
    "DiagnosticNavTarget",
    "ExecutionConsoleState",
    "TextMatch",
    "build_execution_console_state",
    "check_bracket_balance",
    "compute_next_line_indent",
    "extract_diagnostic_targets",
    "find_matches",
    "format_ruleflow_indentation",
    "line_col_to_char_offset",
    "replace_all_matches",
    "replace_single_match",
]

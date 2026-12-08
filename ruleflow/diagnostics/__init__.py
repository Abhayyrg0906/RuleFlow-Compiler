"""RuleFlow Diagnostics package.

Provides structured, compiler-wide error diagnostics, source location tracking,
code snippet highlighting with caret indicators, and intelligent typo suggestions.
"""

from .codes import DiagnosticCode
from .diagnostic import (
    Diagnostic,
    DiagnosticCategory,
    DiagnosticSeverity,
    SourceLocation,
    SourceRange,
)
from .formatter import DiagnosticFormatter, format_tokens_for_display
from .highlighter import highlight_ruleflow_html, get_line_numbered_code
from .inspector import (
    TOKEN_CATEGORIES,
    build_token_records,
    categorize_token_type,
    filter_token_records,
    flatten_ast_tree,
    format_source_location_snippet,
)
from .reporter import DiagnosticReporter
from .suggestions import (
    BUILTIN_FUNCTIONS,
    KEYWORDS,
    find_best_match,
    suggest_builtin_function,
    suggest_keyword,
    suggest_variable,
)

__all__ = [
    "DiagnosticCode",
    "Diagnostic",
    "DiagnosticSeverity",
    "DiagnosticCategory",
    "SourceLocation",
    "SourceRange",
    "DiagnosticFormatter",
    "DiagnosticReporter",
    "format_tokens_for_display",
    "highlight_ruleflow_html",
    "get_line_numbered_code",
    "TOKEN_CATEGORIES",
    "build_token_records",
    "categorize_token_type",
    "filter_token_records",
    "flatten_ast_tree",
    "format_source_location_snippet",
    "find_best_match",
    "suggest_variable",
    "suggest_builtin_function",
    "suggest_keyword",
    "BUILTIN_FUNCTIONS",
    "KEYWORDS",
]

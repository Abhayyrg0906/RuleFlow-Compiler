"""Find and Replace engine operating cleanly on active RuleFlow DSL source buffers."""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
import re
from typing import List, Tuple


@dataclass(frozen=True)
class TextMatch:
    """Represents an individual literal search match inside a RuleFlow source file."""

    index: int
    start: int
    end: int
    line: int
    column: int
    text: str
    line_preview: str


def _line_start_offsets(source: str) -> List[int]:
    """Return 0-based character start offset for every line (1-based index + 1)."""
    offsets = [0]
    for line in source.splitlines(keepends=True):
        offsets.append(offsets[-1] + len(line))
    return offsets


def find_matches(
    source: str,
    query: str,
    case_sensitive: bool = False,
    whole_word: bool = False,
) -> List[TextMatch]:
    """Find all literal occurrences of *query* inside *source* with 1-based line/column."""
    if not source or not query:
        return []

    flags = 0 if case_sensitive else re.IGNORECASE
    escaped = re.escape(query)
    pattern = rf"\b{escaped}\b" if whole_word else escaped

    starts = _line_start_offsets(source)
    lines = source.splitlines()
    matches: List[TextMatch] = []

    for idx, m in enumerate(re.finditer(pattern, source, flags=flags)):
        s_pos, e_pos = m.start(), m.end()
        if e_pos <= s_pos:
            continue
        line_zero = max(0, bisect_right(starts, s_pos) - 1)
        line_num = line_zero + 1
        col_num = (s_pos - starts[line_zero]) + 1
        preview = lines[line_zero] if line_zero < len(lines) else ""
        matches.append(
            TextMatch(
                index=idx,
                start=s_pos,
                end=e_pos,
                line=line_num,
                column=col_num,
                text=m.group(0),
                line_preview=preview,
            )
        )
    return matches


def replace_single_match(
    source: str,
    matches: List[TextMatch],
    match_idx: int,
    replacement: str,
) -> Tuple[str, int]:
    """Replace the match at *match_idx* in *matches*; returns (new_source, count_replaced)."""
    if not matches or match_idx < 0 or match_idx >= len(matches):
        return source, 0
    target = matches[match_idx]
    new_source = source[: target.start] + replacement + source[target.end :]
    return new_source, 1


def replace_all_matches(
    source: str,
    query: str,
    replacement: str,
    case_sensitive: bool = False,
    whole_word: bool = False,
) -> Tuple[str, int]:
    """Safely replace all literal occurrences of *query* with *replacement*."""
    matches = find_matches(
        source,
        query,
        case_sensitive=case_sensitive,
        whole_word=whole_word,
    )
    if not matches:
        return source, 0

    parts: List[str] = []
    cursor = 0
    for m in matches:
        parts.append(source[cursor : m.start])
        parts.append(replacement)
        cursor = m.end
    parts.append(source[cursor:])
    return "".join(parts), len(matches)

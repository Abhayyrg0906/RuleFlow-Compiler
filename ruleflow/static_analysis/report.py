"""UTF-8 JSON and Markdown report serializers for Static Analysis Studio."""

from __future__ import annotations

import json
from typing import List

from .models import FindingCategory, StaticAnalysisResult


def format_static_analysis_json(result: StaticAnalysisResult) -> str:
    """Serialize a StaticAnalysisResult into formatted UTF-8 JSON."""
    return json.dumps(result.to_dict(), indent=2, ensure_ascii=False) + "\n"


def format_static_analysis_markdown(result: StaticAnalysisResult) -> str:
    """Render a complete human-readable Markdown static analysis report."""
    lines: List[str] = [
        "# RuleFlow Static Analysis Report",
        "",
        f"- **Source File:** `{result.source_filename}`",
        f"- **Analysis Status:** `{result.status.upper()}`",
        f"- **Source Fingerprint:** `{result.source_fingerprint}`",
        f"- **Analyzed Units:** `{result.analyzed_units_count}`",
        "",
    ]

    if result.status != "passed":
        lines.extend(
            [
                "## Compilation Gate Blocker",
                f"- **Stage:** {result.compile_error_stage or 'Unknown'}",
                f"- **Details:** {result.compile_error_message or 'Source could not be analyzed cleanly.'}",
                "",
            ]
        )
        return "\n".join(lines)

    lines.extend(
        [
            "## Summary",
            f"- **Total Findings:** {len(result.findings)}",
            f"- **Errors:** {result.error_count}",
            f"- **Warnings:** {result.warning_count}",
            f"- **Informational:** {result.info_count}",
            f"- **Max Cyclomatic Complexity:** {result.max_complexity}",
            f"- **Project Complexity Thresholds:** Low <= {result.thresholds.low_max}, "
            f"Moderate <= {result.thresholds.moderate_max}, High <= {result.thresholds.high_max}",
            "",
            "## Findings",
        ]
    )

    if not result.findings:
        lines.append("No static analysis findings or issues were detected.")
    else:
        lines.append("| ID | Severity | Category | Unit | Line | Col | Description |")
        lines.append("|---|---|---|---|---|---|---|")
        for f in result.findings:
            ln = str(f.line) if f.line is not None else "—"
            col = str(f.column) if f.column is not None else "—"
            desc = f.description.replace("|", "\\|")
            lines.append(
                f"| `{f.finding_id}` | {f.severity.value} | `{f.category.value}` | "
                f"`{f.unit_name}` | {ln} | {col} | {desc} |"
            )

    lines.extend(["", "## Cyclomatic Complexity"])
    if not result.complexity_metrics:
        lines.append("No rules or functions found to measure.")
    else:
        lines.append("| Unit | Kind | Complexity | Classification (Project-Defined) | Decision Points | Max Nesting |")
        lines.append("|---|---|---|---|---|---|")
        for m in result.complexity_metrics:
            lines.append(
                f"| `{m.unit_name}` | {m.unit_kind} | {m.complexity} | "
                f"{m.classification} | {m.decision_points} | {m.max_nesting_depth} |"
            )

    lines.extend(["", "## Function Call Analysis"])
    if not result.functions:
        lines.append("No user-defined functions declared.")
    else:
        for fn in result.functions:
            status = "Unused" if fn.is_unused else f"Called {fn.call_count} time(s)"
            rec_note = " [Recursive Cycle]" if fn.is_recursive else ""
            callers_str = ", ".join(fn.callers) if fn.callers else "None"
            lines.append(f"- `{fn.name}` (Line {fn.line}): {status}{rec_note} • Callers: {callers_str}")

    lines.extend(["", "## Optimization Suggestions"])
    opt_suggestions = [f for f in result.findings if f.category == FindingCategory.OPTIMIZATION_SUGGESTION]
    if not opt_suggestions:
        lines.append("No optimization suggestions were generated.")
    else:
        for sug in opt_suggestions:
            loc = f"Line {sug.line}, Col {sug.column}" if (sug.line and sug.column) else (f"Line {sug.line}" if sug.line else "General")
            advice = f" Consider: {sug.suggestion}" if sug.suggestion else ""
            lines.append(f"- **`{sug.finding_id}`** (`{sug.unit_name}` • {loc}): {sug.title} — {sug.description}{advice}")

    lines.append("")
    return "\n".join(lines)

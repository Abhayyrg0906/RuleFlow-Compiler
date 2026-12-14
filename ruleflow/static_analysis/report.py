"""UTF-8 JSON and Markdown report serializers for Static Analysis Studio."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from .models import FindingCategory, StaticAnalysisResult


def format_static_analysis_json(
    result: StaticAnalysisResult,
    comparison: Optional[Any] = None,
) -> str:
    """Serialize a StaticAnalysisResult (plus optional snapshot comparison) into UTF-8 JSON."""
    payload: Dict[str, Any] = result.to_dict()
    if comparison is not None and hasattr(comparison, "to_dict"):
        payload["comparison"] = comparison.to_dict()
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"


def format_static_analysis_markdown(
    result: StaticAnalysisResult,
    comparison: Optional[Any] = None,
) -> str:
    """Render a complete human-readable Markdown static analysis report."""
    lines: List[str] = [
        "# RuleFlow Static Analysis Report",
        "",
        f"- **Project Name:** `{result.project_name}`",
        f"- **Source File:** `{result.source_filename}`",
        f"- **Analysis Timestamp:** `{result.timestamp}`",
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

    by_sev = result.findings_by_severity()
    by_cat = result.findings_by_category()
    lines.extend(
        [
            "## Summary",
            f"- **Total Findings:** {len(result.findings)}",
            f"- **Errors:** {result.error_count}",
            f"- **Warnings:** {result.warning_count}",
            f"- **Informational:** {result.info_count}",
            f"- **Unused Variables / Parameters:** {result.unused_variable_count}",
            f"- **Unused Functions:** {result.unused_function_count}",
            f"- **Unreachable / Dead Code:** {result.unreachable_count}",
            f"- **High-Complexity Units:** {result.high_complexity_count}",
            f"- **Average Cyclomatic Complexity:** {result.average_complexity}",
            f"- **Max Cyclomatic Complexity:** {result.max_complexity}",
            f"- **Findings by Severity:** {by_sev or 'None'}",
            f"- **Findings by Category:** {by_cat or 'None'}",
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

    if comparison is not None:
        lines.extend(["", "## Snapshot Comparison"])
        if getattr(comparison, "mismatch_warning", None):
            lines.append(f"- **Warning:** {comparison.mismatch_warning}")
        if getattr(comparison, "comparable", False):
            lines.extend(
                [
                    f"- **Baseline:** `{comparison.baseline_filename}` (`{comparison.baseline_fingerprint[:10]}`)",
                    f"- **Current:** `{comparison.current_filename}` (`{comparison.current_fingerprint[:10]}`)",
                    f"- **New Findings:** {len(comparison.new_findings)}",
                    f"- **Resolved Findings:** {len(comparison.resolved_findings)}",
                    f"- **Unchanged Findings:** {len(comparison.unchanged_findings)}",
                ]
            )

    lines.append("")
    return "\n".join(lines)

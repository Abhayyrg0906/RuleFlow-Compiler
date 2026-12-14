"""UTF-8 benchmark & optimization report formatters (TXT, JSON, Markdown, CSV)."""

from __future__ import annotations

import csv
import io
import json
from typing import List

from .engine import format_duration_adaptive
from .models import BenchmarkResult


def build_benchmark_report(result: BenchmarkResult) -> str:
    """Format a complete UTF-8 benchmark and optimization analysis plain-text report."""
    lines: List[str] = [
        "================================================================",
        "RuleFlow Compiler Studio - Compiler Benchmark Report",
        "================================================================",
        f"Project Name    : {result.project_name}",
        f"Source Filename : {result.source_filename}",
        f"Fingerprint     : {result.source_fingerprint}",
        f"Benchmark Time  : {result.timestamp}",
        f"Benchmark Status: {result.status}",
        f"Comparison Mode : {result.comparison_mode}",
        f"Warm-up Runs    : {result.warmup_runs}",
        f"Repetitions     : {result.repetitions}",
    ]
    if result.failed_stage:
        lines.append(f"Failed Stage    : {result.failed_stage}")
    if result.error_message:
        lines.append(f"Error Details   : {result.error_message}")

    lines.extend(["", "Individual Compiler Stage Timings (ms):", "-" * 64])
    for st in result.stage_stats:
        if not st.samples_ms:
            lines.append(f"{st.stage_name:<30} | Not Executed (0 samples)")
        else:
            lines.append(
                f"{st.stage_name:<30} | mean={st.mean_ms:.4f} | median={st.median_ms:.4f} "
                f"| min={st.min_ms:.4f} | max={st.max_ms:.4f} (ok={st.succeeded_runs}, fail={st.failed_runs})"
            )

    if result.compilation_total_stats:
        ct = result.compilation_total_stats
        lines.extend(["", "Total Compilation Time (Stages 01-06, ms):"])
        if ct.samples_ms:
            lines.append(
                f"  mean={ct.mean_ms:.4f} | median={ct.median_ms:.4f} "
                f"| min={ct.min_ms:.4f} | max={ct.max_ms:.4f}"
            )
        else:
            lines.append("  Not Available (Compilation failed before completion)")

    if result.execution_stats:
        ex = result.execution_stats
        lines.extend(["", f"VM Execution Timings ({ex.stage_name}, ms):"])
        lines.append(
            f"  VM Steps Executed: {result.execution_step_count if result.execution_step_count is not None else 'Not Available'}"
        )
        if ex.samples_ms:
            lines.append(
                f"  mean={ex.mean_ms:.4f} | median={ex.median_ms:.4f} "
                f"| min={ex.min_ms:.4f} | max={ex.max_ms:.4f} (ok={ex.succeeded_runs}, fail={ex.failed_runs})"
            )
        else:
            lines.append("  Not Executed")

    if result.original_execution_stats and result.comparison_mode == "both":
        ox = result.original_execution_stats
        lines.extend(["", "Original (Unoptimized) TAC VM Execution Timings (ms):"])
        lines.append(
            f"  VM Steps Executed: {result.original_execution_step_count if result.original_execution_step_count is not None else 'Not Available'}"
        )
        if ox.samples_ms:
            lines.append(
                f"  mean={ox.mean_ms:.4f} | median={ox.median_ms:.4f} "
                f"| min={ox.min_ms:.4f} | max={ox.max_ms:.4f}"
            )
        else:
            lines.append("  Not Executed")

    opt = result.optimization_analysis
    lines.extend(["", "Optimization Analysis:", "-" * 64])
    if not opt.available:
        lines.append("  Not Available (IR/Optimization did not execute)")
    else:
        ratio_text = (
            f"{opt.reduction_percentage:.2f}%"
            if opt.has_meaningful_ratio
            else "N/A (0 original instructions)"
        )
        lines.extend(
            [
                f"  Original TAC Instructions : {opt.raw_instruction_count}",
                f"  Optimized TAC Instructions: {opt.optimized_instruction_count}",
                f"  Instructions Removed      : {opt.instructions_removed}",
                f"  Reduction Percentage      : {ratio_text}",
                f"  Transformations Logged    : {len(opt.transformations)}",
            ]
        )
        for tr in opt.transformations:
            lines.append(f"    - {tr}")
        lines.append(f"  Note: {opt.note}")

    eff = result.optimization_effectiveness
    lines.extend(["", "Optimization Runtime Effectiveness:", "-" * 64])
    lines.append(f"  Verdict : {eff.verdict}")
    lines.append(f"  Summary : {eff.summary}")

    if result.insights:
        lines.extend(["", "Performance Observations:", "-" * 64])
        for ins in result.insights:
            lines.append(f"  - {ins}")

    lines.extend(
        [
            "",
            "Known Measurement Methodology & Limitations:",
            "  - Measured via Python stdlib time.perf_counter() around pure compiler/VM calls (excluding Streamlit UI rendering).",
            "  - Single-process Windows timing may exhibit OS scheduler jitter on sub-millisecond programs.",
            "  - Fewer TAC instructions reflect static IR reduction and do not automatically guarantee lower wall-clock time.",
            "",
        ]
    )
    return "\n".join(lines)


def build_benchmark_json(result: BenchmarkResult) -> str:
    """Serialize a BenchmarkResult cleanly as formatted UTF-8 JSON."""
    return json.dumps(result.to_dict(), indent=2, ensure_ascii=False) + "\n"


def build_benchmark_markdown(result: BenchmarkResult) -> str:
    """Render a structured Markdown benchmark report."""
    lines: List[str] = [
        "# RuleFlow Compiler Benchmark Report",
        "",
        f"- **Project:** `{result.project_name}`",
        f"- **Source File:** `{result.source_filename}`",
        f"- **Source Fingerprint:** `{result.source_fingerprint}`",
        f"- **Timestamp:** `{result.timestamp}`",
        f"- **Status:** `{result.status}`",
        f"- **Configuration:** `mode={result.comparison_mode}`, `warmup={result.warmup_runs}`, `repetitions={result.repetitions}`",
        "",
        "## Compiler & Execution Timings",
        "| Operation | Mean | Median | Min | Max | Succeeded | Failed |",
        "|---|---|---|---|---|---|---|",
    ]
    rows = [*result.stage_stats]
    if result.compilation_total_stats:
        rows.append(result.compilation_total_stats)
    if result.original_execution_stats:
        rows.append(result.original_execution_stats)
    if result.execution_stats:
        rows.append(result.execution_stats)

    for st in rows:
        if st.samples_ms:
            lines.append(
                f"| `{st.stage_name}` | {format_duration_adaptive(st.mean_ms)} | "
                f"{format_duration_adaptive(st.median_ms)} | {format_duration_adaptive(st.min_ms)} | "
                f"{format_duration_adaptive(st.max_ms)} | {st.succeeded_runs} | {st.failed_runs} |"
            )
        else:
            lines.append(
                f"| `{st.stage_name}` | N/A | N/A | N/A | N/A | {st.succeeded_runs} | {st.failed_runs} |"
            )

    opt = result.optimization_analysis
    eff = result.optimization_effectiveness
    lines.extend(["", "## Optimization Effectiveness"])
    if opt.available:
        pct_txt = f"{opt.reduction_percentage:.2f}%" if opt.has_meaningful_ratio else "N/A"
        lines.append(
            f"- **TAC Instructions:** `{opt.raw_instruction_count}` original -> `{opt.optimized_instruction_count}` optimized "
            f"(`{opt.instructions_removed}` removed, `{pct_txt}`)"
        )
    lines.append(f"- **Runtime Verdict:** `{eff.verdict}` — {eff.summary}")

    if result.insights:
        lines.extend(["", "## Performance Observations"])
        for ins in result.insights:
            lines.append(f"- {ins}")

    lines.append("")
    return "\n".join(lines)


def build_benchmark_csv(result: BenchmarkResult) -> str:
    """Export per-stage and VM benchmark summary statistics as UTF-8 CSV."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(
        [
            "project_name",
            "source_filename",
            "source_fingerprint",
            "timestamp",
            "stage_id",
            "stage_name",
            "mean_ms",
            "median_ms",
            "min_ms",
            "max_ms",
            "succeeded_runs",
            "failed_runs",
        ]
    )
    rows = [*result.stage_stats]
    if result.compilation_total_stats:
        rows.append(result.compilation_total_stats)
    if result.original_execution_stats:
        rows.append(result.original_execution_stats)
    if result.execution_stats:
        rows.append(result.execution_stats)

    for st in rows:
        writer.writerow(
            [
                result.project_name,
                result.source_filename,
                result.source_fingerprint,
                result.timestamp,
                st.stage_id,
                st.stage_name,
                f"{st.mean_ms:.6f}" if st.samples_ms else "",
                f"{st.median_ms:.6f}" if st.samples_ms else "",
                f"{st.min_ms:.6f}" if st.samples_ms else "",
                f"{st.max_ms:.6f}" if st.samples_ms else "",
                st.succeeded_runs,
                st.failed_runs,
            ]
        )
    return buf.getvalue()

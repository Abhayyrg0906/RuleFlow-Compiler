"""UTF-8 benchmark & optimization report formatter for RuleFlow Benchmark Studio."""

from __future__ import annotations

from .models import BenchmarkResult


def build_benchmark_report(result: BenchmarkResult) -> str:
    """Format a complete UTF-8 benchmark and optimization analysis report."""
    lines = [
        "================================================================",
        "RuleFlow Compiler Studio - Compiler Benchmark Report",
        "================================================================",
        f"Source Filename : {result.source_filename}",
        f"Benchmark Time  : {result.timestamp}",
        f"Benchmark Status: {result.status}",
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
        lines.extend(["", "VM Execution Timings (Separate Stage 07, ms):"])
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

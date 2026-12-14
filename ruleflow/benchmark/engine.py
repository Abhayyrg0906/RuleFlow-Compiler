"""High-resolution compiler stage and VM execution benchmarking engine."""

from __future__ import annotations

from datetime import datetime
import math
import statistics
import time
from typing import Any, Dict, List, Optional, Tuple
import uuid

from ruleflow.codegen import CodeGenerator
from ruleflow.diagnostics import DiagnosticReporter
from ruleflow.execution import Executor
from ruleflow.ir import IRGenerator
from ruleflow.lexer import Lexer, LexerError
from ruleflow.optimizer import Optimizer
from ruleflow.parser import Parser, ParserError
from ruleflow.semantic import SemanticAnalyzer, SemanticError
from ruleflow.testing.engine import compute_source_fingerprint

from .models import (
    BenchmarkHistoryEntry,
    BenchmarkResult,
    OptimizationAnalysis,
    OptimizationEffectiveness,
    StageTimingStats,
)

MAX_WARMUP_RUNS = 10
MAX_REPETITIONS = 100
MAX_BENCHMARK_HISTORY = 30
VALID_COMPARISON_MODES = frozenset({"both", "optimized", "original"})

STAGE_SPECS: List[Tuple[str, str]] = [
    ("lexer", "01. Lexical Analysis"),
    ("parser", "02. Syntax Analysis"),
    ("semantic", "03. Semantic Analysis"),
    ("ir", "04. IR Generation"),
    ("optimizer", "05. Code Optimization"),
    ("codegen", "06. Code Generation"),
]


def format_duration_adaptive(ms: Optional[float]) -> str:
    """Format a millisecond duration cleanly in µs (< 1 ms) or ms (>= 1 ms)."""
    if ms is None or not math.isfinite(float(ms)):
        return "N/A"
    val = float(ms)
    if abs(val) < 1.0:
        return f"{val * 1000.0:.1f} µs"
    return f"{val:.3f} ms"


def summarize_samples(
    stage_id: str,
    stage_name: str,
    samples_ms: List[float],
    *,
    succeeded_runs: int,
    failed_runs: int,
    notes: str = "",
) -> StageTimingStats:
    """Compute real mean, median, min, max statistics over measured millisecond samples."""
    clean_samples = [
        float(val) for val in samples_ms if val is not None and math.isfinite(float(val)) and float(val) >= 0.0
    ]
    if not clean_samples:
        return StageTimingStats(
            stage_id=stage_id,
            stage_name=stage_name,
            samples_ms=[],
            mean_ms=0.0,
            median_ms=0.0,
            min_ms=0.0,
            max_ms=0.0,
            succeeded_runs=succeeded_runs,
            failed_runs=failed_runs,
            notes=notes,
        )
    return StageTimingStats(
        stage_id=stage_id,
        stage_name=stage_name,
        samples_ms=clean_samples,
        mean_ms=statistics.mean(clean_samples),
        median_ms=statistics.median(clean_samples),
        min_ms=min(clean_samples),
        max_ms=max(clean_samples),
        succeeded_runs=succeeded_runs,
        failed_runs=failed_runs,
        notes=notes,
    )


def analyze_optimization(
    raw_ir: Optional[List[Any]],
    optimized_ir: Optional[List[Any]],
    transformations: Optional[List[str]] = None,
    warnings: Optional[List[str]] = None,
) -> OptimizationAnalysis:
    """Compute real TAC instruction reduction metrics and optimization logs."""
    if raw_ir is None or optimized_ir is None:
        return OptimizationAnalysis(available=False)

    raw_count = len(raw_ir)
    opt_count = len(optimized_ir)
    removed = raw_count - opt_count
    if raw_count > 0:
        reduction_pct = round((removed / raw_count) * 100.0, 2)
        meaningful = True
    else:
        reduction_pct = 0.0
        meaningful = False

    return OptimizationAnalysis(
        available=True,
        raw_instruction_count=raw_count,
        optimized_instruction_count=opt_count,
        instructions_removed=removed,
        reduction_percentage=reduction_pct,
        has_meaningful_ratio=meaningful,
        transformations=list(transformations or []),
        original_tac_lines=[str(inst) for inst in raw_ir],
        optimized_tac_lines=[str(inst) for inst in optimized_ir],
        warnings=list(warnings or []),
    )


def compute_optimization_effectiveness(
    original_stats: Optional[StageTimingStats],
    optimized_stats: Optional[StageTimingStats],
    opt_analysis: OptimizationAnalysis,
) -> OptimizationEffectiveness:
    """Compute honest runtime speedup or regression between Original and Optimized TAC execution."""
    ir_removed = opt_analysis.instructions_removed if opt_analysis.available else 0
    ir_pct = opt_analysis.reduction_percentage if (opt_analysis.available and opt_analysis.has_meaningful_ratio) else 0.0

    if (
        original_stats is None
        or optimized_stats is None
        or not original_stats.samples_ms
        or not optimized_stats.samples_ms
    ):
        return OptimizationEffectiveness(
            comparable=False,
            original_mean_ms=(original_stats.mean_ms if original_stats and original_stats.samples_ms else None),
            optimized_mean_ms=(optimized_stats.mean_ms if optimized_stats and optimized_stats.samples_ms else None),
            verdict="Unavailable",
            ir_instructions_removed=ir_removed,
            ir_reduction_pct=ir_pct,
            summary="Both Original and Optimized TAC execution timings are required to compare wall-clock impact.",
        )

    orig_mean = float(original_stats.mean_ms)
    opt_mean = float(optimized_stats.mean_ms)
    delta_ms = opt_mean - orig_mean  # Negative => optimized was faster

    if orig_mean <= 0.0:
        return OptimizationEffectiveness(
            comparable=True,
            original_mean_ms=orig_mean,
            optimized_mean_ms=opt_mean,
            time_delta_ms=delta_ms,
            speedup_pct=None,
            verdict="Neutral",
            ir_instructions_removed=ir_removed,
            ir_reduction_pct=ir_pct,
            summary=(
                "Baseline Original TAC execution measured 0.000 ms; percentage speedup is undefined "
                "for zero-duration baselines."
            ),
        )

    pct_change = round(((orig_mean - opt_mean) / orig_mean) * 100.0, 2)
    if pct_change >= 1.0:
        verdict = "Improvement"
        summary = (
            f"Optimized TAC executed {abs(pct_change):.2f}% faster "
            f"({format_duration_adaptive(orig_mean)} -> {format_duration_adaptive(opt_mean)}, "
            f"removed {ir_removed} IR instruction(s))."
        )
    elif pct_change <= -1.0:
        verdict = "Regression"
        summary = (
            f"Optimized TAC executed {abs(pct_change):.2f}% slower "
            f"({format_duration_adaptive(orig_mean)} -> {format_duration_adaptive(opt_mean)}) "
            f"despite {ir_removed} IR instruction(s) removed (sub-millisecond overhead or OS jitter)."
        )
    else:
        verdict = "Neutral"
        summary = (
            f"Measured VM execution time was nearly identical ({pct_change:+.2f}%, "
            f"{format_duration_adaptive(orig_mean)} vs {format_duration_adaptive(opt_mean)}), "
            f"with {ir_removed} IR instruction(s) removed."
        )

    return OptimizationEffectiveness(
        comparable=True,
        original_mean_ms=orig_mean,
        optimized_mean_ms=opt_mean,
        time_delta_ms=delta_ms,
        speedup_pct=pct_change,
        verdict=verdict,
        ir_instructions_removed=ir_removed,
        ir_reduction_pct=ir_pct,
        summary=summary,
    )


def generate_performance_insights(
    result: BenchmarkResult,
    previous_result: Optional[BenchmarkResult] = None,
) -> List[str]:
    """Produce strictly evidence-based observations from measured benchmark metrics."""
    insights: List[str] = []

    if result.status != "COMPLETED":
        insights.append(
            f"Benchmark ended with status '{result.status}' at '{result.failed_stage or 'Unknown'}'; "
            "partial or failed stages are excluded from speedup claims."
        )
        return insights

    opt = result.optimization_analysis
    eff = result.optimization_effectiveness

    if opt.available:
        if opt.instructions_removed > 0:
            insights.append(
                f"Static IR optimizer eliminated {opt.instructions_removed} TAC instruction(s) "
                f"({opt.raw_instruction_count} -> {opt.optimized_instruction_count}, {opt.reduction_percentage:.2f}%)."
            )
        else:
            insights.append(
                f"Optimizer kept all {opt.raw_instruction_count} TAC instruction(s) unchanged; no redundant temporaries or constant folds applied."
            )

    if eff.comparable:
        if eff.verdict == "Improvement" and eff.speedup_pct is not None:
            insights.append(
                f"Optimized TAC improved average VM execution time by {eff.speedup_pct:.2f}% under identical inputs."
            )
        elif eff.verdict == "Regression" and eff.speedup_pct is not None:
            insights.append(
                f"Optimized TAC did not improve measured wall-clock VM execution time ({eff.speedup_pct:.2f}% regression vs Original TAC)."
            )
        else:
            insights.append(
                "Original TAC and Optimized TAC execution times were within ±1% under current repetition settings."
            )

    ex = result.execution_stats
    if ex and len(ex.samples_ms) >= 2 and ex.mean_ms > 0.0:
        stdev = statistics.stdev(ex.samples_ms)
        cv = stdev / ex.mean_ms
        if cv <= 0.15:
            insights.append(
                f"Repeated VM measurements are relatively stable (spread {format_duration_adaptive(ex.min_ms)}–{format_duration_adaptive(ex.max_ms)}, CV={cv:.2f})."
            )
        elif cv >= 0.35:
            insights.append(
                f"Benchmark repetitions show high timing variation (min {format_duration_adaptive(ex.min_ms)} vs max {format_duration_adaptive(ex.max_ms)}, CV={cv:.2f}); consider increasing warm-up or repetition counts."
            )

    if (
        previous_result is not None
        and previous_result.source_fingerprint == result.source_fingerprint
        and previous_result.status == "COMPLETED"
        and previous_result.execution_stats is not None
        and previous_result.execution_stats.samples_ms
        and ex is not None
        and ex.samples_ms
        and previous_result.execution_stats.mean_ms > 0.0
    ):
        prev_mean = previous_result.execution_stats.mean_ms
        cur_mean = ex.mean_ms
        delta_pct = ((cur_mean - prev_mean) / prev_mean) * 100.0
        if delta_pct > 2.0:
            insights.append(
                f"Average VM execution time increased by {delta_pct:.2f}% compared with the previous matched run "
                f"({format_duration_adaptive(prev_mean)} -> {format_duration_adaptive(cur_mean)})."
            )
        elif delta_pct < -2.0:
            insights.append(
                f"Average VM execution time decreased by {abs(delta_pct):.2f}% compared with the previous matched run "
                f"({format_duration_adaptive(prev_mean)} -> {format_duration_adaptive(cur_mean)})."
            )

    return insights


def _execute_timed_single_pass(
    *,
    source_code: str,
    input_types: Optional[Dict[str, str]],
    runtime_inputs: Optional[Dict[str, Any]],
    max_steps: int,
    comparison_mode: str = "both",
) -> Dict[str, Any]:
    """Run one instrumented pass measuring each compiler stage separately from VM execution."""
    stage_ms: Dict[str, float] = {}
    failed_stage: Optional[str] = None
    error_message: Optional[str] = None
    raw_ir = None
    opt_ir = None
    opt_log: List[str] = []
    opt_warnings: List[str] = []
    target_code_opt = None
    symbol_table: Dict[str, Any] = {}
    exec_ms: Optional[float] = None
    exec_steps: Optional[int] = None
    exec_ok = False
    orig_exec_ms: Optional[float] = None
    orig_exec_steps: Optional[int] = None
    orig_exec_ok = False

    # --- Compilation Stages (01-06) timed cleanly without UI overhead ---
    compile_t0 = time.perf_counter()
    try:
        t0 = time.perf_counter()
        tokens = Lexer(source_code).tokenize()
        stage_ms["lexer"] = (time.perf_counter() - t0) * 1000.0
    except LexerError as err:
        stage_ms["lexer"] = (time.perf_counter() - t0) * 1000.0
        return {
            "compile_ok": False,
            "exec_ok": False,
            "failed_stage": "01. Lexical Analysis",
            "error_message": str(err),
            "stage_ms": stage_ms,
            "compile_total_ms": (time.perf_counter() - compile_t0) * 1000.0,
            "exec_ms": None,
            "exec_steps": None,
            "orig_exec_ms": None,
            "orig_exec_steps": None,
            "orig_exec_ok": False,
            "raw_ir": None,
            "opt_ir": None,
            "opt_log": [],
            "opt_warnings": [],
        }

    try:
        t0 = time.perf_counter()
        ast_root = Parser(tokens, source_code=source_code, recovery=True).parse()
        stage_ms["parser"] = (time.perf_counter() - t0) * 1000.0
    except ParserError as err:
        stage_ms["parser"] = (time.perf_counter() - t0) * 1000.0
        return {
            "compile_ok": False,
            "exec_ok": False,
            "failed_stage": "02. Syntax Analysis",
            "error_message": str(err),
            "stage_ms": stage_ms,
            "compile_total_ms": (time.perf_counter() - compile_t0) * 1000.0,
            "exec_ms": None,
            "exec_steps": None,
            "orig_exec_ms": None,
            "orig_exec_steps": None,
            "orig_exec_ok": False,
            "raw_ir": None,
            "opt_ir": None,
            "opt_log": [],
            "opt_warnings": [],
        }

    try:
        t0 = time.perf_counter()
        analyzer = SemanticAnalyzer(
            ast_root,
            input_types=input_types,
            source_code=source_code,
            recovery=True,
        )
        analyzer.analyze()
        stage_ms["semantic"] = (time.perf_counter() - t0) * 1000.0
        symbol_table = dict(analyzer.symbol_table)
    except SemanticError as err:
        stage_ms["semantic"] = (time.perf_counter() - t0) * 1000.0
        return {
            "compile_ok": False,
            "exec_ok": False,
            "failed_stage": "03. Semantic Analysis",
            "error_message": str(err),
            "stage_ms": stage_ms,
            "compile_total_ms": (time.perf_counter() - compile_t0) * 1000.0,
            "exec_ms": None,
            "exec_steps": None,
            "orig_exec_ms": None,
            "orig_exec_steps": None,
            "orig_exec_ok": False,
            "raw_ir": None,
            "opt_ir": None,
            "opt_log": [],
            "opt_warnings": [],
        }

    t0 = time.perf_counter()
    raw_ir = IRGenerator(ast_root).generate()
    stage_ms["ir"] = (time.perf_counter() - t0) * 1000.0

    t0 = time.perf_counter()
    opt_reporter = DiagnosticReporter(source_code=source_code)
    optimizer = Optimizer(raw_ir, reporter=opt_reporter)
    opt_ir = optimizer.optimize()
    stage_ms["optimizer"] = (time.perf_counter() - t0) * 1000.0
    opt_log = optimizer.get_log()
    opt_warnings = [f"[{w.code}] {w.message}" for w in opt_reporter.get_warnings()]

    t0 = time.perf_counter()
    target_code_opt = CodeGenerator(opt_ir).generate()
    stage_ms["codegen"] = (time.perf_counter() - t0) * 1000.0

    compile_total_ms = (time.perf_counter() - compile_t0) * 1000.0

    # --- VM Execution (Stage 07) timed strictly independently ---
    if comparison_mode in ("both", "optimized"):
        executor_opt = Executor(target_code_opt, symbol_table=symbol_table, max_steps=max_steps)
        exec_t0 = time.perf_counter()
        exec_res = executor_opt.execute(dict(runtime_inputs or {}))
        exec_ms = (time.perf_counter() - exec_t0) * 1000.0
        exec_steps = exec_res.steps
        if exec_res.status in ("success", "ready"):
            exec_ok = True
        else:
            exec_ok = False
            failed_stage = "07. Rule Execution"
            error_message = exec_res.error or exec_res.message or "Runtime execution failed."

    if comparison_mode in ("both", "original"):
        target_code_orig = CodeGenerator(raw_ir).generate()
        executor_orig = Executor(target_code_orig, symbol_table=symbol_table, max_steps=max_steps)
        orig_t0 = time.perf_counter()
        orig_res = executor_orig.execute(dict(runtime_inputs or {}))
        orig_exec_ms = (time.perf_counter() - orig_t0) * 1000.0
        orig_exec_steps = orig_res.steps
        if orig_res.status in ("success", "ready"):
            orig_exec_ok = True
        else:
            orig_exec_ok = False
            if failed_stage is None:
                failed_stage = "07. Rule Execution (Original TAC)"
                error_message = orig_res.error or orig_res.message or "Original TAC runtime execution failed."

    return {
        "compile_ok": True,
        "exec_ok": exec_ok,
        "failed_stage": failed_stage,
        "error_message": error_message,
        "stage_ms": stage_ms,
        "compile_total_ms": compile_total_ms,
        "exec_ms": exec_ms,
        "exec_steps": exec_steps,
        "orig_exec_ms": orig_exec_ms,
        "orig_exec_steps": orig_exec_steps,
        "orig_exec_ok": orig_exec_ok,
        "raw_ir": raw_ir,
        "opt_ir": opt_ir,
        "opt_log": opt_log,
        "opt_warnings": opt_warnings,
    }


def run_benchmark(
    *,
    source_code: str,
    source_filename: str = "custom_rule.rf",
    input_types: Optional[Dict[str, str]] = None,
    runtime_inputs: Optional[Dict[str, Any]] = None,
    warmup_runs: int = 1,
    repetitions: int = 5,
    max_steps: int = 10000,
    timestamp: Optional[datetime] = None,
    comparison_mode: str = "both",
    project_name: str = "Standalone",
    previous_result: Optional[BenchmarkResult] = None,
) -> BenchmarkResult:
    """Measure genuine stage-by-stage compilation and separate VM execution performance."""
    bounded_warmup = max(0, min(MAX_WARMUP_RUNS, int(warmup_runs)))
    bounded_reps = max(1, min(MAX_REPETITIONS, int(repetitions)))
    mode = comparison_mode if comparison_mode in VALID_COMPARISON_MODES else "both"
    fp = compute_source_fingerprint(source_code, input_types)
    now_str = (timestamp or datetime.now()).strftime("%Y-%m-%d %H:%M:%S")

    # Warm-up passes (unrecorded)
    for _ in range(bounded_warmup):
        _execute_timed_single_pass(
            source_code=source_code,
            input_types=input_types,
            runtime_inputs=runtime_inputs,
            max_steps=max_steps,
            comparison_mode=mode,
        )

    samples_by_stage: Dict[str, List[float]] = {sid: [] for sid, _ in STAGE_SPECS}
    ok_by_stage: Dict[str, int] = {sid: 0 for sid, _ in STAGE_SPECS}
    fail_by_stage: Dict[str, int] = {sid: 0 for sid, _ in STAGE_SPECS}

    compile_totals: List[float] = []
    compile_ok_runs = 0
    compile_fail_runs = 0

    exec_samples: List[float] = []
    exec_ok_runs = 0
    exec_fail_runs = 0

    orig_exec_samples: List[float] = []
    orig_exec_ok_runs = 0
    orig_exec_fail_runs = 0

    last_pass: Optional[Dict[str, Any]] = None
    first_failure_stage: Optional[str] = None
    first_error_msg: Optional[str] = None
    last_exec_steps: Optional[int] = None
    last_orig_steps: Optional[int] = None

    for _ in range(bounded_reps):
        pass_res = _execute_timed_single_pass(
            source_code=source_code,
            input_types=input_types,
            runtime_inputs=runtime_inputs,
            max_steps=max_steps,
            comparison_mode=mode,
        )
        last_pass = pass_res

        for sid, sname in STAGE_SPECS:
            if sid in pass_res["stage_ms"]:
                samples_by_stage[sid].append(pass_res["stage_ms"][sid])
                if pass_res["failed_stage"] == sname:
                    fail_by_stage[sid] += 1
                else:
                    ok_by_stage[sid] += 1

        if pass_res["compile_ok"]:
            compile_totals.append(pass_res["compile_total_ms"])
            compile_ok_runs += 1
        else:
            compile_fail_runs += 1
            if first_failure_stage is None:
                first_failure_stage = pass_res["failed_stage"]
                first_error_msg = pass_res["error_message"]

        if pass_res["exec_ms"] is not None:
            last_exec_steps = pass_res["exec_steps"]
            exec_samples.append(pass_res["exec_ms"])
            if pass_res["exec_ok"]:
                exec_ok_runs += 1
            else:
                exec_fail_runs += 1
                if first_failure_stage is None:
                    first_failure_stage = pass_res["failed_stage"]
                    first_error_msg = pass_res["error_message"]

        if pass_res["orig_exec_ms"] is not None:
            last_orig_steps = pass_res["orig_exec_steps"]
            orig_exec_samples.append(pass_res["orig_exec_ms"])
            if pass_res["orig_exec_ok"]:
                orig_exec_ok_runs += 1
            else:
                orig_exec_fail_runs += 1
                if first_failure_stage is None:
                    first_failure_stage = pass_res["failed_stage"]
                    first_error_msg = pass_res["error_message"]

    stage_stats = [
        summarize_samples(
            sid,
            sname,
            samples_by_stage[sid],
            succeeded_runs=ok_by_stage[sid],
            failed_runs=fail_by_stage[sid],
        )
        for sid, sname in STAGE_SPECS
    ]

    comp_total_stats = summarize_samples(
        "compilation_total",
        "Total Compilation (Stages 01-06)",
        compile_totals,
        succeeded_runs=compile_ok_runs,
        failed_runs=compile_fail_runs,
    )

    # Preserve execution_stats contract for both single-mode and comparison-mode runs
    primary_samples = orig_exec_samples if mode == "original" else exec_samples
    primary_ok = orig_exec_ok_runs if mode == "original" else exec_ok_runs
    primary_fail = orig_exec_fail_runs if mode == "original" else exec_fail_runs
    primary_steps = last_orig_steps if mode == "original" else last_exec_steps
    exec_notes = (
        f"Measured failed runs ({primary_fail}) preserved cleanly."
        if primary_fail > 0
        else ""
    )
    execution_stats = summarize_samples(
        "execution",
        "07. VM Execution" if mode != "original" else "07. VM Execution (Original TAC)",
        primary_samples,
        succeeded_runs=primary_ok,
        failed_runs=primary_fail,
        notes=exec_notes,
    )

    orig_execution_stats = (
        summarize_samples(
            "execution_original",
            "07a. Original TAC VM Execution",
            orig_exec_samples,
            succeeded_runs=orig_exec_ok_runs,
            failed_runs=orig_exec_fail_runs,
        )
        if mode in ("both", "original")
        else None
    )

    if last_pass and last_pass["raw_ir"] is not None:
        opt_analysis = analyze_optimization(
            last_pass["raw_ir"],
            last_pass["opt_ir"],
            transformations=last_pass["opt_log"],
            warnings=last_pass["opt_warnings"],
        )
    else:
        opt_analysis = OptimizationAnalysis(available=False)

    if compile_fail_runs > 0:
        status = "COMPILATION_FAILED"
    elif exec_fail_runs > 0 or orig_exec_fail_runs > 0:
        status = "EXECUTION_FAILED"
    else:
        status = "COMPLETED"

    effectiveness = (
        compute_optimization_effectiveness(
            original_stats=orig_execution_stats,
            optimized_stats=execution_stats,
            opt_analysis=opt_analysis,
        )
        if mode == "both" and status == "COMPLETED"
        else OptimizationEffectiveness(
            comparable=False,
            ir_instructions_removed=opt_analysis.instructions_removed if opt_analysis.available else 0,
            ir_reduction_pct=opt_analysis.reduction_percentage if (opt_analysis.available and opt_analysis.has_meaningful_ratio) else 0.0,
            summary=(
                "Comparison skipped (only one TAC variant executed or benchmark failed)."
            ),
        )
    )

    result = BenchmarkResult(
        source_filename=source_filename,
        source_fingerprint=fp,
        timestamp=now_str,
        warmup_runs=bounded_warmup,
        repetitions=bounded_reps,
        status=status,
        failed_stage=first_failure_stage,
        error_message=first_error_msg,
        stage_stats=stage_stats,
        compilation_total_stats=comp_total_stats,
        execution_stats=execution_stats,
        execution_step_count=primary_steps,
        optimization_analysis=opt_analysis,
        project_name=project_name,
        comparison_mode=mode,
        original_execution_stats=orig_execution_stats,
        original_execution_step_count=last_orig_steps,
        optimization_effectiveness=effectiveness,
    )
    result.insights = generate_performance_insights(result, previous_result=previous_result)
    return result


def append_benchmark_history(
    history: List[BenchmarkHistoryEntry],
    result: BenchmarkResult,
    *,
    project_id: Optional[str],
    project_name: str,
    max_entries: int = MAX_BENCHMARK_HISTORY,
) -> List[BenchmarkHistoryEntry]:
    """Return a new bounded history list prepended with *result*."""
    entry = BenchmarkHistoryEntry(
        run_id=uuid.uuid4().hex[:8],
        project_id=project_id,
        project_name=project_name or "Standalone",
        source_filename=result.source_filename,
        source_fingerprint=result.source_fingerprint,
        timestamp=result.timestamp,
        comparison_mode=result.comparison_mode,
        warmup_runs=result.warmup_runs,
        repetitions=result.repetitions,
        result=result,
    )
    updated = [entry, *list(history or [])]
    return updated[: max(1, int(max_entries))]


def filter_benchmark_history(
    history: List[BenchmarkHistoryEntry],
    *,
    source_fingerprint: Optional[str] = None,
    project_id: Optional[str] = None,
    only_current_fingerprint: bool = False,
) -> List[BenchmarkHistoryEntry]:
    """Filter session benchmark history cleanly by fingerprint or project scope."""
    items = list(history or [])
    if only_current_fingerprint and source_fingerprint is not None:
        return [h for h in items if h.source_fingerprint == source_fingerprint]
    if project_id is not None:
        return [h for h in items if h.project_id == project_id]
    return items

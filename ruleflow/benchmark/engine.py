"""High-resolution compiler stage and VM execution benchmarking engine."""

from __future__ import annotations

import statistics
import time
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from ruleflow.codegen import CodeGenerator
from ruleflow.diagnostics import DiagnosticReporter
from ruleflow.execution import Executor
from ruleflow.ir import IRGenerator
from ruleflow.lexer import Lexer, LexerError
from ruleflow.optimizer import Optimizer
from ruleflow.parser import Parser, ParserError
from ruleflow.semantic import SemanticAnalyzer, SemanticError
from ruleflow.testing.engine import compute_source_fingerprint

from .models import BenchmarkResult, OptimizationAnalysis, StageTimingStats

MAX_WARMUP_RUNS = 10
MAX_REPETITIONS = 100

STAGE_SPECS: List[Tuple[str, str]] = [
    ("lexer", "01. Lexical Analysis"),
    ("parser", "02. Syntax Analysis"),
    ("semantic", "03. Semantic Analysis"),
    ("ir", "04. IR Generation"),
    ("optimizer", "05. Code Optimization"),
    ("codegen", "06. Code Generation"),
]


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
    if not samples_ms:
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
        samples_ms=list(samples_ms),
        mean_ms=statistics.mean(samples_ms),
        median_ms=statistics.median(samples_ms),
        min_ms=min(samples_ms),
        max_ms=max(samples_ms),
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


def _execute_timed_single_pass(
    *,
    source_code: str,
    input_types: Optional[Dict[str, str]],
    runtime_inputs: Optional[Dict[str, Any]],
    max_steps: int,
) -> Dict[str, Any]:
    """Run one instrumented pass measuring each compiler stage separately from VM execution."""
    stage_ms: Dict[str, float] = {}
    failed_stage: Optional[str] = None
    error_message: Optional[str] = None
    raw_ir = None
    opt_ir = None
    opt_log: List[str] = []
    opt_warnings: List[str] = []
    target_code = None
    symbol_table: Dict[str, Any] = {}
    exec_ms: Optional[float] = None
    exec_steps: Optional[int] = None
    exec_ok = False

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
    target_code = CodeGenerator(opt_ir).generate()
    stage_ms["codegen"] = (time.perf_counter() - t0) * 1000.0

    compile_total_ms = (time.perf_counter() - compile_t0) * 1000.0

    # --- VM Execution (Stage 07) timed strictly independently ---
    executor = Executor(target_code, symbol_table=symbol_table, max_steps=max_steps)
    exec_t0 = time.perf_counter()
    exec_res = executor.execute(dict(runtime_inputs or {}))
    exec_ms = (time.perf_counter() - exec_t0) * 1000.0
    exec_steps = exec_res.steps

    if exec_res.status in ("success", "ready"):
        exec_ok = True
    else:
        exec_ok = False
        failed_stage = "07. Rule Execution"
        error_message = exec_res.error or exec_res.message or "Runtime execution failed."

    return {
        "compile_ok": True,
        "exec_ok": exec_ok,
        "failed_stage": failed_stage,
        "error_message": error_message,
        "stage_ms": stage_ms,
        "compile_total_ms": compile_total_ms,
        "exec_ms": exec_ms,
        "exec_steps": exec_steps,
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
) -> BenchmarkResult:
    """Measure genuine stage-by-stage compilation and separate VM execution performance."""
    bounded_warmup = max(0, min(MAX_WARMUP_RUNS, int(warmup_runs)))
    bounded_reps = max(1, min(MAX_REPETITIONS, int(repetitions)))
    fp = compute_source_fingerprint(source_code, input_types)
    now_str = (timestamp or datetime.now()).strftime("%Y-%m-%d %H:%M:%S")

    # Warm-up passes (unrecorded)
    for _ in range(bounded_warmup):
        _execute_timed_single_pass(
            source_code=source_code,
            input_types=input_types,
            runtime_inputs=runtime_inputs,
            max_steps=max_steps,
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

    last_pass: Optional[Dict[str, Any]] = None
    first_failure_stage: Optional[str] = None
    first_error_msg: Optional[str] = None
    last_exec_steps: Optional[int] = None

    for _ in range(bounded_reps):
        pass_res = _execute_timed_single_pass(
            source_code=source_code,
            input_types=input_types,
            runtime_inputs=runtime_inputs,
            max_steps=max_steps,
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
            if pass_res["exec_ok"]:
                exec_samples.append(pass_res["exec_ms"])
                exec_ok_runs += 1
            else:
                exec_samples.append(pass_res["exec_ms"])
                exec_fail_runs += 1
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

    exec_notes = (
        f"Measured failed runs ({exec_fail_runs}) preserved cleanly."
        if exec_fail_runs > 0
        else ""
    )
    execution_stats = summarize_samples(
        "execution",
        "07. VM Execution",
        exec_samples,
        succeeded_runs=exec_ok_runs,
        failed_runs=exec_fail_runs,
        notes=exec_notes,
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
    elif exec_fail_runs > 0:
        status = "EXECUTION_FAILED"
    else:
        status = "COMPLETED"

    return BenchmarkResult(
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
        execution_step_count=last_exec_steps,
        optimization_analysis=opt_analysis,
    )

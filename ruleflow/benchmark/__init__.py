"""RuleFlow Compiler Benchmark Studio & Optimization Analysis package."""

from .engine import MAX_REPETITIONS, MAX_WARMUP_RUNS, analyze_optimization, run_benchmark, summarize_samples
from .models import BenchmarkResult, OptimizationAnalysis, StageTimingStats
from .report import build_benchmark_report

__all__ = [
    "BenchmarkResult",
    "MAX_REPETITIONS",
    "MAX_WARMUP_RUNS",
    "OptimizationAnalysis",
    "StageTimingStats",
    "analyze_optimization",
    "build_benchmark_report",
    "run_benchmark",
    "summarize_samples",
]

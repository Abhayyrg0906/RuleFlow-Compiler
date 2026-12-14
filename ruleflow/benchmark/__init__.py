"""RuleFlow Compiler Benchmark Studio & Optimization Analysis package."""

from .engine import (
    MAX_BENCHMARK_HISTORY,
    MAX_REPETITIONS,
    MAX_WARMUP_RUNS,
    VALID_COMPARISON_MODES,
    analyze_optimization,
    append_benchmark_history,
    compute_optimization_effectiveness,
    filter_benchmark_history,
    format_duration_adaptive,
    generate_performance_insights,
    run_benchmark,
    summarize_samples,
)
from .models import (
    BenchmarkHistoryEntry,
    BenchmarkResult,
    OptimizationAnalysis,
    OptimizationEffectiveness,
    StageTimingStats,
)
from .report import (
    build_benchmark_csv,
    build_benchmark_json,
    build_benchmark_markdown,
    build_benchmark_report,
)

__all__ = [
    "BenchmarkHistoryEntry",
    "BenchmarkResult",
    "MAX_BENCHMARK_HISTORY",
    "MAX_REPETITIONS",
    "MAX_WARMUP_RUNS",
    "OptimizationAnalysis",
    "OptimizationEffectiveness",
    "StageTimingStats",
    "VALID_COMPARISON_MODES",
    "analyze_optimization",
    "append_benchmark_history",
    "build_benchmark_csv",
    "build_benchmark_json",
    "build_benchmark_markdown",
    "build_benchmark_report",
    "compute_optimization_effectiveness",
    "filter_benchmark_history",
    "format_duration_adaptive",
    "generate_performance_insights",
    "run_benchmark",
    "summarize_samples",
]

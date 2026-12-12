"""Data models for RuleFlow Compiler Benchmark Studio and Optimization Analysis."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class StageTimingStats:
    """Statistical summary (in milliseconds) for a benchmarked compiler or VM stage."""

    stage_id: str
    stage_name: str
    samples_ms: List[float] = field(default_factory=list)
    mean_ms: float = 0.0
    median_ms: float = 0.0
    min_ms: float = 0.0
    max_ms: float = 0.0
    succeeded_runs: int = 0
    failed_runs: int = 0
    notes: str = ""


@dataclass
class OptimizationAnalysis:
    """Actual TAC optimization counts, transformations, and code listings."""

    available: bool = False
    raw_instruction_count: int = 0
    optimized_instruction_count: int = 0
    instructions_removed: int = 0
    reduction_percentage: float = 0.0
    has_meaningful_ratio: bool = False
    transformations: List[str] = field(default_factory=list)
    original_tac_lines: List[str] = field(default_factory=list)
    optimized_tac_lines: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    note: str = (
        "Fewer TAC instructions indicate static IR simplification, "
        "which does not automatically guarantee proportional wall-clock speedups."
    )


@dataclass
class BenchmarkResult:
    """Complete compilation stage and VM execution benchmark dataset."""

    source_filename: str
    source_fingerprint: str
    timestamp: str
    warmup_runs: int
    repetitions: int
    status: str  # "COMPLETED", "COMPILATION_FAILED", "EXECUTION_FAILED", "INVALID_CONFIG"
    failed_stage: Optional[str] = None
    error_message: Optional[str] = None
    stage_stats: List[StageTimingStats] = field(default_factory=list)
    compilation_total_stats: Optional[StageTimingStats] = None
    execution_stats: Optional[StageTimingStats] = None
    execution_step_count: Optional[int] = None
    optimization_analysis: OptimizationAnalysis = field(default_factory=OptimizationAnalysis)

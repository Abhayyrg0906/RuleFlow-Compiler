"""Data models for RuleFlow Compiler Benchmark Studio and Optimization Analysis."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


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

    def to_dict(self) -> Dict[str, Any]:
        return {
            "stage_id": self.stage_id,
            "stage_name": self.stage_name,
            "samples_ms": [round(float(x), 6) for x in self.samples_ms],
            "mean_ms": round(float(self.mean_ms), 6),
            "median_ms": round(float(self.median_ms), 6),
            "min_ms": round(float(self.min_ms), 6),
            "max_ms": round(float(self.max_ms), 6),
            "succeeded_runs": self.succeeded_runs,
            "failed_runs": self.failed_runs,
            "notes": self.notes,
        }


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

    def to_dict(self) -> Dict[str, Any]:
        return {
            "available": self.available,
            "raw_instruction_count": self.raw_instruction_count,
            "optimized_instruction_count": self.optimized_instruction_count,
            "instructions_removed": self.instructions_removed,
            "reduction_percentage": self.reduction_percentage,
            "has_meaningful_ratio": self.has_meaningful_ratio,
            "transformations": list(self.transformations),
            "warnings": list(self.warnings),
            "note": self.note,
        }


@dataclass
class OptimizationEffectiveness:
    """Comparison between Original TAC and Optimized TAC execution under identical inputs."""

    comparable: bool = False
    original_mean_ms: Optional[float] = None
    optimized_mean_ms: Optional[float] = None
    time_delta_ms: Optional[float] = None
    speedup_pct: Optional[float] = None
    verdict: str = "Unavailable"  # Improvement | Regression | Neutral | Unavailable
    ir_instructions_removed: int = 0
    ir_reduction_pct: float = 0.0
    summary: str = "Run both Original and Optimized TAC execution to measure runtime effectiveness."

    def to_dict(self) -> Dict[str, Any]:
        return {
            "comparable": self.comparable,
            "original_mean_ms": self.original_mean_ms,
            "optimized_mean_ms": self.optimized_mean_ms,
            "time_delta_ms": self.time_delta_ms,
            "speedup_pct": self.speedup_pct,
            "verdict": self.verdict,
            "ir_instructions_removed": self.ir_instructions_removed,
            "ir_reduction_pct": self.ir_reduction_pct,
            "summary": self.summary,
        }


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
    project_name: str = "Standalone"
    comparison_mode: str = "both"  # both | optimized | original
    original_execution_stats: Optional[StageTimingStats] = None
    original_execution_step_count: Optional[int] = None
    optimization_effectiveness: OptimizationEffectiveness = field(default_factory=OptimizationEffectiveness)
    insights: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "source_filename": self.source_filename,
            "project_name": self.project_name,
            "source_fingerprint": self.source_fingerprint,
            "timestamp": self.timestamp,
            "warmup_runs": self.warmup_runs,
            "repetitions": self.repetitions,
            "comparison_mode": self.comparison_mode,
            "status": self.status,
            "failed_stage": self.failed_stage,
            "error_message": self.error_message,
            "stage_stats": [s.to_dict() for s in self.stage_stats],
            "compilation_total_stats": (
                self.compilation_total_stats.to_dict() if self.compilation_total_stats else None
            ),
            "execution_stats": (
                self.execution_stats.to_dict() if self.execution_stats else None
            ),
            "execution_step_count": self.execution_step_count,
            "original_execution_stats": (
                self.original_execution_stats.to_dict() if self.original_execution_stats else None
            ),
            "original_execution_step_count": self.original_execution_step_count,
            "optimization_analysis": self.optimization_analysis.to_dict(),
            "optimization_effectiveness": self.optimization_effectiveness.to_dict(),
            "insights": list(self.insights),
        }


@dataclass
class BenchmarkHistoryEntry:
    """Bounded session-level record associating a benchmark run with project & source fingerprint."""

    run_id: str
    project_id: Optional[str]
    project_name: str
    source_filename: str
    source_fingerprint: str
    timestamp: str
    comparison_mode: str
    warmup_runs: int
    repetitions: int
    result: BenchmarkResult

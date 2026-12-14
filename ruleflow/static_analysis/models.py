"""Data models, severity levels, and category enumerations for static analysis."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional


def _default_timestamp() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class FindingSeverity(str, Enum):
    """Severity levels for compiler intelligence and static analysis findings."""

    ERROR = "ERROR"
    WARNING = "WARNING"
    INFO = "INFO"

    def __str__(self) -> str:
        return self.value


class FindingCategory(str, Enum):
    """Supported static analysis finding categories."""

    UNUSED_VARIABLE = "UNUSED_VARIABLE"
    UNUSED_PARAMETER = "UNUSED_PARAMETER"
    UNUSED_FUNCTION = "UNUSED_FUNCTION"
    UNREACHABLE_CODE = "UNREACHABLE_CODE"
    DEAD_CODE = "DEAD_CODE"
    COMPLEXITY = "COMPLEXITY"
    CONTROL_FLOW = "CONTROL_FLOW"
    OPTIMIZATION_SUGGESTION = "OPTIMIZATION_SUGGESTION"

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True)
class StaticFinding:
    """Individual structured finding emitted by the Static Analysis layer."""

    finding_id: str
    unit_name: str
    unit_kind: str  # RULE | FUNCTION | GLOBAL
    category: FindingCategory
    severity: FindingSeverity
    title: str
    description: str
    line: Optional[int] = None
    column: Optional[int] = None
    suggestion: Optional[str] = None
    rationale: Optional[str] = None

    @property
    def stable_signature(self) -> tuple[str, str, str, str]:
        """Stable content identity independent of sequential counter numbering."""
        return (self.unit_name, self.unit_kind, self.category.value, self.title)

    def to_dict(self) -> Dict[str, Any]:
        """Convert this finding to a JSON-serializable dictionary."""
        return {
            "finding_id": self.finding_id,
            "unit_name": self.unit_name,
            "unit_kind": self.unit_kind,
            "category": self.category.value,
            "severity": self.severity.value,
            "title": self.title,
            "description": self.description,
            "line": self.line,
            "column": self.column,
            "suggestion": self.suggestion,
            "rationale": self.rationale,
        }


@dataclass(frozen=True)
class VariableRecord:
    """Tracks declarations, writes, reads, and usage classification for one variable."""

    name: str
    unit_name: str
    unit_kind: str
    is_parameter: bool = False
    is_external_input: bool = False
    first_write_line: Optional[int] = None
    first_write_column: Optional[int] = None
    write_count: int = 0
    read_count: int = 0
    read_lines: List[int] = field(default_factory=list)
    overwritten_before_read_lines: List[int] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "unit_name": self.unit_name,
            "unit_kind": self.unit_kind,
            "is_parameter": self.is_parameter,
            "is_external_input": self.is_external_input,
            "first_write_line": self.first_write_line,
            "first_write_column": self.first_write_column,
            "write_count": self.write_count,
            "read_count": self.read_count,
            "read_lines": list(self.read_lines),
            "overwritten_before_read_lines": list(self.overwritten_before_read_lines),
        }


@dataclass(frozen=True)
class FunctionCallEdge:
    """Directed call relationship from caller unit to target function."""

    caller_name: str
    caller_kind: str  # RULE | FUNCTION | GLOBAL
    callee_name: str
    is_builtin: bool
    line: int
    column: int

    def to_dict(self) -> Dict[str, Any]:
        return {
            "caller_name": self.caller_name,
            "caller_kind": self.caller_kind,
            "callee_name": self.callee_name,
            "is_builtin": self.is_builtin,
            "line": self.line,
            "column": self.column,
        }


@dataclass(frozen=True)
class FunctionUsageRecord:
    """Call-site summary for a single user-defined function."""

    name: str
    line: int
    column: int
    call_count: int
    callers: List[str] = field(default_factory=list)
    calls_made: List[str] = field(default_factory=list)
    is_recursive: bool = False
    is_unused: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "line": self.line,
            "column": self.column,
            "call_count": self.call_count,
            "callers": list(self.callers),
            "calls_made": list(self.calls_made),
            "is_recursive": self.is_recursive,
            "is_unused": self.is_unused,
        }


@dataclass(frozen=True)
class CFGBlock:
    """Basic block node inside an intra-procedural AST Control Flow Graph."""

    block_id: str
    kind: str  # ENTRY | BLOCK | DECISION | LOOP_HEADER | RETURN | EXIT
    label: str
    line_start: Optional[int] = None
    line_end: Optional[int] = None
    statement_count: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "block_id": self.block_id,
            "kind": self.kind,
            "label": self.label,
            "line_start": self.line_start,
            "line_end": self.line_end,
            "statement_count": self.statement_count,
        }


@dataclass(frozen=True)
class CFGEdge:
    """Directed edge between CFG blocks."""

    source_id: str
    target_id: str
    label: str  # NEXT | TRUE | FALSE | LOOP_BACK | RETURN

    def to_dict(self) -> Dict[str, Any]:
        return {
            "source_id": self.source_id,
            "target_id": self.target_id,
            "label": self.label,
        }


@dataclass(frozen=True)
class ControlFlowGraph:
    """Control-flow summary and graph for one rule, function, or global scope."""

    unit_name: str
    unit_kind: str
    blocks: List[CFGBlock] = field(default_factory=list)
    edges: List[CFGEdge] = field(default_factory=list)
    decision_points: int = 0
    loop_count: int = 0
    return_paths: int = 0
    max_nesting_depth: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "unit_name": self.unit_name,
            "unit_kind": self.unit_kind,
            "blocks": [b.to_dict() for b in self.blocks],
            "edges": [e.to_dict() for e in self.edges],
            "decision_points": self.decision_points,
            "loop_count": self.loop_count,
            "return_paths": self.return_paths,
            "max_nesting_depth": self.max_nesting_depth,
        }


@dataclass(frozen=True)
class ComplexityThresholds:
    """Project-defined cyclomatic complexity classification boundaries."""

    low_max: int = 5
    moderate_max: int = 10
    high_max: int = 20

    def classify(self, score: int) -> str:
        """Classify a complexity score using project-defined thresholds."""
        if score <= self.low_max:
            return "Low"
        if score <= self.moderate_max:
            return "Moderate"
        if score <= self.high_max:
            return "High"
        return "Very High"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "low_max": self.low_max,
            "moderate_max": self.moderate_max,
            "high_max": self.high_max,
            "note": "Project-defined thresholds for RuleFlow complexity classification.",
        }


@dataclass(frozen=True)
class ComplexityMetric:
    """Cyclomatic complexity measurement for a single RuleFlow rule or function."""

    unit_name: str
    unit_kind: str
    complexity: int
    decision_points: int
    if_count: int
    elif_count: int
    while_count: int
    boolean_operator_count: int
    max_nesting_depth: int
    classification: str
    line: Optional[int] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "unit_name": self.unit_name,
            "unit_kind": self.unit_kind,
            "complexity": self.complexity,
            "decision_points": self.decision_points,
            "if_count": self.if_count,
            "elif_count": self.elif_count,
            "while_count": self.while_count,
            "boolean_operator_count": self.boolean_operator_count,
            "max_nesting_depth": self.max_nesting_depth,
            "classification": self.classification,
            "line": self.line,
        }


@dataclass
class StaticAnalysisResult:
    """Complete deterministic output of a RuleFlow static analysis run."""

    status: str  # passed | blocked
    source_filename: str
    source_fingerprint: str
    analyzed_units_count: int = 0
    findings: List[StaticFinding] = field(default_factory=list)
    variables: List[VariableRecord] = field(default_factory=list)
    functions: List[FunctionUsageRecord] = field(default_factory=list)
    call_edges: List[FunctionCallEdge] = field(default_factory=list)
    cfgs: List[ControlFlowGraph] = field(default_factory=list)
    complexity_metrics: List[ComplexityMetric] = field(default_factory=list)
    thresholds: ComplexityThresholds = field(default_factory=ComplexityThresholds)
    compile_error_stage: Optional[str] = None
    compile_error_message: Optional[str] = None
    compile_diagnostics: List[Dict[str, Any]] = field(default_factory=list)
    project_name: str = "Standalone"
    timestamp: str = field(default_factory=_default_timestamp)

    @property
    def error_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == FindingSeverity.ERROR)

    @property
    def warning_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == FindingSeverity.WARNING)

    @property
    def info_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == FindingSeverity.INFO)

    @property
    def unused_variable_count(self) -> int:
        return sum(
            1
            for f in self.findings
            if f.category in (FindingCategory.UNUSED_VARIABLE, FindingCategory.UNUSED_PARAMETER)
        )

    @property
    def unused_function_count(self) -> int:
        return sum(1 for f in self.findings if f.category == FindingCategory.UNUSED_FUNCTION)

    @property
    def unreachable_count(self) -> int:
        return sum(
            1
            for f in self.findings
            if f.category in (FindingCategory.UNREACHABLE_CODE, FindingCategory.DEAD_CODE)
        )

    @property
    def high_complexity_count(self) -> int:
        return sum(1 for m in self.complexity_metrics if m.complexity > self.thresholds.moderate_max)

    @property
    def average_complexity(self) -> float:
        if not self.complexity_metrics:
            return 0.0
        return round(
            sum(m.complexity for m in self.complexity_metrics) / len(self.complexity_metrics),
            2,
        )

    @property
    def max_complexity(self) -> int:
        return max((m.complexity for m in self.complexity_metrics), default=0)

    def findings_by_category(self) -> Dict[str, int]:
        counts = Counter(f.category.value for f in self.findings)
        return dict(sorted(counts.items()))

    def findings_by_severity(self) -> Dict[str, int]:
        counts = Counter(f.severity.value for f in self.findings)
        return dict(sorted(counts.items()))

    def to_dict(self) -> Dict[str, Any]:
        suggestions = [
            f.to_dict()
            for f in self.findings
            if f.category == FindingCategory.OPTIMIZATION_SUGGESTION
        ]
        return {
            "status": self.status,
            "project_name": self.project_name,
            "source_filename": self.source_filename,
            "source_fingerprint": self.source_fingerprint,
            "timestamp": self.timestamp,
            "analyzed_units_count": self.analyzed_units_count,
            "summary": {
                "total_findings": len(self.findings),
                "errors": self.error_count,
                "warnings": self.warning_count,
                "info": self.info_count,
                "unused_variables": self.unused_variable_count,
                "unused_functions": self.unused_function_count,
                "unreachable_code": self.unreachable_count,
                "high_complexity_units": self.high_complexity_count,
                "average_complexity": self.average_complexity,
                "max_complexity": self.max_complexity,
                "variables_analyzed": len(self.variables),
                "functions_analyzed": len(self.functions),
            },
            "findings_by_severity": self.findings_by_severity(),
            "findings_by_category": self.findings_by_category(),
            "thresholds": self.thresholds.to_dict(),
            "findings": [f.to_dict() for f in self.findings],
            "optimization_suggestions": suggestions,
            "variables": [v.to_dict() for v in self.variables],
            "functions": [fn.to_dict() for fn in self.functions],
            "call_edges": [e.to_dict() for e in self.call_edges],
            "cfgs": [c.to_dict() for c in self.cfgs],
            "complexity_metrics": [m.to_dict() for m in self.complexity_metrics],
            "compile_error_stage": self.compile_error_stage,
            "compile_error_message": self.compile_error_message,
            "compile_diagnostics": list(self.compile_diagnostics),
        }

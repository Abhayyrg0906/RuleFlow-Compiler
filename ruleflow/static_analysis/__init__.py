"""Static analysis and compiler intelligence layer for RuleFlow DSL."""

from .analyzer import StaticAnalyzerEngine
from .complexity import analyze_complexity, compute_unit_complexity
from .control_flow import build_cfg_for_unit, build_program_cfgs
from .function_analysis import analyze_functions
from .history import (
    AnalysisComparisonResult,
    MAX_CFG_RENDER_BLOCKS,
    MAX_CFG_RENDER_EDGES,
    MAX_STATIC_ANALYSIS_HISTORY,
    StaticAnalysisHistoryEntry,
    append_analysis_history,
    build_cfg_mermaid,
    compare_analysis_snapshots,
    compute_function_hub_metrics,
    filter_and_sort_findings,
    render_cfg_flow_html,
)
from .models import (
    CFGBlock,
    CFGEdge,
    ComplexityMetric,
    ComplexityThresholds,
    ControlFlowGraph,
    FindingCategory,
    FindingSeverity,
    FunctionCallEdge,
    FunctionUsageRecord,
    StaticAnalysisResult,
    StaticFinding,
    VariableRecord,
)
from .report import format_static_analysis_json, format_static_analysis_markdown
from .suggestions import generate_optimization_suggestions
from .unreachable_analysis import analyze_unreachability_and_dead_code
from .variable_analysis import analyze_variables

__all__ = [
    "AnalysisComparisonResult",
    "CFGBlock",
    "CFGEdge",
    "ComplexityMetric",
    "ComplexityThresholds",
    "ControlFlowGraph",
    "FindingCategory",
    "FindingSeverity",
    "FunctionCallEdge",
    "FunctionUsageRecord",
    "MAX_CFG_RENDER_BLOCKS",
    "MAX_CFG_RENDER_EDGES",
    "MAX_STATIC_ANALYSIS_HISTORY",
    "StaticAnalysisHistoryEntry",
    "StaticAnalysisResult",
    "StaticAnalyzerEngine",
    "StaticFinding",
    "VariableRecord",
    "analyze_complexity",
    "analyze_functions",
    "analyze_unreachability_and_dead_code",
    "analyze_variables",
    "append_analysis_history",
    "build_cfg_for_unit",
    "build_cfg_mermaid",
    "build_program_cfgs",
    "compare_analysis_snapshots",
    "compute_function_hub_metrics",
    "compute_unit_complexity",
    "filter_and_sort_findings",
    "format_static_analysis_json",
    "format_static_analysis_markdown",
    "generate_optimization_suggestions",
    "render_cfg_flow_html",
]

"""Session history, stable snapshot comparison, filtering, and graph helpers for Static Analysis."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
import html
from typing import Any, Dict, List, Optional, Sequence, Tuple
import uuid

from .models import (
    ControlFlowGraph,
    FindingCategory,
    FindingSeverity,
    FunctionCallEdge,
    FunctionUsageRecord,
    StaticAnalysisResult,
    StaticFinding,
)

MAX_STATIC_ANALYSIS_HISTORY = 30
MAX_CFG_RENDER_BLOCKS = 24
MAX_CFG_RENDER_EDGES = 36

_SEVERITY_RANK = {
    FindingSeverity.ERROR.value: 0,
    FindingSeverity.WARNING.value: 1,
    FindingSeverity.INFO.value: 2,
}


@dataclass(frozen=True)
class StaticAnalysisHistoryEntry:
    """Bounded session history entry binding an analysis snapshot to source & fingerprint."""

    run_id: str
    project_id: Optional[str]
    project_name: str
    source_filename: str
    source_fingerprint: str
    timestamp: str
    status: str
    result: StaticAnalysisResult


@dataclass(frozen=True)
class AnalysisComparisonResult:
    """Diff comparing two StaticAnalysisResult snapshots using stable finding identities."""

    baseline_id: str
    current_id: str
    baseline_filename: str
    current_filename: str
    baseline_fingerprint: str
    current_fingerprint: str
    same_source_file: bool
    same_fingerprint: bool
    mismatch_warning: Optional[str] = None
    comparable: bool = True
    new_findings: List[StaticFinding] = field(default_factory=list)
    resolved_findings: List[StaticFinding] = field(default_factory=list)
    unchanged_findings: List[StaticFinding] = field(default_factory=list)
    complexity_deltas: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "baseline_id": self.baseline_id,
            "current_id": self.current_id,
            "baseline_filename": self.baseline_filename,
            "current_filename": self.current_filename,
            "baseline_fingerprint": self.baseline_fingerprint,
            "current_fingerprint": self.current_fingerprint,
            "same_source_file": self.same_source_file,
            "same_fingerprint": self.same_fingerprint,
            "comparable": self.comparable,
            "mismatch_warning": self.mismatch_warning,
            "summary": {
                "new_count": len(self.new_findings),
                "resolved_count": len(self.resolved_findings),
                "unchanged_count": len(self.unchanged_findings),
            },
            "new_findings": [f.to_dict() for f in self.new_findings],
            "resolved_findings": [f.to_dict() for f in self.resolved_findings],
            "unchanged_findings": [f.to_dict() for f in self.unchanged_findings],
            "complexity_deltas": list(self.complexity_deltas),
        }


def _index_stable_findings(findings: Sequence[StaticFinding]) -> Dict[Tuple[str, str, str, str, int], StaticFinding]:
    """Assign deterministic occurrence-keyed identities independent of line shifts."""
    counts: Dict[Tuple[str, str, str, str], int] = defaultdict(int)
    indexed: Dict[Tuple[str, str, str, str, int], StaticFinding] = {}
    for f in findings:
        sig = f.stable_signature
        occ = counts[sig]
        counts[sig] = occ + 1
        indexed[(*sig, occ)] = f
    return indexed


def append_analysis_history(
    history: List[StaticAnalysisHistoryEntry],
    result: StaticAnalysisResult,
    *,
    project_id: Optional[str],
    project_name: str,
    max_entries: int = MAX_STATIC_ANALYSIS_HISTORY,
) -> List[StaticAnalysisHistoryEntry]:
    """Return bounded analysis history prepended with *result*."""
    entry = StaticAnalysisHistoryEntry(
        run_id=uuid.uuid4().hex[:8],
        project_id=project_id,
        project_name=project_name or "Standalone",
        source_filename=result.source_filename,
        source_fingerprint=result.source_fingerprint,
        timestamp=result.timestamp,
        status=result.status,
        result=result,
    )
    updated = [entry, *list(history or [])]
    return updated[: max(1, int(max_entries))]


def compare_analysis_snapshots(
    baseline: StaticAnalysisResult,
    current: StaticAnalysisResult,
    *,
    baseline_id: str = "baseline",
    current_id: str = "current",
    allow_cross_file_comparison: bool = False,
) -> AnalysisComparisonResult:
    """Compare two analysis snapshots cleanly without falsely matching unrelated source files."""
    same_file = baseline.source_filename == current.source_filename
    same_fp = baseline.source_fingerprint == current.source_fingerprint

    mismatch_msg: Optional[str] = None
    if not same_file:
        mismatch_msg = (
            f"Source filename mismatch: baseline '{baseline.source_filename}' "
            f"vs current '{current.source_filename}'."
        )
        if not allow_cross_file_comparison:
            return AnalysisComparisonResult(
                baseline_id=baseline_id,
                current_id=current_id,
                baseline_filename=baseline.source_filename,
                current_filename=current.source_filename,
                baseline_fingerprint=baseline.source_fingerprint,
                current_fingerprint=current.source_fingerprint,
                same_source_file=False,
                same_fingerprint=False,
                mismatch_warning=mismatch_msg,
                comparable=False,
            )

    if baseline.status != "passed" or current.status != "passed":
        return AnalysisComparisonResult(
            baseline_id=baseline_id,
            current_id=current_id,
            baseline_filename=baseline.source_filename,
            current_filename=current.source_filename,
            baseline_fingerprint=baseline.source_fingerprint,
            current_fingerprint=current.source_fingerprint,
            same_source_file=same_file,
            same_fingerprint=same_fp,
            mismatch_warning=(
                mismatch_msg
                or "One or both snapshots failed compilation gating and cannot be structurally compared."
            ),
            comparable=False,
        )

    base_map = _index_stable_findings(baseline.findings)
    cur_map = _index_stable_findings(current.findings)

    new_f = [cur_map[k] for k in cur_map if k not in base_map]
    resolved_f = [base_map[k] for k in base_map if k not in cur_map]
    unchanged_f = [cur_map[k] for k in cur_map if k in base_map]

    base_comp = {(m.unit_kind, m.unit_name): m.complexity for m in baseline.complexity_metrics}
    cur_comp = {(m.unit_kind, m.unit_name): m.complexity for m in current.complexity_metrics}
    all_units = sorted(set(base_comp.keys()) | set(cur_comp.keys()))
    comp_deltas: List[Dict[str, Any]] = []
    for kind, name in all_units:
        b_val = base_comp.get((kind, name))
        c_val = cur_comp.get((kind, name))
        delta = (c_val - b_val) if (b_val is not None and c_val is not None) else None
        comp_deltas.append(
            {
                "unit_kind": kind,
                "unit_name": name,
                "before": b_val,
                "after": c_val,
                "delta": delta,
            }
        )

    return AnalysisComparisonResult(
        baseline_id=baseline_id,
        current_id=current_id,
        baseline_filename=baseline.source_filename,
        current_filename=current.source_filename,
        baseline_fingerprint=baseline.source_fingerprint,
        current_fingerprint=current.source_fingerprint,
        same_source_file=same_file,
        same_fingerprint=same_fp,
        mismatch_warning=mismatch_msg,
        comparable=True,
        new_findings=new_f,
        resolved_findings=resolved_f,
        unchanged_findings=unchanged_f,
        complexity_deltas=comp_deltas,
    )


def filter_and_sort_findings(
    findings: Sequence[StaticFinding],
    *,
    query: str = "",
    severities: Optional[Sequence[str]] = None,
    categories: Optional[Sequence[str]] = None,
    units: Optional[Sequence[str]] = None,
    sort_by: str = "line_asc",  # line_asc | line_desc | severity_desc
) -> List[StaticFinding]:
    """Filter by keyword/facets and sort deterministically without mutating original findings."""
    q = (query or "").strip().lower()
    sev_set = set(severities) if severities is not None else None
    cat_set = set(categories) if categories is not None else None
    unit_set = set(units) if units is not None else None

    filtered: List[StaticFinding] = []
    for f in findings:
        if sev_set is not None and f.severity.value not in sev_set:
            continue
        if cat_set is not None and f.category.value not in cat_set:
            continue
        if unit_set is not None and f.unit_name not in unit_set:
            continue
        if q:
            haystack = " ".join(
                [
                    f.finding_id,
                    f.title,
                    f.description,
                    f.unit_name,
                    f.category.value,
                    f.suggestion or "",
                ]
            ).lower()
            if q not in haystack:
                continue
        filtered.append(f)

    if sort_by == "severity_desc":
        filtered.sort(
            key=lambda f: (
                _SEVERITY_RANK.get(f.severity.value, 9),
                f.line if f.line is not None else 10**9,
                f.column if f.column is not None else 10**9,
                f.finding_id,
            )
        )
    elif sort_by == "line_desc":
        filtered.sort(
            key=lambda f: (
                -(f.line if f.line is not None else -1),
                -(f.column if f.column is not None else -1),
                f.finding_id,
            )
        )
    else:  # line_asc
        filtered.sort(
            key=lambda f: (
                f.line if f.line is not None else 10**9,
                f.column if f.column is not None else 10**9,
                _SEVERITY_RANK.get(f.severity.value, 9),
                f.finding_id,
            )
        )
    return filtered


def compute_function_hub_metrics(
    functions: Sequence[FunctionUsageRecord],
    call_edges: Sequence[FunctionCallEdge],
) -> List[Dict[str, Any]]:
    """Compute fan-in / fan-out dependency metrics per declared user function."""
    rows: List[Dict[str, Any]] = []
    outgoing_by_caller: Dict[str, List[FunctionCallEdge]] = defaultdict(list)
    for edge in call_edges:
        if edge.caller_kind == "FUNCTION":
            outgoing_by_caller[edge.caller_name].append(edge)

    for fn in functions:
        out_edges = outgoing_by_caller.get(fn.name, [])
        user_out = sorted({e.callee_name for e in out_edges if not e.is_builtin})
        builtin_out = sorted({e.callee_name for e in out_edges if e.is_builtin})
        total_out = len(user_out) + len(builtin_out)
        rows.append(
            {
                "name": fn.name,
                "line": fn.line,
                "incoming_calls": fn.call_count,
                "outgoing_user_calls": len(user_out),
                "outgoing_builtin_calls": len(builtin_out),
                "total_outgoing_targets": total_out,
                "callers": list(fn.callers),
                "outgoing_targets": user_out + builtin_out,
                "is_unused": fn.is_unused,
                "is_recursive": fn.is_recursive,
                "high_fan_in": fn.call_count >= 2,
                "high_fan_out": total_out >= 2,
            }
        )
    return rows


def build_cfg_mermaid(cfg: ControlFlowGraph, max_blocks: int = MAX_CFG_RENDER_BLOCKS) -> Tuple[str, bool]:
    """Generate a bounded Mermaid flowchart string for a ControlFlowGraph."""
    truncated = len(cfg.blocks) > max_blocks or len(cfg.edges) > MAX_CFG_RENDER_EDGES
    shown_blocks = cfg.blocks[:max_blocks]
    shown_ids = {b.block_id for b in shown_blocks}
    lines = ["flowchart TD"]
    for b in shown_blocks:
        line_info = f" L{b.line_start}" if b.line_start is not None else ""
        safe_lbl = f"{b.block_id}: {b.kind} ({b.label}{line_info})".replace('"', "'")
        lines.append(f'    {b.block_id}["{safe_lbl}"]')
    edge_count = 0
    for e in cfg.edges:
        if e.source_id in shown_ids and e.target_id in shown_ids:
            lines.append(f'    {e.source_id} -->|"{e.label}"| {e.target_id}')
            edge_count += 1
            if edge_count >= MAX_CFG_RENDER_EDGES:
                truncated = True
                break
    return "\n".join(lines), truncated


def render_cfg_flow_html(cfg: ControlFlowGraph, max_blocks: int = MAX_CFG_RENDER_BLOCKS) -> Tuple[str, bool]:
    """Render a compact, zero-dependency HTML card chain summarizing CFG structure cleanly."""
    truncated = len(cfg.blocks) > max_blocks
    shown_blocks = cfg.blocks[:max_blocks]
    outgoing_map: Dict[str, List[str]] = defaultdict(list)
    for e in cfg.edges:
        outgoing_map[e.source_id].append(f"{e.label} → {e.target_id}")

    rows: List[str] = ['<div style="display:flex;flex-direction:column;gap:0.4rem;">']
    for b in shown_blocks:
        badge_bg = {
            "ENTRY": "var(--accent-primary-soft)",
            "DECISION": "var(--color-warning-soft)",
            "LOOP_HEADER": "var(--accent-secondary-soft)",
            "RETURN": "var(--color-success-soft)",
            "EXIT": "var(--bg-secondary)",
        }.get(b.kind, "var(--bg-secondary)")
        line_txt = f" • Line {b.line_start}" if b.line_start is not None else ""
        edges_txt = ", ".join(outgoing_map.get(b.block_id, [])) or "Terminal"
        rows.append(
            f'<div style="background:var(--bg-panel);border:1px solid var(--border-color);border-radius:6px;padding:0.45rem 0.65rem;display:flex;justify-content:space-between;align-items:center;gap:0.5rem;flex-wrap:wrap;">'
            f'<div><span style="background:{badge_bg};padding:0.1rem 0.42rem;border-radius:4px;font-family:var(--font-mono);font-size:0.72rem;font-weight:700;">{html.escape(b.block_id)} • {html.escape(b.kind)}</span> '
            f'<span style="font-size:0.78rem;color:var(--text-primary);font-weight:600;margin-left:0.35rem;">{html.escape(b.label)}{html.escape(line_txt)}</span></div>'
            f'<div style="font-family:var(--font-mono);font-size:0.72rem;color:var(--text-secondary);">{html.escape(edges_txt)}</div>'
            f'</div>'
        )
    rows.append("</div>")
    return "".join(rows), truncated

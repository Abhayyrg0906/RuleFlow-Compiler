"""Tests for Phase C & F Static Analysis Studio dashboard upgrade features."""

from __future__ import annotations

import json
from pathlib import Path

from streamlit.testing.v1 import AppTest

from ruleflow.static_analysis import (
    CFGBlock,
    CFGEdge,
    ControlFlowGraph,
    FindingCategory,
    FindingSeverity,
    StaticAnalyzerEngine,
    append_analysis_history,
    build_cfg_mermaid,
    compare_analysis_snapshots,
    compute_function_hub_metrics,
    filter_and_sort_findings,
    format_static_analysis_json,
    format_static_analysis_markdown,
    render_cfg_flow_html,
)

APP_FILE = str(Path(__file__).resolve().parents[1] / "app.py")


def test_filter_sort_function_hub_metrics_and_cfg_truncation():
    src = (
        "FUNCTION Hub(x: INTEGER) RETURNS INTEGER:\n"
        "    RETURN ABS(x) + MIN(x, 10)\n"
        "END\n"
        "FUNCTION CallerA(a: INTEGER) RETURNS INTEGER:\n"
        "    dead_local = 1\n"
        "    RETURN Hub(a)\n"
        "END\n"
        "FUNCTION CallerB(b: INTEGER) RETURNS INTEGER:\n"
        "    RETURN Hub(b)\n"
        "END\n"
        "RULE Main:\n"
        "    out = CallerA(2) + CallerB(3)\n"
        "END\n"
    )
    res = StaticAnalyzerEngine().analyze_source(src, project_name="HubProj", source_filename="hub.rf")
    assert res.status == "passed"
    assert res.project_name == "HubProj"
    assert res.timestamp != ""
    assert res.average_complexity >= 1.0

    # Keyword search + severity descending sorting
    searched = filter_and_sort_findings(
        res.findings,
        query="dead_local",
        sort_by="severity_desc",
    )
    assert len(searched) >= 1
    assert searched[0].severity == FindingSeverity.WARNING
    assert any(f.category == FindingCategory.UNUSED_VARIABLE for f in searched)

    # Function hub fan-in / fan-out metrics
    hubs = {r["name"]: r for r in compute_function_hub_metrics(res.functions, res.call_edges)}
    assert hubs["Hub"]["high_fan_in"] is True  # called by CallerA and CallerB
    assert hubs["Hub"]["high_fan_out"] is True  # calls ABS and MIN

    # Large CFG truncation guard
    big_blocks = [CFGBlock(block_id=f"B{i}", kind="BLOCK", label=f"Step {i}") for i in range(1, 40)]
    big_edges = [CFGEdge(source_id=f"B{i}", target_id=f"B{i + 1}", label="NEXT") for i in range(1, 39)]
    big_cfg = ControlFlowGraph(unit_name="Big", unit_kind="RULE", blocks=big_blocks, edges=big_edges)
    mermaid_txt, mermaid_trunc = build_cfg_mermaid(big_cfg)
    html_txt, html_trunc = render_cfg_flow_html(big_cfg)
    assert mermaid_trunc is True
    assert html_trunc is True
    assert "B24" in mermaid_txt and "B25" not in mermaid_txt
    assert "B24 • BLOCK" in html_txt and "B25 • BLOCK" not in html_txt


def test_snapshot_comparison_stable_identity_and_mismatch_protection():
    engine = StaticAnalyzerEngine()
    src_v1 = (
        "FUNCTION UnusedFn(p: INTEGER) RETURNS INTEGER:\n"
        "    dead_a = 1\n"
        "    RETURN p + 1\n"
        "END\n"
        "RULE Flow:\n"
        "    out = x + 1\n"
        "END\n"
    )
    # Remove dead_a and add an IF branch inside Flow -> resolves dead_a & adds complexity delta
    src_v2 = (
        "FUNCTION UnusedFn(p: INTEGER) RETURNS INTEGER:\n"
        "    RETURN p + 1\n"
        "END\n"
        "RULE Flow:\n"
        "    IF x > 0 THEN\n"
        "        out = x + 1\n"
        "    ELSE\n"
        "        out = 0\n"
        "    END\n"
        "END\n"
    )
    r1 = engine.analyze_source(src_v1, input_types={"x": "INTEGER"}, source_filename="rules.rf")
    r2 = engine.analyze_source(src_v2, input_types={"x": "INTEGER"}, source_filename="rules.rf")
    assert r1.status == "passed" and r2.status == "passed"

    cmp_ok = compare_analysis_snapshots(r1, r2, baseline_id="run1", current_id="run2")
    assert cmp_ok.comparable is True
    assert cmp_ok.same_source_file is True
    assert cmp_ok.same_fingerprint is False
    assert any("dead_a" in f.title for f in cmp_ok.resolved_findings)
    assert any(f.unit_name == "UnusedFn" and f.category == FindingCategory.UNUSED_FUNCTION for f in cmp_ok.unchanged_findings)
    flow_delta = next(d for d in cmp_ok.complexity_deltas if d["unit_name"] == "Flow")
    assert flow_delta["before"] == 1
    assert flow_delta["after"] == 2
    assert flow_delta["delta"] == 1

    # Different source filename comparison blocked unless explicitly allowed, with clear mismatch warning
    r_other = engine.analyze_source(src_v2, input_types={"x": "INTEGER"}, source_filename="other.rf")
    cmp_mismatch = compare_analysis_snapshots(r1, r_other)
    assert cmp_mismatch.comparable is False
    assert cmp_mismatch.same_source_file is False
    assert "mismatch" in (cmp_mismatch.mismatch_warning or "").lower()

    # Reports include comparison summary & optimization suggestions
    rep_json = json.loads(format_static_analysis_json(r2, comparison=cmp_ok))
    assert rep_json["comparison"]["summary"]["resolved_count"] == len(cmp_ok.resolved_findings)
    assert "findings_by_severity" in rep_json
    assert "findings_by_category" in rep_json
    rep_md = format_static_analysis_markdown(r2, comparison=cmp_ok)
    assert "## Snapshot Comparison" in rep_md

    # Bounded session history
    hist = []
    for _ in range(5):
        hist = append_analysis_history(hist, r2, project_id="p1", project_name="P1", max_entries=3)
    assert len(hist) == 3


def test_ui_advanced_static_analysis_search_sort_history_comparison_and_themes(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("RULEFLOW_WORKSPACE_DIR", str(tmp_path))
    monkeypatch.setenv("RULEFLOW_THEME_FILE", str(tmp_path / "theme.json"))

    at = AppTest.from_file(APP_FILE, default_timeout=20).run()
    assert len(at.exception) == 0

    # Snapshot 1 on Custom Program
    src_1 = (
        "FUNCTION UnusedOne(p: INTEGER) RETURNS INTEGER:\n"
        "    temp_dead = 5\n"
        "    RETURN p + 1\n"
        "END\n"
        "RULE Demo:\n"
        "    res = score + 1\n"
        "END\n"
    )
    at.text_area(key="rf_source_code").set_value(src_1).run()
    at.button(key="rf_sa_run_btn").click().run()
    assert len(at.exception) == 0
    assert len(at.session_state["rf_static_analysis_history"]) == 1

    # Snapshot 2 (resolved temp_dead, added branch)
    src_2 = (
        "FUNCTION UnusedOne(p: INTEGER) RETURNS INTEGER:\n"
        "    RETURN p + 1\n"
        "END\n"
        "RULE Demo:\n"
        "    IF score > 50 THEN\n"
        "        res = score + 1\n"
        "    END\n"
        "END\n"
    )
    at.text_area(key="rf_source_code").set_value(src_2).run()
    at.button(key="rf_sa_run_btn").click().run()
    assert len(at.exception) == 0
    assert len(at.session_state["rf_static_analysis_history"]) == 2

    # Verify search + sort controls execute cleanly
    at.text_input(key="rf_sa_search").set_value("UnusedOne")
    at.selectbox(key="rf_sa_sort").set_value("Severity (High -> Low)").run()
    assert len(at.exception) == 0

    # Clear Filters button resets search text as well as facets
    at.button(key="rf_sa_clear_filters_btn").click().run()
    assert at.session_state["rf_sa_search"] == ""

    # Confirm history comparison rendered cleanly & Clear History confirmation works
    at.button(key="rf_sa_clear_hist_btn").click().run()
    at.button(key="rf_sa_confirm_clear_hist_btn").click().run()
    assert at.session_state["rf_static_analysis_history"] == []

    # Themes verify cleanly
    at.segmented_control(key="rf_theme_selector").set_value("☀️ Light").run()
    assert len(at.exception) == 0
    at.segmented_control(key="rf_theme_selector").set_value("🌙 Dark").run()
    assert len(at.exception) == 0

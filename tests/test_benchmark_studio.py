"""Unit and Streamlit UI tests for Phase 7 Benchmark Studio and Optimization Analysis."""

import io
import statistics
import zipfile
from pathlib import Path

from streamlit.testing.v1 import AppTest

from ruleflow.benchmark import (
    analyze_optimization,
    build_benchmark_report,
    run_benchmark,
    summarize_samples,
)
from ruleflow.export_studio import collect_export_artifacts
from ruleflow.testing import TestCase, compute_source_fingerprint, run_test_suite

APP_FILE = str(Path(__file__).parent.parent / "app.py")
EXAMPLES_DIR = Path(__file__).parent.parent / "examples"


def test_benchmark_stage_timings_warmup_repetitions_and_stats():
    """Verify per-stage instrumentation, separate VM execution timings, warmup exclusion, and exact stats."""
    source = (EXAMPLES_DIR / "arithmetic_folding.rf").read_text(encoding="utf-8")
    res = run_benchmark(
        source_code=source,
        source_filename="arithmetic_folding.rf",
        warmup_runs=2,
        repetitions=4,
    )
    assert res.status == "COMPLETED"
    assert res.warmup_runs == 2
    assert res.repetitions == 4
    assert len(res.stage_stats) == 6
    assert res.compilation_total_stats is not None
    assert res.execution_stats is not None
    assert res.execution_step_count is not None and res.execution_step_count > 0

    for st_stat in [*res.stage_stats, res.compilation_total_stats, res.execution_stats]:
        assert len(st_stat.samples_ms) == 4
        assert st_stat.succeeded_runs == 4
        assert st_stat.failed_runs == 0
        assert all(val >= 0.0 for val in st_stat.samples_ms)
        assert st_stat.mean_ms == statistics.mean(st_stat.samples_ms)
        assert st_stat.median_ms == statistics.median(st_stat.samples_ms)
        assert st_stat.min_ms == min(st_stat.samples_ms)
        assert st_stat.max_ms == max(st_stat.samples_ms)

    # Optimization analysis checks on arithmetic_folding.rf
    opt = res.optimization_analysis
    assert opt.available is True
    assert opt.raw_instruction_count > opt.optimized_instruction_count
    expected_removed = opt.raw_instruction_count - opt.optimized_instruction_count
    expected_pct = round((expected_removed / opt.raw_instruction_count) * 100.0, 2)
    assert opt.instructions_removed == expected_removed
    assert opt.reduction_percentage == expected_pct
    assert opt.has_meaningful_ratio is True
    assert len(opt.transformations) > 0

    rep = build_benchmark_report(res)
    assert "RuleFlow Compiler Studio - Compiler Benchmark Report" in rep
    assert "Known Measurement Methodology & Limitations:" in rep
    assert "fewer tac instructions" in rep.lower()


def test_benchmark_empty_samples_and_zero_instruction_optimization():
    """Verify summarize_samples on empty/zero samples and 0-instruction optimization division safety."""
    empty_stat = summarize_samples("empty", "Empty Stage", [], succeeded_runs=0, failed_runs=2)
    assert empty_stat.mean_ms == 0.0
    assert empty_stat.median_ms == 0.0
    assert empty_stat.min_ms == 0.0
    assert empty_stat.max_ms == 0.0
    assert empty_stat.failed_runs == 2

    zero_opt = analyze_optimization([], [])
    assert zero_opt.available is True
    assert zero_opt.raw_instruction_count == 0
    assert zero_opt.optimized_instruction_count == 0
    assert zero_opt.reduction_percentage == 0.0
    assert zero_opt.has_meaningful_ratio is False


def test_benchmark_failed_compile_and_execution_step_limit():
    """Verify failed compilation halts cleanly and infinite loops respect VM max_steps limit."""
    bad_src = "RULE Broken:\n    a = unknown_var\nEND\n"
    comp_fail = run_benchmark(source_code=bad_src, source_filename="bad.rf", warmup_runs=0, repetitions=2)
    assert comp_fail.status == "COMPILATION_FAILED"
    assert comp_fail.failed_stage == "03. Semantic Analysis"
    assert comp_fail.compilation_total_stats.failed_runs == 2
    assert comp_fail.execution_stats.samples_ms == []
    assert comp_fail.optimization_analysis.available is False

    # Infinite loop hits max_steps cleanly
    inf_src = "RULE Inf:\n    x = 0\n    WHILE 1 == 1 DO\n        x = x + 1\n    END\nEND\n"
    inf_bench = run_benchmark(
        source_code=inf_src,
        source_filename="inf.rf",
        warmup_runs=0,
        repetitions=1,
        max_steps=50,
    )
    assert inf_bench.status == "EXECUTION_FAILED"
    assert inf_bench.failed_stage == "07. Rule Execution"
    assert "step limit" in (inf_bench.error_message or "").lower()
    assert inf_bench.execution_stats.failed_runs == 1


def test_export_studio_includes_fresh_test_and_benchmark_reports_only():
    """Export Studio ZIP includes test_report.txt & benchmark_report.txt iff fingerprint matches."""
    src = (EXAMPLES_DIR / "while_loop.rf").read_text(encoding="utf-8")
    fp = compute_source_fingerprint(src, {})
    tc = TestCase(id="w1", name="Countdown", inputs={}, expected_outputs={"result": 15}, source_fingerprint=fp)
    suite = run_test_suite(source_code=src, source_filename="while_loop.rf", test_cases=[tc])
    bench = run_benchmark(source_code=src, source_filename="while_loop.rf", warmup_runs=0, repetitions=2)

    bundle_ok = collect_export_artifacts(
        source_text=src,
        source_label="while_loop.rf",
        test_suite_result=suite,
        benchmark_result=bench,
    )
    assert bundle_ok["test_report_text"] is not None
    assert bundle_ok["benchmark_report_text"] is not None
    with zipfile.ZipFile(io.BytesIO(bundle_ok["zip_bytes"]), "r") as zf:
        names = set(zf.namelist())
        assert "RuleFlow_Export/reports/test_report.txt" in names
        assert "RuleFlow_Export/reports/benchmark_report.txt" in names

    # Stale source drops stale test & benchmark reports cleanly
    bundle_stale = collect_export_artifacts(
        source_text="RULE Changed:\n    x = 1\nEND\n",
        source_label="while_loop.rf",
        test_suite_result=suite,
        benchmark_result=bench,
    )
    assert bundle_stale["test_report_text"] is None
    assert bundle_stale["benchmark_report_text"] is None
    with zipfile.ZipFile(io.BytesIO(bundle_stale["zip_bytes"]), "r") as zf:
        names = set(zf.namelist())
        assert "RuleFlow_Export/reports/test_report.txt" not in names
        assert "RuleFlow_Export/reports/benchmark_report.txt" not in names


def test_ui_benchmark_studio_execution_report_and_themes(monkeypatch, tmp_path):
    """Verify Benchmark Studio UI execution, charts, download report, stale clear, and themes via AppTest."""
    monkeypatch.setenv("RULEFLOW_THEME_FILE", str(tmp_path / "theme.json"))
    at = AppTest.from_file(APP_FILE, default_timeout=10)
    at.run()
    assert len(at.exception) == 0

    at.sidebar.selectbox[0].select("arithmetic_folding.rf").run()
    run_btn = next(b for b in at.button if getattr(b, "key", None) == "rf_bench_run_btn")
    run_btn.click().run()
    assert len(at.exception) == 0

    bench_res = at.session_state["rf_benchmark_result"]
    assert bench_res is not None
    assert bench_res.status == "COMPLETED"
    assert bench_res.optimization_analysis.instructions_removed > 0
    assert any(getattr(w, "key", None) == "rf_bench_dl_report_btn" for w in at.get("download_button"))

    # Edit source -> stale benchmark cleared immediately
    src_area = next(t for t in at.main.text_area if getattr(t, "key", None) == "rf_source_code")
    src_area.set_value("RULE Fresh:\n    x = 7\nEND").run()
    assert len(at.exception) == 0
    assert at.session_state["rf_benchmark_result"] is None

    # Switch themes cleanly
    at.segmented_control[0].set_value("☀️ Light").run()
    assert len(at.exception) == 0
    assert at.session_state["rf_theme"] == "light"

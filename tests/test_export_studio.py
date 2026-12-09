"""Comprehensive unit and integration tests for Phase 6 Export Studio and Compilation Reports."""

import ast
import io
import zipfile
from datetime import datetime
from pathlib import Path

from streamlit.testing.v1 import AppTest

from ruleflow.codegen import CodeGenerator
from ruleflow.execution import Executor
from ruleflow.export_studio import (
    EXPORT_ROOT_DIR,
    build_compilation_report,
    build_export_filename,
    collect_export_artifacts,
    sanitize_export_stem,
)
from ruleflow.ir import IRGenerator
from ruleflow.lexer import Lexer, LexerError
from ruleflow.optimizer import Optimizer
from ruleflow.parser import Parser
from ruleflow.python_codegen import PythonCodeGenerator
from ruleflow.semantic import SemanticAnalyzer, SemanticError

APP_FILE = str(Path(__file__).parent.parent / "app.py")


def _run_full_pipeline_dict(source: str, input_types=None, runtime_inputs=None):
    """Run real compiler pipeline stages 0..6 and return a pipeline_results dict matching app.py."""
    results = {
        "source_code": source,
        "last_completed_stage": -1,
        "failed_stage": None,
        "error_message": None,
        "diagnostics": [],
        "tokens": None,
        "ast": None,
        "symbol_tables": {},
        "symbol_table": {},
        "ir_instructions": None,
        "optimized_ir": None,
        "optimization_log": [],
        "optimization_warnings": [],
        "target_code": None,
        "python_code": None,
        "python_codegen_error": None,
        "execution_result": None,
    }
    try:
        tokens = Lexer(source).tokenize()
        results["tokens"] = tokens
        results["last_completed_stage"] = 0

        parsed = Parser(tokens, source_code=source, recovery=True).parse()
        results["ast"] = parsed
        results["last_completed_stage"] = 1

        analyzer = SemanticAnalyzer(parsed, input_types=input_types, source_code=source, recovery=True)
        analyzer.analyze()
        results["symbol_tables"] = {k: v.to_dict() for k, v in analyzer.symbol_tables.items()}
        results["symbol_table"] = analyzer.symbol_table
        results["python_code"] = PythonCodeGenerator(
            ast=parsed,
            symbol_tables=results["symbol_tables"],
            input_types=input_types,
            source_code=source,
        ).generate()
        results["last_completed_stage"] = 2

        ir_insts = IRGenerator(parsed).generate()
        results["ir_instructions"] = ir_insts
        results["last_completed_stage"] = 3

        opt = Optimizer(ir_insts)
        results["optimized_ir"] = opt.optimize()
        results["optimization_log"] = opt.get_log()
        results["last_completed_stage"] = 4

        results["target_code"] = CodeGenerator(results["optimized_ir"]).generate()
        results["last_completed_stage"] = 5

        exec_res = Executor(results["target_code"], symbol_table=results["symbol_table"]).execute(runtime_inputs or {})
        results["execution_result"] = exec_res
        if exec_res.status in ("success", "ready"):
            results["last_completed_stage"] = 6
        else:
            results["failed_stage"] = 6
            results["error_message"] = exec_res.error or exec_res.message
            if exec_res.diagnostic:
                results["diagnostics"] = [exec_res.diagnostic]
    except LexerError as err:
        results["failed_stage"] = 0
        results["error_message"] = str(err)
        results["diagnostics"] = [err.diagnostic]
    except SemanticError as err:
        results["failed_stage"] = 2
        results["error_message"] = str(err)
        results["diagnostics"] = getattr(err, "diagnostics", [err.diagnostic])
    return results


def test_filename_sanitization_and_extensions():
    """Verify path-traversal stripping, reserved names, whitespace, and non-duplicated extensions."""
    assert sanitize_export_stem(None) == "custom_rule"
    assert sanitize_export_stem("") == "custom_rule"
    assert sanitize_export_stem("Custom Program") == "custom_rule"
    assert sanitize_export_stem("../../secrets/CON.rf") == "CON_export"
    assert sanitize_export_stem("my evil:file*.rf.py") == "my_evil_file"

    assert build_export_filename("grade_evaluation.rf", "rf") == "grade_evaluation.rf"
    assert build_export_filename("grade_evaluation.rf", "py") == "grade_evaluation.py"
    assert build_export_filename("duplicate.py.py", "py") == "duplicate.py"
    assert build_export_filename("my rule file.rf", "py") == "my_rule_file.py"


def test_full_export_artifacts_tac_reports_and_zip_structure():
    """Verify all individual exports and in-memory ZIP archive layout on a successful compilation."""
    source = (
        "// Demo UTF-8 λ\n"
        "RULE ExportDemo:\n"
        "    x = 10 + 20 * 2\n"
        "    msg = \"Hello λ ✓\"\n"
        "END\n"
    )
    pipe_res = _run_full_pipeline_dict(source)
    ts = datetime(2026, 12, 9, 15, 30, 0)
    bundle = collect_export_artifacts(
        source_text=source,
        source_label="export demo.rf",
        pipeline_results=pipe_res,
        timestamp=ts,
    )

    assert bundle["rf_filename"] == "export_demo.rf"
    assert bundle["py_filename"] == "export_demo.py"
    assert bundle["source_text"] == source
    assert bundle["python_code"] is not None
    ast.parse(bundle["python_code"])

    assert "Original Three-Address Code" in bundle["original_tac_text"]
    assert "Optimized Three-Address Code" in bundle["optimized_tac_text"]
    assert "Diagnostics Report" in bundle["diagnostics_text"]
    assert "Execution Status: SUCCESS" in bundle["execution_text"]
    assert "x = 50 (int)" in bundle["execution_text"]

    comp = bundle["compilation_report_text"]
    assert "RuleFlow Compiler Studio - Compilation Summary Report" in comp
    assert "Source Filename             : export_demo.rf" in comp
    assert "Compilation Date & Time     : 2026-12-09 15:30:00" in comp
    assert "PASSED (All Compilation Stages 01-06)" in comp
    assert "Optimization Reduction" in comp
    assert "Execution Status            : SUCCESS" in comp

    # Validate in-memory ZIP structure, CRC integrity, UTF-8 decoding, and security exclusions
    zf_buf = io.BytesIO(bundle["zip_bytes"])
    with zipfile.ZipFile(zf_buf, "r") as zf:
        assert zf.testzip() is None
        names = set(zf.namelist())
        expected_names = {
            f"{EXPORT_ROOT_DIR}/source/export_demo.rf",
            f"{EXPORT_ROOT_DIR}/python/export_demo.py",
            f"{EXPORT_ROOT_DIR}/intermediate/original_tac.txt",
            f"{EXPORT_ROOT_DIR}/intermediate/optimized_tac.txt",
            f"{EXPORT_ROOT_DIR}/reports/compilation_report.txt",
            f"{EXPORT_ROOT_DIR}/reports/diagnostics.txt",
            f"{EXPORT_ROOT_DIR}/reports/execution_report.txt",
            f"{EXPORT_ROOT_DIR}/README.txt",
        }
        assert names == expected_names
        assert zf.read(f"{EXPORT_ROOT_DIR}/source/export_demo.rf").decode("utf-8") == source
        assert "Hello λ ✓" in zf.read(f"{EXPORT_ROOT_DIR}/python/export_demo.py").decode("utf-8")

        for name in names:
            assert ".env" not in name and ".git" not in name and "__pycache__" not in name and "venv" not in name
            text = zf.read(name).decode("utf-8")
            assert "object at 0x" not in text


def test_failed_compilation_and_failed_python_exports_omit_unavailable_stages():
    """Failed compilation and failed Python conversion must omit TAC, Python, and Execution artifacts cleanly."""
    bad_lex_src = "RULE BadLex:\n    a = 1 @ 2\nEND\n"
    pipe_err = _run_full_pipeline_dict(bad_lex_src)
    bundle_err = collect_export_artifacts(
        source_text=bad_lex_src,
        source_label="lexical_error.rf",
        pipeline_results=pipe_err,
    )

    assert bundle_err["python_code"] is None
    assert bundle_err["original_tac_text"] is None
    assert bundle_err["optimized_tac_text"] is None
    assert bundle_err["execution_text"] is None
    assert bundle_err["diagnostics_text"] is not None
    assert "[LEX001]" in bundle_err["diagnostics_text"]
    assert "Not Available" in bundle_err["compilation_report_text"]
    assert "Not Executed" in bundle_err["compilation_report_text"]

    with zipfile.ZipFile(io.BytesIO(bundle_err["zip_bytes"]), "r") as zf:
        names = set(zf.namelist())
        assert names == {
            f"{EXPORT_ROOT_DIR}/source/lexical_error.rf",
            f"{EXPORT_ROOT_DIR}/reports/compilation_report.txt",
            f"{EXPORT_ROOT_DIR}/reports/diagnostics.txt",
            f"{EXPORT_ROOT_DIR}/README.txt",
        }

    # Explicit failed Python conversion overrides stale pipeline_results cleanly
    valid_src = "RULE Ok:\n    x = 1\nEND\n"
    failed_py_conv = {
        "source_code": valid_src,
        "input_types": {},
        "status": "failed",
        "failed_stage_name": "Semantic Analysis",
        "python_code": None,
        "error_message": "Simulated Python block",
        "diagnostics": [],
    }
    bundle_no_py = collect_export_artifacts(
        source_text=valid_src,
        source_label="ok.rf",
        pipeline_results=None,
        py_conv_result=failed_py_conv,
    )
    assert bundle_no_py["python_code"] is None
    assert "FAILED" in bundle_no_py["compilation_report_text"]


def test_stale_pipeline_and_missing_execution_stage_exports():
    """Stale pipeline/conversion results are ignored; Compile-Only omits execution_report.txt cleanly."""
    old_src = "RULE V1:\n    x = 10\nEND\n"
    new_src = "RULE V2:\n    x = 99\nEND\n"
    stale_pipe = _run_full_pipeline_dict(old_src)
    stale_py = {
        "source_code": old_src,
        "input_types": {},
        "status": "passed",
        "python_code": "x = 10\n",
    }
    bundle_stale = collect_export_artifacts(
        source_text=new_src,
        source_label="v2.rf",
        pipeline_results=stale_pipe,
        py_conv_result=stale_py,
    )
    assert bundle_stale["is_fresh_pipeline"] is False
    assert bundle_stale["is_fresh_python"] is False
    assert bundle_stale["python_code"] is None
    assert bundle_stale["original_tac_text"] is None
    assert bundle_stale["execution_text"] is None
    assert "Compilation Status          : Not Executed" in bundle_stale["compilation_report_text"]
    with zipfile.ZipFile(io.BytesIO(bundle_stale["zip_bytes"]), "r") as zf:
        assert set(zf.namelist()) == {
            f"{EXPORT_ROOT_DIR}/source/v2.rf",
            f"{EXPORT_ROOT_DIR}/README.txt",
        }

    # Compile-Only run (no ExecutionResult) omits execution_report.txt
    compile_only_pipe = _run_full_pipeline_dict(new_src)
    compile_only_pipe["execution_result"] = None
    bundle_co = collect_export_artifacts(
        source_text=new_src,
        source_label="v2.rf",
        pipeline_results=compile_only_pipe,
    )
    assert bundle_co["execution_text"] is None
    assert bundle_co["original_tac_text"] is not None
    assert bundle_co["python_code"] is not None
    with zipfile.ZipFile(io.BytesIO(bundle_co["zip_bytes"]), "r") as zf:
        assert f"{EXPORT_ROOT_DIR}/reports/execution_report.txt" not in set(zf.namelist())


def test_idle_compilation_report_never_invents_metrics():
    """Compilation report prior to running compiler states Not Executed / Not Available for all stages."""
    src = "RULE Idle:\n    a = 1\nEND\n"
    rep = build_compilation_report(
        source_filename="idle.rf",
        source_text=src,
        pipeline_res=None,
        py_conv_res=None,
    )
    assert "Compilation Status          : Not Executed" in rep
    assert "Token Count                 : Not Available" in rep
    assert "AST Node Count              : Not Available" in rep
    assert "Execution Status            : Not Executed" in rep
    assert "Execution Steps             : Not Executed" in rep


def test_ui_export_studio_and_clear_editor_across_themes(monkeypatch, tmp_path):
    """Verify Playground Clear Editor + Export Studio tab controls & themes via Streamlit AppTest."""
    monkeypatch.setenv("RULEFLOW_THEME_FILE", str(tmp_path / "theme.json"))
    at = AppTest.from_file(APP_FILE, default_timeout=10)
    at.run()
    assert len(at.exception) == 0

    # Export Studio heading rendered and ZIP/source/report downloads present initially
    assert "Export Studio" in "\n".join(m.value for m in at.main.markdown)
    dl_before = {getattr(w, "label", ""): w for w in at.get("download_button")}
    assert "🗜️ Download Complete Project (.zip)" in dl_before
    assert "⬇️ Download Source (.rf)" in dl_before
    assert "⬇️ Download Compilation Report (.txt)" in dl_before
    # Uncompiled Python/TAC/Execution downloads disabled initially
    assert dl_before["⬇️ Download Execution Report (.txt)"].disabled is True
    assert dl_before["⬇️ Download Python (.py)"].disabled is True

    # Run full pipeline on arithmetic_folding.rf
    at.sidebar.selectbox[0].select("arithmetic_folding.rf").run()
    at.button[0].click().run()
    assert len(at.exception) == 0

    dl_after = {getattr(w, "label", ""): w for w in at.get("download_button")}
    assert dl_after["⬇️ Download Python (.py)"].disabled is False
    assert dl_after["⬇️ Original TAC (.txt)"].disabled is False
    assert dl_after["⬇️ Optimized TAC (.txt)"].disabled is False
    assert dl_after["⬇️ Download Execution Report (.txt)"].disabled is False

    # Switch to Clean Arctic Light theme cleanly with Export Studio open
    at.segmented_control[0].set_value("☀️ Light").run()
    assert len(at.exception) == 0
    assert at.session_state["rf_theme"] == "light"
    assert "Export Studio" in "\n".join(m.value for m in at.main.markdown)

    # Clear Editor action wipes editor buffer & clears pipeline/python results cleanly
    clear_ed_btn = next(b for b in at.button if getattr(b, "key", None) == "rf_clear_editor_btn")
    clear_ed_btn.click().run()
    assert len(at.exception) == 0
    assert at.session_state["rf_source_code"] == ""
    assert at.session_state["pipeline_results"] is None
    assert at.session_state["rf_py_conv_result"] is None

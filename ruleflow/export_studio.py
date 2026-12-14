"""Export Studio & Compilation Report utilities for RuleFlow Compiler Studio.

Safely packages verified compiler artifacts (RuleFlow source, generated Python,
TAC streams, structured diagnostics, compilation summary, execution report, and
in-memory ZIP project archives) without stale or fabricated outputs.
"""

from __future__ import annotations

import io
import re
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from ruleflow.ast.nodes import ASTNode
from ruleflow.benchmark import (
    build_benchmark_csv,
    build_benchmark_json,
    build_benchmark_report,
)
from ruleflow.static_analysis import format_static_analysis_json, format_static_analysis_markdown
from ruleflow.testing import build_test_report, compute_source_fingerprint

EXPORT_ROOT_DIR = "RuleFlow_Export"

_WINDOWS_RESERVED_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}

_STAGE_DISPLAY_NAMES = [
    "Lexical Analysis",
    "Syntax Analysis",
    "Semantic Analysis",
    "Intermediate Code Generation",
    "Code Optimization",
    "Target Code Generation",
    "Rule Execution",
]


def sanitize_export_stem(source_label: Optional[str]) -> str:
    """Return a safe, cross-platform filename stem without extensions or path traversal."""
    raw = str(source_label or "").strip()
    if not raw or raw == "Custom Program":
        return "custom_rule"

    # Drop directory components defensively and replace whitespace
    name_only = Path(raw.replace("\\", "/")).name.strip().replace(" ", "_")

    # Strip known single/repeated compiler extensions in any order cleanly
    while True:
        lowered = name_only.lower()
        stripped = False
        for ext in (".rf", ".py", ".txt", ".zip"):
            if lowered.endswith(ext):
                name_only = name_only[: -len(ext)]
                stripped = True
                break
        if not stripped:
            break

    sanitized = re.sub(r"[^A-Za-z0-9._-]+", "_", name_only)
    sanitized = re.sub(r"_+", "_", sanitized).strip("._-")

    if not sanitized or sanitized.upper() in _WINDOWS_RESERVED_NAMES:
        sanitized = f"{sanitized}_export" if sanitized else "ruleflow_program"

    return sanitized


def build_export_filename(source_label: Optional[str], extension: str) -> str:
    """Build a sanitized export filename ending cleanly with the single requested extension."""
    ext = str(extension or "").strip().lstrip(".")
    stem = sanitize_export_stem(source_label)
    if not ext:
        return stem
    return f"{stem}.{ext}"


def _count_ast_nodes_safe(node: Any) -> int:
    """Safely count AST nodes using visited-id cycle protection."""
    if node is None:
        return 0
    count = 0
    stack: List[Any] = [node]
    visited: set[int] = set()
    while stack:
        cur = stack.pop()
        obj_id = id(cur)
        if obj_id in visited:
            continue
        visited.add(obj_id)
        if isinstance(cur, ASTNode):
            count += 1
            for attr_val in vars(cur).values():
                if isinstance(attr_val, ASTNode):
                    stack.append(attr_val)
                elif isinstance(attr_val, (list, tuple)):
                    for item in attr_val:
                        if isinstance(item, ASTNode):
                            stack.append(item)
    return count


def _resolve_fresh_pipeline(
    pipeline_results: Optional[Dict[str, Any]],
    source_text: str,
) -> Optional[Dict[str, Any]]:
    """Return pipeline_results only when it matches the active source_text exactly."""
    if not pipeline_results:
        return None
    if pipeline_results.get("source_code") != source_text:
        return None
    return pipeline_results


def _resolve_fresh_py_conv(
    py_conv_result: Optional[Dict[str, Any]],
    source_text: str,
    input_types: Optional[Dict[str, str]],
) -> Optional[Dict[str, Any]]:
    """Return py_conv_result only when source_text and declared input_types match exactly."""
    if not py_conv_result:
        return None
    if py_conv_result.get("source_code") != source_text:
        return None
    expected_inputs = dict(input_types or {})
    if py_conv_result.get("input_types") != expected_inputs:
        return None
    return py_conv_result


def _get_effective_failed_idx(pipeline_res: Optional[Dict[str, Any]]) -> Optional[int]:
    if not pipeline_res:
        return None
    raw_failed = pipeline_res.get("failed_stage")
    if raw_failed is not None:
        return int(raw_failed)
    exec_res = pipeline_res.get("execution_result")
    if exec_res is not None and getattr(exec_res, "status", None) not in ("success", "ready"):
        return 6
    return None


def _get_last_completed_idx(pipeline_res: Optional[Dict[str, Any]]) -> int:
    if not pipeline_res:
        return -1
    if pipeline_res.get("last_completed_stage") is not None:
        return int(pipeline_res["last_completed_stage"])
    eff_fail = _get_effective_failed_idx(pipeline_res)
    if eff_fail is not None:
        return eff_fail - 1
    if pipeline_res.get("execution_result") is not None:
        return 6
    if pipeline_res.get("target_code") is not None:
        return 5
    if pipeline_res.get("optimized_ir") is not None:
        return 4
    if pipeline_res.get("ir_instructions") is not None:
        return 3
    if pipeline_res.get("symbol_tables") is not None:
        return 2
    if pipeline_res.get("ast") is not None:
        return 1
    if pipeline_res.get("tokens") is not None:
        return 0
    return -1


def _format_safe_scalar(val: Any) -> str:
    """Format scalar runtime values cleanly without exposing object memory addresses."""
    if isinstance(val, (bool, int, float, str)) or val is None:
        return repr(val)
    return str(val)


def format_tac_export(
    instructions: List[Any],
    *,
    kind_label: str,
    source_filename: str,
    optimization_log: Optional[List[str]] = None,
) -> str:
    """Format a Three-Address Code (TAC) instruction stream for .txt export."""
    lines = [
        f"RuleFlow Compiler Studio - {kind_label}",
        f"Source File: {source_filename}",
        f"Instruction Count: {len(instructions)}",
        "=" * 64,
        "",
    ]
    if not instructions:
        lines.append("(No TAC instructions emitted)")
    else:
        for idx, inst in enumerate(instructions, start=1):
            lines.append(f"{idx:04d} | {inst}")

    if optimization_log:
        lines.extend(
            [
                "",
                "=" * 64,
                f"Applied Optimization Passes ({len(optimization_log)}):",
            ]
        )
        for item in optimization_log:
            lines.append(f"  - {item}")

    lines.append("")
    return "\n".join(lines)


def build_diagnostics_report(
    *,
    source_filename: str,
    pipeline_res: Optional[Dict[str, Any]],
    py_conv_res: Optional[Dict[str, Any]],
) -> Optional[str]:
    """Build formatted diagnostics text report if compilation or conversion ran."""
    if pipeline_res is None and py_conv_res is None:
        return None

    diagnostics: List[Any] = []
    if pipeline_res and pipeline_res.get("diagnostics"):
        diagnostics.extend(pipeline_res["diagnostics"])
    elif py_conv_res and py_conv_res.get("diagnostics"):
        diagnostics.extend(py_conv_res["diagnostics"])

    opt_warnings: List[Any] = list(
        (pipeline_res or {}).get("optimization_warnings") or []
    )
    fallback_err = (
        (pipeline_res or {}).get("error_message")
        or (py_conv_res or {}).get("error_message")
        or (pipeline_res or {}).get("python_codegen_error")
    )

    lines = [
        "RuleFlow Compiler Studio - Diagnostics Report",
        f"Source File: {source_filename}",
        "=" * 64,
        "",
    ]

    all_entries = [*diagnostics, *opt_warnings]
    error_count = sum(
        1 for d in all_entries if getattr(getattr(d, "severity", None), "value", "") == "ERROR"
    )
    warn_count = sum(
        1 for d in all_entries if getattr(getattr(d, "severity", None), "value", "") == "WARNING"
    )
    if error_count == 0 and fallback_err and not diagnostics:
        error_count = 1

    lines.append(f"Summary: {error_count} Error(s), {warn_count} Warning(s)")
    lines.append("")

    if not all_entries and not fallback_err:
        lines.append("No compiler errors or warnings were reported.")
    else:
        for idx, diag in enumerate(all_entries, start=1):
            code = getattr(diag, "code", "UNKNOWN")
            cat = getattr(getattr(diag, "category", None), "value", "DIAGNOSTIC")
            sev = getattr(getattr(diag, "severity", None), "value", "ERROR")
            line_num = getattr(diag, "line", None)
            col_num = getattr(diag, "column", None)
            loc = f"Line {line_num if line_num is not None else '?'}, Col {col_num if col_num is not None else '?'}"
            msg = getattr(diag, "message", str(diag))
            sug = getattr(diag, "suggestion", None)
            lines.append(f"[{idx}] [{code}] {sev} ({cat}) @ {loc}")
            lines.append(f"    Message: {msg}")
            if sug:
                lines.append(f"    Suggestion: {sug}")
            lines.append("")

        if fallback_err and not diagnostics:
            lines.append(f"Error Details: {fallback_err}")
            lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def build_execution_report(
    *,
    source_filename: str,
    pipeline_res: Optional[Dict[str, Any]],
) -> Optional[str]:
    """Build VM execution report if Stage 07 ran on the current source."""
    if pipeline_res is None:
        return None
    exec_res = pipeline_res.get("execution_result")
    if exec_res is None:
        return None

    status = str(getattr(exec_res, "status", "unknown")).upper()
    steps = getattr(exec_res, "step_count", getattr(exec_res, "steps", 0))
    outputs = getattr(exec_res, "outputs", {}) or {}
    trace = getattr(exec_res, "trace", []) or []
    error_msg = getattr(exec_res, "error", None) or getattr(exec_res, "message", None)

    lines = [
        "RuleFlow Compiler Studio - Execution Report",
        f"Source File: {source_filename}",
        f"Execution Status: {status}",
        f"Executed Steps: {steps}",
        "=" * 64,
        "",
        "Final Output Variables:",
    ]
    if outputs:
        for var_name, val in outputs.items():
            lines.append(f"  - {var_name} = {_format_safe_scalar(val)} ({type(val).__name__})")
    else:
        lines.append("  (No user-visible output variables produced)")

    if status != "SUCCESS" and status != "READY" and error_msg:
        lines.extend(["", f"Runtime Error: {error_msg}"])

    lines.extend(["", f"Execution Trace ({len(trace)} step entries):"])
    if trace:
        for entry in trace:
            lines.append(f"  {entry}")
    else:
        lines.append("  (No instruction trace entries logged)")

    lines.append("")
    return "\n".join(lines)


def build_compilation_report(
    *,
    source_filename: str,
    source_text: str,
    pipeline_res: Optional[Dict[str, Any]],
    py_conv_res: Optional[Dict[str, Any]],
    timestamp: Optional[datetime] = None,
) -> str:
    """Build an accurate compilation summary report using real pipeline telemetry only."""
    now_str = (timestamp or datetime.now()).strftime("%Y-%m-%d %H:%M:%S")
    source_lines = len(source_text.strip().splitlines()) if source_text.strip() else 0

    eff_failed = _get_effective_failed_idx(pipeline_res)
    last_done = _get_last_completed_idx(pipeline_res)

    # Overall compilation status (stages 01-06 / partial)
    if pipeline_res is None and py_conv_res is None:
        comp_status = "Not Executed"
    elif eff_failed is not None and eff_failed < 6:
        comp_status = f"FAILED at Stage 0{eff_failed + 1} ({_STAGE_DISPLAY_NAMES[eff_failed]})"
    elif pipeline_res is not None:
        if last_done >= 5:
            comp_status = "PASSED (All Compilation Stages 01-06)"
        else:
            comp_status = f"IN PROGRESS (Completed {last_done + 1} / 7 Stages)"
    elif py_conv_res is not None:
        if py_conv_res.get("status") == "passed":
            comp_status = "VALIDATED (Python Conversion Passed Front-End 01-03)"
        else:
            fail_s = py_conv_res.get("failed_stage_name") or "Front-End"
            comp_status = f"FAILED ({fail_s})"
    else:
        comp_status = "Not Available"

    # Tokens
    if pipeline_res and pipeline_res.get("tokens") is not None:
        token_count_str = str(len(pipeline_res["tokens"]))
    else:
        token_count_str = "Not Available"

    # AST nodes
    if pipeline_res and pipeline_res.get("ast") is not None:
        ast_count_str = str(_count_ast_nodes_safe(pipeline_res["ast"]))
    else:
        ast_count_str = "Not Available"

    # Semantic status
    if pipeline_res is not None:
        if eff_failed is not None:
            if eff_failed < 2:
                sem_status = "Skipped (Upstream Failure)"
            elif eff_failed == 2:
                sem_status = "FAILED"
            else:
                sem_status = "PASSED"
        elif last_done >= 2:
            sem_status = "PASSED"
        else:
            sem_status = "Not Executed"
    elif py_conv_res is not None:
        fail_s_idx = py_conv_res.get("failed_stage")
        if fail_s_idx is not None and fail_s_idx < 2:
            sem_status = "Skipped (Upstream Failure)"
        elif fail_s_idx == 2:
            sem_status = "FAILED"
        else:
            sem_status = "PASSED"
    else:
        sem_status = "Not Executed"

    # IR & Optimization stats
    ir_ok = bool(
        pipeline_res
        and pipeline_res.get("ir_instructions") is not None
        and (eff_failed is None or eff_failed > 3)
        and last_done >= 3
    )
    opt_ok = bool(
        pipeline_res
        and pipeline_res.get("optimized_ir") is not None
        and (eff_failed is None or eff_failed > 4)
        and last_done >= 4
    )

    if ir_ok:
        raw_count = len(pipeline_res["ir_instructions"])  # type: ignore[index]
        raw_tac_str = str(raw_count)
    else:
        raw_count = 0
        raw_tac_str = "Not Available"

    if opt_ok:
        opt_count = len(pipeline_res["optimized_ir"])  # type: ignore[index]
        opt_tac_str = str(opt_count)
        if raw_count > 0:
            diff = raw_count - opt_count
            pct = round((diff / raw_count) * 100.0, 1)
            opt_reduction_str = f"{pct}% ({diff} instruction(s) eliminated)"
        else:
            opt_reduction_str = "Not Applicable (0 original instructions)"
    else:
        opt_tac_str = "Not Available"
        opt_reduction_str = "Not Available"

    # Python Conversion status
    if py_conv_res is not None:
        if py_conv_res.get("status") == "passed" and py_conv_res.get("python_code") is not None:
            py_status = "PASSED (Valid Python Generated)"
        else:
            py_status = f"FAILED ({py_conv_res.get('failed_stage_name') or 'Blocked'})"
    elif pipeline_res is not None:
        if eff_failed is not None and eff_failed <= 2:
            py_status = f"BLOCKED ({_STAGE_DISPLAY_NAMES[eff_failed]} Failed)"
        elif pipeline_res.get("python_code") is not None:
            py_status = "PASSED (Valid Python Generated)"
        elif pipeline_res.get("python_codegen_error"):
            py_status = "FAILED (Python Codegen Error)"
        else:
            py_status = "Not Executed"
    else:
        py_status = "Not Executed"

    # Execution status, steps & outputs
    exec_res = pipeline_res.get("execution_result") if pipeline_res else None
    if exec_res is not None:
        exec_status = str(getattr(exec_res, "status", "unknown")).upper()
        exec_steps_str = str(getattr(exec_res, "step_count", getattr(exec_res, "steps", 0)))
        outputs = getattr(exec_res, "outputs", {}) or {}
    else:
        exec_status = "Not Executed"
        exec_steps_str = "Not Executed"
        outputs = {}

    lines = [
        "================================================================",
        "RuleFlow Compiler Studio - Compilation Summary Report",
        "================================================================",
        f"Source Filename             : {source_filename}",
        f"Compilation Date & Time     : {now_str}",
        f"Compilation Status          : {comp_status}",
        f"Source Lines                : {source_lines}",
        f"Token Count                 : {token_count_str}",
        f"AST Node Count              : {ast_count_str}",
        f"Semantic Analysis Status    : {sem_status}",
        f"Original TAC Instructions   : {raw_tac_str}",
        f"Optimized TAC Instructions  : {opt_tac_str}",
        f"Optimization Reduction      : {opt_reduction_str}",
        f"Python Conversion Status    : {py_status}",
        f"Execution Status            : {exec_status}",
        f"Execution Steps             : {exec_steps_str}",
        "",
        "Final Output Values:",
    ]
    if exec_res is None:
        lines.append("  Not Available (VM execution not run)")
    elif outputs:
        for var_name, val in outputs.items():
            lines.append(f"  - {var_name} = {_format_safe_scalar(val)} ({type(val).__name__})")
    else:
        lines.append("  (No user-visible output variables)")

    lines.append("")
    lines.append("Diagnostics and Warnings:")
    diag_report = build_diagnostics_report(
        source_filename=source_filename,
        pipeline_res=pipeline_res,
        py_conv_res=py_conv_res,
    )
    if diag_report is None:
        lines.append("  Not Available (Compilation not executed)")
    else:
        # Append summary + details cleanly indented
        diag_body = diag_report.splitlines()[4:]
        for line in diag_body:
            lines.append(f"  {line}" if line else "")

    lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def build_archive_readme(
    *,
    source_filename: str,
    included_paths: List[str],
    omitted_notes: List[str],
    timestamp: Optional[datetime] = None,
) -> str:
    """Create a human-readable README.txt describing the contents of RuleFlow_Export.zip."""
    now_str = (timestamp or datetime.now()).strftime("%Y-%m-%d %H:%M:%S")
    lines = [
        "RuleFlow Compiler Studio - Exported Project Archive",
        "=" * 56,
        f"Exported At : {now_str}",
        f"Source File : {source_filename}",
        "Encoding    : UTF-8",
        "",
        "Included Artifacts:",
    ]
    for path_str in included_paths:
        lines.append(f"  - {path_str}")

    if omitted_notes:
        lines.extend(["", "Omitted Stages / Unavailable Artifacts:"])
        for note in omitted_notes:
            lines.append(f"  - {note}")

    lines.extend(
        [
            "",
            "Usage:",
            "  - RuleFlow source files live under source/.",
            "  - If python/ is present, run the standalone script with Python 3:",
            f"      python {EXPORT_ROOT_DIR}/python/<script>.py",
            "  - TAC representations (if generated) are plain text under intermediate/.",
            "  - Summaries, diagnostics, and VM traces (if generated) are under reports/.",
            "",
        ]
    )
    return "\n".join(lines)


def collect_export_artifacts(
    *,
    source_text: str,
    source_label: Optional[str],
    input_types: Optional[Dict[str, str]] = None,
    pipeline_results: Optional[Dict[str, Any]] = None,
    py_conv_result: Optional[Dict[str, Any]] = None,
    test_suite_result: Optional[Any] = None,
    benchmark_result: Optional[Any] = None,
    static_analysis_result: Optional[Any] = None,
    timestamp: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Assemble validated, non-stale export artifacts and downloadable ZIP payload."""
    clean_source = source_text if source_text is not None else ""
    rf_filename = build_export_filename(source_label, "rf")
    py_filename = build_export_filename(source_label, "py")
    stem = sanitize_export_stem(source_label)
    ts = timestamp or datetime.now()
    current_fp = compute_source_fingerprint(clean_source, input_types)

    fresh_pipe = _resolve_fresh_pipeline(pipeline_results, clean_source)
    fresh_py = _resolve_fresh_py_conv(py_conv_result, clean_source, input_types)

    eff_failed = _get_effective_failed_idx(fresh_pipe)
    last_done = _get_last_completed_idx(fresh_pipe)

    # Verified Python code ONLY when lex/parse/semantic passed cleanly
    python_code: Optional[str] = None
    if fresh_py is not None:
        if fresh_py.get("status") == "passed" and fresh_py.get("python_code") is not None:
            python_code = fresh_py["python_code"]
    elif fresh_pipe is not None:
        if (
            fresh_pipe.get("python_code") is not None
            and (eff_failed is None or eff_failed > 2)
            and last_done >= 2
        ):
            python_code = fresh_pipe["python_code"]

    # Verified TAC streams ONLY when IR Generation / Optimization succeeded
    original_tac_text: Optional[str] = None
    if (
        fresh_pipe is not None
        and fresh_pipe.get("ir_instructions") is not None
        and (eff_failed is None or eff_failed > 3)
        and last_done >= 3
    ):
        original_tac_text = format_tac_export(
            fresh_pipe["ir_instructions"],
            kind_label="Original Three-Address Code (IR)",
            source_filename=rf_filename,
        )

    optimized_tac_text: Optional[str] = None
    if (
        fresh_pipe is not None
        and fresh_pipe.get("optimized_ir") is not None
        and (eff_failed is None or eff_failed > 4)
        and last_done >= 4
    ):
        optimized_tac_text = format_tac_export(
            fresh_pipe["optimized_ir"],
            kind_label="Optimized Three-Address Code",
            source_filename=rf_filename,
            optimization_log=fresh_pipe.get("optimization_log") or [],
        )

    diagnostics_text = build_diagnostics_report(
        source_filename=rf_filename,
        pipeline_res=fresh_pipe,
        py_conv_res=fresh_py,
    )
    execution_text = build_execution_report(
        source_filename=rf_filename,
        pipeline_res=fresh_pipe,
    )
    compilation_report_text = build_compilation_report(
        source_filename=rf_filename,
        source_text=clean_source,
        pipeline_res=fresh_pipe,
        py_conv_res=fresh_py,
        timestamp=ts,
    )

    # Determine genuine ZIP entries (never add failed/unexecuted placeholders)
    zip_entries: Dict[str, str] = {}
    omitted_notes: List[str] = []

    zip_entries[f"{EXPORT_ROOT_DIR}/source/{rf_filename}"] = clean_source

    if python_code is not None:
        zip_entries[f"{EXPORT_ROOT_DIR}/python/{py_filename}"] = python_code
    else:
        omitted_notes.append(f"{EXPORT_ROOT_DIR}/python/{py_filename}: Python conversion not passed or not executed.")

    if original_tac_text is not None:
        zip_entries[f"{EXPORT_ROOT_DIR}/intermediate/original_tac.txt"] = original_tac_text
    else:
        omitted_notes.append(f"{EXPORT_ROOT_DIR}/intermediate/original_tac.txt: IR Generation not available.")

    if optimized_tac_text is not None:
        zip_entries[f"{EXPORT_ROOT_DIR}/intermediate/optimized_tac.txt"] = optimized_tac_text
    else:
        omitted_notes.append(f"{EXPORT_ROOT_DIR}/intermediate/optimized_tac.txt: Code Optimization not available.")

    if fresh_pipe is not None or fresh_py is not None:
        zip_entries[f"{EXPORT_ROOT_DIR}/reports/compilation_report.txt"] = compilation_report_text
    else:
        omitted_notes.append(f"{EXPORT_ROOT_DIR}/reports/compilation_report.txt: No compilation or conversion executed.")

    if diagnostics_text is not None:
        zip_entries[f"{EXPORT_ROOT_DIR}/reports/diagnostics.txt"] = diagnostics_text
    else:
        omitted_notes.append(f"{EXPORT_ROOT_DIR}/reports/diagnostics.txt: No diagnostics run recorded.")

    if execution_text is not None:
        zip_entries[f"{EXPORT_ROOT_DIR}/reports/execution_report.txt"] = execution_text
    else:
        omitted_notes.append(f"{EXPORT_ROOT_DIR}/reports/execution_report.txt: VM Rule Execution not executed.")

    test_report_text: Optional[str] = None
    if test_suite_result is not None and getattr(test_suite_result, "source_fingerprint", None) == current_fp:
        test_report_text = build_test_report(test_suite_result, timestamp=ts)
        zip_entries[f"{EXPORT_ROOT_DIR}/reports/test_report.txt"] = test_report_text

    benchmark_report_text: Optional[str] = None
    benchmark_json_text: Optional[str] = None
    benchmark_csv_text: Optional[str] = None
    if benchmark_result is not None and getattr(benchmark_result, "source_fingerprint", None) == current_fp:
        benchmark_report_text = build_benchmark_report(benchmark_result)
        benchmark_json_text = build_benchmark_json(benchmark_result)
        benchmark_csv_text = build_benchmark_csv(benchmark_result)
        zip_entries[f"{EXPORT_ROOT_DIR}/reports/benchmark_report.txt"] = benchmark_report_text
        zip_entries[f"{EXPORT_ROOT_DIR}/reports/benchmark_report.json"] = benchmark_json_text
        zip_entries[f"{EXPORT_ROOT_DIR}/reports/benchmark_report.csv"] = benchmark_csv_text

    static_analysis_json_text: Optional[str] = None
    static_analysis_md_text: Optional[str] = None
    if static_analysis_result is not None and getattr(static_analysis_result, "source_fingerprint", None) == current_fp:
        static_analysis_json_text = format_static_analysis_json(static_analysis_result)
        static_analysis_md_text = format_static_analysis_markdown(static_analysis_result)
        zip_entries[f"{EXPORT_ROOT_DIR}/reports/static_analysis_report.json"] = static_analysis_json_text
        zip_entries[f"{EXPORT_ROOT_DIR}/reports/static_analysis_report.md"] = static_analysis_md_text

    readme_path = f"{EXPORT_ROOT_DIR}/README.txt"
    included_paths = [*zip_entries.keys(), readme_path]
    readme_text = build_archive_readme(
        source_filename=rf_filename,
        included_paths=included_paths,
        omitted_notes=omitted_notes,
        timestamp=ts,
    )
    zip_entries[readme_path] = readme_text

    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel_path, content in zip_entries.items():
            zf.writestr(rel_path, content.encode("utf-8"))

    return {
        "stem": stem,
        "rf_filename": rf_filename,
        "py_filename": py_filename,
        "original_tac_filename": f"{stem}_original_tac.txt",
        "optimized_tac_filename": f"{stem}_optimized_tac.txt",
        "diagnostics_filename": f"{stem}_diagnostics.txt",
        "execution_filename": f"{stem}_execution_report.txt",
        "compilation_report_filename": f"{stem}_compilation_report.txt",
        "test_report_filename": f"{stem}_test_report.txt",
        "benchmark_report_filename": f"{stem}_benchmark_report.txt",
        "zip_filename": f"{stem}_RuleFlow_Export.zip",
        "source_text": clean_source,
        "python_code": python_code,
        "original_tac_text": original_tac_text,
        "optimized_tac_text": optimized_tac_text,
        "diagnostics_text": diagnostics_text,
        "execution_text": execution_text,
        "compilation_report_text": compilation_report_text,
        "test_report_text": test_report_text,
        "benchmark_report_text": benchmark_report_text,
        "benchmark_json_text": benchmark_json_text,
        "benchmark_csv_text": benchmark_csv_text,
        "static_analysis_json_text": static_analysis_json_text,
        "static_analysis_md_text": static_analysis_md_text,
        "readme_text": readme_text,
        "zip_paths": list(zip_entries.keys()),
        "omitted_notes": omitted_notes,
        "zip_bytes": zip_buf.getvalue(),
        "is_fresh_pipeline": fresh_pipe is not None,
        "is_fresh_python": fresh_py is not None,
    }

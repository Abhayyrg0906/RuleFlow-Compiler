"""Diagnostic navigation models and Execution Console state projection."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from ruleflow.diagnostics.formatter import DiagnosticFormatter


@dataclass(frozen=True)
class DiagnosticNavTarget:
    """Actionable compiler or runtime diagnostic target for IDE navigation."""

    index: int
    code: str
    category: str
    severity: str
    filename: str
    line: Optional[int]
    column: Optional[int]
    end_line: Optional[int]
    end_column: Optional[int]
    message: str
    suggestion: Optional[str]
    source_line: Optional[str]
    stage_id: str
    stage_label: str

    @property
    def has_location(self) -> bool:
        """True only when a valid 1-based line number was reported by the compiler."""
        return self.line is not None and self.line >= 1

    @property
    def location_label(self) -> str:
        """Human-readable location string without inventing unavailable coordinates."""
        if self.line is not None and self.column is not None:
            return f"{self.filename} • Line {self.line}, Col {self.column}"
        if self.line is not None:
            return f"{self.filename} • Line {self.line}"
        return f"{self.filename} • Location unavailable"


@dataclass
class ExecutionConsoleState:
    """Structured state snapshot driving the IDE Execution Console panel."""

    status_key: str
    status_label: str
    compile_ok: Optional[bool]
    exec_ok: Optional[bool]
    compile_duration_ms: Optional[float] = None
    execution_duration_ms: Optional[float] = None
    steps: int = 0
    stdout_rows: List[Dict[str, str]] = field(default_factory=list)
    stdout_lines: List[str] = field(default_factory=list)
    error_lines: List[str] = field(default_factory=list)
    trace_lines: List[str] = field(default_factory=list)
    summary_note: str = ""


_CATEGORY_STAGE_MAP = {
    "LEXICAL": ("lexer", "Stage 01 • Lexer"),
    "SYNTAX": ("parser", "Stage 02 • Parser"),
    "SEMANTIC": ("semantic", "Stage 03 • Semantics"),
    "OPTIMIZATION": ("optimizer", "Stage 05 • Optimizer"),
    "CODE_GENERATION": ("codegen", "Stage 06 • Codegen"),
    "RUNTIME": ("execution", "Stage 07 • Runtime VM"),
}


def extract_diagnostic_targets(
    pipeline_results: Optional[Dict[str, Any]],
    active_filename: str,
) -> List[DiagnosticNavTarget]:
    """Extract real compiler/runtime diagnostics and warnings into navigable targets."""
    if not pipeline_results:
        return []

    compiled_file = pipeline_results.get("source_filename") or active_filename or "custom_rule.rf"
    source_text = pipeline_results.get("source_code", "")
    raw_items: List[Any] = []
    raw_items.extend(pipeline_results.get("diagnostics") or [])
    raw_items.extend(pipeline_results.get("optimization_warnings") or [])

    targets: List[DiagnosticNavTarget] = []
    for idx, diag in enumerate(raw_items):
        cat_obj = getattr(diag, "category", None)
        cat_val = cat_obj.value if hasattr(cat_obj, "value") else str(cat_obj or "COMPILER")
        sev_obj = getattr(diag, "severity", None)
        sev_val = sev_obj.value if hasattr(sev_obj, "value") else str(sev_obj or "ERROR")
        line_val = getattr(diag, "line", None)
        col_val = getattr(diag, "column", None)
        src_line = getattr(diag, "source_line", None)
        if src_line is None and line_val is not None and source_text:
            src_line = DiagnosticFormatter.extract_source_line(source_text, line_val)

        stage_id, stage_label = _CATEGORY_STAGE_MAP.get(cat_val, ("source", "Compiler"))
        diag_filename = getattr(diag, "filename", None) or compiled_file
        targets.append(
            DiagnosticNavTarget(
                index=idx,
                code=str(getattr(diag, "code", "DIAG")),
                category=cat_val,
                severity=sev_val,
                filename=str(diag_filename),
                line=line_val,
                column=col_val,
                end_line=getattr(diag, "end_line", None),
                end_column=getattr(diag, "end_column", None),
                message=str(getattr(diag, "message", "")),
                suggestion=getattr(diag, "suggestion", None),
                source_line=src_line,
                stage_id=stage_id,
                stage_label=stage_label,
            )
        )

    # Fallback if a stage failed with error_message only (no structured Diagnostic objects)
    failed_idx = pipeline_results.get("failed_stage")
    err_msg = pipeline_results.get("error_message")
    if failed_idx is not None and not any(t.severity == "ERROR" for t in targets) and err_msg:
        stage_lookup = {
            0: ("LEXICAL", "lexer", "Stage 01 • Lexer"),
            1: ("SYNTAX", "parser", "Stage 02 • Parser"),
            2: ("SEMANTIC", "semantic", "Stage 03 • Semantics"),
            3: ("CODE_GENERATION", "ir", "Stage 04 • IR Gen"),
            4: ("OPTIMIZATION", "optimizer", "Stage 05 • Optimizer"),
            5: ("CODE_GENERATION", "codegen", "Stage 06 • Codegen"),
            6: ("RUNTIME", "execution", "Stage 07 • Runtime VM"),
        }
        cat_val, stg_id, stg_lbl = stage_lookup.get(failed_idx, ("COMPILER", "source", "Compiler"))
        targets.append(
            DiagnosticNavTarget(
                index=len(targets),
                code="ERR",
                category=cat_val,
                severity="ERROR",
                filename=str(compiled_file),
                line=None,
                column=None,
                end_line=None,
                end_column=None,
                message=str(err_msg),
                suggestion=None,
                source_line=None,
                stage_id=stg_id,
                stage_label=stg_lbl,
            )
        )

    return targets


def build_execution_console_state(
    pipeline_results: Optional[Dict[str, Any]],
    is_compiling: bool = False,
    console_cleared: bool = False,
) -> ExecutionConsoleState:
    """Derive faithful Execution Console status, outputs, errors, trace, and real timings."""
    if is_compiling:
        return ExecutionConsoleState(
            status_key="compiling",
            status_label="Compiling",
            compile_ok=None,
            exec_ok=None,
            summary_note="Running RuleFlow compiler pipeline stages...",
        )

    if console_cleared or pipeline_results is None:
        note = "Console output cleared." if console_cleared else "Ready. Compile or Run the active .rf file to view console output."
        return ExecutionConsoleState(
            status_key="ready",
            status_label="Ready",
            compile_ok=None,
            exec_ok=None,
            summary_note=note,
        )

    failed_idx = pipeline_results.get("failed_stage")
    compile_ms = pipeline_results.get("compile_duration_ms")
    exec_ms = pipeline_results.get("execution_duration_ms")
    diag_targets = extract_diagnostic_targets(
        pipeline_results,
        active_filename=pipeline_results.get("source_filename") or "program.rf",
    )

    err_lines: List[str] = []
    for t in diag_targets:
        if t.severity == "ERROR":
            loc = f"Line {t.line}, Col {t.column}" if (t.line and t.column) else (f"Line {t.line}" if t.line else "No source location")
            err_lines.append(f"[{t.code}] ({t.category} • {loc}) {t.message}")
    if not err_lines and pipeline_results.get("error_message"):
        err_lines.append(str(pipeline_results["error_message"]))

    # Compile failed before Stage 07
    if failed_idx is not None and failed_idx < 6:
        return ExecutionConsoleState(
            status_key="compile_failed",
            status_label="Compilation Failed",
            compile_ok=False,
            exec_ok=False,
            compile_duration_ms=compile_ms,
            execution_duration_ms=None,
            error_lines=err_lines,
            summary_note=f"Compilation halted at Stage 0{failed_idx + 1}. Execution skipped.",
        )

    exec_res = pipeline_results.get("execution_result")
    # Compile-only or Step mode before VM execution
    if exec_res is None:
        mode = pipeline_results.get("mode", "compile_only")
        if mode == "step" and pipeline_results.get("last_completed_stage", -1) < 5:
            return ExecutionConsoleState(
                status_key="ready",
                status_label="Ready",
                compile_ok=None,
                exec_ok=None,
                compile_duration_ms=compile_ms,
                summary_note="Step-by-step compilation in progress.",
            )
        return ExecutionConsoleState(
            status_key="compile_success",
            status_label="Compilation Successful",
            compile_ok=True,
            exec_ok=None,
            compile_duration_ms=compile_ms,
            execution_duration_ms=None,
            summary_note="Compilation succeeded (Stages 01–06). Execute pipeline to run VM Stage 07.",
        )

    trace_items = [str(item) for item in (getattr(exec_res, "trace", None) or [])]
    steps = int(getattr(exec_res, "steps", 0) or 0)

    if exec_res.status in ("success", "ready"):
        outputs = getattr(exec_res, "outputs", None) or {}
        out_rows = [
            {"Variable": str(k), "Value": str(v), "Type": type(v).__name__}
            for k, v in outputs.items()
        ]
        out_lines = [f"{k} = {repr(v)}  ({type(v).__name__})" for k, v in outputs.items()]
        note = (
            f"Execution succeeded ({steps} VM step(s), {len(out_rows)} output variable(s))."
            if exec_res.status == "success"
            else "Compiled cleanly (READY): program contains no executable rule instructions."
        )
        return ExecutionConsoleState(
            status_key="exec_success",
            status_label="Execution Successful",
            compile_ok=True,
            exec_ok=True,
            compile_duration_ms=compile_ms,
            execution_duration_ms=exec_ms,
            steps=steps,
            stdout_rows=out_rows,
            stdout_lines=out_lines,
            trace_lines=trace_items,
            summary_note=note,
        )

    # Runtime error inside Stage 07
    if not err_lines:
        fallback_err = getattr(exec_res, "error", None) or getattr(exec_res, "message", None) or "Runtime execution failed."
        err_lines.append(str(fallback_err))

    return ExecutionConsoleState(
        status_key="runtime_error",
        status_label="Runtime Error",
        compile_ok=True,
        exec_ok=False,
        compile_duration_ms=compile_ms,
        execution_duration_ms=exec_ms,
        steps=steps,
        error_lines=err_lines,
        trace_lines=trace_items,
        summary_note=f"Compilation succeeded, but VM execution halted with a runtime error at step {steps}.",
    )

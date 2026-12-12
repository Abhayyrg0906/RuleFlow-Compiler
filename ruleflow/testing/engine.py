"""Batch testing engine, typed value parser, and value comparison logic for RuleFlow."""

from __future__ import annotations

import hashlib
import math
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ruleflow.codegen import CodeGenerator
from ruleflow.execution import Executor
from ruleflow.ir import IRGenerator
from ruleflow.lexer import Lexer, LexerError
from ruleflow.optimizer import Optimizer
from ruleflow.parser import Parser, ParserError
from ruleflow.semantic import SemanticAnalyzer, SemanticError
from ruleflow.semantic.types import DataType

from .models import BatchTestSuiteResult, TestCase, TestCaseResult, TestStatus

DECIMAL_REL_TOL = 1e-6
DECIMAL_ABS_TOL = 1e-6


def compute_source_fingerprint(
    source_code: str,
    input_types: Optional[Dict[str, str]] = None,
) -> str:
    """Compute deterministic SHA-256 fingerprint of RuleFlow source and external input types."""
    h = hashlib.sha256()
    h.update((source_code or "").encode("utf-8"))
    h.update(b"\x00")
    normalized_types = sorted(
        (str(k).strip(), str(v).strip().upper())
        for k, v in (input_types or {}).items()
        if str(k).strip()
    )
    for k, v in normalized_types:
        h.update(f"{k}:{v}\n".encode("utf-8"))
    return h.hexdigest()


def parse_typed_literal(raw_val: str, expected_type: Optional[str] = None) -> Any:
    """Safely parse a string value without eval/exec, optionally validating expected RuleFlow type."""
    token = raw_val.strip()
    if token == "":
        raise ValueError("Value cannot be empty.")

    if expected_type:
        norm_type = expected_type.strip().upper()
        if norm_type == "INTEGER":
            if token.lower() in ("true", "false"):
                raise ValueError(f"Expected INTEGER, got boolean token {token!r}.")
            try:
                return int(token)
            except ValueError as exc:
                raise ValueError(f"Expected INTEGER, got {token!r}.") from exc

        if norm_type == "DECIMAL":
            if token.lower() in ("true", "false"):
                raise ValueError(f"Expected DECIMAL, got boolean token {token!r}.")
            if (token.startswith('"') and token.endswith('"')) or (
                token.startswith("'") and token.endswith("'")
            ):
                raise ValueError(f"Expected DECIMAL, got quoted string {token!r}.")
            try:
                val = float(token)
            except ValueError as exc:
                raise ValueError(f"Expected DECIMAL, got {token!r}.") from exc
            if not math.isfinite(val):
                raise ValueError(f"Expected finite DECIMAL, got {token!r}.")
            return val

        if norm_type == "BOOLEAN":
            low = token.lower()
            if low == "true":
                return True
            if low == "false":
                return False
            raise ValueError(f"Expected BOOLEAN ('true' or 'false'), got {token!r}.")

        if norm_type == "STRING":
            if len(token) >= 2 and (
                (token.startswith('"') and token.endswith('"'))
                or (token.startswith("'") and token.endswith("'"))
            ):
                return token[1:-1]
            return token

    # Untyped inference (used for expected outputs or untyped fields)
    if len(token) >= 2 and (
        (token.startswith('"') and token.endswith('"'))
        or (token.startswith("'") and token.endswith("'"))
    ):
        return token[1:-1]

    low = token.lower()
    if low == "true":
        return True
    if low == "false":
        return False

    try:
        if "." in token or "e" in low:
            val = float(token)
            if math.isfinite(val):
                return val
        return int(token)
    except ValueError:
        return token


def parse_key_value_assignments(
    raw_text: str,
    *,
    type_hints: Optional[Dict[str, str]] = None,
    strict_types: bool = False,
) -> Tuple[Dict[str, Any], List[str]]:
    """Parse multi-line `key = value` definitions safely without eval/exec."""
    parsed: Dict[str, Any] = {}
    errors: List[str] = []
    hints = {k.strip(): v.strip().upper() for k, v in (type_hints or {}).items()}

    for line_no, raw_line in enumerate((raw_text or "").splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("//") or line.startswith("#"):
            continue
        if "=" not in line:
            errors.append(f"Line {line_no}: Expected 'name = value', got {line!r}.")
            continue
        key_part, val_part = line.split("=", 1)
        key = key_part.strip()
        val_raw = val_part.strip()
        if not key:
            errors.append(f"Line {line_no}: Variable name before '=' cannot be empty.")
            continue
        if strict_types and key not in hints:
            errors.append(f"Line {line_no}: Input variable '{key}' is not declared in External Variable Types.")
            continue

        expected_type = hints.get(key)
        try:
            parsed[key] = parse_typed_literal(val_raw, expected_type=expected_type)
        except ValueError as err:
            errors.append(f"Line {line_no} ('{key}'): {err}")

    return parsed, errors


def validate_inputs_against_types(
    inputs: Dict[str, Any],
    input_types: Optional[Dict[str, str]],
) -> Tuple[Dict[str, Any], List[str]]:
    """Validate an already-constructed input dictionary against declared RuleFlow types."""
    errors: List[str] = []
    validated: Dict[str, Any] = {}
    hints = {k.strip(): v.strip().upper() for k, v in (input_types or {}).items()}

    for req_name in hints:
        if req_name not in inputs:
            errors.append(f"Missing required external input '{req_name}' ({hints[req_name]}).")

    for name, val in inputs.items():
        if name not in hints:
            validated[name] = val
            continue
        expected_str = hints[name]
        try:
            expected_type = DataType.from_value(expected_str)
        except ValueError:
            errors.append(f"Unsupported declared input type '{expected_str}' for '{name}'.")
            continue

        if expected_type == DataType.INTEGER:
            if isinstance(val, bool) or not isinstance(val, int):
                errors.append(f"Input '{name}': Expected INTEGER, got {type(val).__name__}.")
            else:
                validated[name] = val
        elif expected_type == DataType.DECIMAL:
            if isinstance(val, bool) or not isinstance(val, (int, float)):
                errors.append(f"Input '{name}': Expected DECIMAL, got {type(val).__name__}.")
            elif not math.isfinite(float(val)):
                errors.append(f"Input '{name}': DECIMAL value must be finite.")
            else:
                validated[name] = float(val)
        elif expected_type == DataType.BOOLEAN:
            if not isinstance(val, bool):
                errors.append(f"Input '{name}': Expected BOOLEAN, got {type(val).__name__}.")
            else:
                validated[name] = val
        elif expected_type == DataType.STRING:
            if not isinstance(val, str):
                errors.append(f"Input '{name}': Expected STRING, got {type(val).__name__}.")
            else:
                validated[name] = val
        else:
            validated[name] = val

    return validated, errors


def compare_expected_value(expected: Any, actual: Any) -> Tuple[bool, str]:
    """Compare expected and actual RuleFlow outputs preserving strict bool/string separation."""
    if isinstance(expected, bool) != isinstance(actual, bool):
        return (
            False,
            f"Type mismatch: expected {type(expected).__name__} ({expected!r}), "
            f"got {type(actual).__name__} ({actual!r})",
        )
    if isinstance(expected, str) != isinstance(actual, str):
        return (
            False,
            f"Type mismatch: expected {type(expected).__name__} ({expected!r}), "
            f"got {type(actual).__name__} ({actual!r})",
        )
    if isinstance(expected, bool) and isinstance(actual, bool):
        if expected == actual:
            return True, ""
        return False, f"Boolean mismatch: expected {expected!r}, got {actual!r}"

    if isinstance(expected, str) and isinstance(actual, str):
        if expected == actual:
            return True, ""
        return False, f"String mismatch: expected {expected!r}, got {actual!r}"

    if isinstance(expected, (int, float)) and isinstance(actual, (int, float)):
        if isinstance(expected, float) or isinstance(actual, float):
            if math.isclose(
                float(expected),
                float(actual),
                rel_tol=DECIMAL_REL_TOL,
                abs_tol=DECIMAL_ABS_TOL,
            ):
                return True, ""
            return (
                False,
                f"Decimal mismatch (tol={DECIMAL_REL_TOL}): expected {expected!r}, got {actual!r}",
            )
        if expected == actual:
            return True, ""
        return False, f"Integer mismatch: expected {expected!r}, got {actual!r}"

    if type(expected) is not type(actual):
        return (
            False,
            f"Type mismatch: expected {type(expected).__name__}, got {type(actual).__name__}",
        )
    if expected == actual:
        return True, ""
    return False, f"Value mismatch: expected {expected!r}, got {actual!r}"


def _compile_for_testing(
    source_code: str,
    input_types: Optional[Dict[str, str]],
) -> Dict[str, Any]:
    """Compile RuleFlow source once using genuine Lexer -> Parser -> Semantic -> IR -> Opt -> Codegen."""
    try:
        tokens = Lexer(source_code).tokenize()
    except LexerError as err:
        return {
            "ok": False,
            "compilation_status": "FAILED (Lexer)",
            "error_summary": str(err),
            "error_details": str(err),
            "diagnostics": [err.diagnostic],
        }

    try:
        ast_root = Parser(tokens, source_code=source_code, recovery=True).parse()
    except ParserError as err:
        return {
            "ok": False,
            "compilation_status": "FAILED (Parser)",
            "error_summary": str(err),
            "error_details": str(err),
            "diagnostics": list(getattr(err, "diagnostics", [err.diagnostic])),
        }

    try:
        analyzer = SemanticAnalyzer(
            ast_root,
            input_types=input_types,
            source_code=source_code,
            recovery=True,
        )
        analyzer.analyze()
    except SemanticError as err:
        return {
            "ok": False,
            "compilation_status": "FAILED (Semantic)",
            "error_summary": str(err),
            "error_details": str(err),
            "diagnostics": list(getattr(err, "diagnostics", [err.diagnostic])),
        }

    raw_ir = IRGenerator(ast_root).generate()
    optimized_ir = Optimizer(raw_ir).optimize()
    target_code = CodeGenerator(optimized_ir).generate()
    return {
        "ok": True,
        "compilation_status": "PASSED",
        "symbol_table": dict(analyzer.symbol_table),
        "target_code": target_code,
        "diagnostics": [],
    }


def _build_batch_summary(
    source_filename: str,
    current_fp: str,
    results: List[TestCaseResult],
    halted_early: bool = False,
) -> BatchTestSuiteResult:
    total = len(results)
    passed = sum(1 for r in results if r.status == TestStatus.PASS)
    failed = sum(1 for r in results if r.status == TestStatus.FAIL)
    errors = sum(1 for r in results if r.status == TestStatus.ERROR)
    skipped = sum(1 for r in results if r.status == TestStatus.SKIPPED)
    executed_count = passed + failed + errors
    pass_pct = round((passed / executed_count) * 100.0, 1) if executed_count > 0 else 0.0
    return BatchTestSuiteResult(
        source_filename=source_filename,
        source_fingerprint=current_fp,
        total=total,
        passed=passed,
        failed=failed,
        errors=errors,
        skipped=skipped,
        pass_percentage=pass_pct,
        results=results,
        halted_early=halted_early,
    )


def run_test_suite(
    *,
    source_code: str,
    source_filename: str = "custom_rule.rf",
    test_cases: Sequence[TestCase],
    input_types: Optional[Dict[str, str]] = None,
    max_steps: int = 10000,
    stop_on_error: bool = False,
    allow_fingerprint_mismatch: bool = False,
) -> BatchTestSuiteResult:
    """Execute a sequence of TestCases against current RuleFlow source cleanly."""
    current_fp = compute_source_fingerprint(source_code, input_types)
    if not test_cases:
        return _build_batch_summary(source_filename, current_fp, [])

    results: List[TestCaseResult] = []
    compiled: Optional[Dict[str, Any]] = None
    halted = False

    for idx, tc in enumerate(test_cases):
        if not tc.enabled:
            results.append(
                TestCaseResult(
                    test_id=tc.id,
                    test_name=tc.name,
                    status=TestStatus.SKIPPED,
                    inputs=dict(tc.inputs),
                    expected_outputs=dict(tc.expected_outputs),
                    compilation_status="SKIPPED",
                    execution_status="SKIPPED",
                    error_summary="Test case is disabled.",
                )
            )
            continue

        if (
            not allow_fingerprint_mismatch
            and tc.source_fingerprint
            and tc.source_fingerprint != current_fp
        ):
            results.append(
                TestCaseResult(
                    test_id=tc.id,
                    test_name=tc.name,
                    status=TestStatus.ERROR,
                    inputs=dict(tc.inputs),
                    expected_outputs=dict(tc.expected_outputs),
                    compilation_status="SKIPPED",
                    execution_status="NOT EXECUTED",
                    error_category="StaleSourceMismatch",
                    error_summary="Incompatible test case: source code or input types changed.",
                    error_details=(
                        "This test case was saved against an earlier program source or "
                        "input-type configuration. Re-sync or update the test case before running."
                    ),
                )
            )
            if stop_on_error:
                halted = True
                for rem in test_cases[idx + 1 :]:
                    results.append(
                        TestCaseResult(
                            test_id=rem.id,
                            test_name=rem.name,
                            status=TestStatus.SKIPPED,
                            inputs=dict(rem.inputs),
                            expected_outputs=dict(rem.expected_outputs),
                            compilation_status="SKIPPED",
                            execution_status="SKIPPED",
                            error_summary="Skipped after stop-on-error halt.",
                        )
                    )
                break
            continue

        if compiled is None:
            compiled = _compile_for_testing(source_code, input_types)

        if not compiled["ok"]:
            results.append(
                TestCaseResult(
                    test_id=tc.id,
                    test_name=tc.name,
                    status=TestStatus.ERROR,
                    inputs=dict(tc.inputs),
                    expected_outputs=dict(tc.expected_outputs),
                    compilation_status=compiled["compilation_status"],
                    execution_status="NOT EXECUTED",
                    error_category="CompilationError",
                    error_summary=compiled["error_summary"],
                    error_details=compiled["error_details"],
                    diagnostics=list(compiled["diagnostics"]),
                )
            )
            if stop_on_error:
                halted = True
                for rem in test_cases[idx + 1 :]:
                    results.append(
                        TestCaseResult(
                            test_id=rem.id,
                            test_name=rem.name,
                            status=TestStatus.SKIPPED,
                            inputs=dict(rem.inputs),
                            expected_outputs=dict(rem.expected_outputs),
                            compilation_status="SKIPPED",
                            execution_status="SKIPPED",
                            error_summary="Skipped after stop-on-error halt.",
                        )
                    )
                break
            continue

        # Validate test case inputs strictly against configured external types
        validated_inputs, val_errors = validate_inputs_against_types(tc.inputs, input_types)
        if val_errors:
            err_msg = "; ".join(val_errors)
            results.append(
                TestCaseResult(
                    test_id=tc.id,
                    test_name=tc.name,
                    status=TestStatus.ERROR,
                    inputs=dict(tc.inputs),
                    expected_outputs=dict(tc.expected_outputs),
                    compilation_status="PASSED",
                    execution_status="VALIDATION ERROR",
                    error_category="ValidationError",
                    error_summary=val_errors[0],
                    error_details=err_msg,
                )
            )
            if stop_on_error:
                halted = True
                for rem in test_cases[idx + 1 :]:
                    results.append(
                        TestCaseResult(
                            test_id=rem.id,
                            test_name=rem.name,
                            status=TestStatus.SKIPPED,
                            inputs=dict(rem.inputs),
                            expected_outputs=dict(rem.expected_outputs),
                            compilation_status="SKIPPED",
                            execution_status="SKIPPED",
                            error_summary="Skipped after stop-on-error halt.",
                        )
                    )
                break
            continue

        # Execute via genuine RuleFlow Executor
        executor = Executor(
            compiled["target_code"],
            symbol_table=compiled["symbol_table"],
            max_steps=max_steps,
        )
        t0 = time.perf_counter()
        exec_res = executor.execute(validated_inputs)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0

        if exec_res.status not in ("success", "ready"):
            err_text = exec_res.error or exec_res.message or "Runtime execution failed."
            diags = [exec_res.diagnostic] if exec_res.diagnostic else []
            results.append(
                TestCaseResult(
                    test_id=tc.id,
                    test_name=tc.name,
                    status=TestStatus.ERROR,
                    inputs=dict(validated_inputs),
                    expected_outputs=dict(tc.expected_outputs),
                    actual_outputs=dict(exec_res.outputs or {}),
                    execution_time_ms=elapsed_ms,
                    compilation_status="PASSED",
                    execution_status=str(exec_res.status).upper(),
                    error_category="RuntimeError",
                    error_summary=err_text,
                    error_details=str(exec_res.message or err_text),
                    diagnostics=diags,
                )
            )
            if stop_on_error:
                halted = True
                for rem in test_cases[idx + 1 :]:
                    results.append(
                        TestCaseResult(
                            test_id=rem.id,
                            test_name=rem.name,
                            status=TestStatus.SKIPPED,
                            inputs=dict(rem.inputs),
                            expected_outputs=dict(rem.expected_outputs),
                            compilation_status="SKIPPED",
                            execution_status="SKIPPED",
                            error_summary="Skipped after stop-on-error halt.",
                        )
                    )
                break
            continue

        # Compare expected outputs by data type
        actual_outputs = dict(exec_res.outputs or {})
        mismatches: List[Dict[str, Any]] = []
        for var_name, exp_val in tc.expected_outputs.items():
            if var_name not in actual_outputs:
                mismatches.append(
                    {
                        "variable": var_name,
                        "expected": exp_val,
                        "expected_type": type(exp_val).__name__,
                        "actual": "<MISSING>",
                        "actual_type": "None",
                        "reason": f"Expected output variable '{var_name}' was not produced.",
                    }
                )
                continue

            act_val = actual_outputs[var_name]
            matched, reason = compare_expected_value(exp_val, act_val)
            if not matched:
                mismatches.append(
                    {
                        "variable": var_name,
                        "expected": exp_val,
                        "expected_type": type(exp_val).__name__,
                        "actual": act_val,
                        "actual_type": type(act_val).__name__,
                        "reason": reason,
                    }
                )

        if mismatches:
            first_reason = mismatches[0]["reason"]
            all_reasons = "\n".join(f"- {m['variable']}: {m['reason']}" for m in mismatches)
            results.append(
                TestCaseResult(
                    test_id=tc.id,
                    test_name=tc.name,
                    status=TestStatus.FAIL,
                    inputs=dict(validated_inputs),
                    expected_outputs=dict(tc.expected_outputs),
                    actual_outputs=actual_outputs,
                    execution_time_ms=elapsed_ms,
                    compilation_status="PASSED",
                    execution_status=str(exec_res.status).upper(),
                    error_category="AssertionMismatch",
                    error_summary=first_reason,
                    error_details=all_reasons,
                    mismatches=mismatches,
                )
            )
        else:
            results.append(
                TestCaseResult(
                    test_id=tc.id,
                    test_name=tc.name,
                    status=TestStatus.PASS,
                    inputs=dict(validated_inputs),
                    expected_outputs=dict(tc.expected_outputs),
                    actual_outputs=actual_outputs,
                    execution_time_ms=elapsed_ms,
                    compilation_status="PASSED",
                    execution_status=str(exec_res.status).upper(),
                )
            )

    return _build_batch_summary(
        source_filename=source_filename,
        current_fp=current_fp,
        results=results,
        halted_early=halted,
    )

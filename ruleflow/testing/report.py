"""UTF-8 test suite report generator for RuleFlow Testing Lab."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from .models import BatchTestSuiteResult


def build_test_report(
    suite_result: BatchTestSuiteResult,
    *,
    timestamp: Optional[datetime] = None,
) -> str:
    """Format a complete UTF-8 batch test report from real BatchTestSuiteResult data."""
    now_str = (timestamp or datetime.now()).strftime("%Y-%m-%d %H:%M:%S")
    lines = [
        "================================================================",
        "RuleFlow Compiler Studio - Batch Test Report",
        "================================================================",
        f"Source Filename : {suite_result.source_filename}",
        f"Generated At    : {now_str}",
        f"Total Tests     : {suite_result.total}",
        f"Passed          : {suite_result.passed}",
        f"Failed          : {suite_result.failed}",
        f"Errors          : {suite_result.errors}",
        f"Skipped         : {suite_result.skipped}",
        f"Pass Rate       : {suite_result.pass_percentage:.1f}%",
        "",
        "Individual Test Case Results:",
        "-" * 64,
    ]

    if not suite_result.results:
        lines.append("(No test cases executed)")
    else:
        for idx, res in enumerate(suite_result.results, start=1):
            lines.extend(
                [
                    f"[{idx}] {res.test_name} — Status: {res.status.value}",
                    f"    Compilation     : {res.compilation_status}",
                    f"    Execution       : {res.execution_status}",
                    f"    Execution Time  : {res.execution_time_ms:.4f} ms",
                    f"    Inputs          : {repr(res.inputs)}",
                    f"    Expected Outputs: {repr(res.expected_outputs)}",
                    f"    Actual Outputs  : {repr(res.actual_outputs)}",
                ]
            )
            if res.error_summary:
                lines.append(f"    Failure/Error   : {res.error_summary}")
            if res.error_details and res.error_details != res.error_summary:
                lines.append(f"    Details         : {res.error_details}")
            lines.append("")

    return "\n".join(lines).rstrip() + "\n"

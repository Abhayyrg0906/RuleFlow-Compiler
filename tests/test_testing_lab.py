"""Unit and Streamlit UI tests for Phase 7 RuleFlow Testing Lab and Batch Engine."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from ruleflow.testing import (
    TestCase,
    TestStatus,
    build_test_report,
    compare_expected_value,
    compute_source_fingerprint,
    parse_key_value_assignments,
    run_test_suite,
    validate_inputs_against_types,
)

APP_FILE = str(Path(__file__).parent.parent / "app.py")


def test_passing_failing_disabled_and_empty_suite():
    """Verify PASS, FAIL (assertion mismatch), SKIPPED (disabled), and empty suite stats."""
    source = """
    RULE GradeRule:
        IF marks >= 90 THEN
            grade = "A"
        ELSE IF marks >= 75 THEN
            grade = "B"
        ELSE
            grade = "C"
        END
        scaled = marks / 2
    END
    """
    in_types = {"marks": "INTEGER"}
    fp = compute_source_fingerprint(source, in_types)

    # Empty test suite
    empty_res = run_test_suite(
        source_code=source,
        source_filename="grade.rf",
        test_cases=[],
        input_types=in_types,
    )
    assert empty_res.total == 0
    assert empty_res.pass_percentage == 0.0
    assert empty_res.results == []

    cases = [
        TestCase(
            id="t1",
            name="Top Grade",
            inputs={"marks": 92},
            expected_outputs={"grade": "A", "scaled": 46.0},
            enabled=True,
            source_fingerprint=fp,
        ),
        TestCase(
            id="t2",
            name="Wrong Expectation",
            inputs={"marks": 80},
            expected_outputs={"grade": "A"},  # actual is "B"
            enabled=True,
            source_fingerprint=fp,
        ),
        TestCase(
            id="t3",
            name="Disabled Case",
            inputs={"marks": 50},
            expected_outputs={"grade": "C"},
            enabled=False,
            source_fingerprint=fp,
        ),
    ]
    suite = run_test_suite(
        source_code=source,
        source_filename="grade.rf",
        test_cases=cases,
        input_types=in_types,
    )
    assert suite.total == 3
    assert suite.passed == 1
    assert suite.failed == 1
    assert suite.errors == 0
    assert suite.skipped == 1
    assert suite.pass_percentage == 50.0  # 1 passed / (1 passed + 1 failed)

    assert suite.results[0].status == TestStatus.PASS
    assert suite.results[1].status == TestStatus.FAIL
    assert suite.results[1].error_category == "AssertionMismatch"
    assert suite.results[1].compilation_status == "PASSED"
    assert suite.results[1].execution_status == "SUCCESS"
    assert suite.results[2].status == TestStatus.SKIPPED

    report = build_test_report(suite)
    assert "RuleFlow Compiler Studio - Batch Test Report" in report
    assert "Top Grade — Status: PASS" in report
    assert "Wrong Expectation — Status: FAIL" in report


def test_input_validation_compilation_error_and_runtime_error_separation():
    """Verify strict distinction between ValidationError, CompilationError, and RuntimeError."""
    source = """
    RULE DivCheck:
        out = 100 / divisor
    END
    """
    in_types = {"divisor": "INTEGER"}
    fp = compute_source_fingerprint(source, in_types)

    cases = [
        TestCase(
            id="bad_in",
            name="Invalid String For Integer",
            inputs={"divisor": "not_an_int"},
            expected_outputs={"out": 10.0},
            source_fingerprint=fp,
        ),
        TestCase(
            id="missing_in",
            name="Missing Required Input",
            inputs={},
            expected_outputs={"out": 10.0},
            source_fingerprint=fp,
        ),
        TestCase(
            id="rt_zero",
            name="Runtime Zero Division",
            inputs={"divisor": 0},
            expected_outputs={"out": 0.0},
            source_fingerprint=fp,
        ),
    ]
    suite = run_test_suite(
        source_code=source,
        source_filename="div_check.rf",
        test_cases=cases,
        input_types=in_types,
    )
    assert suite.errors == 3
    assert suite.results[0].error_category == "ValidationError"
    assert suite.results[1].error_category == "ValidationError"
    assert suite.results[2].error_category == "RuntimeError"
    assert "Division by zero" in suite.results[2].error_summary

    # Compilation error -> CompilationError with diagnostics
    bad_src = "RULE Broken:\n    y = missing_var + 1\nEND\n"
    bad_fp = compute_source_fingerprint(bad_src, {})
    comp_suite = run_test_suite(
        source_code=bad_src,
        source_filename="broken.rf",
        test_cases=[
            TestCase(id="c1", name="Compile Fail", inputs={}, expected_outputs={"y": 2}, source_fingerprint=bad_fp)
        ],
    )
    assert comp_suite.errors == 1
    assert comp_suite.results[0].error_category == "CompilationError"
    assert comp_suite.results[0].compilation_status == "FAILED (Semantic)"
    assert len(comp_suite.results[0].diagnostics) >= 1


def test_typed_value_comparison_decimal_tolerance_bool_and_string():
    """Verify type-aware comparison policy: strict bool/str separation and DECIMAL 1e-6 tolerance."""
    # Decimal tolerance
    ok_close, _ = compare_expected_value(0.3000001, 0.3000000)
    assert ok_close is True
    ok_far, reason_far = compare_expected_value(0.3, 0.31)
    assert ok_far is False
    assert "Decimal mismatch" in reason_far

    # Strict bool vs int (must NEVER treat True == 1 or False == 0)
    ok_bi, reason_bi = compare_expected_value(True, 1)
    assert ok_bi is False
    assert "Type mismatch" in reason_bi
    assert compare_expected_value(True, True)[0] is True
    assert compare_expected_value(False, True)[0] is False

    # Strict string vs int
    ok_si, reason_si = compare_expected_value("42", 42)
    assert ok_si is False
    assert "Type mismatch" in reason_si
    assert compare_expected_value("VIP", "VIP")[0] is True


def test_parse_key_value_assignments_and_input_validation_strictness():
    """Verify strict parsing rejects non-integer, boolean-as-integer, and unknown input fields."""
    hints = {"age": "INTEGER", "gpa": "DECIMAL", "active": "BOOLEAN", "name": "STRING"}
    parsed, errs = parse_key_value_assignments(
        'age = 21\ngpa = 3.75\nactive = true\nname = "Ada"',
        type_hints=hints,
        strict_types=True,
    )
    assert errs == []
    assert parsed == {"age": 21, "gpa": 3.75, "active": True, "name": "Ada"}

    _, bad_errs = parse_key_value_assignments(
        "age = true\ngpa = nope\nactive = yes\nunknown_key = 5",
        type_hints=hints,
        strict_types=True,
    )
    assert len(bad_errs) == 4

    # Direct validator rejects bool for INTEGER / DECIMAL
    _, direct_errs = validate_inputs_against_types(
        {"age": True, "gpa": False, "active": 1, "name": 99},
        hints,
    )
    assert len(direct_errs) == 4


def test_source_fingerprint_invalidation_prevents_silent_stale_runs():
    """Changing RuleFlow source or input types prevents running incompatible saved test cases."""
    src_v1 = "RULE R:\n    out = x + 1\nEND\n"
    src_v2 = "RULE R:\n    out = x + 10\nEND\n"
    in_v1 = {"x": "INTEGER"}
    in_v2 = {"x": "DECIMAL"}

    fp_v1 = compute_source_fingerprint(src_v1, in_v1)
    assert fp_v1 != compute_source_fingerprint(src_v2, in_v1)
    assert fp_v1 != compute_source_fingerprint(src_v1, in_v2)

    tc_v1 = TestCase(id="old1", name="Old Case", inputs={"x": 5}, expected_outputs={"out": 6}, source_fingerprint=fp_v1)
    res_stale = run_test_suite(
        source_code=src_v2,
        source_filename="r.rf",
        test_cases=[tc_v1],
        input_types=in_v1,
    )
    assert res_stale.errors == 1
    assert res_stale.results[0].status == TestStatus.ERROR
    assert res_stale.results[0].error_category == "StaleSourceMismatch"


def test_stop_on_error_halts_remaining_cases():
    """Verify stop_on_error marks subsequent test cases SKIPPED immediately on failure/error."""
    src = "RULE Div:\n    res = 10 / x\nEND\n"
    fp = compute_source_fingerprint(src, {"x": "INTEGER"})
    cases = [
        TestCase(id="1", name="ErrZero", inputs={"x": 0}, expected_outputs={"res": 1.0}, source_fingerprint=fp),
        TestCase(id="2", name="NeverRuns", inputs={"x": 2}, expected_outputs={"res": 5.0}, source_fingerprint=fp),
    ]
    res = run_test_suite(
        source_code=src,
        test_cases=cases,
        input_types={"x": "INTEGER"},
        stop_on_error=True,
    )
    assert res.halted_early is True
    assert res.errors == 1
    assert res.skipped == 1
    assert res.results[1].status == TestStatus.SKIPPED


def test_ui_testing_lab_crud_batch_run_stale_prevention_and_themes(monkeypatch, tmp_path):
    """Verify Testing Lab UI workflows (add, duplicate, batch run, detail inspector, stale block, delete confirm, themes)."""
    monkeypatch.setenv("RULEFLOW_THEME_FILE", str(tmp_path / "theme.json"))
    at = AppTest.from_file(APP_FILE, default_timeout=10)
    at.run()
    assert len(at.exception) == 0

    # Select grade_evaluation.rf -> default input_types {"marks": "INTEGER"}
    at.sidebar.selectbox[0].select("grade_evaluation.rf").run()
    assert len(at.exception) == 0

    # Add Pass test case via Testing Lab form
    def _set_by_key(widgets, key, val):
        for w in widgets:
            if getattr(w, "key", None) == key:
                w.set_value(val)
                return w
        raise AssertionError(f"Widget key {key!r} not found")

    def _btn_by_key(key):
        for b in at.button:
            if getattr(b, "key", None) == key:
                return b
        raise AssertionError(f"Button key {key!r} not found")

    _set_by_key(at.text_input, "rf_tc_name", "Grade B Pass")
    _set_by_key(at.text_area, "rf_tc_inputs", "marks = 82")
    _set_by_key(at.text_area, "rf_tc_expected", 'grade = "B"')
    _btn_by_key("rf_tc_save_btn").click().run()
    assert len(at.exception) == 0
    assert len(at.session_state["rf_test_cases"]) == 1

    # Run All Enabled Tests
    _btn_by_key("rf_run_all_tests_btn").click().run()
    assert len(at.exception) == 0
    suite_res = at.session_state["rf_test_suite_result"]
    assert suite_res is not None
    assert suite_res.passed == 1
    assert suite_res.pass_percentage == 100.0
    assert any(getattr(w, "key", None) == "rf_tc_dl_report_btn" for w in at.get("download_button"))

    # Edit source editor -> stale test results clear AND incompatible warning triggers
    src_area = next(t for t in at.main.text_area if getattr(t, "key", None) == "rf_source_code")
    src_area.set_value("RULE Modified:\n    grade = \"X\"\nEND").run()
    assert len(at.exception) == 0
    assert at.session_state["rf_test_suite_result"] is None
    assert any("earlier program source" in w.value for w in at.warning)

    # Re-sync and delete with confirmation cleanly
    _btn_by_key("rf_test_resync_btn").click().run()
    assert len(at.exception) == 0
    sel_box = next(s for s in at.selectbox if getattr(s, "key", None) == "rf_tc_manage_mode")
    edit_opt = [o for o in sel_box.options if o.startswith("Edit:")][0]
    sel_box.set_value(edit_opt).run()
    _btn_by_key("rf_tc_dup_btn").click().run()
    assert len(at.session_state["rf_test_cases"]) == 2

    _btn_by_key("rf_tc_del_btn").click().run()
    _btn_by_key("rf_tc_confirm_del_btn").click().run()
    assert len(at.session_state["rf_test_cases"]) == 1

    # Light theme check
    at.segmented_control[0].set_value("☀️ Light").run()
    assert len(at.exception) == 0
    assert at.session_state["rf_theme"] == "light"

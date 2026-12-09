"""Comprehensive unit and behavioral-equivalence tests for RuleFlow -> Python code generation."""

import ast
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytest
from streamlit.testing.v1 import AppTest

from ruleflow.ast.nodes import (
    ASTNode,
    BinaryOpNode,
    ElseIfNode,
    LiteralNode,
    ParameterNode,
    ProgramNode,
    UnaryOpNode,
)
from ruleflow.codegen import CodeGenerator
from ruleflow.diagnostics import DiagnosticCategory, DiagnosticCode, DiagnosticSeverity
from ruleflow.execution import Executor
from ruleflow.ir import IRGenerator
from ruleflow.lexer import Lexer, LexerError
from ruleflow.optimizer import Optimizer
from ruleflow.parser import Parser, ParserError
from ruleflow.python_codegen import PythonCodeGenerationError, PythonCodeGenerator
from ruleflow.semantic import SemanticAnalyzer, SemanticError

EXAMPLES_DIR = Path(__file__).parent.parent / "examples"
APP_FILE = str(Path(__file__).parent.parent / "app.py")


class _CustomUnsupportedASTNode(ASTNode):
    """Synthetic unsupported AST node for testing strict error reporting."""

    def __init__(self, line: int = 12, column: int = 7):
        super().__init__(line=line, column=column)


def _compile_ruleflow_vm(
    source: str,
    input_types: Optional[Dict[str, str]] = None,
    runtime_inputs: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Compile and run source through the genuine RuleFlow pipeline + VM."""
    tokens = Lexer(source).tokenize()
    parsed_ast = Parser(tokens, source_code=source, recovery=False).parse()
    analyzer = SemanticAnalyzer(parsed_ast, input_types=input_types, source_code=source, recovery=False)
    analyzer.analyze()

    ir_gen = IRGenerator(parsed_ast)
    raw_ir = ir_gen.generate()
    optimized_ir = Optimizer(raw_ir).optimize()
    target_code = CodeGenerator(optimized_ir).generate()
    exec_result = Executor(target_code, symbol_table=analyzer.symbol_table).execute(runtime_inputs or {})
    assert exec_result.status in ("success", "ready"), f"VM failed: {exec_result.error}"
    return {
        "ast": parsed_ast,
        "symbol_tables": analyzer.symbol_tables,
        "outputs": exec_result.outputs,
    }


def _run_generated_python(
    tmp_path: Path,
    py_code: str,
    stdin_lines: Optional[List[str]] = None,
    name: str = "generated_rule.py",
) -> Dict[str, str]:
    """Validate Python syntax via ast.parse() and execute generated script in subprocess (no eval/exec)."""
    ast.parse(py_code)
    py_file = tmp_path / name
    py_file.write_text(py_code, encoding="utf-8")

    stdin_payload = ("\n".join(stdin_lines) + "\n") if stdin_lines else ""
    proc = subprocess.run(
        [sys.executable, str(py_file)],
        input=stdin_payload,
        text=True,
        capture_output=True,
        timeout=10,
        check=True,
    )

    parsed_outputs: Dict[str, str] = {}
    for line in proc.stdout.splitlines():
        if " = " in line:
            # Lines printed as `print('var =', var)` -> "<var> = <value>"
            k, v = line.split(" = ", 1)
            parsed_outputs[k.strip()] = v.strip()
    return parsed_outputs


def test_integer_and_decimal_declarations(tmp_path):
    """1. Integer and decimal declarations map cleanly without type annotations."""
    source = """
    RULE Numbers:
        count = 42
        ratio = 3.14
        neg_int = -7
    END
    """
    vm = _compile_ruleflow_vm(source)
    py_code = PythonCodeGenerator.from_source(source)

    assert py_code.endswith("\n")
    assert "count = 42" in py_code
    assert "ratio = 3.14" in py_code
    assert "neg_int = -7" in py_code
    assert ": int" not in py_code and ": float" not in py_code

    py_out = _run_generated_python(tmp_path, py_code)
    assert py_out["count"] == str(vm["outputs"]["count"])
    assert float(py_out["ratio"]) == pytest.approx(vm["outputs"]["ratio"])
    assert py_out["neg_int"] == str(vm["outputs"]["neg_int"])


def test_string_and_boolean_declarations(tmp_path):
    """2. String and Boolean declarations and direct BOOLEAN AST literals."""
    source = """
    RULE Flags:
        title = "RuleFlow\\nStudio"
        is_ready = 10 == 10
        is_empty = 5 > 9
    END
    """
    vm = _compile_ruleflow_vm(source)
    py_code = PythonCodeGenerator.from_source(source)
    py_out = _run_generated_python(tmp_path, py_code)

    assert py_out["is_ready"] == "True"
    assert py_out["is_empty"] == "False"
    assert vm["outputs"]["is_ready"] is True
    assert vm["outputs"]["is_empty"] is False

    # Direct AST BOOLEAN literal check
    prog = ProgramNode(statements=[])
    gen = PythonCodeGenerator(prog)
    assert gen._visit_literal(LiteralNode(True, "BOOLEAN")) == "True"
    assert gen._visit_literal(LiteralNode(False, "BOOLEAN")) == "False"


def test_variable_assignments_and_reassignment(tmp_path):
    """3. Sequential variable assignments and updates preserve order and final values."""
    source = """
    RULE Updates:
        total = 10
        total = total + 5
        total = total * 2
        label = "Done"
    END
    """
    vm = _compile_ruleflow_vm(source)
    py_code = PythonCodeGenerator.from_source(source)
    py_out = _run_generated_python(tmp_path, py_code)

    assert int(py_out["total"]) == vm["outputs"]["total"] == 30
    assert py_out["label"] == vm["outputs"]["label"] == "Done"


def test_arithmetic_expressions(tmp_path):
    """4. Arithmetic operations (+, -, *, /, %) match RuleFlow VM division/modulo semantics."""
    source = """
    RULE MathOps:
        a = 17
        b = 5
        sum_val = a + b
        diff_val = a - b
        prod_val = a * b
        div_val = a / b
        mod_val = a % b
        exact_div = 10 / 2
    END
    """
    vm = _compile_ruleflow_vm(source)
    py_code = PythonCodeGenerator.from_source(source)
    py_out = _run_generated_python(tmp_path, py_code)

    assert int(py_out["sum_val"]) == vm["outputs"]["sum_val"] == 22
    assert int(py_out["diff_val"]) == vm["outputs"]["diff_val"] == 12
    assert int(py_out["prod_val"]) == vm["outputs"]["prod_val"] == 85
    assert float(py_out["div_val"]) == pytest.approx(vm["outputs"]["div_val"])
    assert int(py_out["mod_val"]) == vm["outputs"]["mod_val"] == 2
    assert float(py_out["exact_div"]) == vm["outputs"]["exact_div"] == 5.0


def test_relational_and_boolean_expressions(tmp_path):
    """5. Relational (<, <=, >, >=, ==, !=) and Boolean (AND, OR, NOT) logic."""
    source = """
    RULE Logic:
        x = 15
        y = 20
        c1 = x < y
        c2 = x <= 15
        c3 = y > x
        c4 = y >= 21
        c5 = x != y
        c6 = "abc" == "abc"
        res = (c1 AND c2) AND (NOT c4 OR c5)
    END
    """
    vm = _compile_ruleflow_vm(source)
    py_code = PythonCodeGenerator.from_source(source)
    assert " and " in py_code
    assert " or " in py_code
    assert "not " in py_code

    py_out = _run_generated_python(tmp_path, py_code)
    for key in ("c1", "c2", "c3", "c4", "c5", "c6", "res"):
        assert py_out[key] == str(vm["outputs"][key])


def test_if_elif_else_statements(tmp_path):
    """6. IF / ELSE IF / ELSE blocks generate clean 4-space indented if/elif/else."""
    source = """
    RULE Classify:
        IF val >= 90 THEN
            tier = "Gold"
        ELSE IF val >= 50 THEN
            tier = "Silver"
        ELSE
            tier = "Bronze"
        END
    END
    """
    for test_val, expected_tier in [(95, "Gold"), (65, "Silver"), (20, "Bronze")]:
        vm = _compile_ruleflow_vm(source, input_types={"val": "INTEGER"}, runtime_inputs={"val": test_val})
        py_code = PythonCodeGenerator.from_source(source, input_types={"val": "INTEGER"})
        assert "    tier =" in py_code
        assert "elif " in py_code
        assert "else:" in py_code

        py_out = _run_generated_python(tmp_path, py_code, stdin_lines=[str(test_val)])
        assert py_out["tier"] == vm["outputs"]["tier"] == expected_tier


def test_while_loop(tmp_path):
    """7. WHILE loop generates valid Python while loop producing identical trace result."""
    source = """
    RULE SumLoop:
        i = 1
        acc = 0
        WHILE i <= 6 DO
            acc = acc + i
            i = i + 1
        END
    END
    """
    vm = _compile_ruleflow_vm(source)
    py_code = PythonCodeGenerator.from_source(source)
    assert "while i <= 6:" in py_code

    py_out = _run_generated_python(tmp_path, py_code)
    assert int(py_out["acc"]) == vm["outputs"]["acc"] == 21
    assert int(py_out["i"]) == vm["outputs"]["i"] == 7


def test_function_declarations_and_return(tmp_path):
    """8 & 10. User-defined functions, parameters, local scope, and RETURN statements."""
    source = """
    FUNCTION ComputeNet(gross: DECIMAL, tax_pct: DECIMAL) RETURNS DECIMAL:
        deduction = gross * tax_pct / 100
        RETURN gross - deduction
    END

    RULE Payroll:
        deduction = 999
        net_pay = ComputeNet(2000.0, 15.0)
    END
    """
    vm = _compile_ruleflow_vm(source)
    py_code = PythonCodeGenerator.from_source(source)
    assert "def ComputeNet(gross, tax_pct):" in py_code
    assert "    return gross - deduction" in py_code

    py_out = _run_generated_python(tmp_path, py_code)
    assert float(py_out["net_pay"]) == pytest.approx(vm["outputs"]["net_pay"])
    # Local function variable `deduction` must not clobber Rule variable `deduction`
    assert int(py_out["deduction"]) == vm["outputs"]["deduction"] == 999


def test_function_calls_and_nested_calls(tmp_path):
    """9. Zero-arg, multi-arg, and nested function calls."""
    source = """
    FUNCTION ConstantSeven() RETURNS INTEGER:
        RETURN 7
    END

    FUNCTION AddOne(v: INTEGER) RETURNS INTEGER:
        RETURN v + 1
    END

    FUNCTION Multiply(a: INTEGER, b: INTEGER) RETURNS INTEGER:
        RETURN a * b
    END

    RULE Nested:
        res = Multiply(AddOne(ConstantSeven()), AddOne(2))
    END
    """
    vm = _compile_ruleflow_vm(source)
    py_code = PythonCodeGenerator.from_source(source)
    py_out = _run_generated_python(tmp_path, py_code)

    assert int(py_out["res"]) == vm["outputs"]["res"] == 24


def test_builtin_functions(tmp_path):
    """11. ABS, MIN, MAX, ROUND, LENGTH map cleanly to Python abs, min, max, round, len."""
    source = """
    RULE Builtins:
        a = ABS(-42)
        b = ABS(-3.5)
        c = MIN(10, 4)
        d = MAX(10, 25)
        e = ROUND(12.7)
        f = LENGTH("RuleFlow")
        g = LENGTH("")
    END
    """
    vm = _compile_ruleflow_vm(source)
    py_code = PythonCodeGenerator.from_source(source)

    assert "abs(-42)" in py_code
    assert "min(10, 4)" in py_code
    assert "max(10, 25)" in py_code
    assert "round(12.7)" in py_code
    assert "len('RuleFlow')" in py_code

    py_out = _run_generated_python(tmp_path, py_code)
    assert int(py_out["a"]) == vm["outputs"]["a"] == 42
    assert float(py_out["b"]) == vm["outputs"]["b"] == 3.5
    assert int(py_out["c"]) == vm["outputs"]["c"] == 4
    assert int(py_out["d"]) == vm["outputs"]["d"] == 25
    assert int(py_out["e"]) == vm["outputs"]["e"] == 13
    assert int(py_out["f"]) == vm["outputs"]["f"] == 8
    assert int(py_out["g"]) == vm["outputs"]["g"] == 0


def test_input_and_output_conversions(tmp_path):
    """12. All 4 external input types convert accurately via input() and conditional outputs avoid NameError."""
    source = """
    RULE IOConversion:
        doubled = count * 2
        scaled = rate + 0.5
        name_len = LENGTH(tag)
        IF enabled AND count > 10 THEN
            conditional_flag = "HIGH"
        END
    END
    """
    in_types = {
        "count": "INTEGER",
        "rate": "DECIMAL",
        "tag": "STRING",
        "enabled": "BOOLEAN",
    }
    py_code = PythonCodeGenerator.from_source(source, input_types=in_types)
    assert "int(input(" in py_code
    assert "float(input(" in py_code
    assert "tag = input(" in py_code
    assert "def _rf_parse_bool(" in py_code
    assert "_rf_parse_bool(input(" in py_code
    assert "if 'conditional_flag' in locals():" in py_code

    # Case A: enabled = true, count = 15 (conditional_flag defined)
    vm_a = _compile_ruleflow_vm(
        source,
        input_types=in_types,
        runtime_inputs={"count": 15, "rate": 2.5, "tag": "Alpha", "enabled": True},
    )
    py_out_a = _run_generated_python(tmp_path, py_code, stdin_lines=["15", "2.5", "Alpha", "true"])
    assert int(py_out_a["doubled"]) == vm_a["outputs"]["doubled"] == 30
    assert float(py_out_a["scaled"]) == pytest.approx(vm_a["outputs"]["scaled"])
    assert int(py_out_a["name_len"]) == vm_a["outputs"]["name_len"] == 5
    assert py_out_a["conditional_flag"] == vm_a["outputs"]["conditional_flag"] == "HIGH"

    # Case B: enabled = false, count = 5 (conditional_flag NOT assigned -> no NameError)
    vm_b = _compile_ruleflow_vm(
        source,
        input_types=in_types,
        runtime_inputs={"count": 5, "rate": 1.0, "tag": "Hi", "enabled": False},
    )
    py_out_b = _run_generated_python(tmp_path, py_code, stdin_lines=["5", "1.0", "Hi", "false"])
    assert int(py_out_b["doubled"]) == vm_b["outputs"]["doubled"] == 10
    assert "conditional_flag" not in py_out_b
    assert "conditional_flag" not in vm_b["outputs"]


def test_nested_expressions_and_operator_precedence(tmp_path):
    """13. Parentheses and operator precedence are strictly preserved across arithmetic & logic."""
    source = """
    RULE Precedence:
        r1 = (2 + 3) * 4
        r2 = 10 - (5 - 2)
        r3 = 20 / (2 * 5)
        r4 = -(3 + 4)
        r5 = -(-5)
        r6 = (1 == 1) == (10 < 5)
        r7 = NOT ((1 == 1) OR (2 == 3))
    END
    """
    vm = _compile_ruleflow_vm(source)
    py_code = PythonCodeGenerator.from_source(source)
    py_out = _run_generated_python(tmp_path, py_code)

    assert int(py_out["r1"]) == vm["outputs"]["r1"] == 20
    assert int(py_out["r2"]) == vm["outputs"]["r2"] == 7
    assert float(py_out["r3"]) == vm["outputs"]["r3"] == 2.0
    assert int(py_out["r4"]) == vm["outputs"]["r4"] == -7
    assert int(py_out["r5"]) == vm["outputs"]["r5"] == 5
    assert py_out["r6"] == str(vm["outputs"]["r6"]) == "False"
    assert py_out["r7"] == str(vm["outputs"]["r7"]) == "False"


def test_unsupported_ast_nodes_and_location_errors():
    """14 & 16. Unsupported AST constructs raise structured PythonCodeGenerationError with line/col."""
    # Unsupported statement node inside a rule
    bad_stmt = _CustomUnsupportedASTNode(line=8, column=14)
    prog_bad = ProgramNode(statements=[bad_stmt], line=1, column=1)
    with pytest.raises(PythonCodeGenerationError) as exc_info:
        PythonCodeGenerator(prog_bad).generate()

    err = exc_info.value
    assert err.line == 8
    assert err.column == 14
    assert err.node_type == "_CustomUnsupportedASTNode"
    assert "[Line 8, Col 14]" in str(err)
    assert err.diagnostic.code == DiagnosticCode.GEN_INTERNAL_ERROR
    assert err.diagnostic.category == DiagnosticCategory.CODE_GENERATION
    assert err.diagnostic.severity == DiagnosticSeverity.ERROR

    # Standalone ElseIfNode / ParameterNode outside enclosing construct
    with pytest.raises(PythonCodeGenerationError) as elif_exc:
        PythonCodeGenerator(
            ProgramNode(statements=[ElseIfNode(condition=LiteralNode(1, "INTEGER"), body=[], line=4, column=2)])
        ).generate()
    # ElseIfNode is invalid top-level node
    assert elif_exc.value.line == 4
    assert elif_exc.value.column == 2

    # Standalone ParameterNode passed directly to _visit_statement
    with pytest.raises(PythonCodeGenerationError) as param_exc:
        PythonCodeGenerator(ProgramNode([]))._visit_statement(ParameterNode("x", "INTEGER", line=9, column=3))
    assert param_exc.value.line == 9
    assert param_exc.value.column == 3

    # Unsupported binary operator & unary operator & literal type
    with pytest.raises(PythonCodeGenerationError) as bin_exc:
        PythonCodeGenerator(ProgramNode([]))._visit_expression(
            BinaryOpNode(LiteralNode(1, "INTEGER"), "**", LiteralNode(2, "INTEGER"), line=6, column=11)
        )
    assert bin_exc.value.line == 6 and bin_exc.value.column == 11

    with pytest.raises(PythonCodeGenerationError) as unary_exc:
        PythonCodeGenerator(ProgramNode([]))._visit_expression(
            UnaryOpNode("~", LiteralNode(1, "INTEGER"), line=7, column=5)
        )
    assert unary_exc.value.line == 7 and unary_exc.value.column == 5

    with pytest.raises(PythonCodeGenerationError) as lit_exc:
        PythonCodeGenerator(ProgramNode([]))._visit_expression(
            LiteralNode("foo", "DATE", line=3, column=9)
        )
    assert lit_exc.value.line == 3 and lit_exc.value.column == 9

    # Non-ProgramNode root and None AST
    with pytest.raises(PythonCodeGenerationError):
        PythonCodeGenerator(None).generate()
    with pytest.raises(PythonCodeGenerationError):
        PythonCodeGenerator(bad_stmt).generate()  # type: ignore[arg-type]


def test_empty_and_invalid_programs():
    """15. Empty programs produce valid comment-only Python; invalid programs fail before Python codegen."""
    empty_py = PythonCodeGenerator.from_source("")
    ast.parse(empty_py)
    assert empty_py.endswith("\n")
    assert "Empty RuleFlow program" in empty_py

    # Lexical failure blocks Python generation
    with pytest.raises(LexerError):
        PythonCodeGenerator.from_source('RULE R:\n  x = "unterminated\nEND')

    # Syntax failure blocks Python generation
    with pytest.raises(ParserError):
        PythonCodeGenerator.from_source("RULE R:\n  x = 1 +\nEND")

    # Semantic failure blocks Python generation
    with pytest.raises(SemanticError):
        PythonCodeGenerator.from_source("RULE R:\n  x = undefined_var + 1\nEND")


@pytest.mark.parametrize(
    "filename,input_types,runtime_inputs,stdin_lines",
    [
        ("arithmetic_folding.rf", None, None, None),
        ("boolean_logic.rf", None, None, None),
        (
            "builtin_functions.rf",
            {"score": "INTEGER", "tax_rate": "DECIMAL", "student_name": "STRING"},
            {"score": 85, "tax_rate": 18.75, "student_name": "RuleFlow"},
            ["85", "18.75", "RuleFlow"],
        ),
        (
            "discount_calculation.rf",
            {"cart_total": "DECIMAL", "customer_tier": "STRING"},
            {"cart_total": 150.0, "customer_tier": "VIP"},
            ["150.0", "VIP"],
        ),
        (
            "grade_evaluation.rf",
            {"marks": "INTEGER"},
            {"marks": 82},
            ["82"],
        ),
        (
            "hello_rule.rf",
            {"user_age": "INTEGER"},
            {"user_age": 20},
            ["20"],
        ),
        ("nested_function_calls.rf", None, None, None),
        (
            "student_eligibility.rf",
            {"gpa": "DECIMAL", "attendance": "INTEGER"},
            {"gpa": 3.8, "attendance": 85},
            ["3.8", "85"],
        ),
        ("user_defined_functions.rf", None, None, None),
        ("while_loop.rf", None, None, None),
    ],
)
def test_all_valid_examples_convert_and_match_vm(
    tmp_path,
    filename: str,
    input_types: Optional[Dict[str, str]],
    runtime_inputs: Optional[Dict[str, Any]],
    stdin_lines: Optional[List[str]],
):
    """Section 7: Verify every valid example in examples/ compiles to valid Python and matches VM outputs."""
    rf_path = EXAMPLES_DIR / filename
    assert rf_path.exists(), f"Missing example file: {rf_path}"
    source = rf_path.read_text(encoding="utf-8")

    vm = _compile_ruleflow_vm(source, input_types=input_types, runtime_inputs=runtime_inputs)
    py_code = PythonCodeGenerator.from_source(source, input_types=input_types)

    assert py_code.endswith("\n")
    ast.parse(py_code)

    py_out = _run_generated_python(tmp_path, py_code, stdin_lines=stdin_lines, name=f"{rf_path.stem}.py")
    # Every computed non-input variable output must match between RuleFlow VM and generated Python
    external_names = set((input_types or {}).keys())
    for var_name, vm_val in vm["outputs"].items():
        if var_name in external_names:
            continue
        assert var_name in py_out, f"Missing output variable '{var_name}' in Python output for {filename}"
        if isinstance(vm_val, float):
            assert float(py_out[var_name]) == pytest.approx(vm_val)
        else:
            assert py_out[var_name] == str(vm_val)


def test_ui_python_codegen_integration():
    """Verify app.py emits valid python_code only on semantically valid programs."""
    at = AppTest.from_file(APP_FILE, default_timeout=10)
    at.run()
    at.button[0].click().run()
    assert len(at.exception) == 0
    res = at.session_state["pipeline_results"]
    assert res is not None
    assert res["python_code"] is not None
    ast.parse(res["python_code"])

    # Switch to semantic error example -> python_code must remain None
    at.sidebar.selectbox[0].select("undefined_variable_error.rf").run()
    at.button[0].click().run()
    assert len(at.exception) == 0
    err_res = at.session_state["pipeline_results"]
    assert err_res["failed_stage"] == 2
    assert err_res["python_code"] is None


@pytest.mark.parametrize(
    "filename,input_types,runtime_inputs,stdin_lines",
    [
        ("grade_evaluation.rf", {"marks": "INTEGER"}, {"marks": 95}, ["95"]),
        ("grade_evaluation.rf", {"marks": "INTEGER"}, {"marks": 65}, ["65"]),
        ("grade_evaluation.rf", {"marks": "INTEGER"}, {"marks": 40}, ["40"]),
        (
            "discount_calculation.rf",
            {"cart_total": "DECIMAL", "customer_tier": "STRING"},
            {"cart_total": 50.0, "customer_tier": "BASIC"},
            ["50.0", "BASIC"],
        ),
        ("hello_rule.rf", {"user_age": "INTEGER"}, {"user_age": 12}, ["12"]),
        (
            "student_eligibility.rf",
            {"gpa": "DECIMAL", "attendance": "INTEGER"},
            {"gpa": 2.8, "attendance": 60},
            ["2.8", "60"],
        ),
    ],
)
def test_differential_example_branches_match_vm(
    tmp_path,
    filename: str,
    input_types: Dict[str, str],
    runtime_inputs: Dict[str, Any],
    stdin_lines: List[str],
):
    """Differential test across alternative IF/ELSE IF/ELSE paths and omitted conditional outputs."""
    source = (EXAMPLES_DIR / filename).read_text(encoding="utf-8")
    vm = _compile_ruleflow_vm(source, input_types=input_types, runtime_inputs=runtime_inputs)
    py_code = PythonCodeGenerator.from_source(source, input_types=input_types)
    py_out = _run_generated_python(tmp_path, py_code, stdin_lines=stdin_lines, name=f"branch_{filename}.py")

    external_names = set(input_types.keys())
    computed_vm_keys = {k for k in vm["outputs"] if k not in external_names}
    assert set(py_out.keys()) == computed_vm_keys
    for key in computed_vm_keys:
        vm_val = vm["outputs"][key]
        if isinstance(vm_val, float):
            assert float(py_out[key]) == pytest.approx(vm_val)
        else:
            assert py_out[key] == str(vm_val)


def test_differential_namespace_collision_builtins_and_functions(tmp_path):
    """Regression: variables named after Python builtins or user functions must not shadow calls."""
    source = """
    FUNCTION Score(n: INTEGER) RETURNS INTEGER:
        min = n - 1
        max = n + 1
        RETURN MAX(min, max)
    END

    RULE CollisionSafe:
        min = 10
        max = 25
        len = 4
        int = 2
        Score = Score(5)
        low = MIN(min, max)
        high = MAX(min, max)
        next_score = Score(10)
        word_len = LENGTH("RuleFlow")
        prod = len * int
    END
    """
    vm = _compile_ruleflow_vm(source)
    py_code = PythonCodeGenerator.from_source(source)
    py_out = _run_generated_python(tmp_path, py_code, name="collision_safe.py")

    for k, vm_val in vm["outputs"].items():
        assert k in py_out, f"Missing output key '{k}' when testing namespace collision safety"
        assert py_out[k] == str(vm_val)


def test_differential_lowercase_logical_operators():
    """Verify lowercase 'and'/'or'/'not' AST operators normalize cleanly without raising errors."""
    prog = ProgramNode(
        statements=[
            BinaryOpNode(
                BinaryOpNode(LiteralNode(True, "BOOLEAN"), "and", LiteralNode(False, "BOOLEAN")),
                "or",
                UnaryOpNode("not", LiteralNode(False, "BOOLEAN")),
            )
        ]
    )
    py_code = PythonCodeGenerator(prog).generate()
    ast.parse(py_code)
    assert "(True and False) or not False" in py_code or "True and False or not False" in py_code


def test_differential_runtime_zero_division_and_modulo_equivalence(tmp_path):
    """Both RuleFlow VM and generated Python fail cleanly on runtime division and modulo by zero."""
    for expr_str, expected_vm_err in [("10 / denom", "Division by zero"), ("10 % denom", "Modulo by zero")]:
        source = f"""
        RULE ZeroDiv:
            denom = 0
            out = {expr_str}
        END
        """
        tokens = Lexer(source).tokenize()
        parsed_ast = Parser(tokens, source_code=source, recovery=False).parse()
        analyzer = SemanticAnalyzer(parsed_ast, source_code=source, recovery=False)
        analyzer.analyze()

        target_code = CodeGenerator(Optimizer(IRGenerator(parsed_ast).generate()).optimize()).generate()
        vm_res = Executor(target_code, symbol_table=analyzer.symbol_table).execute({})
        assert vm_res.status == "failed"
        assert expected_vm_err in (vm_res.error or "")

        py_code = PythonCodeGenerator.from_source(source)
        ast.parse(py_code)
        py_file = tmp_path / "zero_div.py"
        py_file.write_text(py_code, encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, str(py_file)],
            text=True,
            capture_output=True,
            timeout=10,
        )
        assert proc.returncode != 0
        assert "ZeroDivisionError" in proc.stderr


def test_differential_negative_math_rounding_nested_if_and_multi_rule(tmp_path):
    """Verify negative modulo/division, half-even ROUND, nested IF-ELSE definite assignment, and multi-rule state."""
    source = """
    RULE FirstRule:
        neg_mod = -7 % 3
        neg_div = -15 / 4
        r_even_2 = ROUND(2.5)
        r_even_3 = ROUND(3.5)
        r_neg = ROUND(-2.5)

        level = 9
        IF level > 5 THEN
            IF level > 8 THEN
                bonus = 100
            ELSE
                bonus = 50
            END
        ELSE
            bonus = 0
        END
        final_bonus = bonus + 15
    END

    RULE SecondRule:
        tag = "done"
        count = 3
    END
    """
    vm = _compile_ruleflow_vm(source)
    py_code = PythonCodeGenerator.from_source(source)
    py_out = _run_generated_python(tmp_path, py_code, name="complex_diff.py")

    for k, vm_val in vm["outputs"].items():
        assert k in py_out
        if isinstance(vm_val, float):
            assert float(py_out[k]) == pytest.approx(vm_val)
        else:
            assert py_out[k] == str(vm_val)


def test_phase4_min_max_mixed_types_and_multi_args(tmp_path):
    """Phase 4.1: Mixed INTEGER/DECIMAL MIN/MAX widen to float like TACInterpreter and support 3+ args."""
    source = """
    RULE MinMaxTypes:
        min_mixed_int_wins = MIN(5, 10.0)
        max_mixed_int_wins = MAX(10, 5.0)
        min_same_int = MIN(4, 9)
        max_same_int = MAX(4, 9)
        min_same_dec = MIN(4.0, 9.0)
        max_same_dec = MAX(4.0, 9.0)
    END
    """
    vm = _compile_ruleflow_vm(source)
    py_code = PythonCodeGenerator.from_source(source)
    assert "def _rf_min(*args):" in py_code
    assert "def _rf_max(*args):" in py_code

    py_out = _run_generated_python(tmp_path, py_code, name="min_max_types.py")
    # Strict string representation check verifies BOTH value and int vs float type match!
    assert py_out["min_mixed_int_wins"] == str(vm["outputs"]["min_mixed_int_wins"]) == "5.0"
    assert py_out["max_mixed_int_wins"] == str(vm["outputs"]["max_mixed_int_wins"]) == "10.0"
    assert py_out["min_same_int"] == str(vm["outputs"]["min_same_int"]) == "4"
    assert py_out["max_same_int"] == str(vm["outputs"]["max_same_int"]) == "9"
    assert py_out["min_same_dec"] == str(vm["outputs"]["min_same_dec"]) == "4.0"
    assert py_out["max_same_dec"] == str(vm["outputs"]["max_same_dec"]) == "9.0"

    # Multi-argument MIN and MAX directly via AST
    from ruleflow.ast.nodes import AssignmentNode, FunctionCallNode, RuleDeclarationNode

    multi_ast = ProgramNode(
        statements=[
            RuleDeclarationNode(
                name="Multi",
                body=[
                    AssignmentNode(
                        "m_mixed",
                        FunctionCallNode(
                            "MIN",
                            [LiteralNode(10, "INTEGER"), LiteralNode(3, "INTEGER"), LiteralNode(7.5, "DECIMAL")],
                        ),
                    ),
                    AssignmentNode(
                        "x_int",
                        FunctionCallNode(
                            "MAX",
                            [LiteralNode(1, "INTEGER"), LiteralNode(9, "INTEGER"), LiteralNode(4, "INTEGER")],
                        ),
                    ),
                ],
            )
        ]
    )
    multi_py = PythonCodeGenerator(multi_ast).generate()
    multi_out = _run_generated_python(tmp_path, multi_py, name="min_max_multi.py")
    assert multi_out["m_mixed"] == "3.0"
    assert multi_out["x_int"] == "9"


def test_phase4_boolean_input_validation_valid_and_invalid(tmp_path):
    """Phase 4.2: BOOLEAN CLI input accepts 'true'/'false' (case-insensitive) and rejects invalid tokens like Executor."""
    source = """
    RULE BoolCheck:
        out_flag = is_enabled
    END
    """
    in_types = {"is_enabled": "BOOLEAN"}
    py_code = PythonCodeGenerator.from_source(source, input_types=in_types)
    assert "def _rf_parse_bool(" in py_code

    # Valid true/false case variants
    for raw_in, expected_py, expected_vm_val in [
        ("true", "True", True),
        ("TRUE", "True", True),
        (" True ", "True", True),
        ("false", "False", False),
        ("FALSE", "False", False),
        (" False ", "False", False),
    ]:
        vm = _compile_ruleflow_vm(source, input_types=in_types, runtime_inputs={"is_enabled": expected_vm_val})
        py_out = _run_generated_python(tmp_path, py_code, stdin_lines=[raw_in], name="bool_ok.py")
        assert py_out["out_flag"] == expected_py == str(vm["outputs"]["out_flag"])

    # Invalid boolean representations rejected by both Executor and generated Python
    py_file = tmp_path / "bool_bad.py"
    py_file.write_text(py_code, encoding="utf-8")

    for invalid_cli, invalid_vm in [("1", 1), ("0", 0), ("yes", "yes"), ("invalid", "invalid"), ("", "")]:
        tokens = Lexer(source).tokenize()
        parsed_ast = Parser(tokens, source_code=source, recovery=False).parse()
        analyzer = SemanticAnalyzer(parsed_ast, input_types=in_types, source_code=source, recovery=False)
        analyzer.analyze()
        target_code = CodeGenerator(Optimizer(IRGenerator(parsed_ast).generate()).optimize()).generate()
        vm_err = Executor(target_code, symbol_table=analyzer.symbol_table).execute({"is_enabled": invalid_vm})
        assert vm_err.status == "failed"

        proc = subprocess.run(
            [sys.executable, str(py_file)],
            input=f"{invalid_cli}\n",
            text=True,
            capture_output=True,
            timeout=10,
        )
        assert proc.returncode != 0
        assert "Invalid BOOLEAN input" in proc.stderr


def test_phase4_while_loop_nested_and_step_limit(tmp_path):
    """Phase 4.3: Nested loops share global step guard matching TACInterpreter 10,000-step limit."""
    # 1. Valid nested loop well under limit
    nested_ok_src = """
    RULE NestedLoopsOk:
        i = 0
        total = 0
        WHILE i < 10 DO
            j = 0
            WHILE j < 5 DO
                total = total + 1
                j = j + 1
            END
            i = i + 1
        END
    END
    """
    vm_ok = _compile_ruleflow_vm(nested_ok_src)
    py_ok = PythonCodeGenerator.from_source(nested_ok_src)
    assert "_rf_check_step_limit()" in py_ok
    out_ok = _run_generated_python(tmp_path, py_ok, name="nested_loop_ok.py")
    assert int(out_ok["total"]) == vm_ok["outputs"]["total"] == 50

    # 2. Infinite loop hits 10,000-step limit in both VM and generated Python
    inf_src = """
    RULE InfiniteLoop:
        x = 0
        WHILE 1 == 1 DO
            x = x + 1
        END
    END
    """
    tokens = Lexer(inf_src).tokenize()
    inf_ast = Parser(tokens, source_code=inf_src, recovery=False).parse()
    analyzer = SemanticAnalyzer(inf_ast, source_code=inf_src, recovery=False)
    analyzer.analyze()
    target_code = CodeGenerator(Optimizer(IRGenerator(inf_ast).generate()).optimize()).generate()
    vm_inf = Executor(target_code, symbol_table=analyzer.symbol_table).execute({})
    assert vm_inf.status == "failed"
    assert "Execution step limit exceeded" in (vm_inf.error or "")

    py_inf = PythonCodeGenerator.from_source(inf_src)
    py_inf_file = tmp_path / "infinite_loop.py"
    py_inf_file.write_text(py_inf, encoding="utf-8")
    proc_inf = subprocess.run(
        [sys.executable, str(py_inf_file)],
        text=True,
        capture_output=True,
        timeout=10,
    )
    assert proc_inf.returncode != 0
    assert "Execution step limit exceeded (10000 steps)" in proc_inf.stderr

    # 3. Nested loops whose combined iterations exceed 10,000 global budget terminate cleanly
    nested_limit_src = """
    RULE NestedLimitExceeded:
        outer = 0
        hits = 0
        WHILE outer < 200 DO
            inner = 0
            WHILE inner < 60 DO
                hits = hits + 1
                inner = inner + 1
            END
            outer = outer + 1
        END
    END
    """
    py_lim = PythonCodeGenerator.from_source(nested_limit_src)
    py_lim_file = tmp_path / "nested_limit.py"
    py_lim_file.write_text(py_lim, encoding="utf-8")
    proc_lim = subprocess.run(
        [sys.executable, str(py_lim_file)],
        text=True,
        capture_output=True,
        timeout=10,
    )
    assert proc_lim.returncode != 0
    assert "Execution step limit exceeded (10000 steps)" in proc_lim.stderr


def test_phase4_no_unused_helpers_and_helper_name_collision_safety(tmp_path):
    """Phase 4.4: Unused helpers are omitted, and RuleFlow vars cannot collide with helper symbols."""
    simple_src = """
    RULE Simple:
        x = 5 + 3
    END
    """
    simple_py = PythonCodeGenerator.from_source(simple_src)
    assert "_rf_min" not in simple_py
    assert "_rf_max" not in simple_py
    assert "_rf_parse_bool" not in simple_py
    assert "_rf_check_step_limit" not in simple_py

    # Variable names colliding with helper identifiers stay isolated cleanly
    collide_src = """
    RULE HelperCollision:
        _rf_min = 42
        _rf_step_count = 3
        WHILE _rf_step_count > 0 DO
            _rf_min = MIN(_rf_min, 100)
            _rf_step_count = _rf_step_count - 1
        END
    END
    """
    vm_col = _compile_ruleflow_vm(collide_src)
    py_col = PythonCodeGenerator.from_source(collide_src)
    out_col = _run_generated_python(tmp_path, py_col, name="helper_collision.py")
    assert out_col["_rf_min"] == str(vm_col["outputs"]["_rf_min"]) == "42"
    assert out_col["_rf_step_count"] == str(vm_col["outputs"]["_rf_step_count"]) == "0"


def test_phase5_standalone_execution_isolated_cwd_and_no_package_deps(tmp_path):
    """Phase 5.3: Generated .py files run standalone from outside repo root with UTF-8 and zero ruleflow/streamlit deps."""
    source = """
    FUNCTION DoubleIt(n: INTEGER) RETURNS INTEGER:
        RETURN n * 2
    END

    RULE StandaloneUTF8:
        note = "RuleFlow λ Status ✓"
        base = MIN(5, 10.0)
        res = DoubleIt(count)
    END
    """
    py_code = PythonCodeGenerator.from_source(source, input_types={"count": "INTEGER"})
    ast.parse(py_code)

    # Confirm zero dependency on internal compiler or UI frameworks
    assert "import ruleflow" not in py_code
    assert "from ruleflow" not in py_code
    assert "streamlit" not in py_code
    assert "IRGenerator" not in py_code
    assert "TACInterpreter" not in py_code

    # Consistent 4-space indentation & 2 blank lines between def and Rule section
    assert "return n * 2\n\n\n# Rule: StandaloneUTF8" in py_code

    standalone_file = tmp_path / "standalone_script.py"
    standalone_file.write_text(py_code, encoding="utf-8")

    # Run in an isolated working directory completely outside C:\Projects\RuleFlow-Compiler with UTF-8 mode
    clean_env = {"SYSTEMROOT": r"C:\Windows", "PYTHONUTF8": "1"}
    proc = subprocess.run(
        [sys.executable, "-X", "utf8", "-P", str(standalone_file)],
        input="7\n",
        cwd=str(tmp_path),
        text=True,
        encoding="utf-8",
        capture_output=True,
        timeout=10,
        env=clean_env,
        check=True,
    )
    assert "note = RuleFlow λ Status ✓" in proc.stdout
    assert "base = 5.0" in proc.stdout
    assert "res = 14" in proc.stdout


@pytest.mark.parametrize(
    "filename,expected_exc",
    [
        ("lexical_error.rf", LexerError),
        ("syntax_error_recovery.rf", ParserError),
        ("misspelled_function_error.rf", SemanticError),
        ("multiple_semantic_errors.rf", SemanticError),
        ("type_mismatch_error.rf", SemanticError),
        ("undefined_variable_error.rf", SemanticError),
    ],
)
def test_phase5_diagnostic_examples_blocked_from_python_codegen(filename: str, expected_exc):
    """Phase 5.1: All diagnostic .rf examples with compile errors are rejected prior to Python emission."""
    source = (EXAMPLES_DIR / filename).read_text(encoding="utf-8")
    with pytest.raises(expected_exc):
        PythonCodeGenerator.from_source(source)


def test_phase5_runtime_division_example_parity(tmp_path):
    """Phase 5.1 & 5.5: runtime_division_error.rf generates valid Python that raises ZeroDivisionError matching VM RUN001."""
    source = (EXAMPLES_DIR / "runtime_division_error.rf").read_text(encoding="utf-8")
    tokens = Lexer(source).tokenize()
    parsed = Parser(tokens, source_code=source, recovery=False).parse()
    analyzer = SemanticAnalyzer(parsed, source_code=source, recovery=False)
    analyzer.analyze()

    target_code = CodeGenerator(Optimizer(IRGenerator(parsed).generate()).optimize()).generate()
    vm_res = Executor(target_code, symbol_table=analyzer.symbol_table).execute({})
    assert vm_res.status == "failed"
    assert "Division by zero" in (vm_res.error or "")

    py_code = PythonCodeGenerator.from_source(source)
    ast.parse(py_code)
    py_file = tmp_path / "runtime_div.py"
    py_file.write_text(py_code, encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, "-I", str(py_file)],
        cwd=str(tmp_path),
        text=True,
        capture_output=True,
        timeout=10,
    )
    assert proc.returncode != 0
    assert "ZeroDivisionError" in proc.stderr


def test_phase5_multi_rule_shared_state_equivalence(tmp_path):
    """Phase 5.4: Multiple sequential RULE blocks share inputs/runtime state identically to TACInterpreter."""
    source = """
    RULE StageOne:
        subtotal = base_val + 10
        base_val = subtotal
    END

    RULE StageTwo:
        final_total = base_val * 2
        adjusted = final_total + 5
    END
    """
    in_types = {"base_val": "INTEGER"}
    vm = _compile_ruleflow_vm(source, input_types=in_types, runtime_inputs={"base_val": 40})
    py_code = PythonCodeGenerator.from_source(source, input_types=in_types)
    py_out = _run_generated_python(tmp_path, py_code, stdin_lines=["40"], name="multi_rule_shared.py")

    assert int(py_out["subtotal"]) == vm["outputs"]["subtotal"] == 50
    assert int(py_out["base_val"]) == vm["outputs"]["base_val"] == 50
    assert int(py_out["final_total"]) == vm["outputs"]["final_total"] == 100
    assert int(py_out["adjusted"]) == vm["outputs"]["adjusted"] == 105


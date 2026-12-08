# Testing & Verification Guide

**RuleFlow Compiler Studio** uses `pytest` and Streamlit's official `AppTest` framework to verify every compiler module, optimization pass, diagnostic feature, and UI workflow.

---

## 1. Test Suite Organization (`tests/`)

The suite currently contains **269 automated tests** organized across 10 test modules:

| Test File | Coverage Area |
|---|---|
| [tests/test_structure.py](../tests/test_structure.py) | Verifies package structure and instantiation of core compiler classes |
| [tests/test_lexer.py](../tests/test_lexer.py) | Tokenization of keywords, identifiers, integers, decimals, strings, escapes, comments, empty/whitespace inputs, long tokens, and lexical errors (`LEX*`) |
| [tests/test_parser.py](../tests/test_parser.py) | Recursive-descent grammar, operator precedence, `RULE`, `IF / ELSE IF / ELSE`, `WHILE`, `FUNCTION`, `RETURN`, empty blocks, and syntax error edge cases |
| [tests/test_semantic.py](../tests/test_semantic.py) | Type inference, `INTEGER` → `DECIMAL` widening, definite assignment, scope isolation, built-in/user function validation, static zero-division, and `UNKNOWN` recovery behavior |
| [tests/test_ir.py](../tests/test_ir.py) | Three-Address Code (TAC) emission, precedence temporaries, short-circuit jumps, unique labels across rules/loops, nested expressions, and function boundaries |
| [tests/test_optimizer.py](../tests/test_optimizer.py) | Constant propagation, constant folding (arithmetic, negatives, decimals, booleans, built-ins), dead code elimination, loop safety, and `OPT_DEAD_CODE` warnings |
| [tests/test_audit_module4.py](../tests/test_audit_module4.py) | Correctness audits: branch constant isolation, jump target validity, IR immutability, strict boolean vs. integer separation, and zero-division preservation |
| [tests/test_execution.py](../tests/test_execution.py) | End-to-end execution, `TACInterpreter`, `RuntimeEnvironment`, call frames, nested calls, early returns, input validation, step limits, and optimized vs. unoptimized equivalence |
| [tests/test_diagnostics.py](../tests/test_diagnostics.py) | `DiagnosticFormatter` carets, `DiagnosticReporter`, multi-error recovery, typo suggestions, all 5 diagnostic `.rf` examples, PyArrow DataFrame serialization, and HTML syntax highlighting |
| [tests/test_ui.py](../tests/test_ui.py) | End-to-end Streamlit UI integration via `AppTest`: initial state, compilation, loops, optimization, empty/comment inputs, diagnostics, reset, example switching, and 9-node architecture HTML safety |

---

## 2. Running Verification Commands

### Bytecode & Syntax Check
```powershell
.\venv\Scripts\python.exe -m compileall -q ruleflow app.py tests
```

### Run Complete Test Suite
```powershell
.\venv\Scripts\pytest.exe -v
```

### Run Individual Module Tests
```powershell
.\venv\Scripts\pytest.exe tests/test_lexer.py -v
.\venv\Scripts\pytest.exe tests/test_parser.py -v
.\venv\Scripts\pytest.exe tests/test_semantic.py -v
.\venv\Scripts\pytest.exe tests/test_ir.py tests/test_optimizer.py tests/test_audit_module4.py -v
.\venv\Scripts\pytest.exe tests/test_execution.py -v
.\venv\Scripts\pytest.exe tests/test_diagnostics.py -v
.\venv\Scripts\pytest.exe tests/test_ui.py -v
```

---

## 3. Verifying Example `.rf` Programs

17 demonstration programs live in `examples/`:

### Valid Compiler Demonstrations (10 Programs)
| File | Purpose |
|---|---|
| `hello_rule.rf` | Basic rule execution and `IF / ELSE` branching |
| `student_eligibility.rf` | Relational expressions and `AND` logic (`gpa`, `attendance`) |
| `discount_calculation.rf` | Decimal discount math and string comparison (`customer_tier == "VIP"`) |
| `grade_evaluation.rf` | Multi-way `IF / ELSE IF / ELSE` conditional evaluation |
| `boolean_logic.rf` | Boolean variables, comparisons, and compound `AND` / `OR` / `NOT` logic |
| `while_loop.rf` | Iterative `WHILE ... DO ... END` loop countdown and summation |
| `builtin_functions.rf` | All 5 built-in functions (`ABS`, `MIN`, `MAX`, `ROUND`, `LENGTH`) |
| `user_defined_functions.rf` | Top-level `FUNCTION` declarations, parameters, and `RETURN` |
| `nested_function_calls.rf` | Nested user-defined and built-in function calls |
| `arithmetic_folding.rf` | Constant folding, constant propagation, and dead temporary elimination |

### Diagnostic & Error Demonstrations (7 Programs)
| File | Phase | Demonstrated Behavior |
|---|---|---|
| `lexical_error.rf` | Lexical | `LEX001` invalid character `@` |
| `syntax_error_recovery.rf` | Syntax | `SYN002` multi-statement parser error recovery |
| `undefined_variable_error.rf` | Semantic | `SEM001` undefined variable with typo suggestion |
| `type_mismatch_error.rf` | Semantic | `SEM002` incompatible variable reassignment |
| `misspelled_function_error.rf` | Semantic | `SEM005` unknown function with `'LENGTH'` suggestion |
| `multiple_semantic_errors.rf` | Semantic | Multiple independent semantic errors collected in one pass |
| `runtime_division_error.rf` | Runtime | `RUN001` dynamic division by zero caught safely by VM |

All valid example programs compile and execute cleanly, and all diagnostic example programs trigger their expected error categories and codes in `tests/test_diagnostics.py`, `tests/test_execution.py`, and `tests/test_ui.py`.

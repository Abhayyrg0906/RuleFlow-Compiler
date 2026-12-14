# Testing & Verification Guide

**RuleFlow Compiler Studio** uses `pytest` and Streamlit's official `AppTest` framework to verify every compiler module, optimization pass, diagnostic feature, and UI workflow.

---

## 1. Test Suite Organization (`tests/`)

The suite is organized across 26 test modules covering every compiler phase, differential Python conversion, export studio archives, testing lab, benchmark studio, workspace persistence, IDE editing features, static analysis, and UI workflows:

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
| [tests/test_python_codegen.py](../tests/test_python_codegen.py) | RuleFlow-to-Python translation (`ast.parse()` validation, standalone subprocess execution, differential VM comparisons across all 10 valid `.rf` examples, `MIN`/`MAX` type widening, `BOOLEAN` validation, `WHILE` step guards, collision safety, and `GEN001` errors) |
| [tests/test_export_studio.py](../tests/test_export_studio.py) | Export Studio packaging (`.rf`, `.py`, TAC, diagnostics, execution & compilation reports, in-memory `RuleFlow_Export.zip` structure, filename sanitization, failed/stale stage omission, and UI integration) |
| [tests/test_testing_lab.py](../tests/test_testing_lab.py) | Batch Testing Engine & Testing Lab UI (`PASS`/`FAIL`/`ERROR`/`SKIPPED` outcomes, typed comparison with `DECIMAL` tolerance, strict input validation, source fingerprint invalidation, CRUD + delete confirmation, report export, and themes) |
| [tests/test_benchmark_studio.py](../tests/test_benchmark_studio.py) | Benchmark instrumentation (`perf_counter()` per-stage timings, warm-up runs, repetitions, mean/median/min/max, execution limits, TAC optimization reduction analysis, charts, report export, and themes) |
| [tests/test_diagnostics.py](../tests/test_diagnostics.py) | `DiagnosticFormatter` carets, `DiagnosticReporter`, multi-error recovery, typo suggestions, diagnostic `.rf` examples, PyArrow DataFrame serialization, and HTML syntax highlighting |
| [tests/test_inspector.py](../tests/test_inspector.py) | Read-only interactive Token Inspector category/search filtering and AST Explorer hierarchy/depth guards |
| [tests/test_ui.py](../tests/test_ui.py) | End-to-end Streamlit UI integration via `AppTest`: initial state, compilation, step-by-step execution, Token Inspector, AST Explorer, Python Conversion Studio (`Convert`, `Copy`, `Download`, side-by-side, stale clearing, diagnostics), and Dual Themes |
| [tests/test_workspace.py](../tests/test_workspace.py) | Server-side workspace persistence (`WorkspaceManager` CRUD, atomic writes, multi-file `.rf` management, malformed manifest isolation, project-scoped Testing Lab & input profiles, ZIP import/export security validation, and `AppTest` unsaved-change workflow across restarts) |
| [tests/test_ide_experience.py](../tests/test_ide_experience.py) | Phase 9 IDE engine & UI workflow tests (`find_matches`, single/all replace, empty/no-match queries, RuleFlow block indentation, bracket checks, `#`/`//` & search/target-line syntax highlighting, clickable diagnostic navigation, Execution Console states + clear output, and Dark/Light theme compatibility) |
| [tests/test_static_analysis.py](../tests/test_static_analysis.py) | End-to-end `StaticAnalyzerEngine` orchestration, non-mutating optimization suggestions, Export Studio fingerprint gating, and Static Analysis Studio `AppTest` UI workflows across themes |
| [tests/test_variable_analysis.py](../tests/test_variable_analysis.py) | Variable/parameter usage analysis (`UNUSED_VARIABLE`, `UNUSED_PARAMETER`, overwrite-before-read, scope shadowing, external input handling) |
| [tests/test_function_analysis.py](../tests/test_function_analysis.py) | Function call graph analysis, nested/multi-hop calls, built-in exclusion, `UNUSED_FUNCTION`, and static recursion/cycle detection |
| [tests/test_unreachable_analysis.py](../tests/test_unreachable_analysis.py) | Unreachable statements after `RETURN` / terminating `IF-ELSE`, `WHILE` zero-trip conservatism, and constant-boolean `DEAD_CODE` checks |
| [tests/test_control_flow.py](../tests/test_control_flow.py) | Intra-procedural AST Control Flow Graph (`CFGBlock`, `CFGEdge`, loops, decision points, return paths, nesting depth) |
| [tests/test_complexity.py](../tests/test_complexity.py) | Cyclomatic complexity (`IF`, `ELSE IF`, `WHILE`, optional boolean operators) and configurable `ComplexityThresholds` |
| [tests/test_static_analysis_reports.py](../tests/test_static_analysis_reports.py) | Static analysis severity/category metadata, JSON serialization, Markdown report output, empty findings, and invalid-source blocking |
| [tests/test_phase10_audit.py](../tests/test_phase10_audit.py) | Comprehensive Phase 10 verification audit covering unused variables, all 5 built-ins, report suggestions, Export ZIP fingerprint gating, UI filters, Go to Line, thresholds, and Dual Themes |
| [tests/test_dashboard_upgrade.py](../tests/test_dashboard_upgrade.py) | Advanced Static Analysis Studio upgrade tests (keyword search, severity/line sorting, function fan-in/fan-out hubs, bounded CFG truncation, stable snapshot diffing & file-mismatch guards, report payloads, and Dark/Light UI workflows) |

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
.\venv\Scripts\pytest.exe tests/test_python_codegen.py -v
.\venv\Scripts\pytest.exe tests/test_export_studio.py -v
.\venv\Scripts\pytest.exe tests/test_testing_lab.py tests/test_benchmark_studio.py -v
.\venv\Scripts\pytest.exe tests/test_diagnostics.py tests/test_inspector.py -v
.\venv\Scripts\pytest.exe tests/test_ui.py -v
.\venv\Scripts\pytest.exe tests/test_workspace.py -v
.\venv\Scripts\pytest.exe tests/test_ide_experience.py -v
.\venv\Scripts\pytest.exe tests/test_static_analysis.py tests/test_variable_analysis.py tests/test_function_analysis.py tests/test_unreachable_analysis.py tests/test_control_flow.py tests/test_complexity.py tests/test_static_analysis_reports.py -v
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

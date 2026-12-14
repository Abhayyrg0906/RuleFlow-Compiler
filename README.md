# ⚡ RuleFlow Compiler Studio

**RuleFlow Compiler Studio** is a modular, educational, end-to-end compiler and execution engine built in Python for the **RuleFlow Domain-Specific Language (DSL)**, paired with an interactive **Streamlit** developer IDE for inspecting every compilation phase in real time.

---

## 📖 Overview

**RuleFlow Compiler Studio** demonstrates classical compiler construction principles from raw source text to isolated virtual machine execution. Rather than translating RuleFlow code to Python or relying on `eval()` / `exec()`, the compiler implements a complete front-end, middle-end, and direct Three-Address Code (TAC) execution engine with structured diagnostics and visual pipeline telemetry.

---

## 🎯 Problem Statement & Objectives

### Problem Statement
Rule-based business logic (eligibility checks, tier discounts, grading policies, and numeric scoring workflows) is often embedded inside host application code or evaluated via unsafe dynamic expression evaluators, making static validation, step-by-step inspection, and educational debugging difficult.

### Project Objectives
- Design a clean, readable, statically checked rule-based DSL (**RuleFlow DSL**).
- Implement all core phases of a modern compiler pipeline with clear separation of concerns.
- Enforce static type safety, scope isolation, definite assignment, and loop/division safeguards before execution.
- Provide clang/Rust-inspired diagnostics with error codes, line/column spans, caret highlights, and typo suggestions.
- Deliver an interactive IDE-inspired web workbench (**RuleFlow Compiler Studio**) to visualize tokens, ASTs, symbol tables, raw vs. optimized TAC, target instructions, and VM execution traces.

---

## ✨ Key Features

- **Complete 7-Stage Compilation Pipeline** (9-node visual flow from `Source Code` to `Final Output`)
- **Rich RuleFlow DSL Constructs**:
  - Named `RULE` blocks with optional colons and `END` terminators
  - Multi-branch conditionals (`IF ... THEN ... ELSE IF ... THEN ... ELSE ... END`)
  - Iterative loops (`WHILE ... DO ... END`) with runtime infinite-loop protection
  - Built-in mathematical & string functions (`ABS`, `MIN`, `MAX`, `ROUND`, `LENGTH`)
  - Top-level user-defined functions (`FUNCTION ... RETURNS ... : ... RETURN ... END`) with isolated call frames
- **Machine-Independent IR & Optimization**:
  - Linear Three-Address Code (TAC) with short-circuit boolean control flow
  - Iterative **Constant Propagation**, **Constant Folding**, and **Dead Code Elimination** (for compiler temporaries)
- **Safe Virtual Machine Execution**:
  - Direct TAC interpretation (`TACInterpreter`) without `eval()` or `exec()`
  - Strict runtime type validation and `max_steps` infinite-loop protection
- **Advanced Error Diagnostics (`ruleflow/diagnostics/`)**:
  - Categorized diagnostic codes (`LEX`, `SYN`, `SEM`, `OPT`, `GEN`, `RUN`)
  - Multi-error recovery in parser and semantic analyzer
  - Source snippet caret (`^^^^`) highlighting and Levenshtein-based typo suggestions
- **RuleFlow to Python Conversion (`ruleflow/python_codegen/`)**:
  - Converts validated ASTs directly into standalone, dependency-free `.py` source files (gated strictly on Lexer + Parser + Semantic checks)
  - Dedicated **🐍 Python Conversion** Studio tab with syntax highlighting, side-by-side DSL comparison, UTF-8 copy buffer, and `.py` download
- **Interactive Streamlit Studio (`app.py`, `ruleflow/ide/`)**:
  - Live 9-node connected architecture diagram (+ Stage 06 Python Target Extension) with execution progress bar and Dual Themes (**Obsidian Black** / **Clean Arctic**)
  - Zero-dependency RuleFlow DSL syntax highlighter (`ruleflow/diagnostics/highlighter.py`) with line numbers, target-line focus, search match marks, explicit `Format Indent`, and unbalanced parenthesis indicator
  - Find & Replace bar (`ruleflow/ide/find_replace.py`), progressive browser keyboard shortcuts (`Tab`/`Enter` auto-indent, `()`, `""`, `Ctrl+S`, `Ctrl+Enter`, `Ctrl+F`, `Ctrl+H`, native `Ctrl+Z/Y`), clickable diagnostic navigation (`📍 Go to Line ...`), and dedicated **Execution Console** (`Ready`, `Compiling`, `Compilation Successful`, `Compilation Failed`, `Execution Successful`, `Runtime Error`)
  - Interactive Token Inspector, AST Explorer, side-by-side Raw vs. Optimized TAC comparison, Python Conversion Studio, Export Studio, Testing Lab, Benchmark Studio, persistent server-side **Project Workspace** (`workspace/`), and **Static Analysis Studio** (`ruleflow/static_analysis/` — see [docs/STATIC_ANALYSIS.md](docs/STATIC_ANALYSIS.md))

---

## 🏗️ Compiler Architecture & Workflow

RuleFlow processes source programs sequentially through seven compiler stages framed by input and output boundaries:

```mermaid
flowchart LR
    A["Source Code"] --> B["01. Lexical Analysis"]
    B --> C["02. Syntax Analysis"]
    C --> D["03. Semantic Analysis"]
    D --> E["04. IR Generation"]
    E --> F["05. Code Optimization"]
    F --> G["06. Target Code Generation"]
    G --> H["07. Rule Execution"]
    H --> I["Final Output"]
```

Detailed architectural documentation is available in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

---

## 🧩 Four Major Compiler Modules

### 1. Lexical & Syntax Analysis
- **Lexical Analysis (`ruleflow/lexer/`)**: `Lexer` scans RuleFlow source text into `Token` objects (`TokenType`), skipping whitespace and single-line comments (`//` and `#`), parsing literals, enforcing strict decimal digit rules, and tracking exact 1-based line and column coordinates.
- **Syntax Analysis (`ruleflow/parser/`, `ruleflow/ast/`)**: `Parser` uses recursive-descent parsing to enforce operator precedence and construct an Abstract Syntax Tree rooted at `ProgramNode`. Supports multi-error recovery via `synchronize()` when `recovery=True`.

### 2. Semantic Analysis & Type Checking
- **Semantic Analyzer (`ruleflow/semantic/`)**: `SemanticAnalyzer` validates context-sensitive rules over the AST using scoped `SymbolTable` instances:
  - Enforces static typing across `INTEGER`, `DECIMAL`, `STRING`, and `BOOLEAN` with controlled `INTEGER` → `DECIMAL` widening.
  - Verifies definite assignment across all branches of `IF / ELSE IF / ELSE` statements and isolates loop-local assignments in `WHILE`.
  - Enforces rule-level scope isolation, declaration-order user functions, non-recursiveness, return-type checks, and static detection of literal division/modulo by zero.

### 3. Intermediate Code Generation & Optimization
- **IR Generation (`ruleflow/ir/`)**: `IRGenerator` lowers the AST into linear Three-Address Code (`Instruction` subclasses), generating numbered temporaries (`t1`, `t2`, ...), short-circuit jumps (`JumpIfFalseInstruction`, `JumpIfTrueInstruction`), loop labels, and function boundaries.
- **Optimization (`ruleflow/optimizer/`)**: `Optimizer` (aliased as `IROptimizer`) iteratively runs up to 10 passes of **Constant Propagation** (resetting safely at control-flow boundaries), **Constant Folding** (including pure built-ins), and **Dead Code Elimination** (removing unused temporaries while preserving named variables, user function calls, and unsafe zero-division instructions).

### 4. Code Generation & Rule Execution
- **Target Code Generation (`ruleflow/codegen/`)**: `CodeGenerator` packages the optimized TAC sequence into the executable target instruction stream.
- **Execution Engine (`ruleflow/execution/`)**: `Executor` validates external inputs against the symbol table and delegates to `TACInterpreter`, which runs instructions over an isolated `RuntimeEnvironment` and activation call stack (`call_stack`), returning an `ExecutionResult` containing `outputs`, `environment`, `step_count`, `trace`, and any runtime diagnostic.

For deeper module internals, see [docs/COMPILER_MODULES.md](docs/COMPILER_MODULES.md).

---

## 🛠️ Technologies Used

| Technology | Role |
|---|---|
| **Python 3.10+** | Core compiler implementation, AST, IR, optimizer, and VM |
| **Streamlit (`>=1.30.0`)** | Interactive web workbench (`app.py`) and `AppTest` UI integration harness |
| **pytest (`>=8.0.0`)** | Automated unit, integration, optimization, diagnostic, and UI test runner |
| **Python Standard Library** | `re`, `html`, `copy`, `enum`, `difflib`, `pathlib`, `textwrap` |

---

## 📁 Project Directory Structure

```text
RuleFlow-Compiler/
├── app.py                              # Streamlit RuleFlow Compiler Studio UI
├── requirements.txt                    # Python dependencies (streamlit, pytest)
├── README.md                           # Project overview and quickstart
├── .gitignore                          # Git ignore rules
│
├── docs/                               # Technical documentation
│   ├── ARCHITECTURE.md                 # End-to-end pipeline & UI architecture
│   ├── COMPILER_MODULES.md             # Detailed guide to the 4 compiler modules
│   ├── INSTALLATION.md                 # Windows setup & execution guide
│   ├── LANGUAGE_SPECIFICATION.md       # RuleFlow DSL grammar, types, operators
│   ├── STATIC_ANALYSIS.md              # Static Analysis Studio rules, metrics & limits
│   └── TESTING.md                      # Test suite guide & verification steps
│
├── examples/                           # Sample RuleFlow (.rf) programs
│   ├── arithmetic_folding.rf           # Constant folding, propagation & dead-temp elimination
│   ├── boolean_logic.rf                # Boolean variables & AND / OR / NOT logic
│   ├── builtin_functions.rf            # ABS, MIN, MAX, ROUND, LENGTH showcase
│   ├── discount_calculation.rf         # Conditional business arithmetic & string equality
│   ├── grade_evaluation.rf             # Multi-branch ELSE IF grading example
│   ├── hello_rule.rf                   # Basic RULE declaration & IF/ELSE greeting
│   ├── nested_function_calls.rf        # Nested user-defined & built-in function calls
│   ├── student_eligibility.rf          # GPA & attendance relational eligibility rule
│   ├── user_defined_functions.rf       # Top-level FUNCTION, RETURNS & RETURN
│   ├── while_loop.rf                   # Iterative WHILE countdown & summation
│   ├── lexical_error.rf                # Diagnostic demo: LEX001 invalid character
│   ├── misspelled_function_error.rf    # Diagnostic demo: SEM005 typo suggestion
│   ├── multiple_semantic_errors.rf     # Diagnostic demo: multi-error recovery
│   ├── runtime_division_error.rf       # Diagnostic demo: RUN001 runtime division by zero
│   ├── syntax_error_recovery.rf        # Diagnostic demo: SYN002 parser recovery
│   ├── type_mismatch_error.rf          # Diagnostic demo: SEM002 incompatible type
│   └── undefined_variable_error.rf     # Diagnostic demo: SEM001 + typo suggestion
│
├── ruleflow/                           # Core compiler package
│   ├── __init__.py
│   ├── ast/
│   │   ├── __init__.py
│   │   └── nodes.py                    # AST node classes (ProgramNode, RuleDeclarationNode, etc.)
│   ├── lexer/
│   │   ├── __init__.py
│   │   ├── errors.py                   # LexerError
│   │   ├── lexer.py                    # Lexer & Token
│   │   └── token_types.py              # TokenType enum
│   ├── parser/
│   │   ├── __init__.py
│   │   ├── errors.py                   # ParserError
│   │   └── parser.py                   # Recursive-descent Parser
│   ├── semantic/
│   │   ├── __init__.py
│   │   ├── analyzer.py                 # SemanticAnalyzer
│   │   ├── errors.py                   # SemanticError
│   │   ├── symbol_table.py             # SymbolTable, Symbol, FunctionSymbol
│   │   └── types.py                    # DataType enum & widening rules
│   ├── ir/
│   │   ├── __init__.py
│   │   ├── instructions.py             # TAC instruction classes & Constant
│   │   └── ir_generator.py             # IRGenerator
│   ├── optimizer/
│   │   ├── __init__.py
│   │   └── optimizer.py                # Optimizer (IROptimizer)
│   ├── codegen/
│   │   ├── __init__.py
│   │   └── codegen.py                  # CodeGenerator
│   ├── python_codegen/
│   │   ├── __init__.py
│   │   └── generator.py                # PythonCodeGenerator & PythonCodeGenerationError
│   ├── export_studio.py                # Verified artifact formatting & ZIP export builder
│   ├── testing/
│   │   ├── __init__.py
│   │   ├── engine.py                   # Typed comparison, fingerprint validation & batch runner
│   │   ├── models.py                   # TestCase, TestStatus, BatchTestSuiteResult
│   │   └── report.py                   # UTF-8 test suite report formatter
│   ├── benchmark/
│   │   ├── __init__.py
│   │   ├── engine.py                   # Per-stage perf_counter instrumentation & optimization stats
│   │   ├── models.py                   # StageTimingStats, OptimizationAnalysis, BenchmarkResult
│   │   └── report.py                   # UTF-8 benchmark & optimization report formatter
│   ├── workspace/
│   │   ├── __init__.py
│   │   ├── archive.py                  # Validated project ZIP import & export
│   │   ├── models.py                   # ProjectManifest, InputConfiguration & WorkspaceIndex
│   │   └── storage.py                  # Atomic server-side persistence in workspace/
│   ├── ide/
│   │   ├── __init__.py
│   │   ├── editor_assist.py            # RuleFlow block indentation formatter & bracket checker
│   │   ├── find_replace.py             # Active-file literal Find & Replace engine
│   │   └── navigation.py               # Diagnostic navigation targets & Execution Console state
│   ├── static_analysis/
│   │   ├── __init__.py
│   │   ├── analyzer.py                 # Non-executing StaticAnalyzerEngine orchestrator
│   │   ├── complexity.py               # Cyclomatic complexity & project-defined thresholds
│   │   ├── control_flow.py             # Reusable AST Control Flow Graph (CFG) builder
│   │   ├── function_analysis.py        # Call graph, unused function & recursion analysis
│   │   ├── history.py                  # Session history, stable snapshot diffing, hub & CFG views
│   │   ├── models.py                   # StaticFinding, CFG & ComplexityMetric models
│   │   ├── report.py                   # UTF-8 JSON & Markdown static analysis reports
│   │   ├── suggestions.py              # Non-mutating refactoring & optimization suggestions
│   │   ├── unreachable_analysis.py     # Return termination & constant-boolean dead code checks
│   │   └── variable_analysis.py        # Scoped read/write, parameter & overwrite checks
│   ├── execution/
│   │   ├── __init__.py
│   │   ├── errors.py                   # ExecutionError
│   │   ├── executor.py                 # Executor & external input validator
│   │   ├── interpreter.py              # TACInterpreter & ExecutionResult
│   │   └── runtime.py                  # RuntimeEnvironment
│   └── diagnostics/
│       ├── __init__.py
│       ├── codes.py                    # DiagnosticCode constants
│       ├── diagnostic.py               # Diagnostic, SourceLocation, SourceRange
│       ├── formatter.py                # DiagnosticFormatter & token table formatter
│       ├── highlighter.py              # Zero-dependency RuleFlow HTML syntax highlighter
│       ├── reporter.py                 # DiagnosticReporter
│       └── suggestions.py              # Typo suggestion helpers
│
└── tests/                              # Automated test suite
    ├── __init__.py
    ├── test_audit_module4.py
    ├── test_benchmark_studio.py
    ├── test_diagnostics.py
    ├── test_execution.py
    ├── test_export_studio.py
    ├── test_inspector.py
    ├── test_ir.py
    ├── test_lexer.py
    ├── test_optimizer.py
    ├── test_parser.py
    ├── test_python_codegen.py
    ├── test_semantic.py
    ├── test_structure.py
    ├── test_testing_lab.py
    ├── test_ui.py
    ├── test_workspace.py
    ├── test_ide_experience.py
    ├── test_static_analysis.py
    ├── test_variable_analysis.py
    ├── test_function_analysis.py
    ├── test_unreachable_analysis.py
    ├── test_control_flow.py
    ├── test_complexity.py
    ├── test_static_analysis_reports.py
    ├── test_phase10_audit.py
    └── test_dashboard_upgrade.py
```

---

## 🧠 Using the Compiler IDE (`app.py`)

- **Editor Component & Dependencies**: Built on Streamlit's native `st.text_area` (`key="rf_source_code"`) paired with the zero-dependency `ruleflow/diagnostics/highlighter.py` line-numbered HTML renderer and `ruleflow/ide/` modules (requiring no new packages beyond `requirements.txt`).
- **Syntax Highlighting Modes**: Switch seamlessly between **Interactive Editor**, **Split View** (live editor alongside line-numbered syntax preview), and **Syntax View**. Highlights actual RuleFlow Lexer tokens: keywords (`RULE`, `IF`, `THEN`, `ELSE IF`, `ELSE`, `WHILE`, `DO`, `FUNCTION`, `RETURNS`, `RETURN`, `AND`, `OR`, `NOT`, `END`), types, built-ins (`ABS`, `MIN`, `MAX`, `ROUND`, `LENGTH`), booleans, numbers, strings, operators, and comments (`//` and `#`).
- **Editing Assistance & Keyboard Shortcuts**:
  - **Toolbar**: `💾 Save Active File` (persists to `workspace/` in active projects), `📐 Format Indent` (explicit on-demand RuleFlow block indentation), and live `()` bracket balance status in the editor header bar.
  - **Progressive Browser Shortcuts** (via same-origin `st.iframe` script when running in a live browser): `Tab` (4-space indent), `Enter` (auto-indent after `RULE:`, `FUNCTION:`, `IF ... THEN`, `ELSE IF ... THEN`, `ELSE`, `WHILE ... DO` and dedent after `END`), auto-closing `(` / `"`, `Ctrl+S` (Save Active File), `Ctrl+Enter` (Run Compiler Pipeline), `Ctrl+F` (focus Find), `Ctrl+H` (focus Replace), and native browser `Ctrl+Z` / `Ctrl+Y` undo/redo. *Note: browser shortcut behavior can vary inside sandboxed frames or strict OS keybindings, and `Ctrl+S` is enabled only when a workspace project is active.*
- **Find & Replace**: Expand **🔍 Find & Replace in Active File** to search literal matches with `Case Sensitive` and `Whole Word` toggles, navigate `◀ Prev Match` / `▶ Next Match`, inspect highlighted matches, and run `Replace Current` or `Replace All` safely on the active `.rf` buffer.
- **Diagnostic Navigation & Execution Console**: Click **`📍 Go to Line ...`** on any lexical, syntax, semantic, or runtime diagnostic to focus its compiler stage, highlight the target line in the syntax viewer (or safely trigger the unsaved-changes guard if the diagnostic belongs to another `.rf` file in the active project), and inspect **IDE Execution Console** (`Ready`, `Compiling`, `Compilation Successful`, `Compilation Failed`, `Execution Successful`, `Runtime Error`) with measured timings, separate standard/error streams, VM trace, and `🧹 Clear Console Output`.

---

## 💻 Installation & Launch (Windows)

See [docs/INSTALLATION.md](docs/INSTALLATION.md) for full details and troubleshooting.

### 1. Prerequisites
- **Python 3.10+** installed and accessible on `PATH`.

### 2. Create and Activate a Virtual Environment
From `C:\Projects\RuleFlow-Compiler` in **Windows PowerShell**:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

### 3. Install Dependencies
```powershell
pip install -r requirements.txt
```

### 4. Launch RuleFlow Compiler Studio
```powershell
streamlit run app.py
```
*(Or directly without activating the environment: `.\venv\Scripts\streamlit.exe run app.py`.)*

Open the local URL shown in the terminal (default `http://localhost:8501`).

---

## 📜 RuleFlow DSL Syntax & Sample Program

A sample RuleFlow program demonstrating functions, conditionals, built-ins, and arithmetic (`examples/user_defined_functions.rf` + conditional logic):

```ruleflow
FUNCTION CalculateBonus(salary: DECIMAL, percentage: DECIMAL) RETURNS DECIMAL:
    bonus = salary * percentage / 100
    RETURN bonus
END

RULE EmployeeEvaluation:
    salary = 50000
    rating = 4

    IF rating >= 5 THEN
        bonus = CalculateBonus(salary, 15)
        tier = "Exceeds"
    ELSE IF rating >= 3 THEN
        bonus = CalculateBonus(salary, 10)
        tier = "Meets"
    ELSE
        bonus = 0.0
        tier = "Review"
    END

    final_salary = ROUND(salary + bonus)
END
```

Read the complete grammar, operators, types, and verified examples in [docs/LANGUAGE_SPECIFICATION.md](docs/LANGUAGE_SPECIFICATION.md).

### Demonstration Programs (`examples/`)

| Example File | Category | Feature Demonstrated |
|---|---|---|
| `hello_rule.rf` | Core DSL | Basic rule declaration, `IF / ELSE`, string assignment |
| `student_eligibility.rf` | Core DSL | Relational comparisons and `AND` conjunction |
| `discount_calculation.rf` | Core DSL | Decimal arithmetic, string equality, multi-statement `IF` body |
| `grade_evaluation.rf` | Control Flow | Chained `IF / ELSE IF / ELSE` branching |
| `boolean_logic.rf` | Logic & Types | Boolean variables, `AND`, `OR`, `NOT`, comparisons |
| `while_loop.rf` | Control Flow | `WHILE ... DO ... END` countdown and summation |
| `builtin_functions.rf` | Functions | All 5 built-ins: `ABS`, `MIN`, `MAX`, `ROUND`, `LENGTH` |
| `user_defined_functions.rf` | Functions | Top-level `FUNCTION ... RETURNS ... : ... RETURN ... END` |
| `nested_function_calls.rf` | Functions | Nested user-defined and built-in function calls |
| `arithmetic_folding.rf` | Optimization | Constant folding, constant propagation, dead-temp removal |
| `lexical_error.rf` | Diagnostics | Lexical error (`LEX001`) on invalid character `@` |
| `syntax_error_recovery.rf` | Diagnostics | Syntax errors (`SYN002`) with multi-statement recovery |
| `undefined_variable_error.rf` | Diagnostics | Semantic undefined variable (`SEM001`) with typo suggestion |
| `type_mismatch_error.rf` | Diagnostics | Semantic incompatible type reassignment (`SEM002`) |
| `misspelled_function_error.rf` | Diagnostics | Misspelled built-in (`SEM005`) with `"Did you mean 'LENGTH'?"` |
| `multiple_semantic_errors.rf` | Diagnostics | Collecting multiple semantic errors in a single pass |
| `runtime_division_error.rf` | Runtime Error | Dynamic zero divisor caught safely at runtime (`RUN001`) |

---

## 🔄 Compiler Execution Workflow

1. **Select or Write RuleFlow Code**: Choose an example from the sidebar (such as `grade_evaluation.rf`, `while_loop.rf`, or `arithmetic_folding.rf`) or edit custom code in the **Interactive**, **Split**, or **Syntax** workspace view.
2. **Configure External Inputs (Optional)**: Declare external variable types (`name: TYPE`) and runtime values (`name = value`) in the sidebar expanders.
3. **Run Compiler Pipeline**: Click **⚡ Run Compiler Pipeline** to execute all 7 stages sequentially.
4. **Inspect Pipeline Telemetry & Tabs**:
   - View live node status (`READY`, `RUNNING`, `✓ PASS`, `✕ FAIL`, `SKIPPED`, `BLOCKED`) and completion percentage in the **Connected Compiler Architecture Pipeline**.
   - Inspect structured errors with caret highlighting (`^^^^`) and suggestions in the **Diagnostics Panel**.
   - Explore each stage tab: **Lexer**, **Parser**, **Semantics**, **IR Gen**, **Optimizer**, **Codegen**, and **Execution**.

5. **Convert to Python (Optional Standalone Export)**:
   - Open the **🐍 Python Conversion** tab (or Stage 06 **Codegen**) and click **🐍 Convert to Python**.
   - Switch between **Python Output Only** and **Side-by-Side Comparison**, copy the UTF-8 buffer, or download `<program>.py` and run it directly with `python <program>.py`.

---

## 🐍 RuleFlow to Python Conversion

Alongside the direct Three-Address Code (TAC) VM, **RuleFlow Compiler Studio** includes a standalone RuleFlow-to-Python translator implemented in [`ruleflow/python_codegen/`](ruleflow/python_codegen/generator.py).

```text
RuleFlow Source → Lexer → Parser → Semantic Analyzer → PythonCodeGenerator → Standalone .py
```

### How It Differs from RuleFlow VM Execution
- **Pipeline Independence**: Python generation traverses the semantically verified AST directly, without executing the TAC IR generator, TAC optimizer, or TAC interpreter.
- **Standalone Execution**: Generated `.py` scripts use only Python standard syntax (plus minimal self-contained `_rf_*` runtime compatibility helpers when needed) and have zero runtime dependency on `ruleflow` or `streamlit`.
- **Execution Errors**: While the RuleFlow VM catches runtime errors into `ExecutionResult(status="failed", diagnostic=RUN*)`, generated Python raises native Python exceptions (`ZeroDivisionError`, `ValueError`, `RuntimeError`).
- **Loop Step Counting**: `TACInterpreter` counts each executed TAC instruction toward `max_steps=10000`, whereas generated Python enforces a global `_rf_max_steps = 10000` ceiling counted once per `while` loop iteration via `_rf_check_step_limit()`. Loops that never terminate still abort cleanly, while finite high-iteration loops can execute more Python iterations than TAC instructions before hitting the limit.

### Supported Constructs & Built-In Mappings
- **Data Types & Variables**: `INTEGER`, `DECIMAL`, `STRING`, `BOOLEAN`, sequential assignments, conditional assignments (guarded by `'var' in locals()` on output), and automatic variable renaming (`_rf` suffix) on Python keyword/builtin/user-function collisions.
- **Control Flow & Functions**: `IF / ELSE IF / ELSE / END`, `WHILE ... DO ... END` (with `_rf_check_step_limit()`), top-level `FUNCTION ... RETURNS ... : ... RETURN ... END`, and nested calls.
- **Expressions**: Arithmetic (`+`, `-`, `*`, `/`, `%`), relational (`==`, `!=`, `<`, `<=`, `>`, `>=`), boolean logic (`AND`, `OR`, `NOT` -> `and`, `or`, `not`), unary (`+`, `-`), and parenthesized precedence.
- **Built-in Functions**: `ABS` → `abs`, `MIN` → `_rf_min` (widens mixed `int`/`float` results to `float` like RuleFlow), `MAX` → `_rf_max`, `ROUND` → `round`, `LENGTH` → `len`.
- **External Inputs & Outputs**: Declared/free external inputs map to `int(input(...))`, `float(input(...))`, `input(...)`, and strict `_rf_parse_bool(input(...))` (`'true'`/`'false'`), followed by readable `print('<var> =', <var>)` rule outputs.

### Example: RuleFlow DSL → Generated Python
Input (`examples/grade_evaluation.rf` with `marks: INTEGER`):

```ruleflow
RULE GradeEvaluation:
    IF marks >= 90 THEN
        grade = "A"
    ELSE IF marks >= 75 THEN
        grade = "B"
    ELSE IF marks >= 60 THEN
        grade = "C"
    ELSE
        grade = "F"
    END
END
```

Generated standalone Python (`grade_evaluation.py`):

```python
# Generated by RuleFlow Compiler (RuleFlow DSL -> Python)

# External Inputs
marks = int(input('Enter marks (INTEGER): '))
print()

# Rule: GradeEvaluation
if marks >= 90:
    grade = 'A'
elif marks >= 75:
    grade = 'B'
elif marks >= 60:
    grade = 'C'
else:
    grade = 'F'

# Rule Outputs
print('grade =', grade)
```

Run the downloaded file standalone from any terminal:

```powershell
python grade_evaluation.py
```

---

## 📦 Compiler Playground & Export Studio

- **Enhanced Compiler Playground (`app.py`)**: Displays the active filename (`<program>.rf` / `custom_rule.rf`), dirty-edit state, **Interactive / Split / Syntax** views, **Reset Editor** (restores active example), **Clear Editor** (`rf_clear_editor_btn`), **Compile Only**, and **Run Compiler Pipeline**, automatically invalidating stale pipeline and conversion results on any source edit or example switch.
- **Export Studio Tab (`📦 Export Studio`)**: Powered by [`ruleflow/export_studio.py`](ruleflow/export_studio.py), provides UTF-8 downloads for:
  - Original RuleFlow source (`.rf`)
  - Generated standalone Python (`.py`, enabled only after verified conversion)
  - Original TAC (`original_tac.txt`) & Optimized TAC (`optimized_tac.txt`)
  - Structured Diagnostics (`diagnostics.txt`) & Execution Report (`execution_report.txt`)
  - Compilation Summary Report (`compilation_report.txt` reporting live counts, semantic/Python/VM status, optimization reduction %, or `Not Available` / `Not Executed`)
  - In-memory **Complete Project Archive (`<name>_RuleFlow_Export.zip`)**:

```text
RuleFlow_Export/
├── source/<program>.rf
├── python/<program>.py                 # Only if Python conversion succeeded
├── intermediate/
│   ├── original_tac.txt                # Only if IR generation succeeded
│   └── optimized_tac.txt               # Only if Optimization succeeded
├── reports/
│   ├── compilation_report.txt          # Only if compilation or conversion ran
│   ├── diagnostics.txt                 # Only if compilation or conversion ran
│   └── execution_report.txt            # Only if VM execution ran
└── README.txt
```

Failed or skipped stages are omitted from the ZIP archive (no placeholder outputs, secrets, virtual environments, or Git metadata are ever included). When fresh Testing Lab or Benchmark Studio runs exist for the active program fingerprint, `reports/test_report.txt` and `reports/benchmark_report.txt` are included automatically.

---

## 🧪 Compiler Testing Lab & Benchmark Studio

### Compiler Testing Lab (`ruleflow/testing/`, Tab `🧪 Testing Lab`)
- **Test Case Manager**: Create, edit, duplicate, enable/disable, and delete (with confirmation) per-program test cases specifying external input assignments (`name = value`) and expected outputs without `eval()` or `exec()`.
- **Strict Type Validation & Fingerprint Safety**: External inputs are validated against configured `INTEGER`, `DECIMAL`, `STRING`, and `BOOLEAN` types before execution. Every test case stores a SHA-256 `source_fingerprint`; if the program source or external input types change, incompatible cases are flagged and blocked from running silently until re-synced or updated.
- **Type-Aware Comparison & Batch Runner**: Compiles the active program once and executes each enabled test via `Executor`, distinguishing `PASS`, `FAIL` (expected vs. actual mismatch with `1e-6` tolerance for `DECIMAL`, strict type separation for `BOOLEAN`/`STRING`), `ERROR` (validation/compilation/runtime failures), and `SKIPPED`. Includes outcome distribution chart, detailed per-test inspector, and downloadable UTF-8 test report.

### Benchmark & Optimization Studio (`ruleflow/benchmark/`, Tab `⏱️ Benchmark Studio`)
- **Methodology**: Uses `time.perf_counter()` around pure compiler stages (Lexer, Parser, Semantic Analysis, IR Generation, Code Optimization, Target Code Generation) and separately around `Executor.execute()`, excluding Streamlit UI rendering overhead. Supports configurable warm-up runs (`0–10`) and measured repetitions (`1–100`), computing real `mean`, `median`, `min`, and `max` durations in milliseconds while preserving failed-run counts cleanly.
- **Optimization Analysis & Visualization**: Compares raw vs. optimized TAC instruction counts, removed instructions, and reduction percentage (`((Original - Optimized) / Original) * 100`, safely handling `0` instructions), alongside the optimizer transformation log and charts for stage timings, repetition VM runtimes, and TAC reduction.
- **Limitations**: Sub-millisecond timings in single-process Python reflect OS scheduling jitter, and static TAC instruction reductions do not automatically translate to proportional runtime speedups.

---

## 🧪 Testing

Run bytecode validation and the full `pytest` suite across all compiler modules, diagnostics, Python codegen, differential VM tests, and Streamlit `AppTest` UI flows:

```powershell
# Verify Python syntax and bytecode compilation across all files
.\venv\Scripts\python.exe -m compileall -q ruleflow app.py tests

# Run the entire test suite
.\venv\Scripts\pytest.exe -v
```

See [docs/TESTING.md](docs/TESTING.md) for per-module test commands and coverage details.

---

## 📚 Additional Documentation

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — Complete 9-node compilation pipeline & Studio UI architecture
- [docs/LANGUAGE_SPECIFICATION.md](docs/LANGUAGE_SPECIFICATION.md) — Formal RuleFlow DSL grammar, types, operators, built-ins, and verified examples
- [docs/COMPILER_MODULES.md](docs/COMPILER_MODULES.md) — Deep dive into the four compiler modules and diagnostic codes
- [docs/INSTALLATION.md](docs/INSTALLATION.md) — Windows installation, virtual environment, and launch guide
- [docs/TESTING.md](docs/TESTING.md) — Test suite organization and verification commands

---

## 🚀 Future Enhancement Possibilities

The following enhancements are outside the current implementation scope and represent potential future extensions:
- Support for structured collection types (lists/arrays and maps/records)
- Optional boolean literals (`TRUE`, `FALSE`) directly in RuleFlow expressions
- Loop control statements (`BREAK`, `CONTINUE`) and `FOR` loops
- Rule priority/chaining orchestration across multiple dependent rules
- Export of compiled Three-Address Code or bytecode artifacts to disk

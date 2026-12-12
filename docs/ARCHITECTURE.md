# Architecture — RuleFlow Compiler Studio

This document describes the end-to-end compilation pipeline, diagnostic subsystem, and interactive Streamlit Studio architecture of **RuleFlow Compiler Studio**.

---

## 1. End-to-End Compilation Pipeline

RuleFlow follows a linear, single-pass-per-stage architecture connecting nine logical milestones—an input source boundary, seven compiler/runtime stages, and a final output boundary:

```text
Source Code
  → Lexical Analysis
  → Syntax Analysis
  → Semantic Analysis
  → Intermediate Code Generation
  → Code Optimization
  → Target Code Generation
  → Rule Execution
  → Final Output
```

```mermaid
flowchart LR
    SRC["INPUT<br/>Source Code"] --> LEX["Stage 01<br/>Lexical Analysis<br/>(Lexer)"]
    LEX --> PAR["Stage 02<br/>Syntax Analysis<br/>(Parser & AST)"]
    PAR --> SEM["Stage 03<br/>Semantic Analysis<br/>(Type & Scope Check)"]
    SEM --> IRG["Stage 04<br/>IR Generation<br/>(Three-Address Code)"]
    IRG --> OPT["Stage 05<br/>Code Optimization<br/>(Fold / Prop / DCE)"]
    OPT --> GEN["Stage 06<br/>Target Code Gen<br/>(CodeGenerator)"]
    GEN --> EXE["Stage 07<br/>Rule Execution<br/>(TACInterpreter)"]
    EXE --> OUT["OUTPUT<br/>Final Output"]
```

---

## 2. Stage-by-Stage Responsibilities

| Boundary / Stage | Component | Input | Output | Purpose & Failure Behavior |
|---|---|---|---|---|
| **INPUT** | Workspace Editor / `.rf` file | Raw text | `source_code: str` | Supplies RuleFlow DSL source text to the pipeline. |
| **01. Lexical Analysis** | `ruleflow.lexer.Lexer` | `source_code: str` | `List[Token]` | Scans characters into typed `Token` instances with 1-based `line` and `column` tracking; skips whitespace and `//` / `#` comments. Halts with `LexerError` (`LEX001`–`LEX003`) on invalid characters, malformed decimals, or unterminated strings. |
| **02. Syntax Analysis** | `ruleflow.parser.Parser` | `List[Token]` | `ProgramNode` (AST) | Enforces grammar and operator precedence via recursive descent, building AST nodes (`RuleDeclarationNode`, `FunctionDeclarationNode`, `IfStatementNode`, `WhileStatementNode`, etc.). Supports synchronization recovery (`recovery=True`) to report multiple `SYN*` errors. |
| **03. Semantic Analysis** | `ruleflow.semantic.SemanticAnalyzer` | `ProgramNode` + `input_types` | Scoped `SymbolTable`s & `FunctionSymbol`s | Validates variable declarations, branch definite assignment, strict type compatibility, `INTEGER` → `DECIMAL` widening, function signatures, non-recursiveness, return paths, and literal division/modulo by zero. Emits `SEM*` diagnostics. |
| **04. IR Generation** | `ruleflow.ir.IRGenerator` | `ProgramNode` | `List[Instruction]` (Raw TAC) | Lowers AST nodes into linear Three-Address Code (`AssignInstruction`, `BinaryOpInstruction`, `UnaryOpInstruction`, jumps, labels, rule/function boundaries, and calls) using `t1`, `t2`, ... temporaries and unique labels. |
| **05. Code Optimization** | `ruleflow.optimizer.Optimizer` | Raw TAC `List[Instruction]` | Optimized TAC + transformation log + `OPT001` warnings | Runs up to 10 fixed-point iterations of Constant Propagation, Constant Folding, and Dead Code Elimination (`t\d+` temporaries) without mutating the raw IR list. Resets constant tracking at control-flow boundaries. |
| **06. Target Code Generation** | `ruleflow.codegen.CodeGenerator` | Optimized TAC | Executable target `List[Instruction]` | Finalizes the instruction sequence dispatched to the RuleFlow virtual machine. |
| **07. Rule Execution** | `ruleflow.execution.Executor` & `TACInterpreter` | Target instructions + `symbol_table` + `runtime_inputs` | `ExecutionResult` | Validates required external inputs against symbol metadata, interprets TAC directly using a program counter (`pc`), label jump table, isolated `RuntimeEnvironment`, and call stack (`call_stack`), enforcing `max_steps` loop limits. |
| **OUTPUT** | Studio Dashboard / Caller | `ExecutionResult` | Final variables, environment snapshot, and step trace | Surfaces `outputs` (filtering out internal `t\d+` temporaries), `status` (`"success"`, `"ready"`, or `"failed"`), runtime errors (`RUN*`), and disassembled instruction traces. |

### Stage 06 Extension — Python Code Generation (`ruleflow/python_codegen/`)
`PythonCodeGenerator` (`generator.py`) provides an alternate standalone compilation target alongside the TAC VM stream:

```text
Source Code → Lexer → Parser → SemanticAnalyzer → PythonCodeGenerator → Standalone .py
```

- Gated strictly behind Lexical, Syntax, and Semantic checks (never runs or emits partial code on invalid programs).
- Independent of IR generation, TAC optimization, and TAC VM execution.
- Surfaces in Stage 06 (`Codegen`) and the dedicated **🐍 Python Conversion** Studio tab in `app.py` with a live Stage 06 Extension status pill in `build_architecture_pipeline_html`.

---

## 3. Centralized Diagnostics Architecture

Located in `ruleflow/diagnostics/`, diagnostics unify error and warning reporting across every stage:

- **`DiagnosticCode` (`codes.py`)**: Stable identifiers grouped by prefix (`LEX*`, `SYN*`, `SEM*`, `OPT*`, `GEN*`, `RUN*`).
- **`Diagnostic`, `SourceLocation`, `SourceRange` (`diagnostic.py`)**: Structured payload storing code, category, severity (`ERROR`, `WARNING`, `INFO`), message, 1-based span coordinates, source line, and optional remediation suggestion.
- **`DiagnosticReporter` (`reporter.py`)**: Accumulates errors and warnings across recovery passes, auto-populates `source_line` snippets, and provides `has_errors()`, `get_errors()`, `get_warnings()`, and `format_all()`.
- **`DiagnosticFormatter` (`formatter.py`)**: Renders human-readable source context blocks with line gutters and caret (`^^^^`) underlines, plus `format_tokens_for_display()` to stringify mixed-type token values for PyArrow DataFrame display.
- **`suggestions.py`**: Uses `difflib.get_close_matches` to suggest nearby variable names, built-ins, or RuleFlow keywords.
- **`highlighter.py`**: Single-pass regex scanner (`highlight_ruleflow_html`) producing dark IDE HTML syntax highlighting with line numbers using zero external dependencies.

---

## 4. Streamlit UI Architecture (`app.py`)

`app.py` wraps the compiler pipeline in a stateful, dark-themed workbench:

1. **Sidebar Workspace (`WORKSPACE` & `COMPILER SPECS`)**:
   - Discovers all `.rf` programs in `examples/`.
   - Clears stale `st.session_state["pipeline_results"]` automatically when switching examples.
   - Provides expandable inputs for declared external variable types (`name: TYPE`) and runtime values (`name = value`).
2. **Connected 9-Node Architecture Visualizer (`build_architecture_pipeline_html`)**:
   - Uses `st.empty()` (`arch_placeholder`) to show live `RUNNING` state transitions with gradient beam animations during compilation, settling into static `✓ PASS` / `✕ FAIL` / `SKIPPED` / `BLOCKED` cards and an accurate `0%`–`100%` execution progress bar when compilation finishes or halts.
   - Uses `clean_html_markup()` to strip line indentation so Streamlit's Markdown parser renders raw HTML cleanly without code-block leakage.
3. **KPI Strip & Multi-Mode Source Playground**:
   - Displays active source file/line count, pipeline status, diagnostic count, and VM step count.
   - Offers **Interactive Editor**, **Split View** (live editor + line-numbered syntax preview), and **Syntax View**, plus **Reset Editor** and **Clear Editor** controls with immediate stale-result invalidation.
4. **Diagnostics Panel & 11 Workspace Tabs**:
   - Renders severity/category cards with caret snippets when errors occur, or a clean status banner when zero diagnostics exist.
   - Organizes outputs into 7 compiler tabs (`01. Lexer` through `07. Execution`), **`🐍 Python Conversion`** Studio (single-pane or side-by-side DSL comparison, UTF-8 copy buffer, `.py` download), **`📦 Export Studio`** (individual artifact downloads, compilation summary report, in-memory `RuleFlow_Export.zip` archive via `ruleflow/export_studio.py`, and active workspace project ZIP bundle), **`🧪 Testing Lab`** (`ruleflow/testing/`), **`⏱️ Benchmark Studio`** (`ruleflow/benchmark/`), and **`🗂️ Project Workspace`** (`ruleflow/workspace/` — server-side persistent multi-file `.rf` projects, named input profiles, project-scoped Testing Lab suites, unsaved-change guards, and validated `.zip` project import/export).

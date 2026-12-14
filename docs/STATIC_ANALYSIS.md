# Static Analysis & Compiler Intelligence (`ruleflow/static_analysis/`)

**RuleFlow Compiler Studio** includes a non-executing static analysis layer designed to inspect RuleFlow DSL ASTs without altering language syntax, compiler semantics, TAC optimization, or runtime VM execution.

See also: [Architecture Overview](ARCHITECTURE.md) | [Testing Guide](TESTING.md)

---

## 1. Architecture & Pipeline Separation

`StaticAnalyzerEngine` (`ruleflow/static_analysis/analyzer.py`) reuses the existing compiler frontend (`Lexer`, `Parser`, and optionally `SemanticAnalyzer`) to obtain a verified `ProgramNode` AST and declared external `input_types`. All inspection passes operate read-only over the AST and never call `eval()`, `exec()`, or the TAC VM:

1. **`variable_analysis.py`**: Per-scope reads/writes tracking for `RULE`, `FUNCTION`, and `__global__` units.
2. **`function_analysis.py`**: Call-edge extraction (`FunctionCallEdge`), built-in separation, cycle/recursion detection, and unreferenced user function detection.
3. **`unreachable_analysis.py`**: Definite-termination propagation (`RETURN`, exhaustive `IF / ELSE IF / ELSE`) and constant-boolean dead branch checks.
4. **`control_flow.py`**: Intra-procedural AST-to-CFG construction (`build_cfg_for_unit`, `build_program_cfgs`) producing `CFGBlock` and `CFGEdge` models.
5. **`complexity.py`**: Deterministic Cyclomatic Complexity metrics (`compute_unit_complexity`, `analyze_complexity`).
6. **`suggestions.py`**: Non-mutating refactoring & optimization advice grounded strictly in verified findings (`generate_optimization_suggestions`).
7. **`report.py`**: UTF-8 JSON and Markdown report generators (`format_static_analysis_json`, `format_static_analysis_markdown`).

---

## 2. Finding Categories & Severity Definitions

| Category | Default Severity | Meaning |
|---|---|---|
| `UNUSED_VARIABLE` | `WARNING` / `INFO` | Local variable overwritten sequentially before read (`WARNING`), or assigned without any local read (`WARNING` inside `FUNCTION`, `INFO` inside `RULE` since rule variables become runtime outputs). |
| `UNUSED_PARAMETER` | `WARNING` | Declared function parameter never referenced inside the function body. |
| `UNUSED_FUNCTION` | `WARNING` | User-defined `FUNCTION` never invoked by any rule, global block, or other function. Built-ins (`ABS`, `MIN`, `MAX`, `ROUND`, `LENGTH`) and `RULE` entry points are excluded. |
| `UNREACHABLE_CODE` | `WARNING` | Statement appearing sequentially after an unconditional `RETURN` or an exhaustive terminating `IF / ELSE IF / ELSE`. |
| `DEAD_CODE` | `WARNING` | Branch or `WHILE` loop guarded by a constant boolean literal expression evaluating always to `FALSE` or `TRUE` (with unreachable fallback). |
| `COMPLEXITY` | `INFO` / `WARNING` | Cyclomatic complexity exceeding project-defined `Low` or `Moderate` bounds. |
| `CONTROL_FLOW` | `INFO` | Notable structural control-flow pattern such as a static recursive/cyclic function call chain. |
| `OPTIMIZATION_SUGGESTION` | `INFO` | Actionable, non-mutating recommendation derived from actual findings. |

Note: Static analysis findings (`ERROR`, `WARNING`, `INFO`) are kept strictly separate from compiler errors (`LexerError`, `ParserError`, `SemanticError`, `ExecutionError`).

---

## 3. Variable & Function Analysis Rules

- **Scope Isolation**: Each `RULE` and `FUNCTION` is analyzed independently; matching variable names across units do not mask unused assignments.
- **Evaluation Order**: In `AssignmentNode`, right-hand side expressions are traversed before recording left-hand side writes so self-updates like `x = x + 1` accurately record a read of `x`.
- **External Inputs**: Variables declared via `input_types` (`name: TYPE`) are marked `is_external_input=True` and are never reported as unused merely because their initial values come from the runtime environment.
- **Function Calls**: Recursive into nested expressions, conditional predicates, `WHILE` conditions, and argument lists.

---

## 4. Cyclomatic Complexity Metric & Project-Defined Thresholds

For each analyzed unit (`RULE`, `FUNCTION`, or `__global__`):

$$\text{Complexity} = 1 + N_{\text{IF}} + N_{\text{ELSE IF}} + N_{\text{WHILE}} \ (+ N_{\text{AND/OR}} \text{ when enabled})$$

- **Base Complexity**: `1`
- **Structural Decision Points** (always counted): `IF`, `ELSE IF`, `WHILE`
- **Boolean Operator Option**: `Count AND/OR in Complexity` (disabled by default; when enabled, counts each `AND` and `OR` short-circuit decision predicate)

### Project-Defined Classification Thresholds

These bounds are configurable in `ComplexityThresholds` and Static Analysis Studio (they are **project-defined thresholds**, not a universal industry mandate):

| Score Range (Default) | Classification |
|---|---|
| `1 – 5` | **Low** |
| `6 – 10` | **Moderate** |
| `11 – 20` | **High** |
| `> 20` | **Very High** |

---

## 5. Using Static Analysis Studio (`tabs[12]`)

1. Open or write a `.rf` file in the Playground or **🗂️ Project Workspace**.
2. Open the **🔬 Static Analysis** tab (`tabs[12]`) and optionally adjust complexity thresholds or **Validate Semantics First**.
3. Click **🔬 Run Static Analysis** (the VM is never executed).
4. Review:
   - **Code Quality Overview** metrics (including unused variables/functions, unreachable code, high-complexity count, average complexity)
   - **Findings Explorer** with keyword search, Severity/Category/Unit filters, sorting, **Finding Detail Card**, and **📍 Go to Line** editor navigation
   - **Complexity Heatmap & Band Distribution** charts (Altair) with peak-complexity unit highlight
   - **Function Fan-In / Fan-Out Dependency Matrix & Control-Flow Explorer** (bounded SVG/HTML flow graph capped at 24 blocks + Mermaid preview + block/edge tables)
   - **Grouped Optimization Suggestions** by category and severity
   - **Session Analysis History & Snapshot Comparison** (stable identity diffing for New/Resolved/Unchanged findings & complexity deltas, rejecting silent cross-file comparisons)
   - **Detailed Reports** (`.json` and `.md` downloads with timestamp, grouped summaries, suggestions & comparison diff, plus automatic fingerprint-matched inclusion in **📦 Export Studio**)

---

## 6. Known Limitations & Possible False Positives

- **Syntactic Dead-Branch Limit**: `DEAD_CODE` checks evaluate literal boolean expressions (`TRUE`, `FALSE`, `AND`, `OR`, `NOT`), not full symbolic arithmetic range solving (e.g., `IF x > 5 AND x < 3` is not flagged statically).
- **Rule Output Variables (`INFO`)**: Because variables assigned inside a `RULE` become visible VM outputs, an assigned rule variable with zero intra-rule reads emits an `INFO` notice rather than deleting or rejecting intentional outputs.
- **Loop Execution Assumption**: Static reachability assumes every `WHILE` loop could execute zero times, matching runtime semantics; statements after a `WHILE` containing `RETURN` are therefore kept reachable.
- **Straight-Line Overwrite Conservatism**: Overwrite-before-read checks clear pending straight-line state across conditional merges and loops to prevent false-positive warnings on valid accumulators or counters.

# Compiler Modules Guide

RuleFlow Compiler Studio organizes its seven compilation stages into **four major compiler modules**, supported by a cross-cutting **Diagnostics** package.

---

## Module 1: Lexical & Syntax Analysis

**Packages**: `ruleflow/lexer/`, `ruleflow/parser/`, `ruleflow/ast/`

### Lexical Analysis (`ruleflow/lexer/lexer.py`, `token_types.py`, `errors.py`)
- **`TokenType` (`Enum`)**: Defines keywords (`RULE`, `IF`, `THEN`, `ELSE`, `END`, `WHILE`, `DO`, `FUNCTION`, `RETURNS`, `RETURN`, `AND`, `OR`, `NOT`), identifiers/literals (`IDENTIFIER`, `INTEGER`, `DECIMAL`, `STRING`), operators (`PLUS`, `MINUS`, `MULTIPLY`, `DIVIDE`, `MODULO`, `EQUALS`, `NOT_EQUALS`, `LESS_THAN`, `GREATER_THAN`, `LESS_EQUAL`, `GREATER_EQUAL`, `ASSIGN`), delimiters (`LPAREN`, `RPAREN`, `COLON`, `COMMA`), and `EOF`.
- **`Token`**: Stores `type`, `value`, `line`, and `column`, plus `.to_dict()` for UI serialization.
- **`Lexer`**:
  - Skips whitespace (` \t\r\n`) and single-line comments (`//` and `#`) while updating line/column offsets.
  - Parses identifiers/keywords, integers, decimals (requiring at least one digit after `.`), and single/double-quoted strings with escapes (`\n`, `\t`, `\r`, `\\`, `\"`, `\'`).
  - Raises `LexerError` (with `DiagnosticCode.LEX_INVALID_CHAR`, `LEX_UNTERMINATED_STRING`, or `LEX_INVALID_NUMBER`) when invalid input is encountered.

### Syntax Analysis & AST (`ruleflow/parser/parser.py`, `errors.py`, `ruleflow/ast/nodes.py`)
- **`ASTNode` Hierarchy (`ruleflow/ast/nodes.py`)**:
  - `ProgramNode`, `RuleDeclarationNode`, `FunctionDeclarationNode`, `ParameterNode`, `ReturnStatementNode`
  - `IfStatementNode`, `ElseIfNode`, `WhileStatementNode`, `AssignmentNode`
  - `BinaryOpNode`, `UnaryOpNode`, `FunctionCallNode`, `IdentifierNode`, `LiteralNode`
  - Every AST node implements `.to_dict()` (JSON tree export) and `.pretty()` (indented AST viewer).
- **`Parser`**:
  - Implements recursive-descent parsing respecting operator precedence (`OR` → `AND` → `NOT` → relational → additive → multiplicative → unary → primary/calls).
  - Supports **multi-error recovery** (`recovery=True`): catches `ParserError` inside `parse()` and `parse_rule()`, records diagnostics into `DiagnosticReporter`, and calls `synchronize()` to advance to safe boundaries (`RULE`, `FUNCTION`, `IF`, `WHILE`, `RETURN`, `END`, `ELSE`, or `id = ...`).
  - Suggests keyword corrections when common mistakes occur (e.g., `THEN` instead of `DO` after `WHILE`).

---

## Module 2: Semantic Analysis & Type Checking

**Package**: `ruleflow/semantic/` (`analyzer.py`, `symbol_table.py`, `types.py`, `errors.py`)

### Data Types (`types.py`)
- `DataType` enum: `INTEGER`, `DECIMAL`, `STRING`, `BOOLEAN`, and `UNKNOWN` (used solely as an internal error-recovery sentinel to prevent cascading errors).
- `is_compatible_with()` enforces exact type matching except for `INTEGER` widening to `DECIMAL`.

### Symbol Tables (`symbol_table.py`)
- **`Symbol`**: Tracks `name`, `data_type`, `is_input`, `line`, and `column`.
- **`FunctionSymbol`**: Tracks `name`, `parameters` (`List[Tuple[str, DataType]]`), `return_type`, and source position.
- **`SymbolTable`**: Supports `.define()`, `.lookup()`, `.is_defined()`, `.copy()` (for isolated branch/loop checking), and `.to_dict()` (for Stage 3 UI tables).

### Semantic Validation (`analyzer.py`)
`SemanticAnalyzer` validates:
1. **Isolated Rule Scopes**: Each `RULE` gets a fresh `SymbolTable` seeded with declared external `input_types`.
2. **Type Inference & Checking**: Infers variable types on first assignment and rejects incompatible reassignments (`SEM002`).
3. **Definite Assignment Merging**:
   - `IF / ELSE IF / ELSE`: Clones the base symbol table per branch and merges variables present in *all* branches (including a final `ELSE`) back into the base scope.
   - `WHILE`: Clones the base table for the loop body and discards newly introduced loop-local symbols afterward, since a loop may execute zero times.
4. **User-Defined Functions**:
   - Rejects duplicate function names, built-in name collisions, duplicate parameters, unknown types, missing/multiple `RETURN` paths, and self/forward recursion.
   - Analyzes function bodies in an isolated `FUNCTION_<name>` symbol table.
5. **Static Division/Modulo by Zero**: `is_literal_zero()` catches `x / 0`, `x % 0.0`, `x / -0`, etc. at compile time.
6. **Recovery Without Cascades**: When `recovery=True`, `DataType.UNKNOWN` short-circuits downstream operator, condition, return, and call-argument type errors so root undefined-variable or unknown-function diagnostics are not obscured by secondary type errors.

---

## Module 3: Intermediate Code Generation & Optimization

**Packages**: `ruleflow/ir/`, `ruleflow/optimizer/`

### Intermediate Representation (`ruleflow/ir/instructions.py`, `ir_generator.py`)
`IRGenerator` converts the AST into linear Three-Address Code (TAC) instructions:

| Instruction Class | String Representation | Role |
|---|---|---|
| `Constant(value)` | Literal value (`42`, `'A'`, `True`) | Constant wrapper preserving strict Python `bool` vs `int` distinction |
| `AssignInstruction(target, source)` | `target = source` | Variable or temporary copy |
| `BinaryOpInstruction(target, op, left, right)` | `target = left op right` | Arithmetic, relational, and equality operations |
| `UnaryOpInstruction(target, op, operand)` | `target = op operand` | Unary `-`, `+`, `NOT` |
| `LabelInstruction(label)` | `LABEL L_1` | Jump destination |
| `JumpInstruction(target_label)` | `GOTO L_1` | Unconditional branch |
| `JumpIfFalseInstruction(cond, target_label)` | `IF_FALSE cond GOTO L_1` | Conditional jump on false |
| `JumpIfTrueInstruction(cond, target_label)` | `IF_TRUE cond GOTO L_1` | Conditional jump on true |
| `RuleBoundaryInstruction(name, is_start)` | `RULE_START` / `RULE_END` | Rule boundary marker |
| `FunctionBoundaryInstruction(name, params, is_start)` | `FUNC_START` / `FUNC_END` | Function boundary + parameter list |
| `FunctionCallInstruction(target, func_name, args)` | `target = CALL func(args)` | Built-in or user-defined function call |
| `ReturnInstruction(value)` | `RETURN value` | Returns value from active function frame |

Short-circuit `AND` / `OR` expressions emit `JumpIfFalseInstruction` / `JumpIfTrueInstruction` so the right-hand operand is skipped whenever the left-hand operand determines the outcome.

### Optimizer (`ruleflow/optimizer/optimizer.py`)
`Optimizer` (also exported as `IROptimizer`) deep-copies the raw IR list and runs up to 10 fixed-point iterations of three passes:
1. **Constant Propagation (`_pass_constant_propagation`)**: Replaces variable operands with known constants in straight-line blocks and clears `known_constants` conservatively at `LABEL`, `GOTO`, `IF_FALSE`, `IF_TRUE`, `RULE_START/END`, `FUNC_START/END`, and `RETURN`.
2. **Constant Folding (`_pass_constant_folding`)**: Statically evaluates binary ops, unary ops, and pure built-in calls (`ABS`, `MIN`, `MAX`, `ROUND`, `LENGTH`) on `Constant` operands, guarding against `bool`-as-`int` coercion and zero division/modulo.
3. **Dead Code Elimination (`_pass_dead_code_elimination`)**: Eliminates unused compiler temporaries (`t\d+`) and emits `OPT_DEAD_CODE` (`OPT001`) warnings via `DiagnosticReporter`, while strictly preserving named RuleFlow variables, user-defined function calls, control-flow instructions, and unsafe `/ 0` or `% 0` operations.

---

## Module 4: Code Generation & Rule Execution

**Packages**: `ruleflow/codegen/`, `ruleflow/execution/`

### Target Code Generation (`ruleflow/codegen/codegen.py`)
`CodeGenerator` validates and emits the final executable TAC instruction list (`generate()`) ready for virtual machine execution.

### Direct Execution Engine (`executor.py`, `interpreter.py`, `runtime.py`, `errors.py`)
- **`Executor`**:
  - Returns `ExecutionResult(status="ready", step_count=0)` immediately if `target_code` is empty.
  - Validates external inputs against `symbol_table` (`_validate_and_load_inputs`), rejecting missing required inputs, boolean-for-integer mismatches, or wrong types while widening `INTEGER` inputs to `float` when `DECIMAL` is expected.
- **`TACInterpreter`**:
  - Pre-indexes `LabelInstruction` positions (`label_map`) and `FunctionBoundaryInstruction` metadata (`function_map`).
  - Steps through instructions via program counter `pc`, tracking `step <= max_steps` (default `10,000`).
  - Manages user function calls via `call_stack` frames `(return_pc, target_var, caller_env, func_name)`, allocating a fresh isolated `RuntimeEnvironment` per call and popping back on `ReturnInstruction`.
  - Records formatted trace lines (`Step XXXX | PC XXX | ...`).
- **`RuntimeEnvironment`**:
  - Tracks `variables` and `input_names`.
  - Exposes `get_outputs()` (named RuleFlow variables excluding `t\d+` temporaries) and `snapshot()` (full deep copy).

### Standalone Python Target Generation (`ruleflow/python_codegen/generator.py`)
- **`PythonCodeGenerator`**:
  - Traverses semantically validated AST nodes (`ProgramNode`, `RuleDeclarationNode`, `FunctionDeclarationNode`, `IfStatementNode`, `WhileStatementNode`, expressions, calls, and literals) via a structured AST visitor without modifying original compiler state or using `eval()` / `exec()`.
  - Preserves operator precedence (including non-chained relational expressions), 4-space indentation, function scope isolation, and variable-vs-callable disambiguation (`_rf` suffixes on keyword/builtin/user-function collisions).
  - Emits self-contained `_rf_min`, `_rf_max`, `_rf_parse_bool`, and `_rf_check_step_limit` helpers only when those constructs appear in the AST, raising `PythonCodeGenerationError` (`GEN001`) with line/column metadata on unsupported nodes.

---

## Diagnostic Codes Reference (`ruleflow/diagnostics/codes.py`)

| Code | Constant Name | Phase | Meaning |
|---|---|---|---|
| `LEX001` | `LEX_INVALID_CHAR` | Lexical | Unrecognized character or standalone `!` |
| `LEX002` | `LEX_UNTERMINATED_STRING` | Lexical | Missing closing quote or EOF in escape |
| `LEX003` | `LEX_INVALID_NUMBER` | Lexical | Malformed numeric literal (e.g., `3.`) |
| `SYN001` | `SYN_UNEXPECTED_TOKEN` | Syntax | Unexpected token at current grammar rule |
| `SYN002` | `SYN_MISSING_TOKEN` | Syntax | Missing expected keyword, `:`, `(`, or `)` |
| `SYN003` | `SYN_INVALID_STATEMENT` | Syntax | Invalid statement structure |
| `SYN004` | `SYN_UNCLOSED_BLOCK` | Syntax | Block missing `END` |
| `SEM001` | `SEM_UNDEFINED_VARIABLE` | Semantic | Undefined variable usage |
| `SEM002` | `SEM_TYPE_MISMATCH` | Semantic | Incompatible operand or assignment type |
| `SEM003` | `SEM_DUPLICATE_DECLARATION` | Semantic | Duplicate function or parameter name |
| `SEM004` | `SEM_INVALID_RETURN` | Semantic | Invalid or misplaced `RETURN` |
| `SEM005` | `SEM_INVALID_FUNCTION_CALL` | Semantic | Unknown function or bad call signature |
| `SEM006` | `SEM_RECURSION_OR_CIRCULAR` | Semantic | Unsupported recursive call |
| `SEM007` | `SEM_ZERO_DIVISION_LITERAL` | Semantic | Literal division or modulo by zero |
| `SEM008` | `SEM_INDEFINITE_ASSIGNMENT` | Semantic | Variable not definitely assigned |
| `OPT001` | `OPT_DEAD_CODE` | Optimization | Unused temporary eliminated |
| `OPT002` | `OPT_CONSTANT_CONDITION` | Optimization | Constant condition notice |
| `GEN001` | `GEN_INTERNAL_ERROR` | Codegen | Internal code generation error |
| `RUN001` | `RUN_DIVISION_BY_ZERO` | Runtime | Runtime division or modulo by zero |
| `RUN002` | `RUN_STEP_LIMIT_EXCEEDED` | Runtime | Execution exceeded `max_steps` |
| `RUN003` | `RUN_UNDEFINED_VARIABLE` | Runtime | Runtime access to undefined variable |
| `RUN004` | `RUN_TYPE_ERROR` | Runtime | Runtime type constraint failure |

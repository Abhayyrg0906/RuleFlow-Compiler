# RuleFlow DSL Language Specification

This specification documents the exact syntax, lexical rules, type system, operators, statements, built-in functions, and verified examples implemented by **RuleFlow Compiler Studio**.

---

## 1. Lexical Structure

### Comments
Single-line comments are skipped by `Lexer` and may start with either `//` or `#`:
```ruleflow
// Single-line C-style comment
# Single-line hash comment
```

### Whitespace
Spaces (` `), tabs (`\t`), carriage returns (`\r`), and newlines (`\n`) separate tokens and advance line/column counters.

### Keywords
RuleFlow keywords are recognized in uppercase and lowercase aliases (`Lexer.KEYWORDS`):

| Keyword | Lowercase Alias | Purpose |
|---|---|---|
| `RULE` | `rule` | Starts a rule block |
| `IF` | `if` | Starts a conditional statement (and `ELSE IF`) |
| `THEN` | `then` | Terminates an `IF` or `ELSE IF` condition |
| `ELSE` | `else` | Starts an alternative branch (or `ELSE IF`) |
| `END` | `end` | Closes `RULE`, `IF`, `WHILE`, or `FUNCTION` blocks |
| `WHILE` | `while` | Starts a loop statement |
| `DO` | `do` | Terminates a `WHILE` condition |
| `FUNCTION` | `function` | Declares a user-defined function |
| `RETURNS` | `returns` | Specifies a function's return type |
| `RETURN` | `return` | Returns a value from a function |
| `AND` | `and` | Short-circuit logical conjunction |
| `OR` | `or` | Short-circuit logical disjunction |
| `NOT` | `not` | Logical negation |

### Identifiers
Identifiers start with an ASCII/Unicode alphabetic character or underscore (`_`), followed by zero or more alphanumeric characters or underscores:
- Examples: `score`, `gpa_2`, `_flag`, `StudentEligibility`
- Note: Data type names (`INTEGER`, `DECIMAL`, `STRING`, `BOOLEAN`) are lexed as `TokenType.IDENTIFIER` and resolved by `SemanticAnalyzer` (`DataType.from_value`).

### Literals

| Literal Type | Rule | Valid Examples | Invalid Examples |
|---|---|---|---|
| **Integer** | One or more decimal digits (`0-9`) | `0`, `42`, `50000` | — |
| **Decimal** | Digits, `.`, and **at least one digit** after `.` | `3.5`, `0.20`, `18.75` | `3.`, `.5`, `1.2.3` |
| **String** | Enclosed in `"..."` or `'...'` on a single line | `"Eligible"`, `'VIP'` | `"unclosed` |

Supported string escape sequences: `\n` (newline), `\t` (tab), `\r` (carriage return), `\\` (backslash), `\"` (double quote), `\'` (single quote). Unrecognized escapes preserve the escaped character.

---

## 2. Type System

RuleFlow uses four primitive types (`ruleflow.semantic.types.DataType`):

| DataType | Description | Widening / Compatibility |
|---|---|---|
| `INTEGER` | Whole numeric values | Compatible with `INTEGER`; widens to `DECIMAL` |
| `DECIMAL` | Floating-point numeric values | Compatible with `DECIMAL` and `INTEGER` |
| `STRING` | Character strings | Compatible only with `STRING` |
| `BOOLEAN` | Truth values (`True` / `False`) | Produced by comparisons, logical ops, or boolean external inputs |

### Type Rules
- **Variables**: Inferred on first assignment (e.g., `x = 10` defines `x: INTEGER`). Reassignment must remain type-compatible; assigning a `STRING` to an `INTEGER` variable raises `SemanticError` (`SEM002`).
- **True Division (`/`)**: Always returns `DECIMAL`, even when both operands are `INTEGER`.
- **Mixed Numeric Arithmetic (`+`, `-`, `*`, `%`)**: Mixing `INTEGER` and `DECIMAL` promotes the result to `DECIMAL`.
- **Boolean Strictness**: Booleans cannot be used in arithmetic (`+`, `-`, `*`, `/`, `%`) or relational ordering (`<`, `<=`, `>`, `>=`), nor compared to numbers (`==`, `!=`).

---

## 3. Operators & Precedence

Listed from **lowest** precedence to **highest** precedence (matching `Parser` recursive-descent levels):

| Precedence | Operators | Category | Operand Types | Result Type |
|---|---|---|---|---|
| 1 (lowest) | `OR` | Logical disjunction (short-circuit) | `BOOLEAN`, `BOOLEAN` | `BOOLEAN` |
| 2 | `AND` | Logical conjunction (short-circuit) | `BOOLEAN`, `BOOLEAN` | `BOOLEAN` |
| 3 | `NOT` | Logical negation (prefix unary) | `BOOLEAN` | `BOOLEAN` |
| 4 | `==`, `!=`, `<`, `<=`, `>`, `>=` | Equality & Relational | Compatible numeric/string/bool (`==`/`!=`); numeric (`<`/`<=`/`>`/`>=`) | `BOOLEAN` |
| 5 | `+`, `-` | Additive arithmetic | Numeric (`INTEGER` / `DECIMAL`) | `INTEGER` or `DECIMAL` |
| 6 | `*`, `/`, `%` | Multiplicative arithmetic | Numeric (`INTEGER` / `DECIMAL`) | `INTEGER` or `DECIMAL` (`/` always `DECIMAL`) |
| 7 | `+`, `-` | Unary arithmetic prefix | Numeric (`INTEGER` / `DECIMAL`) | Same as operand |
| 8 (highest) | `(expr)`, literals, identifiers, `func(args)` | Primary expressions | — | Expression type |

Static literal division/modulo by `0` or `0.0` (including `-0` / `+0`) is rejected during semantic analysis (`SemanticError`). Dynamic variable denominators equal to zero raise a runtime `ExecutionError`.

---

## 4. Formal EBNF Grammar

Derived directly from `ruleflow/parser/parser.py`:

```ebnf
program              ::= statement* EOF

statement            ::= function_declaration
                       | return_statement
                       | rule_declaration
                       | if_statement
                       | while_statement
                       | assignment

rule_declaration     ::= "RULE" IDENTIFIER [ ":" ] statement* [ "END" ]

if_statement         ::= "IF" expression "THEN" statement*
                         ( "ELSE" "IF" expression "THEN" statement* )*
                         [ "ELSE" statement* ]
                         "END"

while_statement      ::= "WHILE" expression "DO" statement* "END"

function_declaration ::= "FUNCTION" IDENTIFIER "(" [ parameter_list ] ")"
                         "RETURNS" IDENTIFIER ":" statement* "END"

parameter_list       ::= parameter ( "," parameter )*
parameter            ::= IDENTIFIER ":" IDENTIFIER
return_statement     ::= "RETURN" expression
assignment           ::= IDENTIFIER "=" expression

expression           ::= or_expr
or_expr              ::= and_expr ( "OR" and_expr )*
and_expr             ::= not_expr ( "AND" not_expr )*
not_expr             ::= "NOT" not_expr | relational_expr
relational_expr      ::= additive_expr ( ( "==" | "!=" | "<" | "<=" | ">" | ">=" ) additive_expr )*
additive_expr        ::= multiplicative_expr ( ( "+" | "-" ) multiplicative_expr )*
multiplicative_expr  ::= unary_expr ( ( "*" | "/" | "%" ) unary_expr )*
unary_expr           ::= ( "-" | "+" ) unary_expr | primary_expr
primary_expr         ::= INTEGER | DECIMAL | STRING
                       | IDENTIFIER "(" [ expression ( "," expression )* ] ")"
                       | IDENTIFIER
                       | "(" expression ")"
```

---

## 5. Scoping & Function Rules

1. **Rule Isolation**: Each `RULE` receives an isolated `SymbolTable` seeded with declared external `input_types`. Internal variables defined in one rule do not leak into subsequent rules.
2. **Branch Definite Assignment**: Variables introduced inside `IF / ELSE IF / ELSE` are only available after the `END` if assigned in **all** branches (including a final `ELSE`) with compatible types.
3. **Loop Definite Assignment**: Because a `WHILE` loop can run zero times, variables newly assigned only inside a loop body are not considered defined after `END`.
4. **Top-Level User Functions**:
   - Must be declared before they are called (declaration-order resolution).
   - Direct or mutual recursion is statically disallowed.
   - Names cannot collide with built-in functions (`ABS`, `MIN`, `MAX`, `ROUND`, `LENGTH`) or existing user functions.
   - Must have a non-empty body terminating with a single `RETURN` statement as the final statement.
   - Execute in an isolated local scope and runtime frame; rule variables are not accessible unless passed as arguments.

---

## 6. Built-In Functions

| Function | Arguments | Return Type | Behavior |
|---|---|---|---|
| `ABS(value)` | 1 numeric (`INTEGER` or `DECIMAL`) | Matches argument type | Returns `abs(value)` |
| `MIN(a, b)` | 2 numeric arguments | `DECIMAL` if either is `DECIMAL`, else `INTEGER` | Returns `min(a, b)` |
| `MAX(a, b)` | 2 numeric arguments | `DECIMAL` if either is `DECIMAL`, else `INTEGER` | Returns `max(a, b)` |
| `ROUND(value)` | 1 numeric (`INTEGER` or `DECIMAL`) | `INTEGER` | Returns `int(round(value))` |
| `LENGTH(text)` | 1 `STRING` argument | `INTEGER` | Returns `len(text)` |

---

## 7. Verified Examples (From `examples/`)

### Basic Rule & `IF / ELSE` (`examples/hello_rule.rf`, `examples/student_eligibility.rf`)
```ruleflow
// RuleFlow Student Eligibility Rule
RULE StudentEligibility:
    IF gpa >= 3.5 AND attendance >= 75 THEN
        status = "Eligible"
    ELSE
        status = "Not Eligible"
    END
```
*External inputs*: `gpa: DECIMAL`, `attendance: INTEGER`.

### Multi-Branch `ELSE IF` (`examples/grade_evaluation.rf`)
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
*External input*: `marks: INTEGER`.

### `WHILE` Loop (`examples/while_loop.rf`)
```ruleflow
RULE Countdown:
    count = 5
    total = 0

    WHILE count > 0 DO
        total = total + count
        count = count - 1
    END

    result = total
END
```

### Built-In Functions (`examples/builtin_functions.rf`)
```ruleflow
RULE BuiltinFunctionsDemo:
    abs_val = ABS(-42)
    min_val = MIN(score, 100)
    max_val = MAX(score, 0)
    rounded_rate = ROUND(tax_rate)
    name_len = LENGTH(student_name)
    combined = ABS(min_val - max_val) + ROUND(12.7)
END
```
*External inputs*: `score: INTEGER`, `tax_rate: DECIMAL`, `student_name: STRING`.

### User-Defined Functions (`examples/user_defined_functions.rf`)
```ruleflow
FUNCTION CalculateBonus(salary: DECIMAL, percentage: DECIMAL) RETURNS DECIMAL:
    bonus = salary * percentage / 100
    RETURN bonus
END

FUNCTION CalculateSquare(number: INTEGER) RETURNS INTEGER:
    result = number * number
    RETURN result
END

RULE EmployeeSalary:
    salary = 50000
    bonus = CalculateBonus(salary, 10)
    square = CalculateSquare(8)
    final_salary = salary + bonus
END
```

### Optimization Showcase (`examples/arithmetic_folding.rf`)
```ruleflow
RULE Calculation:
    result = 10 + 20 * 2
    base = 100
    total = base + 50
END
```
Compiles from 8 raw TAC instructions down to 5 optimized TAC instructions (`result = 50`, `base = 100`, `total = 150`).

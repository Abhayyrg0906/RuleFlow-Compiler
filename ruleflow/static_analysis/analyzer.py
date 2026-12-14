"""Main non-mutating Static Analysis orchestrator operating on ASTs and compiler checks."""

from __future__ import annotations

from datetime import datetime
from typing import Dict, List, Optional, Set

from ruleflow.ast.nodes import ProgramNode
from ruleflow.lexer import Lexer, LexerError
from ruleflow.parser import Parser, ParserError
from ruleflow.semantic import SemanticAnalyzer, SemanticError
from ruleflow.testing.engine import compute_source_fingerprint

from .complexity import analyze_complexity
from .control_flow import build_program_cfgs
from .function_analysis import analyze_functions
from .models import ComplexityThresholds, StaticAnalysisResult, StaticFinding
from .suggestions import generate_optimization_suggestions
from .unreachable_analysis import analyze_unreachability_and_dead_code
from .variable_analysis import analyze_variables


class StaticAnalyzerEngine:
    """Runs non-executing static analysis passes over RuleFlow DSL source or ASTs."""

    def __init__(
        self,
        thresholds: Optional[ComplexityThresholds] = None,
        include_boolean_operators_in_complexity: bool = False,
    ) -> None:
        self.thresholds = thresholds or ComplexityThresholds()
        self.include_boolean_operators_in_complexity = include_boolean_operators_in_complexity

    def analyze_ast(
        self,
        ast: ProgramNode,
        source_filename: str = "custom_rule.rf",
        input_types: Optional[Dict[str, str]] = None,
        source_fingerprint: str = "",
        project_name: str = "Standalone",
        timestamp: Optional[datetime] = None,
    ) -> StaticAnalysisResult:
        """Execute all static analysis passes on an already-parsed ProgramNode AST."""
        external_names: Set[str] = {str(k).strip() for k in (input_types or {}).keys() if str(k).strip()}
        ts_str = (timestamp or datetime.now()).strftime("%Y-%m-%d %H:%M:%S")

        var_records, var_findings = analyze_variables(ast, external_inputs=external_names)
        unreach_findings = analyze_unreachability_and_dead_code(ast)
        fn_records, call_edges, fn_findings = analyze_functions(ast)
        cfgs = build_program_cfgs(ast)
        comp_metrics, comp_findings = analyze_complexity(
            ast,
            thresholds=self.thresholds,
            include_boolean_operators=self.include_boolean_operators_in_complexity,
        )

        primary_findings: List[StaticFinding] = [
            *unreach_findings,
            *var_findings,
            *fn_findings,
            *comp_findings,
        ]
        suggestions = generate_optimization_suggestions(
            primary_findings,
            complexity_metrics=comp_metrics,
            thresholds=self.thresholds,
        )
        all_findings = primary_findings + suggestions
        all_findings.sort(
            key=lambda f: (
                f.line if f.line is not None else 10**9,
                f.column if f.column is not None else 10**9,
                f.finding_id,
            )
        )

        return StaticAnalysisResult(
            status="passed",
            source_filename=source_filename,
            source_fingerprint=source_fingerprint,
            analyzed_units_count=len(cfgs),
            findings=all_findings,
            variables=var_records,
            functions=fn_records,
            call_edges=call_edges,
            cfgs=cfgs,
            complexity_metrics=comp_metrics,
            thresholds=self.thresholds,
            project_name=project_name,
            timestamp=ts_str,
        )

    def analyze_source(
        self,
        source_code: str,
        input_types: Optional[Dict[str, str]] = None,
        source_filename: str = "custom_rule.rf",
        strict_semantics: bool = True,
        project_name: str = "Standalone",
        timestamp: Optional[datetime] = None,
    ) -> StaticAnalysisResult:
        """Lex, parse, optionally semantic-check, and statically analyze *source_code*."""
        clean_source = source_code or ""
        fp = compute_source_fingerprint(clean_source, input_types)
        ts_str = (timestamp or datetime.now()).strftime("%Y-%m-%d %H:%M:%S")

        if not clean_source.strip():
            return StaticAnalysisResult(
                status="blocked",
                source_filename=source_filename,
                source_fingerprint=fp,
                compile_error_stage="Source Code",
                compile_error_message="Source code is empty. Enter RuleFlow DSL code to run static analysis.",
                project_name=project_name,
                timestamp=ts_str,
            )

        try:
            tokens = Lexer(clean_source).tokenize()
        except LexerError as err:
            return StaticAnalysisResult(
                status="blocked",
                source_filename=source_filename,
                source_fingerprint=fp,
                compile_error_stage="Lexical Analysis",
                compile_error_message=str(err),
                compile_diagnostics=[err.diagnostic.to_dict()] if getattr(err, "diagnostic", None) else [],
                project_name=project_name,
                timestamp=ts_str,
            )

        try:
            ast_root = Parser(tokens, source_code=clean_source, recovery=True).parse()
        except ParserError as err:
            diags = getattr(err, "diagnostics", None) or ([err.diagnostic] if getattr(err, "diagnostic", None) else [])
            return StaticAnalysisResult(
                status="blocked",
                source_filename=source_filename,
                source_fingerprint=fp,
                compile_error_stage="Syntax Analysis",
                compile_error_message=str(err),
                compile_diagnostics=[d.to_dict() for d in diags],
                project_name=project_name,
                timestamp=ts_str,
            )

        if strict_semantics:
            try:
                SemanticAnalyzer(
                    ast_root,
                    input_types=input_types,
                    source_code=clean_source,
                    recovery=True,
                ).analyze()
            except SemanticError as err:
                diags = getattr(err, "diagnostics", None) or ([err.diagnostic] if getattr(err, "diagnostic", None) else [])
                return StaticAnalysisResult(
                    status="blocked",
                    source_filename=source_filename,
                    source_fingerprint=fp,
                    compile_error_stage="Semantic Analysis",
                    compile_error_message=str(err),
                    compile_diagnostics=[d.to_dict() for d in diags],
                    project_name=project_name,
                    timestamp=ts_str,
                )

        return self.analyze_ast(
            ast_root,
            source_filename=source_filename,
            input_types=input_types,
            source_fingerprint=fp,
            project_name=project_name,
            timestamp=timestamp,
        )

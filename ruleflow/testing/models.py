"""Data models for RuleFlow Compiler Studio Testing Lab."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional


class TestStatus(str, Enum):
    """Execution outcome status for an individual compiler test case."""

    __test__ = False

    PASS = "PASS"
    FAIL = "FAIL"
    ERROR = "ERROR"
    SKIPPED = "SKIPPED"


@dataclass
class TestCase:
    """User-defined test case bound to a RuleFlow program source fingerprint."""

    __test__ = False

    id: str
    name: str
    inputs: Dict[str, Any] = field(default_factory=dict)
    expected_outputs: Dict[str, Any] = field(default_factory=dict)
    description: str = ""
    enabled: bool = True
    source_fingerprint: str = ""
    raw_inputs_text: str = ""
    raw_expected_text: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "inputs": dict(self.inputs),
            "expected_outputs": dict(self.expected_outputs),
            "description": self.description,
            "enabled": self.enabled,
            "source_fingerprint": self.source_fingerprint,
            "raw_inputs_text": self.raw_inputs_text,
            "raw_expected_text": self.raw_expected_text,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "TestCase":
        return cls(
            id=str(data.get("id", "")),
            name=str(data.get("name", "Unnamed Test")),
            inputs=dict(data.get("inputs") or {}),
            expected_outputs=dict(data.get("expected_outputs") or {}),
            description=str(data.get("description") or ""),
            enabled=bool(data.get("enabled", True)),
            source_fingerprint=str(data.get("source_fingerprint") or ""),
            raw_inputs_text=str(data.get("raw_inputs_text") or ""),
            raw_expected_text=str(data.get("raw_expected_text") or ""),
        )


@dataclass
class TestCaseResult:
    """Result record produced by executing one TestCase against the compiler & VM."""

    __test__ = False

    test_id: str
    test_name: str
    status: TestStatus
    inputs: Dict[str, Any] = field(default_factory=dict)
    expected_outputs: Dict[str, Any] = field(default_factory=dict)
    actual_outputs: Dict[str, Any] = field(default_factory=dict)
    execution_time_ms: float = 0.0
    compilation_status: str = "NOT EXECUTED"
    execution_status: str = "NOT EXECUTED"
    error_category: Optional[str] = None
    error_summary: str = ""
    error_details: str = ""
    diagnostics: List[Any] = field(default_factory=list)
    mismatches: List[Dict[str, Any]] = field(default_factory=list)


@dataclass
class BatchTestSuiteResult:
    """Aggregated summary across an executed batch of TestCases."""

    source_filename: str
    source_fingerprint: str
    total: int
    passed: int
    failed: int
    errors: int
    skipped: int
    pass_percentage: float
    results: List[TestCaseResult] = field(default_factory=list)
    halted_early: bool = False

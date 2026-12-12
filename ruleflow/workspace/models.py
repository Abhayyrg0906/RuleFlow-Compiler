"""Data models and exception hierarchy for RuleFlow Compiler Studio workspace persistence."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

WORKSPACE_SCHEMA_VERSION = 1
DEFAULT_PROJECT_FILE = "main.rf"
VALID_INPUT_TYPES = frozenset({"INTEGER", "DECIMAL", "STRING", "BOOLEAN"})


def utc_now_iso() -> str:
    """Return the current UTC timestamp formatted as an ISO-8601 string."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


class WorkspaceError(Exception):
    """Base exception for workspace persistence and archive operations."""


class WorkspaceValidationError(WorkspaceError):
    """Raised when a project name, filename, or configuration payload is invalid."""


class WorkspaceNotFoundError(WorkspaceError):
    """Raised when a requested project, source file, or configuration does not exist."""


class WorkspaceConflictError(WorkspaceError):
    """Raised when creating or renaming collides with an existing project or file."""


class MalformedWorkspaceError(WorkspaceError):
    """Raised when persisted JSON metadata is corrupt or has an incompatible schema."""


class ArchiveSecurityError(WorkspaceError):
    """Raised when an imported ZIP archive violates safety, path, or size constraints."""


@dataclass
class InputConfiguration:
    """Named input variable types and runtime values persisted per project."""

    id: str
    name: str
    input_types: Dict[str, str] = field(default_factory=dict)
    runtime_values: Dict[str, Any] = field(default_factory=dict)
    raw_inputs_text: str = ""
    raw_values_text: str = ""
    created_at: str = field(default_factory=utc_now_iso)
    updated_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> Dict[str, Any]:
        """Serialize this input configuration to a JSON-compatible dictionary."""
        return {
            "id": str(self.id),
            "name": str(self.name),
            "input_types": dict(self.input_types),
            "runtime_values": dict(self.runtime_values),
            "raw_inputs_text": str(self.raw_inputs_text),
            "raw_values_text": str(self.raw_values_text),
            "created_at": str(self.created_at),
            "updated_at": str(self.updated_at),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "InputConfiguration":
        """Reconstruct and validate an InputConfiguration from a JSON object."""
        if not isinstance(data, dict):
            raise MalformedWorkspaceError("Input configuration entry must be a JSON object.")

        config_id = str(data.get("id", "")).strip()
        name = str(data.get("name", "")).strip()
        if not config_id or not name:
            raise MalformedWorkspaceError("Input configuration requires non-empty 'id' and 'name'.")

        raw_types = data.get("input_types", {})
        if not isinstance(raw_types, dict):
            raise MalformedWorkspaceError("Input configuration 'input_types' must be an object.")
        cleaned_types: Dict[str, str] = {}
        for var_name, var_type in raw_types.items():
            clean_var = str(var_name).strip()
            clean_type = str(var_type).strip().upper()
            if not clean_var or clean_type not in VALID_INPUT_TYPES:
                raise WorkspaceValidationError(
                    f"Unsupported input type '{var_type}' for variable '{var_name}'."
                )
            cleaned_types[clean_var] = clean_type

        raw_vals = data.get("runtime_values", {})
        if not isinstance(raw_vals, dict):
            raise MalformedWorkspaceError("Input configuration 'runtime_values' must be an object.")

        now_iso = utc_now_iso()
        return cls(
            id=config_id,
            name=name,
            input_types=cleaned_types,
            runtime_values=dict(raw_vals),
            raw_inputs_text=str(data.get("raw_inputs_text", "")),
            raw_values_text=str(data.get("raw_values_text", "")),
            created_at=str(data.get("created_at") or now_iso),
            updated_at=str(data.get("updated_at") or now_iso),
        )


@dataclass
class ProjectManifest:
    """Persistent metadata manifest stored in a project's project.json file."""

    project_id: str
    name: str
    description: str = ""
    created_at: str = field(default_factory=utc_now_iso)
    last_modified: str = field(default_factory=utc_now_iso)
    last_opened: str = field(default_factory=utc_now_iso)
    source_files: List[str] = field(default_factory=lambda: [DEFAULT_PROJECT_FILE])
    active_file: str = DEFAULT_PROJECT_FILE
    active_input_config_id: Optional[str] = None
    input_configs: List[InputConfiguration] = field(default_factory=list)
    schema_version: int = WORKSPACE_SCHEMA_VERSION

    def to_dict(self) -> Dict[str, Any]:
        """Serialize the project manifest to a JSON-compatible dictionary."""
        return {
            "schema_version": int(self.schema_version),
            "project_id": str(self.project_id),
            "name": str(self.name),
            "description": str(self.description),
            "created_at": str(self.created_at),
            "last_modified": str(self.last_modified),
            "last_opened": str(self.last_opened),
            "source_files": list(self.source_files),
            "active_file": str(self.active_file),
            "active_input_config_id": self.active_input_config_id,
            "input_configs": [cfg.to_dict() for cfg in self.input_configs],
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ProjectManifest":
        """Reconstruct and validate a ProjectManifest from parsed JSON."""
        if not isinstance(data, dict):
            raise MalformedWorkspaceError("Project manifest must be a JSON object.")

        schema_version = data.get("schema_version", WORKSPACE_SCHEMA_VERSION)
        if not isinstance(schema_version, int) or schema_version > WORKSPACE_SCHEMA_VERSION or schema_version < 1:
            raise MalformedWorkspaceError(
                f"Unsupported project manifest schema_version: {schema_version!r}."
            )

        project_id = str(data.get("project_id", "")).strip()
        name = str(data.get("name", "")).strip()
        if not project_id or not name:
            raise MalformedWorkspaceError("Project manifest must include non-empty 'project_id' and 'name'.")

        raw_files = data.get("source_files", [])
        if not isinstance(raw_files, list) or not all(isinstance(item, str) for item in raw_files):
            raise MalformedWorkspaceError("Project manifest 'source_files' must be a list of filenames.")

        raw_configs = data.get("input_configs", [])
        if not isinstance(raw_configs, list):
            raise MalformedWorkspaceError("Project manifest 'input_configs' must be a list.")
        configs = [InputConfiguration.from_dict(item) for item in raw_configs]

        active_file = str(data.get("active_file", "")).strip()
        if not active_file and raw_files:
            active_file = raw_files[0]

        active_cfg_id = data.get("active_input_config_id")
        if active_cfg_id is not None:
            active_cfg_id = str(active_cfg_id).strip() or None

        now_iso = utc_now_iso()
        return cls(
            project_id=project_id,
            name=name,
            description=str(data.get("description", "")),
            created_at=str(data.get("created_at") or now_iso),
            last_modified=str(data.get("last_modified") or now_iso),
            last_opened=str(data.get("last_opened") or now_iso),
            source_files=list(raw_files),
            active_file=active_file or DEFAULT_PROJECT_FILE,
            active_input_config_id=active_cfg_id,
            input_configs=configs,
            schema_version=schema_version,
        )


@dataclass
class WorkspaceIndex:
    """Workspace-level index tracking recently opened projects."""

    schema_version: int = WORKSPACE_SCHEMA_VERSION
    recent_project_ids: List[str] = field(default_factory=list)
    last_active_project_id: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        """Serialize workspace index metadata."""
        return {
            "schema_version": int(self.schema_version),
            "recent_project_ids": list(self.recent_project_ids),
            "last_active_project_id": self.last_active_project_id,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "WorkspaceIndex":
        """Reconstruct a WorkspaceIndex from JSON, tolerating missing optional fields."""
        if not isinstance(data, dict):
            raise MalformedWorkspaceError("Workspace index must be a JSON object.")
        raw_recent = data.get("recent_project_ids", [])
        if not isinstance(raw_recent, list):
            raise MalformedWorkspaceError("Workspace index 'recent_project_ids' must be a list.")
        recent_ids = [str(item).strip() for item in raw_recent if isinstance(item, str) and item.strip()]
        last_active = data.get("last_active_project_id")
        if last_active is not None:
            last_active = str(last_active).strip() or None
        return cls(
            schema_version=int(data.get("schema_version", WORKSPACE_SCHEMA_VERSION)),
            recent_project_ids=recent_ids,
            last_active_project_id=last_active,
        )


@dataclass
class ProjectSummary:
    """Summary entry returned when listing projects in the workspace."""

    project_id: str
    name: str
    description: str
    created_at: str
    last_modified: str
    last_opened: str
    file_count: int
    test_case_count: int
    input_config_count: int
    active_file: str
    is_corrupted: bool = False
    error_message: str = ""

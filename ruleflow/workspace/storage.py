"""Persistent local workspace manager with atomic disk writes and strict path safety."""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ruleflow.testing import TestCase, parse_key_value_assignments, validate_inputs_against_types

from .models import (
    DEFAULT_PROJECT_FILE,
    InputConfiguration,
    MalformedWorkspaceError,
    ProjectManifest,
    ProjectSummary,
    VALID_INPUT_TYPES,
    WORKSPACE_SCHEMA_VERSION,
    WorkspaceConflictError,
    WorkspaceError,
    WorkspaceIndex,
    WorkspaceNotFoundError,
    WorkspaceValidationError,
    utc_now_iso,
)

WORKSPACE_INDEX_FILENAME = "workspace_index.json"
PROJECT_MANIFEST_FILENAME = "project.json"
PROJECT_TESTS_FILENAME = "tests.json"
PROJECT_SOURCES_DIRNAME = "sources"

MAX_PROJECT_NAME_LENGTH = 80
MAX_FILENAME_LENGTH = 100
MAX_RECENT_PROJECTS = 10

_PROJECT_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{1,79}$")
_SAFE_FILENAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*\.rf$")
_SAFE_PROJECT_NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.()-]*$")
_WINDOWS_RESERVED_STEMS = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *{f"COM{i}" for i in range(1, 10)},
        *{f"LPT{i}" for i in range(1, 10)},
    }
)

DEFAULT_STARTER_SOURCE = (
    "// RuleFlow Project Starter File\n"
    "RULE EvaluateApplicant:\n"
    "    IF score >= 75 THEN\n"
    '        status = "Approved"\n'
    "    ELSE\n"
    '        status = "Needs Review"\n'
    "    END\n"
    "END\n"
)


def atomic_write_text(target: Path, content: str, encoding: str = "utf-8") -> None:
    """Atomically write UTF-8 text to *target* via a same-directory temp file."""
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Optional[Path] = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding=encoding,
            newline="\n",
            dir=target.parent,
            prefix=f".{target.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            tmp_path = Path(handle.name)
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, target)
    except Exception:
        if tmp_path is not None and tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def atomic_write_json(target: Path, payload: Dict[str, Any]) -> None:
    """Atomically serialize a dictionary as formatted UTF-8 JSON."""
    serialized = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    atomic_write_text(target, serialized, encoding="utf-8")


def validate_project_name(name: str) -> str:
    """Validate and normalize a human-readable project name."""
    if not isinstance(name, str):
        raise WorkspaceValidationError("Project name must be a string.")
    cleaned = " ".join(name.strip().split())
    if not cleaned:
        raise WorkspaceValidationError("Project name cannot be empty.")
    if len(cleaned) > MAX_PROJECT_NAME_LENGTH:
        raise WorkspaceValidationError(
            f"Project name cannot exceed {MAX_PROJECT_NAME_LENGTH} characters."
        )
    if any(ch in cleaned for ch in ("/", "\\", ":", "\x00", "<", ">", '"', "|", "?", "*")):
        raise WorkspaceValidationError("Project name contains invalid filesystem characters.")
    if ".." in cleaned:
        raise WorkspaceValidationError("Project name cannot contain '..'.")
    if not _SAFE_PROJECT_NAME_PATTERN.match(cleaned):
        raise WorkspaceValidationError(
            "Project name must start with a letter or digit and use only letters, numbers, spaces, '_', '-', or '.'."
        )
    if Path(cleaned).stem.upper() in _WINDOWS_RESERVED_STEMS:
        raise WorkspaceValidationError(f"'{cleaned}' is a reserved system name.")
    return cleaned


def validate_rf_filename(filename: str) -> str:
    """Validate a `.rf` source filename inside a project (no subdirectories or traversal)."""
    if not isinstance(filename, str):
        raise WorkspaceValidationError("Source filename must be a string.")
    cleaned = filename.strip()
    if not cleaned:
        raise WorkspaceValidationError("Source filename cannot be empty.")
    if not cleaned.lower().endswith(".rf"):
        cleaned = f"{cleaned}.rf"
    elif not cleaned.endswith(".rf"):
        cleaned = cleaned[:-3] + ".rf"

    if len(cleaned) > MAX_FILENAME_LENGTH:
        raise WorkspaceValidationError(
            f"Source filename cannot exceed {MAX_FILENAME_LENGTH} characters."
        )
    if any(sep in cleaned for sep in ("/", "\\", ":", "\x00")) or ".." in cleaned:
        raise WorkspaceValidationError("Source filename cannot include paths or traversal tokens.")
    if not _SAFE_FILENAME_PATTERN.match(cleaned):
        raise WorkspaceValidationError(
            "Source filename must start with a letter or digit, contain only [A-Za-z0-9._-], and end with '.rf'."
        )
    stem = cleaned[:-3]
    if not stem or stem.endswith(".") or stem.upper() in _WINDOWS_RESERVED_STEMS:
        raise WorkspaceValidationError(f"Invalid source filename '{cleaned}'.")
    return cleaned


def _slugify_project_id(name: str) -> str:
    """Generate a deterministic-format unique project directory ID."""
    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    if not slug:
        slug = "project"
    slug = slug[:40].rstrip("_") or "project"
    suffix = uuid.uuid4().hex[:8]
    candidate = f"{slug}_{suffix}"
    if not candidate[0].isalnum():
        candidate = f"p_{candidate}"
    return candidate


def _ensure_within_directory(base: Path, target: Path) -> Path:
    """Resolve both paths and assert *target* stays strictly inside *base*."""
    resolved_base = base.resolve()
    resolved_target = target.resolve()
    if resolved_target == resolved_base or not resolved_target.is_relative_to(resolved_base):
        raise WorkspaceValidationError(
            f"Resolved path '{resolved_target}' escapes allowed directory '{resolved_base}'."
        )
    return resolved_target


class WorkspaceManager:
    """Server-side local storage controller for RuleFlow Studio projects."""

    def __init__(self, root_dir: Optional[Path] = None) -> None:
        if root_dir is None:
            env_dir = os.environ.get("RULEFLOW_WORKSPACE_DIR", "").strip()
            root_dir = Path(env_dir) if env_dir else Path(__file__).resolve().parents[2] / "workspace"
        self.root_dir = Path(root_dir)
        self.root_dir.mkdir(parents=True, exist_ok=True)
        self.index_path = self.root_dir / WORKSPACE_INDEX_FILENAME

    # ------------------------------------------------------------------
    # Internal path helpers
    # ------------------------------------------------------------------

    def _project_dir(self, project_id: str) -> Path:
        if not isinstance(project_id, str) or not _PROJECT_ID_PATTERN.match(project_id.strip()):
            raise WorkspaceValidationError(f"Invalid project ID '{project_id}'.")
        return _ensure_within_directory(self.root_dir, self.root_dir / project_id.strip())

    def _manifest_path(self, project_id: str) -> Path:
        return self._project_dir(project_id) / PROJECT_MANIFEST_FILENAME

    def _tests_path(self, project_id: str) -> Path:
        return self._project_dir(project_id) / PROJECT_TESTS_FILENAME

    def _sources_dir(self, project_id: str) -> Path:
        return self._project_dir(project_id) / PROJECT_SOURCES_DIRNAME

    def _source_file_path(self, project_id: str, filename: str) -> Path:
        safe_name = validate_rf_filename(filename)
        sources_dir = self._sources_dir(project_id)
        return _ensure_within_directory(sources_dir, sources_dir / safe_name)

    def _read_json_file(self, path: Path, context_label: str) -> Dict[str, Any]:
        if not path.exists():
            raise WorkspaceNotFoundError(f"{context_label} was not found at '{path.name}'.")
        try:
            raw_text = path.read_text(encoding="utf-8")
            parsed = json.loads(raw_text)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise MalformedWorkspaceError(f"Failed to read {context_label}: {exc}") from exc
        if not isinstance(parsed, dict):
            raise MalformedWorkspaceError(f"{context_label} must contain a JSON object.")
        return parsed

    def _load_index(self) -> WorkspaceIndex:
        if not self.index_path.exists():
            return WorkspaceIndex()
        try:
            data = self._read_json_file(self.index_path, "workspace index")
            return WorkspaceIndex.from_dict(data)
        except MalformedWorkspaceError:
            return WorkspaceIndex()

    def _save_index(self, index: WorkspaceIndex) -> None:
        atomic_write_json(self.index_path, index.to_dict())

    def _record_recent(self, project_id: str, set_active: bool = True) -> None:
        index = self._load_index()
        updated = [project_id] + [pid for pid in index.recent_project_ids if pid != project_id]
        # Prune IDs whose project directory no longer exists
        existing = [pid for pid in updated if (self.root_dir / pid).is_dir()]
        index.recent_project_ids = existing[:MAX_RECENT_PROJECTS]
        if set_active:
            index.last_active_project_id = project_id
        self._save_index(index)

    def _remove_from_index(self, project_id: str) -> None:
        index = self._load_index()
        index.recent_project_ids = [pid for pid in index.recent_project_ids if pid != project_id]
        if index.last_active_project_id == project_id:
            index.last_active_project_id = index.recent_project_ids[0] if index.recent_project_ids else None
        self._save_index(index)

    def _save_manifest(self, manifest: ProjectManifest) -> None:
        atomic_write_json(self._manifest_path(manifest.project_id), manifest.to_dict())

    def _assert_unique_project_name(self, name: str, exclude_project_id: Optional[str] = None) -> None:
        normalized = name.strip().lower()
        for summary in self.list_projects(include_corrupted=False):
            if exclude_project_id and summary.project_id == exclude_project_id:
                continue
            if summary.name.strip().lower() == normalized:
                raise WorkspaceConflictError(f"A project named '{name}' already exists.")

    def suggest_unique_project_name(self, base_name: str) -> str:
        """Return a non-colliding project name derived from *base_name*."""
        cleaned = validate_project_name(base_name)
        existing_names = {p.name.strip().lower() for p in self.list_projects(include_corrupted=False)}
        if cleaned.lower() not in existing_names:
            return cleaned
        suffix_num = 2
        while True:
            suffix = f" ({suffix_num})"
            stem = cleaned[: MAX_PROJECT_NAME_LENGTH - len(suffix)].rstrip()
            candidate = validate_project_name(f"{stem}{suffix}")
            if candidate.lower() not in existing_names:
                return candidate
            suffix_num += 1

    # ------------------------------------------------------------------
    # Project CRUD & Discovery
    # ------------------------------------------------------------------

    def list_projects(self, include_corrupted: bool = True) -> List[ProjectSummary]:
        """List all persisted projects ordered by last_modified descending."""
        summaries: List[ProjectSummary] = []
        if not self.root_dir.exists():
            return summaries

        for entry in sorted(self.root_dir.iterdir(), key=lambda p: p.name.lower()):
            if not entry.is_dir() or entry.name.startswith("."):
                continue
            manifest_path = entry / PROJECT_MANIFEST_FILENAME
            if not manifest_path.exists():
                if include_corrupted:
                    summaries.append(
                        ProjectSummary(
                            project_id=entry.name,
                            name=entry.name,
                            description="",
                            created_at="",
                            last_modified="",
                            last_opened="",
                            file_count=0,
                            test_case_count=0,
                            input_config_count=0,
                            active_file="",
                            is_corrupted=True,
                            error_message="Missing project.json manifest.",
                        )
                    )
                continue

            try:
                manifest_data = self._read_json_file(manifest_path, f"manifest for '{entry.name}'")
                manifest = ProjectManifest.from_dict(manifest_data)
                test_count = 0
                tests_path = entry / PROJECT_TESTS_FILENAME
                if tests_path.exists():
                    try:
                        tests_data = self._read_json_file(tests_path, f"tests for '{entry.name}'")
                        raw_cases = tests_data.get("test_cases", [])
                        if isinstance(raw_cases, list):
                            test_count = len(raw_cases)
                    except MalformedWorkspaceError:
                        test_count = 0

                summaries.append(
                    ProjectSummary(
                        project_id=manifest.project_id,
                        name=manifest.name,
                        description=manifest.description,
                        created_at=manifest.created_at,
                        last_modified=manifest.last_modified,
                        last_opened=manifest.last_opened,
                        file_count=len(manifest.source_files),
                        test_case_count=test_count,
                        input_config_count=len(manifest.input_configs),
                        active_file=manifest.active_file,
                    )
                )
            except WorkspaceError as exc:
                if include_corrupted:
                    summaries.append(
                        ProjectSummary(
                            project_id=entry.name,
                            name=entry.name,
                            description="",
                            created_at="",
                            last_modified="",
                            last_opened="",
                            file_count=0,
                            test_case_count=0,
                            input_config_count=0,
                            active_file="",
                            is_corrupted=True,
                            error_message=str(exc),
                        )
                    )

        summaries.sort(key=lambda item: (item.is_corrupted, item.last_modified or ""), reverse=False)
        # Put valid projects sorted newest-first, corrupted items last
        valid = sorted([s for s in summaries if not s.is_corrupted], key=lambda s: s.last_modified, reverse=True)
        corrupted = [s for s in summaries if s.is_corrupted]
        return valid + corrupted

    def get_recent_projects(self, limit: int = 5) -> List[ProjectSummary]:
        """Return recently opened valid projects in most-recent-first order."""
        index = self._load_index()
        by_id = {p.project_id: p for p in self.list_projects(include_corrupted=False)}
        recent: List[ProjectSummary] = []
        for pid in index.recent_project_ids:
            if pid in by_id:
                recent.append(by_id[pid])
            if len(recent) >= limit:
                break
        return recent

    def get_last_active_project_id(self) -> Optional[str]:
        """Return the ID of the last opened valid project, if any."""
        index = self._load_index()
        if not index.last_active_project_id:
            return None
        candidate = self.root_dir / index.last_active_project_id / PROJECT_MANIFEST_FILENAME
        return index.last_active_project_id if candidate.exists() else None

    def create_project(
        self,
        name: str,
        description: str = "",
        initial_filename: str = DEFAULT_PROJECT_FILE,
        initial_source: str = DEFAULT_STARTER_SOURCE,
        input_types: Optional[Dict[str, str]] = None,
        runtime_values: Optional[Dict[str, Any]] = None,
        raw_inputs_text: str = "",
        raw_values_text: str = "",
    ) -> ProjectManifest:
        """Create and persist a new project directory, starter .rf file, and default config."""
        clean_name = validate_project_name(name)
        self._assert_unique_project_name(clean_name)
        clean_filename = validate_rf_filename(initial_filename)

        project_id = _slugify_project_id(clean_name)
        while (self.root_dir / project_id).exists():
            project_id = _slugify_project_id(clean_name)

        proj_dir = self._project_dir(project_id)
        sources_dir = proj_dir / PROJECT_SOURCES_DIRNAME
        proj_dir.mkdir(parents=True, exist_ok=False)
        sources_dir.mkdir(parents=True, exist_ok=True)

        now_iso = utc_now_iso()
        configs: List[InputConfiguration] = []
        active_cfg_id: Optional[str] = None
        if input_types is not None or runtime_values is not None or raw_inputs_text.strip() or raw_values_text.strip():
            cfg = self._build_input_config(
                config_id=f"cfg_{uuid.uuid4().hex[:8]}",
                name="Default",
                input_types=input_types or {},
                runtime_values=runtime_values or {},
                raw_inputs_text=raw_inputs_text,
                raw_values_text=raw_values_text,
                now_iso=now_iso,
            )
            configs.append(cfg)
            active_cfg_id = cfg.id

        manifest = ProjectManifest(
            project_id=project_id,
            name=clean_name,
            description=str(description or "").strip(),
            created_at=now_iso,
            last_modified=now_iso,
            last_opened=now_iso,
            source_files=[clean_filename],
            active_file=clean_filename,
            active_input_config_id=active_cfg_id,
            input_configs=configs,
            schema_version=WORKSPACE_SCHEMA_VERSION,
        )

        atomic_write_text(sources_dir / clean_filename, initial_source)
        atomic_write_json(self._tests_path(project_id), {"schema_version": WORKSPACE_SCHEMA_VERSION, "test_cases": []})
        self._save_manifest(manifest)
        self._record_recent(project_id, set_active=True)
        return manifest

    def load_project(self, project_id: str, mark_opened: bool = True) -> ProjectManifest:
        """Load a project manifest from disk and reconcile missing/extra source references safely."""
        manifest_path = self._manifest_path(project_id)
        data = self._read_json_file(manifest_path, f"manifest for project '{project_id}'")
        manifest = ProjectManifest.from_dict(data)

        sources_dir = self._sources_dir(project_id)
        if not sources_dir.exists():
            sources_dir.mkdir(parents=True, exist_ok=True)

        # Verify listed source files actually exist on disk; keep valid ones
        valid_files: List[str] = []
        for fname in manifest.source_files:
            try:
                safe_name = validate_rf_filename(fname)
            except WorkspaceValidationError:
                continue
            if (sources_dir / safe_name).is_file() and safe_name not in valid_files:
                valid_files.append(safe_name)

        # Also pick up any untracked valid .rf files inside sources/
        for disk_file in sorted(sources_dir.iterdir(), key=lambda p: p.name.lower()):
            if disk_file.is_file() and disk_file.name.endswith(".rf"):
                try:
                    safe_name = validate_rf_filename(disk_file.name)
                except WorkspaceValidationError:
                    continue
                if safe_name not in valid_files:
                    valid_files.append(safe_name)

        if not valid_files:
            atomic_write_text(sources_dir / DEFAULT_PROJECT_FILE, DEFAULT_STARTER_SOURCE)
            valid_files = [DEFAULT_PROJECT_FILE]

        changed = valid_files != manifest.source_files
        manifest.source_files = valid_files
        if manifest.active_file not in valid_files:
            manifest.active_file = valid_files[0]
            changed = True

        if mark_opened:
            manifest.last_opened = utc_now_iso()
            self._save_manifest(manifest)
            self._record_recent(project_id, set_active=True)
        elif changed:
            self._save_manifest(manifest)

        return manifest

    def update_project_metadata(
        self,
        project_id: str,
        name: Optional[str] = None,
        description: Optional[str] = None,
    ) -> ProjectManifest:
        """Rename a project and/or update its description atomically."""
        manifest = self.load_project(project_id, mark_opened=False)
        if name is not None:
            clean_name = validate_project_name(name)
            self._assert_unique_project_name(clean_name, exclude_project_id=project_id)
            manifest.name = clean_name
        if description is not None:
            manifest.description = str(description).strip()
        manifest.last_modified = utc_now_iso()
        self._save_manifest(manifest)
        return manifest

    def rename_project(self, project_id: str, new_name: str) -> ProjectManifest:
        """Rename an existing project cleanly."""
        return self.update_project_metadata(project_id, name=new_name)

    def duplicate_project(self, project_id: str, new_name: Optional[str] = None) -> ProjectManifest:
        """Duplicate an existing project, including all `.rf` files, tests, and input configs."""
        source_manifest = self.load_project(project_id, mark_opened=False)
        target_name = (
            validate_project_name(new_name)
            if new_name is not None
            else self.suggest_unique_project_name(f"{source_manifest.name} Copy")
        )
        self._assert_unique_project_name(target_name)

        new_id = _slugify_project_id(target_name)
        while (self.root_dir / new_id).exists():
            new_id = _slugify_project_id(target_name)

        src_dir = self._project_dir(project_id)
        dst_dir = self._project_dir(new_id)
        shutil.copytree(src_dir, dst_dir)

        now_iso = utc_now_iso()
        cloned = ProjectManifest.from_dict(source_manifest.to_dict())
        cloned.project_id = new_id
        cloned.name = target_name
        cloned.created_at = now_iso
        cloned.last_modified = now_iso
        cloned.last_opened = now_iso
        self._save_manifest(cloned)
        self._record_recent(new_id, set_active=True)
        return cloned

    def delete_project(self, project_id: str) -> None:
        """Permanently delete a project directory from workspace storage."""
        proj_dir = self._project_dir(project_id)
        if not proj_dir.exists():
            raise WorkspaceNotFoundError(f"Project '{project_id}' does not exist.")
        shutil.rmtree(proj_dir)
        self._remove_from_index(project_id)

    # ------------------------------------------------------------------
    # Multi-file Source Management
    # ------------------------------------------------------------------

    def read_source_file(self, project_id: str, filename: str) -> str:
        """Read UTF-8 content from a `.rf` file belonging to *project_id*."""
        file_path = self._source_file_path(project_id, filename)
        if not file_path.is_file():
            raise WorkspaceNotFoundError(f"Source file '{filename}' does not exist in project.")
        return file_path.read_text(encoding="utf-8")

    def save_source_file(
        self,
        project_id: str,
        filename: str,
        content: str,
        set_active: bool = True,
    ) -> ProjectManifest:
        """Atomically save UTF-8 source content to an existing or listed `.rf` file."""
        manifest = self.load_project(project_id, mark_opened=False)
        safe_name = validate_rf_filename(filename)
        if safe_name not in manifest.source_files:
            raise WorkspaceNotFoundError(f"Source file '{safe_name}' is not part of project '{manifest.name}'.")
        file_path = self._source_file_path(project_id, safe_name)
        atomic_write_text(file_path, content)
        if set_active:
            manifest.active_file = safe_name
        manifest.last_modified = utc_now_iso()
        self._save_manifest(manifest)
        return manifest

    def create_source_file(
        self,
        project_id: str,
        filename: str,
        content: str = DEFAULT_STARTER_SOURCE,
        set_active: bool = True,
    ) -> ProjectManifest:
        """Create a new `.rf` file inside the project, rejecting duplicate names."""
        manifest = self.load_project(project_id, mark_opened=False)
        safe_name = validate_rf_filename(filename)
        if safe_name in manifest.source_files or self._source_file_path(project_id, safe_name).exists():
            raise WorkspaceConflictError(f"Source file '{safe_name}' already exists in '{manifest.name}'.")

        atomic_write_text(self._source_file_path(project_id, safe_name), content)
        manifest.source_files.append(safe_name)
        if set_active:
            manifest.active_file = safe_name
        manifest.last_modified = utc_now_iso()
        self._save_manifest(manifest)
        return manifest

    def rename_source_file(self, project_id: str, old_name: str, new_name: str) -> ProjectManifest:
        """Rename a `.rf` file within the project cleanly."""
        manifest = self.load_project(project_id, mark_opened=False)
        safe_old = validate_rf_filename(old_name)
        safe_new = validate_rf_filename(new_name)
        if safe_old not in manifest.source_files:
            raise WorkspaceNotFoundError(f"Source file '{safe_old}' does not exist.")
        if safe_old == safe_new:
            return manifest
        if safe_new in manifest.source_files:
            raise WorkspaceConflictError(f"Source file '{safe_new}' already exists.")

        old_path = self._source_file_path(project_id, safe_old)
        new_path = self._source_file_path(project_id, safe_new)
        if not old_path.is_file():
            raise WorkspaceNotFoundError(f"Source file '{safe_old}' missing on disk.")
        os.replace(old_path, new_path)

        manifest.source_files = [safe_new if item == safe_old else item for item in manifest.source_files]
        if manifest.active_file == safe_old:
            manifest.active_file = safe_new
        manifest.last_modified = utc_now_iso()
        self._save_manifest(manifest)
        return manifest

    def delete_source_file(self, project_id: str, filename: str) -> ProjectManifest:
        """Delete a `.rf` file from the project (must keep at least one `.rf` file)."""
        manifest = self.load_project(project_id, mark_opened=False)
        safe_name = validate_rf_filename(filename)
        if safe_name not in manifest.source_files:
            raise WorkspaceNotFoundError(f"Source file '{safe_name}' does not exist.")
        if len(manifest.source_files) <= 1:
            raise WorkspaceValidationError("Cannot delete the last remaining .rf file in a project.")

        file_path = self._source_file_path(project_id, safe_name)
        if file_path.exists():
            file_path.unlink()

        manifest.source_files = [item for item in manifest.source_files if item != safe_name]
        if manifest.active_file == safe_name:
            manifest.active_file = manifest.source_files[0]
        manifest.last_modified = utc_now_iso()
        self._save_manifest(manifest)
        return manifest

    def set_active_file(self, project_id: str, filename: str) -> ProjectManifest:
        """Update the active `.rf` filename recorded in project metadata."""
        manifest = self.load_project(project_id, mark_opened=False)
        safe_name = validate_rf_filename(filename)
        if safe_name not in manifest.source_files:
            raise WorkspaceNotFoundError(f"Source file '{safe_name}' does not exist in project.")
        manifest.active_file = safe_name
        self._save_manifest(manifest)
        return manifest

    # ------------------------------------------------------------------
    # Project-Scoped Testing Lab Storage
    # ------------------------------------------------------------------

    def load_project_tests(self, project_id: str) -> List[TestCase]:
        """Load saved Testing Lab test cases for a project, recovering safely if missing."""
        self.load_project(project_id, mark_opened=False)
        tests_path = self._tests_path(project_id)
        if not tests_path.exists():
            return []
        data = self._read_json_file(tests_path, f"tests for project '{project_id}'")
        raw_cases = data.get("test_cases", [])
        if not isinstance(raw_cases, list):
            raise MalformedWorkspaceError("tests.json 'test_cases' field must be a list.")
        cases: List[TestCase] = []
        for item in raw_cases:
            if not isinstance(item, dict):
                raise MalformedWorkspaceError("Each persisted test case must be a JSON object.")
            cases.append(TestCase.from_dict(item))
        return cases

    def save_project_tests(self, project_id: str, test_cases: List[TestCase]) -> ProjectManifest:
        """Persist project-scoped Testing Lab cases atomically."""
        manifest = self.load_project(project_id, mark_opened=False)
        serialized_cases: List[Dict[str, Any]] = []
        for case in test_cases:
            if isinstance(case, TestCase):
                serialized_cases.append(case.to_dict())
            elif isinstance(case, dict):
                serialized_cases.append(TestCase.from_dict(case).to_dict())
            else:
                raise WorkspaceValidationError("Invalid test case item provided for persistence.")

        atomic_write_json(
            self._tests_path(project_id),
            {
                "schema_version": WORKSPACE_SCHEMA_VERSION,
                "test_cases": serialized_cases,
            },
        )
        manifest.last_modified = utc_now_iso()
        self._save_manifest(manifest)
        return manifest

    # ------------------------------------------------------------------
    # Project-Scoped Input Configurations
    # ------------------------------------------------------------------

    def _build_input_config(
        self,
        config_id: str,
        name: str,
        input_types: Dict[str, str],
        runtime_values: Dict[str, Any],
        raw_inputs_text: str,
        raw_values_text: str,
        now_iso: str,
    ) -> InputConfiguration:
        clean_name = " ".join(str(name).strip().split())
        if not clean_name:
            raise WorkspaceValidationError("Input configuration name cannot be empty.")

        cleaned_types: Dict[str, str] = {}
        for var_name, var_type in input_types.items():
            c_var = str(var_name).strip()
            c_type = str(var_type).strip().upper()
            if not c_var:
                raise WorkspaceValidationError("Input variable name cannot be empty.")
            if c_type not in VALID_INPUT_TYPES:
                raise WorkspaceValidationError(f"Unsupported input type '{var_type}' for '{c_var}'.")
            cleaned_types[c_var] = c_type

        if raw_values_text.strip() and not runtime_values:
            parsed_raw, parse_errors = parse_key_value_assignments(
                raw_values_text,
                type_hints=cleaned_types,
                strict_types=bool(cleaned_types),
            )
            if parse_errors:
                raise WorkspaceValidationError("; ".join(parse_errors))
            runtime_values = parsed_raw

        if runtime_values and cleaned_types:
            _, val_errors = validate_inputs_against_types(runtime_values, cleaned_types)
            if val_errors:
                raise WorkspaceValidationError("; ".join(val_errors))

        return InputConfiguration(
            id=config_id,
            name=clean_name,
            input_types=cleaned_types,
            runtime_values=dict(runtime_values),
            raw_inputs_text=raw_inputs_text,
            raw_values_text=raw_values_text,
            created_at=now_iso,
            updated_at=now_iso,
        )

    def save_input_config(
        self,
        project_id: str,
        name: str,
        input_types: Dict[str, str],
        runtime_values: Dict[str, Any],
        raw_inputs_text: str = "",
        raw_values_text: str = "",
        config_id: Optional[str] = None,
        set_active: bool = True,
    ) -> Tuple[ProjectManifest, InputConfiguration]:
        """Create or update a named input configuration inside a project."""
        manifest = self.load_project(project_id, mark_opened=False)
        clean_name = " ".join(str(name).strip().split())
        if not clean_name:
            raise WorkspaceValidationError("Input configuration name cannot be empty.")

        now_iso = utc_now_iso()
        existing_idx = None
        for idx, cfg in enumerate(manifest.input_configs):
            if config_id and cfg.id == config_id:
                existing_idx = idx
                break
            if cfg.name.strip().lower() == clean_name.lower() and not config_id:
                existing_idx = idx
                break

        for idx, cfg in enumerate(manifest.input_configs):
            if idx != existing_idx and cfg.name.strip().lower() == clean_name.lower():
                raise WorkspaceConflictError(f"Input configuration '{clean_name}' already exists.")

        target_id = manifest.input_configs[existing_idx].id if existing_idx is not None else f"cfg_{uuid.uuid4().hex[:8]}"
        created_at = manifest.input_configs[existing_idx].created_at if existing_idx is not None else now_iso

        new_cfg = self._build_input_config(
            config_id=target_id,
            name=clean_name,
            input_types=input_types,
            runtime_values=runtime_values,
            raw_inputs_text=raw_inputs_text,
            raw_values_text=raw_values_text,
            now_iso=now_iso,
        )
        new_cfg.created_at = created_at

        if existing_idx is not None:
            manifest.input_configs[existing_idx] = new_cfg
        else:
            manifest.input_configs.append(new_cfg)

        if set_active:
            manifest.active_input_config_id = new_cfg.id
        manifest.last_modified = now_iso
        self._save_manifest(manifest)
        return manifest, new_cfg

    def set_active_input_config(self, project_id: str, config_id: str) -> Tuple[ProjectManifest, InputConfiguration]:
        """Mark a saved input configuration as active and return it."""
        manifest = self.load_project(project_id, mark_opened=False)
        for cfg in manifest.input_configs:
            if cfg.id == config_id:
                manifest.active_input_config_id = cfg.id
                self._save_manifest(manifest)
                return manifest, cfg
        raise WorkspaceNotFoundError(f"Input configuration '{config_id}' was not found.")

    def delete_input_config(self, project_id: str, config_id: str) -> ProjectManifest:
        """Delete a named input configuration from a project."""
        manifest = self.load_project(project_id, mark_opened=False)
        filtered = [cfg for cfg in manifest.input_configs if cfg.id != config_id]
        if len(filtered) == len(manifest.input_configs):
            raise WorkspaceNotFoundError(f"Input configuration '{config_id}' does not exist.")
        manifest.input_configs = filtered
        if manifest.active_input_config_id == config_id:
            manifest.active_input_config_id = filtered[0].id if filtered else None
        manifest.last_modified = utc_now_iso()
        self._save_manifest(manifest)
        return manifest

"""Secure in-memory ZIP archive export and validated import for RuleFlow projects."""

from __future__ import annotations

import io
import json
import re
import stat
import uuid
import zipfile
from pathlib import PurePosixPath
from typing import Any, Dict, List, Optional, Tuple

from ruleflow.export_studio import sanitize_export_stem
from ruleflow.testing.models import TestCase

from .models import (
    ArchiveSecurityError,
    DEFAULT_PROJECT_FILE,
    MalformedWorkspaceError,
    ProjectManifest,
    WORKSPACE_SCHEMA_VERSION,
    WorkspaceConflictError,
    utc_now_iso,
)
from .storage import (
    PROJECT_MANIFEST_FILENAME,
    PROJECT_SOURCES_DIRNAME,
    PROJECT_TESTS_FILENAME,
    WorkspaceManager,
    atomic_write_json,
    atomic_write_text,
    validate_project_name,
    validate_rf_filename,
)

MAX_ZIP_COMPRESSED_BYTES = 2 * 1024 * 1024
MAX_ZIP_UNCOMPRESSED_BYTES = 5 * 1024 * 1024
MAX_ZIP_ENTRIES = 100


def _build_project_readme(manifest: ProjectManifest, test_count: int) -> str:
    """Create a human-readable README.txt describing an exported RuleFlow project archive."""
    lines = [
        f"RuleFlow Compiler Studio Project Archive: {manifest.name}",
        "=" * 64,
        f"Project ID       : {manifest.project_id}",
        f"Description      : {manifest.description or 'N/A'}",
        f"Active File      : {manifest.active_file}",
        f"Source Files ({len(manifest.source_files)}):",
    ]
    for fname in manifest.source_files:
        lines.append(f"  - sources/{fname}")
    lines.extend(
        [
            f"Saved Input Configs : {len(manifest.input_configs)}",
            f"Saved Test Cases    : {test_count}",
            "",
            "How to Restore:",
            "  Open RuleFlow Compiler Studio -> Project Workspace -> Import Project ZIP",
            "  and upload this .zip archive.",
            "",
        ]
    )
    return "\n".join(lines)


def export_project_zip(manager: WorkspaceManager, project_id: str) -> Tuple[str, bytes]:
    """Package an entire persisted project (sources, metadata, configs, tests) into an in-memory ZIP."""
    manifest = manager.load_project(project_id, mark_opened=False)
    test_cases = manager.load_project_tests(project_id)

    stem = sanitize_export_stem(manifest.name)
    root_folder = f"{stem}_Project"
    zip_filename = f"{stem}_project.zip"

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            f"{root_folder}/{PROJECT_MANIFEST_FILENAME}",
            json.dumps(manifest.to_dict(), indent=2, ensure_ascii=False) + "\n",
        )
        zf.writestr(
            f"{root_folder}/{PROJECT_TESTS_FILENAME}",
            json.dumps(
                {
                    "schema_version": WORKSPACE_SCHEMA_VERSION,
                    "test_cases": [tc.to_dict() for tc in test_cases],
                },
                indent=2,
                ensure_ascii=False,
            )
            + "\n",
        )
        for fname in manifest.source_files:
            content = manager.read_source_file(project_id, fname)
            zf.writestr(f"{root_folder}/{PROJECT_SOURCES_DIRNAME}/{fname}", content)
        zf.writestr(
            f"{root_folder}/README.txt",
            _build_project_readme(manifest, test_count=len(test_cases)),
        )

    return zip_filename, buffer.getvalue()


def _validate_archive_member_path(raw_name: str) -> List[str]:
    """Validate a raw ZIP member path for traversal, drive prefixes, and null bytes."""
    if not raw_name or "\x00" in raw_name:
        raise ArchiveSecurityError("Archive contains an empty or null-byte entry path.")
    normalized = raw_name.replace("\\", "/")
    if normalized.startswith("/") or re.match(r"^[A-Za-z]:", normalized):
        raise ArchiveSecurityError(f"Absolute or drive-prefixed path '{raw_name}' is not allowed.")
    parts = [part for part in PurePosixPath(normalized).parts if part not in ("", ".")]
    if any(part == ".." for part in parts):
        raise ArchiveSecurityError(f"Path traversal segment '..' rejected in '{raw_name}'.")
    return parts


def _strip_optional_root(entries: List[Tuple[zipfile.ZipInfo, List[str]]]) -> Dict[str, zipfile.ZipInfo]:
    """Normalize archive entries while supporting an optional single top-level wrapper folder."""
    if not entries:
        raise MalformedWorkspaceError("Project archive contains no files.")

    # Detect whether every entry shares a single top-level folder that is not 'sources'
    first_segments = {parts[0] for _, parts in entries if parts}
    strip_prefix = (
        len(first_segments) == 1
        and next(iter(first_segments)) not in {PROJECT_SOURCES_DIRNAME, PROJECT_MANIFEST_FILENAME, PROJECT_TESTS_FILENAME}
        and all(len(parts) >= 2 for _, parts in entries)
    )

    mapped: Dict[str, zipfile.ZipInfo] = {}
    for info, parts in entries:
        rel_parts = parts[1:] if strip_prefix else parts
        if not rel_parts:
            continue
        rel_path = "/".join(rel_parts)
        if rel_path in mapped:
            raise ArchiveSecurityError(f"Duplicate archive entry '{rel_path}'.")
        mapped[rel_path] = info
    return mapped


def import_project_zip(
    manager: WorkspaceManager,
    zip_bytes: bytes,
    custom_name: Optional[str] = None,
    auto_rename_on_conflict: bool = True,
) -> ProjectManifest:
    """Validate and import a RuleFlow project ZIP archive into *manager* safely."""
    if not isinstance(zip_bytes, (bytes, bytearray)) or not zip_bytes:
        raise MalformedWorkspaceError("Uploaded archive is empty.")
    if len(zip_bytes) > MAX_ZIP_COMPRESSED_BYTES:
        raise ArchiveSecurityError(
            f"Archive size exceeds maximum allowed compressed limit ({MAX_ZIP_COMPRESSED_BYTES // (1024 * 1024)} MB)."
        )

    stream = io.BytesIO(zip_bytes)
    if not zipfile.is_zipfile(stream):
        raise MalformedWorkspaceError("Uploaded file is not a valid ZIP archive.")
    stream.seek(0)

    try:
        with zipfile.ZipFile(stream, mode="r") as zf:
            corrupt_member = zf.testzip()
            if corrupt_member is not None:
                raise MalformedWorkspaceError(f"Corrupt ZIP entry detected: '{corrupt_member}'.")

            infos = zf.infolist()
            if len(infos) > MAX_ZIP_ENTRIES:
                raise ArchiveSecurityError(
                    f"Archive contains too many entries ({len(infos)} > {MAX_ZIP_ENTRIES})."
                )

            total_uncompressed = 0
            file_entries: List[Tuple[zipfile.ZipInfo, List[str]]] = []

            for info in infos:
                # Reject symbolic links stored in UNIX external attributes
                mode = (info.external_attr >> 16) & 0o170000
                if mode == stat.S_IFLNK:
                    raise ArchiveSecurityError(f"Symbolic link entry '{info.filename}' is not allowed.")

                parts = _validate_archive_member_path(info.filename)
                if info.is_dir():
                    continue
                if info.file_size < 0:
                    raise ArchiveSecurityError(f"Invalid negative file size on '{info.filename}'.")
                total_uncompressed += info.file_size
                if total_uncompressed > MAX_ZIP_UNCOMPRESSED_BYTES:
                    raise ArchiveSecurityError(
                        f"Uncompressed archive size exceeds safety limit ({MAX_ZIP_UNCOMPRESSED_BYTES // (1024 * 1024)} MB)."
                    )
                file_entries.append((info, parts))

            mapped_entries = _strip_optional_root(file_entries)

            # Enforce strict file whitelist before reading payloads
            rf_entries: Dict[str, zipfile.ZipInfo] = {}
            for rel_path, info in mapped_entries.items():
                if rel_path in {PROJECT_MANIFEST_FILENAME, PROJECT_TESTS_FILENAME, "README.txt"}:
                    continue
                rel_parts = rel_path.split("/")
                if len(rel_parts) == 2 and rel_parts[0] == PROJECT_SOURCES_DIRNAME:
                    safe_rf = validate_rf_filename(rel_parts[1])
                    if safe_rf != rel_parts[1]:
                        raise ArchiveSecurityError(
                            f"Source filename '{rel_parts[1]}' must use canonical '.rf' naming."
                        )
                    rf_entries[safe_rf] = info
                    continue
                raise ArchiveSecurityError(
                    f"Unexpected or disallowed archive file '{rel_path}'. Only project metadata and sources/*.rf files are permitted."
                )

            if PROJECT_MANIFEST_FILENAME not in mapped_entries:
                raise MalformedWorkspaceError("Archive is missing required 'project.json' manifest.")
            if not rf_entries:
                raise MalformedWorkspaceError("Archive must include at least one '.rf' file under 'sources/'.")

            def _read_member_text(member_info: zipfile.ZipInfo, label: str) -> str:
                raw_payload = zf.read(member_info)
                if len(raw_payload) > MAX_ZIP_UNCOMPRESSED_BYTES:
                    raise ArchiveSecurityError(f"Entry '{label}' exceeds maximum allowed size.")
                try:
                    return raw_payload.decode("utf-8")
                except UnicodeDecodeError as exc:
                    raise MalformedWorkspaceError(f"Entry '{label}' is not valid UTF-8 text.") from exc

            # Parse and validate manifest JSON
            manifest_text = _read_member_text(mapped_entries[PROJECT_MANIFEST_FILENAME], PROJECT_MANIFEST_FILENAME)
            try:
                manifest_json = json.loads(manifest_text)
            except json.JSONDecodeError as exc:
                raise MalformedWorkspaceError(f"Malformed project.json: {exc}") from exc
            parsed_manifest = ProjectManifest.from_dict(manifest_json)

            # Parse and validate optional tests.json
            imported_tests: List[TestCase] = []
            if PROJECT_TESTS_FILENAME in mapped_entries:
                tests_text = _read_member_text(mapped_entries[PROJECT_TESTS_FILENAME], PROJECT_TESTS_FILENAME)
                try:
                    tests_json = json.loads(tests_text)
                except json.JSONDecodeError as exc:
                    raise MalformedWorkspaceError(f"Malformed tests.json: {exc}") from exc
                if not isinstance(tests_json, dict) or not isinstance(tests_json.get("test_cases", []), list):
                    raise MalformedWorkspaceError("tests.json must contain a JSON object with a 'test_cases' list.")
                for item in tests_json.get("test_cases", []):
                    imported_tests.append(TestCase.from_dict(item))

            # Read all .rf sources into memory before creating anything on disk
            sources_payload: Dict[str, str] = {}
            for safe_rf, info in rf_entries.items():
                sources_payload[safe_rf] = _read_member_text(info, f"sources/{safe_rf}")

    except zipfile.BadZipFile as exc:
        raise MalformedWorkspaceError(f"Invalid ZIP archive: {exc}") from exc

    # Resolve safe project name (never colliding silently)
    desired_name = validate_project_name(custom_name if custom_name is not None else parsed_manifest.name)
    existing_names = {p.name.strip().lower() for p in manager.list_projects(include_corrupted=False)}
    if desired_name.lower() in existing_names:
        if not auto_rename_on_conflict:
            raise WorkspaceConflictError(f"A project named '{desired_name}' already exists.")
        desired_name = manager.suggest_unique_project_name(desired_name)

    ordered_files = [f for f in parsed_manifest.source_files if f in sources_payload]
    for extra in sorted(sources_payload.keys(), key=str.lower):
        if extra not in ordered_files:
            ordered_files.append(extra)
    if not ordered_files:
        ordered_files = [DEFAULT_PROJECT_FILE]

    active_file = parsed_manifest.active_file if parsed_manifest.active_file in sources_payload else ordered_files[0]

    # Create fresh project shell via WorkspaceManager so ID & directories are safe
    created = manager.create_project(
        name=desired_name,
        description=parsed_manifest.description,
        initial_filename=ordered_files[0],
        initial_source=sources_payload[ordered_files[0]],
    )
    for fname in ordered_files[1:]:
        manager.create_source_file(created.project_id, fname, content=sources_payload[fname], set_active=False)

    # Restore input configurations and active selection cleanly
    created = manager.load_project(created.project_id, mark_opened=False)
    created.source_files = ordered_files
    created.active_file = active_file
    created.input_configs = parsed_manifest.input_configs
    valid_cfg_ids = {cfg.id for cfg in created.input_configs}
    created.active_input_config_id = (
        parsed_manifest.active_input_config_id
        if parsed_manifest.active_input_config_id in valid_cfg_ids
        else (created.input_configs[0].id if created.input_configs else None)
    )
    created.last_modified = utc_now_iso()
    atomic_write_json(manager._manifest_path(created.project_id), created.to_dict())
    if imported_tests:
        manager.save_project_tests(created.project_id, imported_tests)
    return manager.load_project(created.project_id, mark_opened=True)

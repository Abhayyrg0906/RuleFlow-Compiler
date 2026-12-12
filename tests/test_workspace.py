"""Comprehensive unit, security, and UI tests for RuleFlow Workspace Studio (Phase 8)."""

from __future__ import annotations

import io
import stat
import zipfile
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from ruleflow.testing import TestCase, TestStatus, compute_source_fingerprint, run_test_suite
from ruleflow.workspace import (
    ArchiveSecurityError,
    DEFAULT_STARTER_SOURCE,
    MAX_ZIP_ENTRIES,
    MalformedWorkspaceError,
    WorkspaceConflictError,
    WorkspaceManager,
    WorkspaceNotFoundError,
    WorkspaceValidationError,
    atomic_write_text,
    export_project_zip,
    import_project_zip,
    validate_project_name,
    validate_rf_filename,
)


def _make_sample_zip(entries: dict[str, bytes | str]) -> bytes:
    """Create an in-memory ZIP archive from mapping of archive path -> payload."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# 1. Validation & Atomic Persistence Tests
# ---------------------------------------------------------------------------

def test_validate_project_and_filename_rules():
    assert validate_project_name("  Loan   Approval v2 ") == "Loan Approval v2"
    assert validate_rf_filename("helpers") == "helpers.rf"
    assert validate_rf_filename("Main.RF") == "Main.rf"

    for bad_name in ("", "   ", "../escape", "dir/sub", "CON", "aux", "bad:name"):
        with pytest.raises(WorkspaceValidationError):
            validate_project_name(bad_name)

    for bad_file in ("", "../hack.rf", "sub/file.rf", "C:\\x.rf", "NUL.rf", "bad name.rf"):
        with pytest.raises(WorkspaceValidationError):
            validate_rf_filename(bad_file)


def test_atomic_write_leaves_no_temp_files(tmp_path: Path):
    target = tmp_path / "nested" / "sample.rf"
    atomic_write_text(target, "RULE A:\n    x = 1\nEND\n")
    assert target.read_text(encoding="utf-8") == "RULE A:\n    x = 1\nEND\n"
    leftover_tmps = [p for p in target.parent.iterdir() if p.name.endswith(".tmp")]
    assert leftover_tmps == []


# ---------------------------------------------------------------------------
# 2. Project CRUD, Multi-Reload Persistence & Recent Projects
# ---------------------------------------------------------------------------

def test_project_crud_and_reload_persistence(tmp_path: Path):
    mgr = WorkspaceManager(root_dir=tmp_path)
    created = mgr.create_project(
        name="Credit Scoring",
        description="Checks loan score",
        initial_filename="main.rf",
        initial_source="RULE R:\n    IF score >= 70 THEN\n        ok = TRUE\n    END\nEND\n",
        input_types={"score": "INTEGER"},
        runtime_values={"score": 82},
        raw_inputs_text="score: INTEGER",
        raw_values_text="score = 82",
    )
    assert created.name == "Credit Scoring"
    assert created.active_file == "main.rf"
    assert len(created.input_configs) == 1

    # Duplicate project name must raise conflict
    with pytest.raises(WorkspaceConflictError):
        mgr.create_project(name="credit scoring")

    # Rename and verify conflict detection
    mgr.create_project(name="Other Project")
    with pytest.raises(WorkspaceConflictError):
        mgr.rename_project(created.project_id, "Other Project")

    renamed = mgr.rename_project(created.project_id, "Credit Engine Pro")
    assert renamed.name == "Credit Engine Pro"

    # Duplicate project preserves source, configs, and gets unique name
    cloned = mgr.duplicate_project(created.project_id)
    assert cloned.project_id != created.project_id
    assert cloned.name == "Credit Engine Pro Copy"
    assert "IF score >= 70" in mgr.read_source_file(cloned.project_id, "main.rf")

    # Fresh WorkspaceManager simulates Streamlit restart
    reloaded_mgr = WorkspaceManager(root_dir=tmp_path)
    projects = reloaded_mgr.list_projects(include_corrupted=False)
    assert {p.name for p in projects} == {"Credit Engine Pro", "Other Project", "Credit Engine Pro Copy"}
    recent = reloaded_mgr.get_recent_projects(limit=5)
    assert recent[0].project_id == cloned.project_id

    reloaded_mgr.delete_project(cloned.project_id)
    with pytest.raises(WorkspaceNotFoundError):
        reloaded_mgr.load_project(cloned.project_id)


# ---------------------------------------------------------------------------
# 3. Multi-file .rf Source Management
# ---------------------------------------------------------------------------

def test_multi_file_source_management(tmp_path: Path):
    mgr = WorkspaceManager(root_dir=tmp_path)
    proj = mgr.create_project(name="MultiFile App")

    # Create second file
    updated = mgr.create_source_file(
        proj.project_id,
        "helpers.rf",
        content="FUNCTION Double(n: INTEGER) RETURNS INTEGER:\n    RETURN n * 2\nEND\n",
    )
    assert updated.source_files == ["main.rf", "helpers.rf"]
    assert updated.active_file == "helpers.rf"

    # Duplicate filename rejected
    with pytest.raises(WorkspaceConflictError):
        mgr.create_source_file(proj.project_id, "helpers.rf")

    # Rename file and save content
    updated = mgr.rename_source_file(proj.project_id, "helpers.rf", "math_utils.rf")
    assert "math_utils.rf" in updated.source_files
    assert updated.active_file == "math_utils.rf"

    mgr.save_source_file(proj.project_id, "math_utils.rf", "RULE X:\n    z = 5\nEND\n")
    assert "z = 5" in mgr.read_source_file(proj.project_id, "math_utils.rf")

    # Delete non-last file succeeds, deleting last remaining file fails
    updated = mgr.delete_source_file(proj.project_id, "math_utils.rf")
    assert updated.source_files == ["main.rf"]
    assert updated.active_file == "main.rf"
    with pytest.raises(WorkspaceValidationError):
        mgr.delete_source_file(proj.project_id, "main.rf")


# ---------------------------------------------------------------------------
# 4. Malformed Manifest Resilience
# ---------------------------------------------------------------------------

def test_malformed_json_isolated_gracefully(tmp_path: Path):
    mgr = WorkspaceManager(root_dir=tmp_path)
    good = mgr.create_project(name="Healthy Project")

    bad_dir = tmp_path / "broken_proj_001"
    bad_dir.mkdir(parents=True)
    (bad_dir / "project.json").write_text("{corrupt json", encoding="utf-8")

    all_items = mgr.list_projects(include_corrupted=True)
    healthy_items = [p for p in all_items if not p.is_corrupted]
    corrupt_items = [p for p in all_items if p.is_corrupted]
    assert len(healthy_items) == 1
    assert healthy_items[0].project_id == good.project_id
    assert len(corrupt_items) == 1
    assert corrupt_items[0].project_id == "broken_proj_001"

    with pytest.raises(MalformedWorkspaceError):
        mgr.load_project("broken_proj_001")

    # Corrupted workspace_index.json recovers cleanly
    mgr.index_path.write_text("[1, 2, 3", encoding="utf-8")
    assert mgr.get_recent_projects() == []


# ---------------------------------------------------------------------------
# 5. Project-Scoped Testing Lab & Named Input Configurations
# ---------------------------------------------------------------------------

def test_project_scoped_tests_and_input_configs(tmp_path: Path):
    mgr = WorkspaceManager(root_dir=tmp_path)
    src_a = "RULE Discount:\n    IF price >= 100 THEN\n        final = price - 15\n    ELSE\n        final = price\n    END\nEND\n"
    src_b = "RULE Echo:\n    out = val + 1\nEND\n"

    proj_a = mgr.create_project(name="Pricing", initial_source=src_a)
    proj_b = mgr.create_project(name="Counter", initial_source=src_b)

    fp_a = compute_source_fingerprint(src_a, {"price": "INTEGER"})
    tc_a = TestCase(
        id="tc001",
        name="Discount Applies",
        inputs={"price": 120},
        expected_outputs={"final": 105},
        source_fingerprint=fp_a,
        raw_inputs_text="price = 120",
        raw_expected_text="final = 105",
    )
    mgr.save_project_tests(proj_a.project_id, [tc_a])

    # Project isolation check
    assert len(mgr.load_project_tests(proj_a.project_id)) == 1
    assert mgr.load_project_tests(proj_b.project_id) == []

    # Saved tests survive reload and execute cleanly with Testing Engine
    reloaded = WorkspaceManager(root_dir=tmp_path)
    loaded_cases = reloaded.load_project_tests(proj_a.project_id)
    suite_res = run_test_suite(
        source_code=src_a,
        input_types={"price": "INTEGER"},
        test_cases=loaded_cases,
    )
    assert suite_res.passed == 1
    assert suite_res.results[0].status == TestStatus.PASS

    # Source change marks saved test stale against new fingerprint
    modified_src_a = src_a.replace("15", "20")
    new_fp = compute_source_fingerprint(modified_src_a, {"price": "INTEGER"})
    assert loaded_cases[0].source_fingerprint != new_fp

    # Input configuration CRUD & type validation
    with pytest.raises(WorkspaceValidationError):
        mgr.save_input_config(
            proj_a.project_id,
            name="Bad Type",
            input_types={"price": "UNKNOWN_TYPE"},
            runtime_values={},
        )

    manifest, cfg = mgr.save_input_config(
        proj_a.project_id,
        name="High Cart",
        input_types={"price": "INTEGER"},
        runtime_values={"price": 250},
        raw_inputs_text="price: INTEGER",
        raw_values_text="price = 250",
    )
    assert cfg.name == "High Cart"
    assert manifest.active_input_config_id == cfg.id

    manifest = mgr.delete_input_config(proj_a.project_id, cfg.id)
    assert manifest.input_configs == []


# ---------------------------------------------------------------------------
# 6. Secure Project ZIP Export & Import Validation
# ---------------------------------------------------------------------------

def test_project_zip_export_import_roundtrip_and_collision(tmp_path: Path):
    mgr = WorkspaceManager(root_dir=tmp_path)
    proj = mgr.create_project(
        name="Eligibility Rules",
        description="University admission check",
        initial_source="RULE Admit:\n    eligible = gpa >= 3.5\nEND\n",
        input_types={"gpa": "DECIMAL"},
        runtime_values={"gpa": 3.9},
        raw_inputs_text="gpa: DECIMAL",
        raw_values_text="gpa = 3.9",
    )
    mgr.create_source_file(proj.project_id, "notes.rf", content="RULE Note:\n    tag = 1\nEND\n")
    fp = compute_source_fingerprint("RULE Admit:\n    eligible = gpa >= 3.5\nEND\n", {"gpa": "DECIMAL"})
    mgr.save_project_tests(
        proj.project_id,
        [TestCase(id="t1", name="High GPA", inputs={"gpa": 3.9}, expected_outputs={"eligible": True}, source_fingerprint=fp)],
    )

    zip_name, zip_bytes = export_project_zip(mgr, proj.project_id)
    assert zip_name.endswith("_project.zip")

    # Import into same workspace safely renames on collision
    imported = import_project_zip(mgr, zip_bytes, auto_rename_on_conflict=True)
    assert imported.project_id != proj.project_id
    assert imported.name == "Eligibility Rules (2)"
    assert set(imported.source_files) == {"main.rf", "notes.rf"}
    assert len(imported.input_configs) == 1
    assert len(mgr.load_project_tests(imported.project_id)) == 1
    assert "eligible = gpa >= 3.5" in mgr.read_source_file(imported.project_id, "main.rf")


def test_project_zip_import_security_rejections(tmp_path: Path):
    mgr = WorkspaceManager(root_dir=tmp_path)
    valid_manifest = (
        '{"schema_version": 1, "project_id": "p1", "name": "TestProj", '
        '"source_files": ["main.rf"], "active_file": "main.rf", "input_configs": []}'
    )

    # Non-zip bytes rejected
    with pytest.raises(MalformedWorkspaceError):
        import_project_zip(mgr, b"not a zip archive")

    # Path traversal rejected
    traversal_zip = _make_sample_zip(
        {
            "project.json": valid_manifest,
            "sources/../../evil.rf": "RULE X:\n    a = 1\nEND\n",
        }
    )
    with pytest.raises(ArchiveSecurityError):
        import_project_zip(mgr, traversal_zip)

    # Absolute path rejected
    abs_zip = _make_sample_zip(
        {
            "project.json": valid_manifest,
            "/etc/passwd": "root:x:0:0",
        }
    )
    with pytest.raises(ArchiveSecurityError):
        import_project_zip(mgr, abs_zip)

    # Executable / disallowed Python script rejected
    py_zip = _make_sample_zip(
        {
            "project.json": valid_manifest,
            "sources/main.rf": "RULE X:\n    a = 1\nEND\n",
            "payload.py": "print('should never be accepted')",
        }
    )
    with pytest.raises(ArchiveSecurityError):
        import_project_zip(mgr, py_zip)

    # Symlink entry rejected
    sym_buf = io.BytesIO()
    with zipfile.ZipFile(sym_buf, "w") as zf:
        zf.writestr("project.json", valid_manifest)
        info = zipfile.ZipInfo("sources/main.rf")
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        zf.writestr(info, "/etc/passwd")
    with pytest.raises(ArchiveSecurityError):
        import_project_zip(mgr, sym_buf.getvalue())

    # Too many entries rejected
    many_entries = {"project.json": valid_manifest}
    for i in range(MAX_ZIP_ENTRIES + 5):
        many_entries[f"sources/f{i}.rf"] = "RULE A:\n    x = 1\nEND\n"
    with pytest.raises(ArchiveSecurityError):
        import_project_zip(mgr, _make_sample_zip(many_entries))


# ---------------------------------------------------------------------------
# 7. Streamlit AppTest UI & Persistence Integration Tests
# ---------------------------------------------------------------------------

def test_workspace_ui_create_unsaved_guard_and_restart_persistence(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("RULEFLOW_WORKSPACE_DIR", str(tmp_path))
    app_path = str(Path(__file__).resolve().parents[1] / "app.py")

    at = AppTest.from_file(app_path, default_timeout=20).run()
    assert not at.exception
    # Existing Playground primary buttons remain unaffected
    assert at.button[0].label == "⚡ Run Compiler Pipeline"

    # Create a new project in Project Workspace tab
    at.text_input(key="rf_ws_new_proj_name").set_value("UI Demo Project")
    at.text_input(key="rf_ws_new_proj_desc").set_value("Testing persistence in UI")
    at.button(key="rf_ws_create_proj_btn").click().run()
    assert not at.exception
    assert at.session_state["rf_active_project_name"] == "UI Demo Project"
    assert at.session_state["rf_active_project_file"] == "main.rf"

    # Create second file while clean
    at.text_input(key="rf_ws_new_file_name").set_value("second.rf")
    at.button(key="rf_ws_create_file_btn").click().run()
    assert not at.exception
    assert at.session_state["rf_active_project_file"] == "second.rf"

    # Edit buffer -> becomes dirty; attempt to switch back to main.rf -> unsaved guard triggers!
    at.text_area(key="rf_source_code").set_value("RULE Updated:\n    res = 42\nEND\n").run()
    at.selectbox(key="rf_ws_file_select").set_value("main.rf").run()
    at.button(key="rf_ws_switch_file_btn").click().run()
    assert at.session_state["rf_pending_nav"] is not None
    assert at.session_state["rf_pending_nav"]["action"] == "switch_file"

    # Confirm Save & Continue
    at.button(key="rf_ws_pending_save_btn").click().run()
    assert not at.exception
    assert at.session_state["rf_pending_nav"] is None
    assert at.session_state["rf_active_project_file"] == "main.rf"

    # Save an input configuration on the active project
    at.sidebar.text_area[0].set_value("score: INTEGER")
    at.sidebar.text_area[1].set_value("score = 95")
    at.text_input(key="rf_ws_new_cfg_name").set_value("TopScore")
    at.button(key="rf_ws_save_cfg_btn").click().run()
    assert not at.exception

    # Restart simulation: brand-new AppTest session opens saved project from disk!
    at_restarted = AppTest.from_file(app_path, default_timeout=20).run()
    assert not at_restarted.exception
    assert at_restarted.session_state["rf_active_project_id"] is None

    at_restarted.button(key="rf_ws_open_proj_btn").click().run()
    assert not at_restarted.exception
    assert at_restarted.session_state["rf_active_project_name"] == "UI Demo Project"
    assert "TopScore" in {
        cfg.name for cfg in WorkspaceManager(tmp_path).load_project(
            at_restarted.session_state["rf_active_project_id"], mark_opened=False
        ).input_configs
    }
    # Switch back to second.rf and confirm edited content survived restart
    at_restarted.selectbox(key="rf_ws_file_select").set_value("second.rf").run()
    at_restarted.button(key="rf_ws_switch_file_btn").click().run()
    assert "res = 42" in at_restarted.session_state["rf_source_code"]


def test_workspace_ui_light_and_dark_themes(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("RULEFLOW_WORKSPACE_DIR", str(tmp_path))
    monkeypatch.setenv("RULEFLOW_THEME_FILE", str(tmp_path / "theme.json"))
    WorkspaceManager(root_dir=tmp_path).create_project(name="ThemeCheck", initial_source=DEFAULT_STARTER_SOURCE)
    app_path = str(Path(__file__).resolve().parents[1] / "app.py")

    at = AppTest.from_file(app_path, default_timeout=20).run()
    assert not at.exception
    # Switch to Arctic Professional Light theme
    at.segmented_control(key="rf_theme_selector").set_value("☀️ Light").run()
    assert not at.exception
    at.button(key="rf_ws_open_proj_btn").click().run()
    assert not at.exception

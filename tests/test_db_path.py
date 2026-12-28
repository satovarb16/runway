"""Which database file the server opens (RUNWAY_DB_PATH, the plugin's db_path setting)."""

from __future__ import annotations

import pytest

import tools._db as db_mod
from tools._db import resolve_db_path


@pytest.fixture
def unpatched(monkeypatch):
    """Use the real default path logic, with no test override in place."""
    monkeypatch.setattr(db_mod, "_DB_PATH", db_mod._DEFAULT_DB_PATH)
    monkeypatch.delenv("RUNWAY_DB_PATH", raising=False)
    return monkeypatch


def test_unset_uses_the_default(unpatched):
    assert resolve_db_path() == (db_mod._DEFAULT_DB_PATH, "default", None)


def test_empty_setting_uses_the_default(unpatched):
    unpatched.setenv("RUNWAY_DB_PATH", "   ")
    assert resolve_db_path() == (db_mod._DEFAULT_DB_PATH, "default", None)


def test_absolute_file_path_is_used(unpatched, tmp_path):
    target = tmp_path / "jobs.db"
    unpatched.setenv("RUNWAY_DB_PATH", str(target))
    assert resolve_db_path() == (target, "setting", None)


def test_a_folder_gets_runway_db_inside_it(unpatched, tmp_path):
    unpatched.setenv("RUNWAY_DB_PATH", str(tmp_path))
    assert resolve_db_path()[0] == tmp_path / "runway.db"


def test_tilde_is_expanded(unpatched, tmp_path):
    unpatched.setenv("HOME", str(tmp_path))
    unpatched.setenv("RUNWAY_DB_PATH", "~/sync/runway.db")
    assert resolve_db_path()[0] == tmp_path / "sync" / "runway.db"


def test_relative_path_falls_back_with_a_warning(unpatched):
    unpatched.setenv("RUNWAY_DB_PATH", "data/runway.db")
    path, source, warning = resolve_db_path()
    assert path == db_mod._DEFAULT_DB_PATH and source == "default"
    assert "absolute" in warning


def test_unsubstituted_placeholder_falls_back_with_a_warning(unpatched):
    unpatched.setenv("RUNWAY_DB_PATH", "${user_config.db_path}")
    path, source, warning = resolve_db_path()
    assert path == db_mod._DEFAULT_DB_PATH and source == "default"
    assert "placeholder" in warning


def test_tools_write_to_the_configured_file_and_create_its_folder(unpatched, tmp_path):
    from tools.resumes import list_resume_versions, save_resume_version

    target = tmp_path / "new" / "folder" / "runway.db"
    unpatched.setenv("RUNWAY_DB_PATH", str(target))
    assert save_resume_version(content="cv", label="General").success
    assert target.exists()
    assert list_resume_versions().count == 1


def test_unwritable_location_is_a_clear_error_not_a_crash(unpatched, tmp_path):
    from tools.resumes import save_resume_version

    blocker = tmp_path / "a-file"
    blocker.write_text("not a folder")
    unpatched.setenv("RUNWAY_DB_PATH", str(blocker / "runway.db"))
    result = save_resume_version(content="cv", label="General")
    assert not result.success
    assert str(blocker) in result.message

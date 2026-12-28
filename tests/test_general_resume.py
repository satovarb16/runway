"""Which resume analyze_job scores against, and how it survives delete_job.

0.4.0 derived "general" from job_id IS NULL, which is exactly what delete_job
writes when it unlinks a tailored version, so deleting a job silently made
its tailored resume the scoring baseline. 0.4.1 records `kind` at save time.
"""

from __future__ import annotations

import shutil
import sqlite3
from pathlib import Path

import pytest

from tools.analyze import analyze_job
from tools.jobs_store import delete_job, save_job_analysis
from tools.resumes import (
    list_resume_versions,
    save_resume_version,
    set_general_resume,
)
from tools.work_auth import set_work_authorization

_FIXTURE_040 = Path(__file__).parent / "fixtures" / "runway-0.4.0.db"


def _general_label(url: str = "https://new/1") -> str:
    result = analyze_job(title="x", company="y", country="United States", url=url)
    assert result.error is None, result.message
    return result.resume.label


def _setup(db_path):
    general = save_resume_version(content="GENERAL", label="General")
    set_work_authorization(countries=["United States"])
    return general


def test_deleting_a_job_never_promotes_its_tailored_resume(db_path):
    general = _setup(db_path)
    job = save_job_analysis(
        title="ML", company="Acme", country="US", url="https://acme/1"
    )
    save_resume_version(
        content="TAILORED", label="Acme tailored", parent_id=general.id, job_id=job.id
    )
    assert _general_label() == "General"

    receipt = delete_job(id=job.id)
    assert receipt.success

    assert _general_label() == "General"


def test_tailored_versions_are_recorded_as_tailored_and_stay_so_after_unlink(db_path):
    general = _setup(db_path)
    job = save_job_analysis(
        title="ML", company="Acme", country="US", url="https://acme/1"
    )
    tailored = save_resume_version(
        content="T", label="Acme tailored", parent_id=general.id, job_id=job.id
    )
    assert general.kind == "general"
    assert tailored.kind == "tailored"

    delete_job(id=job.id)
    kinds = {v.label: (v.kind, v.job_id) for v in list_resume_versions().versions}
    assert kinds["Acme tailored"] == ("tailored", None)


def test_kind_is_immutable_at_the_database(db_path):
    _setup(db_path)
    conn = sqlite3.connect(str(db_path))
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        conn.execute("UPDATE resume_versions SET kind = 'tailored'")
    conn.close()


def test_a_newer_general_version_is_used_automatically(db_path):
    general = _setup(db_path)
    save_resume_version(content="GENERAL v2", label="General v2", parent_id=general.id)
    assert _general_label() == "General v2"


def test_pin_overrides_the_newest_general_and_a_new_cv_clears_it(db_path):
    general = _setup(db_path)
    v2 = save_resume_version(content="v2", label="General v2", parent_id=general.id)

    pinned = set_general_resume(id=general.id)
    assert pinned.success and pinned.pinned
    assert _general_label() == "General"

    save_resume_version(content="v3", label="General v3", parent_id=v2.id)
    assert _general_label() == "General v3"


def test_clearing_the_pin_returns_to_the_newest_general(db_path):
    general = _setup(db_path)
    save_resume_version(content="v2", label="General v2", parent_id=general.id)
    set_general_resume(id=general.id)

    cleared = set_general_resume(id=None)
    assert cleared.success and not cleared.pinned
    assert cleared.label == "General v2"
    assert _general_label() == "General v2"


def test_a_tailored_version_cannot_be_pinned(db_path):
    general = _setup(db_path)
    job = save_job_analysis(
        title="ML", company="Acme", country="US", url="https://acme/1"
    )
    tailored = save_resume_version(
        content="T", label="Acme tailored", parent_id=general.id, job_id=job.id
    )
    result = set_general_resume(id=tailored.id)
    assert not result.success
    assert result.error == "not_general"


def test_pinning_an_unknown_id_is_not_found(db_path):
    _setup(db_path)
    result = set_general_resume(id="nope")
    assert result.error == "not_found"


# ---------------------------------------------------------------------------
# Upgrading a real 0.4.0 database (built with the published 0.4.0 package)
# ---------------------------------------------------------------------------


@pytest.fixture
def db_040(db_path):
    shutil.copyfile(_FIXTURE_040, db_path)
    return db_path


def test_upgrade_backfills_kind_for_linked_tailored_versions(db_040):
    kinds = {v.label: v.kind for v in list_resume_versions().versions}
    assert kinds["General v1"] == "general"
    assert kinds["Keep tailored"] == "tailored"
    # Orphaned by the 0.4.0 bug before upgrading: nothing in the row says it
    # was tailored, so it cannot be repaired automatically. The pin is the fix.
    assert kinds["Gone tailored"] == "general"


def test_upgrade_keeps_every_row_and_the_timeline(db_040):
    from tools.jobs_store import list_jobs

    jobs = list_jobs(fields="full").jobs
    assert [j.company for j in jobs] == ["Keep Co"]
    assert jobs[0].notes == "analysis"
    assert "applied" in jobs[0].status_notes
    assert len(list_resume_versions().versions) == 3


def test_pin_repairs_a_database_the_040_bug_already_affected(db_040):
    assert _general_label() == "Gone tailored"
    general_id = next(
        v.id for v in list_resume_versions().versions if v.label == "General v1"
    )
    assert set_general_resume(id=general_id).success
    assert _general_label() == "General v1"


def test_upgrade_stamps_the_current_schema_version(db_040):
    from tools._db import _SCHEMA_VERSION, connect

    with connect() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == _SCHEMA_VERSION
        tables = {
            r["name"]
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        assert "settings" in tables

"""Dated status events (0.6.0): when things happened, not when they were logged."""

from __future__ import annotations

import shutil
import sqlite3
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from tools._db import _SCHEMA_VERSION, _backfill_status_events, connect
from tools.jobs_store import (
    delete_job,
    get_job,
    list_jobs,
    save_job_analysis,
    set_application_status,
)

_FIXTURE_040 = Path(__file__).parent / "fixtures" / "runway-0.4.0.db"


def _today() -> date:
    return datetime.now(timezone.utc).date()


def _ago(days: int) -> str:
    return (_today() - timedelta(days=days)).isoformat()


def _job(**kw) -> str:
    args = {"title": "Backend", "company": "Acme", "country": "United States"}
    args.update(kw)
    args.setdefault("url", f"https://x.test/{args['title']}")
    return save_job_analysis(**args).id


def test_a_new_job_starts_with_a_not_applied_event_today(db_path):
    job = get_job(id=_job()).job
    assert job.applied_at is None
    assert job.last_activity_at == _today().isoformat()
    assert job.days_since_activity == 0
    timeline = get_job(id=job.id).timeline
    assert [(e.status, e.occurred_at) for e in timeline] == [
        ("not_applied", _today().isoformat())
    ]


def test_updating_a_job_adds_no_event(db_path):
    job_id = _job()
    save_job_analysis(
        title="Backend", company="Acme", country="US", id=job_id, score=80
    )
    assert len(get_job(id=job_id).timeline) == 1


def test_occurred_at_dates_the_event_and_the_timeline_line(db_path):
    job_id = _job()
    result = set_application_status(
        status="applied", id=job_id, notes="portal", occurred_at=_ago(1)
    )
    assert result.success
    assert result.status == "applied"
    assert result.occurred_at == _ago(1)
    assert result.status_notes == f"[{_ago(1)}] applied — portal"
    job = get_job(id=job_id).job
    assert job.applied_at == _ago(1)
    assert job.days_since_activity == 0  # saved today, so today is the latest event


def test_applied_before_the_day_it_was_saved_still_counts(db_path):
    """The everyday case: apply first, save the job in Runway afterwards."""
    job_id = _job()
    result = set_application_status(status="applied", id=job_id, occurred_at=_ago(4))
    assert result.status == "applied"
    assert get_job(id=job_id).job.status == "applied"
    assert [e.status for e in result.timeline] == ["applied", "not_applied"]


def test_default_date_is_today(db_path):
    job_id = _job()
    result = set_application_status(status="applied", id=job_id)
    assert result.occurred_at == _today().isoformat()
    assert result.status_notes is None  # no note, no line: unchanged behaviour


def test_a_back_dated_event_never_overrides_a_later_one(db_path):
    job_id = _job()
    set_application_status(status="interviewing", id=job_id, occurred_at=_ago(0))
    result = set_application_status(
        status="applied", id=job_id, notes="forgot to log it", occurred_at=_ago(5)
    )
    assert result.success
    assert result.status == "interviewing"
    assert result.recorded_status == "applied"
    assert "stays interviewing" in result.message
    assert get_job(id=job_id).job.status == "interviewing"
    assert get_job(id=job_id).job.applied_at == _ago(5)


def test_timeline_is_ordered_by_when_it_happened(db_path):
    job_id = _job()
    set_application_status(status="interviewing", id=job_id, occurred_at=_ago(0))
    set_application_status(status="applied", id=job_id, occurred_at=_ago(5))
    statuses = [e.status for e in get_job(id=job_id).timeline]
    assert statuses == ["applied", "not_applied", "interviewing"]


def test_same_day_events_keep_the_order_they_were_logged(db_path):
    job_id = _job()
    set_application_status(status="applied", id=job_id)
    set_application_status(status="rejected", id=job_id)
    assert get_job(id=job_id).job.status == "rejected"


@pytest.mark.parametrize("bad", ["yesterday", "14/12/2026", "2026-13-01"])
def test_an_unreadable_date_is_refused_and_changes_nothing(db_path, bad):
    job_id = _job()
    result = set_application_status(status="applied", id=job_id, occurred_at=bad)
    assert not result.success
    assert result.error == "invalid_date"
    assert get_job(id=job_id).job.status == "not_applied"
    assert len(get_job(id=job_id).timeline) == 1


def test_a_future_date_is_refused_but_tomorrow_is_allowed(db_path):
    job_id = _job()
    future = (_today() + timedelta(days=3)).isoformat()
    assert set_application_status(
        status="applied", id=job_id, occurred_at=future
    ).error == ("invalid_date")
    tomorrow = (_today() + timedelta(days=1)).isoformat()
    assert set_application_status(
        status="applied", id=job_id, occurred_at=tomorrow
    ).success


def test_a_full_timestamp_is_read_as_its_date(db_path):
    job_id = _job()
    result = set_application_status(
        status="applied", id=job_id, occurred_at=f"{_ago(2)}T09:30:00-05:00"
    )
    assert result.occurred_at == _ago(2)


def test_list_jobs_carries_the_derived_dates(db_path):
    job_id = _job()
    set_application_status(status="applied", id=job_id, occurred_at=_ago(3))
    (job,) = list_jobs().jobs
    assert job.applied_at == _ago(3)
    assert job.last_activity_at == _today().isoformat()


def test_delete_job_removes_its_events(db_path):
    job_id = _job()
    set_application_status(status="applied", id=job_id)
    assert delete_job(id=job_id).success
    with connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM status_events").fetchone()[0] == 0


# --- backfill -----------------------------------------------------------------


def _legacy_job(conn, job_id, status, notes, analyzed_at="2026-11-01T10:00:00+00:00"):
    conn.execute(
        "INSERT INTO jobs (id, url, title, company, status, status_notes, analyzed_at) "
        "VALUES (?, ?, 't', 'c', ?, ?, ?)",
        (job_id, f"https://x.test/{job_id}", status, notes, analyzed_at),
    )


def _events(conn, job_id):
    return [
        (r[0], r[1], r[2], r[3])
        for r in conn.execute(
            "SELECT status, occurred_at, note, source FROM status_events "
            "WHERE job_id = ? ORDER BY occurred_at, rowid",
            (job_id,),
        )
    ]


def test_backfill_reads_timeline_lines_exactly(db_path):
    with connect(write=True) as conn:
        _legacy_job(
            conn,
            "a" * 32,
            "interviewing",
            "[2026-11-03] applied — portal\n[2026-11-10] interviewing — screen\nwith Sam",
        )
        _backfill_status_events(conn)
        assert _events(conn, "a" * 32) == [
            ("not_applied", "2026-11-01", None, "saved"),
            ("applied", "2026-11-03", "portal", "imported"),
            ("interviewing", "2026-11-10", "screen\nwith Sam", "imported"),
        ]


def test_backfill_marks_an_undated_status_change_as_approximate(db_path):
    with connect(write=True) as conn:
        _legacy_job(conn, "b" * 32, "applied", None)
        _backfill_status_events(conn)
        events = _events(conn, "b" * 32)
    assert events[0] == ("not_applied", "2026-11-01", None, "saved")
    assert events[1][0] == "applied" and events[1][1] == "2026-11-01"
    assert events[1][3] == "inferred"
    job = get_job(id="b" * 32)
    assert job.job.status == "applied"
    assert job.timeline[-1].approximate is True


def test_backfill_keeps_an_unparsed_line_and_says_so(db_path, capsys):
    with connect(write=True) as conn:
        _legacy_job(conn, "c" * 32, "not_applied", "hand-edited line")
        _backfill_status_events(conn)
        assert _events(conn, "c" * 32) == [("not_applied", "2026-11-01", None, "saved")]
        notes = conn.execute(
            "SELECT status_notes FROM jobs WHERE id = ?", ("c" * 32,)
        ).fetchone()[0]
    assert notes == "hand-edited line"
    assert "unparsed" in capsys.readouterr().err


def test_backfill_runs_once_per_job(db_path):
    with connect(write=True) as conn:
        _legacy_job(conn, "d" * 32, "applied", "[2026-11-03] applied — portal")
        _backfill_status_events(conn)
        _backfill_status_events(conn)
        assert len(_events(conn, "d" * 32)) == 2


def test_upgrading_a_real_040_database_backfills_its_timeline(db_path):
    shutil.copyfile(_FIXTURE_040, db_path)
    (job,) = list_jobs().jobs
    assert job.status == "applied"
    assert job.applied_at == "2026-12-16"
    timeline = get_job(id=job.id).timeline
    assert [(e.status, e.occurred_at, e.approximate) for e in timeline] == [
        ("not_applied", "2026-12-16", False),
        ("applied", "2026-12-16", False),
    ]
    assert timeline[1].note == "sent tailored"
    raw = sqlite3.connect(db_path)
    assert raw.execute("PRAGMA user_version").fetchone()[0] == _SCHEMA_VERSION == 7
    raw.close()


def test_a_legacy_json_import_gets_events(db_path):
    """The fresh-schema path (an old jobs.json) runs the same backfill."""
    from tests.test_migration import _job as legacy_job
    from tests.test_migration import _write_jobs_json

    _write_jobs_json(db_path.parent, [legacy_job(status="applied")])
    (job,) = list_jobs().jobs
    timeline = get_job(id=job.id).timeline
    assert [e.status for e in timeline] == ["not_applied", "applied"]
    assert timeline[-1].approximate is True

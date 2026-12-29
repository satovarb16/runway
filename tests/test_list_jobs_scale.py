"""list_jobs at real size (0.6.0): compact pages, search, and time filters."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone

import pytest

import server
from tools.jobs_store import list_jobs, save_job_analysis, set_application_status


def _ago(days: int) -> str:
    return (datetime.now(timezone.utc).date() - timedelta(days=days)).isoformat()


def _save(n: int, **kw):
    args = {
        "title": f"Engineer {n}",
        "company": f"Company {n}",
        "country": "United States",
        "url": f"https://jobs.test/{n}",
        "score": 50 + n % 50,
        "recommendation": "CONSIDER",
        "notes": "Strong Go and Postgres match. Missing Terraform. " * 6,
    }
    args.update(kw)
    return save_job_analysis(**args)


def _many(count: int) -> list[str]:
    ids = []
    for n in range(count):
        job = _save(n)
        set_application_status(
            status="applied", id=job.id, notes="sent the general resume " * 3
        )
        ids.append(job.id)
    return ids


# --- compact pages -----------------------------------------------------------


def test_compact_by_default_and_full_on_request(db_path):
    _many(1)
    (compact,) = list_jobs().jobs
    assert compact.notes is None and compact.status_notes is None
    assert compact.country is None and "notes" not in compact.model_dump()
    assert compact.title == "Engineer 0" and compact.applied_at is not None
    (full,) = list_jobs(fields="full").jobs
    assert (
        full.notes.startswith("Strong Go") and "sent the general" in full.status_notes
    )
    assert list_jobs().fields == "compact"


def test_pages_of_fifty_with_total_and_has_more(db_path):
    _many(60)
    first = list_jobs()
    assert (first.count, first.total, first.has_more) == (50, 60, True)
    second = list_jobs(offset=50)
    assert (second.count, second.total, second.has_more) == (10, 60, False)
    assert {j.id for j in first.jobs}.isdisjoint(j.id for j in second.jobs)
    assert list_jobs(limit=5).count == 5


def test_default_call_at_300_jobs_stays_under_5k_tokens(db_path):
    """Measured on the wire payload, at about 4 characters per token."""
    _many(300)
    blocks, structured = asyncio.run(server.mcp.call_tool("list_jobs", {}))
    # The text block is what the model reads; the structured copy is for clients.
    text = "".join(b.text for b in blocks)
    assert len(text) / 4 < 5000, f"text: {len(text)} chars"
    assert len(json.dumps(structured)) / 4 < 5000


# --- search --------------------------------------------------------------------


def test_title_search_is_case_insensitive(db_path):
    _save(1, title="Senior Backend Engineer")
    _save(2, title="Data Scientist")
    assert [j.title for j in list_jobs(title="backend").jobs] == [
        "Senior Backend Engineer"
    ]


def test_query_searches_title_company_custom_title_and_notes(db_path):
    _save(1, company="Datadog", notes="n")
    _save(2, url=None, custom_title="Acme referral role", notes="n")
    _save(3, notes="Needs Terraform and Kafka")
    _save(4, notes="n")
    assert list_jobs(query="datadog").total == 1
    assert list_jobs(query="REFERRAL").total == 1
    assert list_jobs(query="kafka").total == 1
    assert list_jobs(query="engineer").total == 4


def test_search_text_is_literal(db_path):
    _save(1, title="100% remote")
    _save(2, title="Onsite")
    assert list_jobs(title="100%").total == 1
    assert list_jobs(title="%").total == 1


# --- time filters --------------------------------------------------------------


def _applied(n: int, days_ago: int, status: str = "applied") -> str:
    job = _save(n)
    set_application_status(status="applied", id=job.id, occurred_at=_ago(days_ago))
    if status != "applied":
        set_application_status(status=status, id=job.id, occurred_at=_ago(days_ago))
    return job.id


def test_applied_since_and_before_use_the_applied_date(db_path):
    old = _applied(1, 40)
    recent = _applied(2, 3)
    _save(3)  # never applied
    assert [j.id for j in list_jobs(applied_since=_ago(7)).jobs] == [recent]
    assert [j.id for j in list_jobs(applied_before=_ago(7)).jobs] == [old]
    assert list_jobs(applied_since=_ago(60), applied_before=_ago(0)).total == 2


def test_stale_for_days_finds_quiet_active_applications(db_path):
    """Saved long ago, so the saved event doesn't count as activity."""
    quiet = []
    for n, days, status in (
        (1, 20, "applied"),
        (2, 15, "interviewing"),
        (3, 2, "applied"),
        (4, 30, "rejected"),
    ):
        job = _save(n)
        with_saved_date_in_past(job.id, days + 1)
        set_application_status(status=status, id=job.id, occurred_at=_ago(days))
        if days >= 10 and status in ("applied", "interviewing"):
            quiet.append(job.id)
    assert sorted(j.id for j in list_jobs(stale_for_days=10).jobs) == sorted(quiet)


def with_saved_date_in_past(job_id: str, days: int) -> None:
    from tools._db import connect

    with connect(write=True) as conn:
        conn.execute(
            "UPDATE status_events SET occurred_at = ? WHERE job_id = ? AND source = 'saved'",
            (_ago(days), job_id),
        )


def test_active_since_and_sort_by_last_activity(db_path):
    a = _save(1)
    b = _save(2)
    with_saved_date_in_past(a.id, 30)
    with_saved_date_in_past(b.id, 30)
    set_application_status(status="applied", id=a.id, occurred_at=_ago(20))
    set_application_status(status="applied", id=b.id, occurred_at=_ago(2))
    assert [j.id for j in list_jobs(active_since=_ago(7)).jobs] == [b.id]
    assert [j.id for j in list_jobs(sort_by="last_activity_at").jobs] == [b.id, a.id]


# --- input errors --------------------------------------------------------------


@pytest.mark.parametrize(
    "kwargs, fragment",
    [
        ({"applied_since": "last week"}, "applied_since"),
        ({"stale_for_days": 0}, "stale_for_days"),
        ({"fields": "everything"}, "fields"),
        ({"offset": -1}, "offset"),
        ({"limit": 0}, "limit"),
        ({"sort_by": "title"}, "sort_by"),
        ({"query": "  "}, "query"),
    ],
)
def test_bad_arguments_are_explained(db_path, kwargs, fragment):
    result = list_jobs(**kwargs)
    assert not result.success
    assert fragment in result.error_message


def test_has_applied_means_applied_at_some_point(db_path):
    applied = _save(1)
    set_application_status(status="applied", id=applied.id, occurred_at=_ago(9))
    set_application_status(status="rejected", id=applied.id, occurred_at=_ago(2))
    never = _save(2)
    assert [j.id for j in list_jobs(has_applied=True).jobs] == [applied.id]
    assert [j.id for j in list_jobs(has_applied=False).jobs] == [never.id]

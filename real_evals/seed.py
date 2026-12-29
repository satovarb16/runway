"""Build a case's starting database with Runway's own functions.

Every helper writes to the database named by RUNWAY_DB_PATH, which the runner
sets before calling a case's seed function. Dates are relative to today, so a
case means the same thing whenever it runs.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from tools._db import connect
from tools.jobs_store import save_job_analysis, set_application_status
from tools.resumes import save_resume_version
from tools.work_auth import set_work_authorization

CV = (
    "Jane Doe - Backend Engineer. 6 years backend. Python (Django, FastAPI), Go, "
    "PostgreSQL, Kubernetes, AWS. Acme Payments (2021-now): led migration of the ledger "
    "service to Go; cut p99 latency 40%. ShopCo (2018-2021): built the order pipeline in "
    "Django handling 2M orders/day."
)


def ago(days: int) -> str:
    return (datetime.now(timezone.utc).date() - timedelta(days=days)).isoformat()


def resume(label: str = "General", content: str = CV, **kw) -> str:
    return save_resume_version(content=content, label=label, **kw).id


def countries(*names: str) -> None:
    set_work_authorization(countries=list(names))


def job(
    title: str,
    company: str,
    *,
    url: str | None = None,
    saved_days_ago: int = 30,
    events: tuple[tuple[str, int, str | None], ...] = (),
    country: str = "United States",
    score: int | None = None,
    recommendation: str | None = None,
    notes: str | None = None,
    custom_title: str | None = None,
) -> str:
    """Save a job as if it was saved `saved_days_ago` days ago, then log `events`.

    events: (status, days_ago, note) in the order they happened.
    """
    saved = save_job_analysis(
        title=title,
        company=company,
        country=country,
        url=url,
        custom_title=custom_title,
        score=score,
        recommendation=recommendation,
        notes=notes,
    )
    assert saved.success, saved.message
    with connect(write=True) as conn:
        conn.execute(
            "UPDATE status_events SET occurred_at = ? WHERE job_id = ? AND source = 'saved'",
            (ago(saved_days_ago), saved.id),
        )
    for status, days_ago, note in events:
        result = set_application_status(
            status=status, id=saved.id, occurred_at=ago(days_ago), notes=note
        )
        assert result.success, result.message
    return saved.id

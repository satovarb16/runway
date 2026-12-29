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
    missing: tuple[str, ...] | list[str] = (),
    matched: tuple[str, ...] | list[str] = (),
    required: tuple[str, ...] | list[str] = (),
    scored_by: str | None = "claude-seed",
    legacy_score: bool = False,
) -> str:
    """Save a job as if it was saved `saved_days_ago` days ago, then log `events`.

    events: (status, days_ago, note) in the order they happened.
    missing / matched / required: the analysis's skill lists (0.7.0).
    legacy_score: make the score look saved before 0.7.0 (model and rubric unknown).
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
        matched_skills=list(matched) or None,
        missing_skills=list(missing) or None,
        required_missing=list(required) or None,
        scored_by=scored_by if score is not None else None,
    )
    assert saved.success, saved.message
    if legacy_score:
        with connect(write=True) as conn:
            conn.execute(
                "UPDATE jobs SET scored_by = NULL, rubric_version = NULL WHERE id = ?",
                (saved.id,),
            )
            conn.execute(
                "UPDATE score_history SET scored_by = NULL, rubric_version = NULL WHERE job_id = ?",
                (saved.id,),
            )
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


def sent_file(
    job_id: str, name: str, data: bytes, sent_on_days_ago: int = 0, version=None
) -> str:
    """Record a file as sent for a job (0.8.0), from a throwaway copy on disk."""
    import tempfile
    from pathlib import Path

    from tools.files import record_sent_document

    folder = Path(tempfile.mkdtemp(prefix="runway-seed-"))
    (folder / name).write_bytes(data)
    result = record_sent_document(
        job_id=job_id,
        path=str(folder / name),
        resume_version_id=version,
        sent_on=ago(sent_on_days_ago),
    )
    assert result.success, result.message
    return result.document.id

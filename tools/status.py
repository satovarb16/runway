"""runway_status: is Runway set up, what does it hold, how is it configured.

One cheap, read-only call that the /runway:start and /runway:review skills
make first, so setup is checked up front instead of discovered by running
into analyze_job's no_resume and then no_work_authorization errors.

It never returns resume or posting text: only labels, ids, dates and counts,
so it stays small whatever the database holds.
"""

from __future__ import annotations

import os
import sqlite3
from importlib import metadata

from pydantic import BaseModel

from tools._db import _SCHEMA_VERSION, connect, resolve_db_path
from tools.resumes import _general_resume, _pinned_general_id
from tools.work_auth import _declared_authorizations

_FOLLOW_UP_ENV = "RUNWAY_FOLLOW_UP_DAYS"
_DEFAULT_FOLLOW_UP_DAYS = 10
_STATUSES = (
    "not_applied",
    "applied",
    "interviewing",
    "offer",
    "rejected",
    "withdrawn",
    "ghosted",
)


def package_version() -> str:
    try:
        return metadata.version("runway-mcp")
    except metadata.PackageNotFoundError:
        return "unknown"


def follow_up_after_days() -> tuple[int, str | None]:
    """The plugin's follow_up_after_days setting, or 10 with a warning if unusable."""
    raw = os.environ.get(_FOLLOW_UP_ENV, "").strip()
    if not raw or "${" in raw:
        return _DEFAULT_FOLLOW_UP_DAYS, None
    try:
        value = int(float(raw))
    except ValueError:
        value = 0
    if value < 1:
        return (
            _DEFAULT_FOLLOW_UP_DAYS,
            f"follow_up_after_days setting {raw!r} is not a positive number; using "
            f"{_DEFAULT_FOLLOW_UP_DAYS}.",
        )
    return value, None


class GeneralResumeInfo(BaseModel):
    id: str
    label: str
    saved_at: str
    pinned: bool


class WorkAuthorizationInfo(BaseModel):
    declared: bool
    countries: list[str] = []


class SetupInfo(BaseModel):
    ready: bool
    next_step: str | None  # "save_resume" | "declare_countries" | None
    general_resume: GeneralResumeInfo | None = None
    resume_versions: int = 0
    work_authorization: WorkAuthorizationInfo


class JobsInfo(BaseModel):
    total: int = 0
    by_status: dict[str, int] = {}
    last_saved_at: str | None = None


class SettingsInfo(BaseModel):
    follow_up_after_days: int
    db_path_source: str  # "default" | "setting" | "override"


class RunwayStatus(BaseModel):
    success: bool
    version: str
    schema_version: int
    db_path: str
    setup: SetupInfo | None = None
    jobs: JobsInfo | None = None
    settings: SettingsInfo | None = None
    warnings: list[str] = []
    error: str | None = None  # "corrupt"
    message: str | None = None


def runway_status() -> RunwayStatus:
    path, source, path_warning = resolve_db_path()
    follow_up, follow_up_warning = follow_up_after_days()
    warnings = [w for w in (path_warning, follow_up_warning) if w]
    base = {
        "version": package_version(),
        "schema_version": _SCHEMA_VERSION,
        "db_path": str(path),
    }
    try:
        with connect() as conn:
            general = _general_resume(conn=conn)
            pinned = _pinned_general_id(conn)
            versions = conn.execute("SELECT COUNT(*) FROM resume_versions").fetchone()[
                0
            ]
            declared = _declared_authorizations(conn)
            counts = {
                r["status"]: r["n"]
                for r in conn.execute(
                    "SELECT status, COUNT(*) AS n FROM jobs GROUP BY status"
                )
            }
            last_saved = conn.execute("SELECT MAX(analyzed_at) FROM jobs").fetchone()[0]
    except (ValueError, sqlite3.Error) as exc:
        return RunwayStatus(success=False, error="corrupt", message=str(exc), **base)

    if general is None:
        next_step = "save_resume"
    elif declared is None:
        next_step = "declare_countries"
    else:
        next_step = None

    total = sum(counts.values())
    if total == 0 and versions == 0 and source == "setting":
        warnings.append(
            f"The database at {path} is empty. If you expected your data here, check "
            f"the db_path setting."
        )

    return RunwayStatus(
        success=True,
        setup=SetupInfo(
            ready=next_step is None,
            next_step=next_step,
            general_resume=(
                GeneralResumeInfo(
                    id=general.id,
                    label=general.label,
                    saved_at=general.created_at,
                    pinned=pinned == general.id,
                )
                if general
                else None
            ),
            resume_versions=versions,
            work_authorization=WorkAuthorizationInfo(
                declared=declared is not None,
                countries=[d.raw for d in declared or []],
            ),
        ),
        jobs=JobsInfo(
            total=total,
            by_status={s: counts.get(s, 0) for s in _STATUSES},
            last_saved_at=last_saved,
        ),
        settings=SettingsInfo(follow_up_after_days=follow_up, db_path_source=source),
        warnings=warnings,
        **base,
    )

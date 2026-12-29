"""job_stats and show_dashboard: how the search is going, in numbers and on one page.

Both come from one function, so the chat answer and the page can never
disagree. The page is a fixed template shipped with the package; the server
only fills its JSON data block. No chart library, no web fonts, no network:
it opens from disk and works offline.

The same template is also an MCP App (io.modelcontextprotocol/ui): hosts that
support it, such as Claude Desktop, show it inside the chat. For that, the
official ext-apps client bundle is inlined, unchanged, from the package
(templates/ext-apps-app-with-deps-2.2.0.js, Apache-2.0/MIT, see
templates/EXT_APPS_LICENSE), so even the in-chat page loads nothing.
"""

from __future__ import annotations

import json
import re
import sqlite3
import statistics
from datetime import date, datetime, timedelta, timezone
from importlib import resources
from pathlib import Path

from pydantic import BaseModel

from tools._db import connect, resolve_db_path
from tools.skills import SkillCount, skill_gaps
from tools.status import follow_up_after_days

_STATUS_ORDER = (
    "not_applied",
    "applied",
    "interviewing",
    "offer",
    "rejected",
    "ghosted",
    "withdrawn",
)
_STATUS_LABELS = {
    "not_applied": "Not applied",
    "applied": "Applied",
    "interviewing": "Interviewing",
    "offer": "Offer",
    "rejected": "Rejected",
    "ghosted": "Ghosted",
    "withdrawn": "Withdrawn",
}
_ACTIVE = ("applied", "interviewing")
_REPLIES = ("interviewing", "offer", "rejected")
_WEEKS = 8
_ATTENTION_ROWS = 8
_SMALL_SAMPLE = 5
_TEMPLATE_MARKER = "/*RUNWAY_DATA*/{}"
_SDK_MARKER = "<!--RUNWAY_SDK-->"
_SDK_FILE = "templates/ext-apps-app-with-deps-2.2.0.js"
_SDK_EXPORTS = re.compile(r"export\s*\{([^}]*)\}\s*;?\s*$")
DASHBOARD_URI = "ui://runway/dashboard"
APP_MIME_TYPE = "text/html;profile=mcp-app"


class WeekCount(BaseModel):
    week_start: str  # Monday, YYYY-MM-DD
    applied: int


class AttentionJob(BaseModel):
    id: str
    company: str
    title: str
    status: str
    days_quiet: int
    group: str  # "follow_up" | "possibly_ghosted"


class JobStats(BaseModel):
    success: bool
    as_of: str | None = None  # today, YYYY-MM-DD (UTC)
    total_jobs: int = 0
    by_status: dict[str, int] = {}
    applied: int = 0  # jobs with an `applied` event
    applied_this_week: int = 0
    interviewing: int = 0  # current status
    offers: int = 0  # current status
    reached_interview: int = 0  # applied jobs that ever reached interviewing or offer
    interview_rate: float | None = (
        None  # reached_interview / applied; None if none applied
    )
    median_days_to_reply: float | None = (
        None  # applied -> first interview/offer/rejection
    )
    replies_counted: int = 0
    # Fewer than 5 applications: rates and medians say little yet.
    small_sample: bool = True
    weekly: list[WeekCount] = []  # last 8 weeks, oldest first
    follow_up_after_days: int = 10
    needs_attention: list[AttentionJob] = []  # up to 8, quietest first
    needs_attention_total: int = 0
    # Top 5 skills most often missing from the resume (0.7.0), and how many
    # jobs the count covers. Empty until some saved job has skill data.
    top_missing_skills: list[SkillCount] = []
    jobs_with_skills: int = 0
    error: str | None = None
    message: str | None = None


class ShowDashboardResult(BaseModel):
    success: bool
    path: str | None = None  # the HTML file, written every time
    # The page's numbers. Hosts that show MCP Apps hand this to the in-chat
    # page as structuredContent; elsewhere it's the same summary in text.
    dashboard: dict | None = None
    error: str | None = None  # "invalid_input" | "corrupt" | "write_error"
    message: str | None = None


def _today() -> date:
    return datetime.now(timezone.utc).date()


def job_stats() -> JobStats:
    """How the search is going: counts, weekly applications, rates, and what's overdue.

    Read-only. Dates are when things happened (status events), not when they
    were logged. This tool NEVER raises.
    """
    try:
        with connect() as conn:
            stats = _compute(conn)
    except (ValueError, sqlite3.Error) as exc:
        return JobStats(success=False, error="corrupt", message=str(exc))
    gaps = skill_gaps(limit=5)
    if gaps.success and gaps.groups:
        stats.top_missing_skills = gaps.groups[0].skills
        stats.jobs_with_skills = gaps.jobs_with_skills
    return stats


def _compute(conn: sqlite3.Connection) -> JobStats:
    today = _today()
    follow_up, _warning = follow_up_after_days()

    jobs = {
        r["id"]: r
        for r in conn.execute("SELECT id, company, title, status FROM jobs").fetchall()
    }
    events: dict[str, list[tuple[str, date]]] = {job_id: [] for job_id in jobs}
    for r in conn.execute(
        "SELECT job_id, status, occurred_at FROM status_events ORDER BY occurred_at, rowid"
    ):
        if r["job_id"] in events:
            events[r["job_id"]].append(
                (r["status"], date.fromisoformat(r["occurred_at"][:10]))
            )

    by_status = dict.fromkeys(_STATUS_ORDER, 0)
    for job in jobs.values():
        by_status[job["status"]] = by_status.get(job["status"], 0) + 1

    this_week = today - timedelta(days=today.weekday())
    weeks = [this_week - timedelta(weeks=n) for n in range(_WEEKS - 1, -1, -1)]
    weekly = dict.fromkeys(weeks, 0)

    applied = reached = applied_this_week = 0
    reply_days: list[int] = []
    attention: list[AttentionJob] = []
    for job_id, job in jobs.items():
        timeline = events[job_id]
        applied_on = next((d for s, d in timeline if s == "applied"), None)
        if applied_on is not None:
            applied += 1
            week = applied_on - timedelta(days=applied_on.weekday())
            if week in weekly:
                weekly[week] += 1
            if applied_on >= this_week:
                applied_this_week += 1
            if any(s in ("interviewing", "offer") for s, _ in timeline):
                reached += 1
            reply = next(
                (d for s, d in timeline if s in _REPLIES and d >= applied_on), None
            )
            if reply is not None:
                reply_days.append((reply - applied_on).days)
        if job["status"] in _ACTIVE and timeline:
            quiet = (today - max(d for _, d in timeline)).days
            if quiet > follow_up:
                attention.append(
                    AttentionJob(
                        id=job_id,
                        company=job["company"],
                        title=job["title"],
                        status=job["status"],
                        days_quiet=quiet,
                        group="possibly_ghosted"
                        if quiet > 3 * follow_up
                        else "follow_up",
                    )
                )
    attention.sort(key=lambda a: a.days_quiet, reverse=True)

    return JobStats(
        success=True,
        as_of=today.isoformat(),
        total_jobs=len(jobs),
        by_status=by_status,
        applied=applied,
        applied_this_week=applied_this_week,
        interviewing=by_status["interviewing"],
        offers=by_status["offer"],
        reached_interview=reached,
        interview_rate=round(reached / applied, 3) if applied else None,
        median_days_to_reply=statistics.median(reply_days) if reply_days else None,
        replies_counted=len(reply_days),
        small_sample=applied < _SMALL_SAMPLE,
        weekly=[
            WeekCount(week_start=w.isoformat(), applied=n) for w, n in weekly.items()
        ],
        follow_up_after_days=follow_up,
        needs_attention=attention[:_ATTENTION_ROWS],
        needs_attention_total=len(attention),
    )


# ---------------------------------------------------------------------------
# The page
# ---------------------------------------------------------------------------


def _short(day: date) -> str:
    return f"{day:%b} {day.day}"


def dashboard_data(stats: JobStats) -> dict:
    """The page's data block: display-ready, so the template does no arithmetic."""
    rate = (
        f"{round(stats.interview_rate * 100)}%"
        if stats.interview_rate is not None
        else "—"
    )
    median = stats.median_days_to_reply
    return {
        "updated": _short(date.fromisoformat(stats.as_of)) + f", {stats.as_of[:4]}",
        "total_jobs": stats.total_jobs,
        "follow_up_days": stats.follow_up_after_days,
        "small_sample": stats.small_sample,
        "figures": {
            "applied": stats.applied,
            "applied_note": f"+{stats.applied_this_week} this week"
            if stats.applied_this_week
            else "",
            "interviewing": stats.interviewing,
            "offers": stats.offers,
            "response_rate": rate,
            "response_note": f"{stats.reached_interview} of {stats.applied} reached an interview"
            if stats.applied
            else "No applications yet",
            "median_days_to_reply": "—" if median is None else f"{median:g}",
        },
        "weekly": [
            {"week": _short(date.fromisoformat(w.week_start)), "n": w.applied}
            for w in stats.weekly
        ],
        "pipeline": [
            {"status": _STATUS_LABELS[s], "n": stats.by_status.get(s, 0)}
            for s in _STATUS_ORDER
        ],
        "attention": [
            {
                "company": a.company,
                "role": a.title,
                "status": _STATUS_LABELS.get(a.status, a.status),
                "days": a.days_quiet,
                "group": "ghosted" if a.group == "possibly_ghosted" else "follow_up",
            }
            for a in stats.needs_attention
        ],
        "attention_more": stats.needs_attention_total - len(stats.needs_attention),
        "skills": [
            {"skill": s.skill, "n": s.missing_in} for s in stats.top_missing_skills
        ],
        "skills_base": stats.jobs_with_skills,
    }


def _safe_json(data: dict) -> str:
    """JSON that can't end the <script> block it sits in, whatever a company is called."""
    return (
        json.dumps(data, ensure_ascii=False)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _template() -> str:
    return (
        resources.files("tools")
        .joinpath("templates/dashboard.html")
        .read_text(encoding="utf-8")
    )


def _sdk_script() -> str:
    """The ext-apps bundle as an inline module, with its App class published.

    An inline module can't import another, and the bundle names App only in
    its closing export statement. So the bundle is inlined as published and
    one line after it puts that binding on globalThis, where the page's own
    module (which runs next, modules run in order) picks it up.
    """
    sdk = resources.files("tools").joinpath(_SDK_FILE).read_text(encoding="utf-8")
    if "</script" in sdk.lower() or "<!--" in sdk:
        raise ValueError("the ext-apps bundle cannot be inlined into a script element")
    exports = _SDK_EXPORTS.search(sdk)
    if exports is None:
        raise ValueError("the ext-apps bundle does not end in an export statement")
    names = {}
    for pair in exports.group(1).split(","):
        local, _, exported = pair.strip().partition(" as ")
        names[(exported or local).strip()] = local.strip()
    if "App" not in names:
        raise ValueError("the ext-apps bundle does not export App")
    return (
        f'<script type="module">\n{sdk}\n'
        f"globalThis.runwayApps = {{ App: {names['App']} }};\n</script>"
    )


def _fill(template: str, marker: str, value: str) -> str:
    if template.count(marker) != 1:
        raise ValueError(f"dashboard template must contain {marker!r} exactly once")
    return template.replace(marker, value)


def render_html(stats: JobStats) -> str:
    """The standalone page: numbers in the data block, no app code."""
    page = _fill(_template(), _TEMPLATE_MARKER, _safe_json(dashboard_data(stats)))
    return _fill(page, _SDK_MARKER, "")


def app_html() -> str:
    """The in-chat page: no numbers of its own; they arrive as the tool result."""
    page = _fill(_template(), _TEMPLATE_MARKER, "null")
    return _fill(page, _SDK_MARKER, _sdk_script())


def show_dashboard(path: str | None = None) -> ShowDashboardResult:
    """Show the dashboard: inside the chat where the host supports it, and as a file.

    Always writes the HTML file and returns its path (default: dashboard.html
    next to the database). Hosts that show MCP Apps (Claude Desktop) also
    render it in the conversation from the `dashboard` numbers. The page is
    fixed: headline numbers, applications per week, where every job stands,
    and what needs attention. It works offline and changes no data.
    This tool NEVER raises.
    """
    if path is None or not path.strip():
        target = resolve_db_path()[0].parent / "dashboard.html"
    else:
        target = Path(path.strip()).expanduser()
        if not target.is_absolute():
            return ShowDashboardResult(
                success=False,
                error="invalid_input",
                message=f"path must be absolute, got {path!r}.",
            )
        if target.suffix == "":
            target = target / "dashboard.html"
    stats = job_stats()
    if not stats.success:
        return ShowDashboardResult(
            success=False, error=stats.error, message=stats.message
        )
    try:
        html = render_html(stats)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(html, encoding="utf-8")
    except (OSError, ValueError) as exc:
        return ShowDashboardResult(success=False, error="write_error", message=str(exc))
    return ShowDashboardResult(
        success=True, path=str(target), dashboard=dashboard_data(stats)
    )

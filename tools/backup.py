"""export_data and import_data (0.8.0): your data out, as a file you control.

JSON is the backup: every table, row for row, files included (base64), so an
export imported into an empty database restores it exactly. CSV is one row per
job, for a spreadsheet. Markdown is a report you can read. Exports go to a new
file at an absolute path the user chose; nothing is ever overwritten, and
nothing leaves the computer.
"""

from __future__ import annotations

import base64
import csv
import io
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from pydantic import BaseModel

from tools._db import _SCHEMA_VERSION, connect
from tools.files import FileError, write_new_file
from tools.status import package_version

EXPORT_MARKER = "runway-export"
EXPORT_FORMAT_VERSION = 1

# Parents before children, so foreign keys hold while importing.
_TABLES = (
    "jobs",
    "job_descriptions",
    "status_events",
    "job_skills",
    "score_history",
    "resume_versions",
    "resume_files",
    "sent_documents",
    "work_authorizations",
    "settings",
)
_BLOB_COLUMNS = {("resume_files", "content"), ("sent_documents", "content")}


class ExportResult(BaseModel):
    success: bool
    path: str | None = None
    format: str | None = None
    counts: dict[str, int] = {}  # rows per table (json) or jobs (csv, markdown)
    error: str | None = None  # "invalid_input" | "file_error" | "corrupt"
    message: str | None = None


class ImportResult(BaseModel):
    success: bool
    counts: dict[str, int] = {}
    error: str | None = (
        None  # "invalid_input" | "file_error" | "not_empty" | "too_new" | "corrupt"
    )
    message: str | None = None


def _columns(conn: sqlite3.Connection, table: str) -> list[str]:
    return [r["name"] for r in conn.execute(f"PRAGMA table_info('{table}')")]


def _dump(conn: sqlite3.Connection) -> dict[str, list[dict]]:
    tables: dict[str, list[dict]] = {}
    for table in _TABLES:
        rows = []
        for row in conn.execute(f"SELECT * FROM {table} ORDER BY rowid"):
            record = dict(row)
            for column in record:
                if (table, column) in _BLOB_COLUMNS and record[column] is not None:
                    record[column] = base64.b64encode(record[column]).decode("ascii")
            rows.append(record)
        tables[table] = rows
    return tables


def export_data(format: str, path: str) -> ExportResult:
    """Write everything Runway holds to a new file at `path`.

    format: "json" (the full backup, files included; import_data restores it),
    "csv" (one row per job, for a spreadsheet) or "markdown" (a readable
    report). `path` must be absolute and must not exist yet.
    This tool NEVER raises.
    """
    if format not in ("json", "csv", "markdown"):
        return ExportResult(
            success=False,
            error="invalid_input",
            message=f"format must be json, csv or markdown, got {format!r}.",
        )
    try:
        with connect() as conn:
            if format == "json":
                tables = _dump(conn)
                document = {
                    "format": EXPORT_MARKER,
                    "format_version": EXPORT_FORMAT_VERSION,
                    "schema_version": _SCHEMA_VERSION,
                    "runway_version": package_version(),
                    "exported_at": datetime.now(timezone.utc).isoformat(),
                    "tables": tables,
                }
                data = json.dumps(document, indent=1, ensure_ascii=False).encode(
                    "utf-8"
                )
                counts = {t: len(rows) for t, rows in tables.items()}
            else:
                data, counts = _readable(conn, format)
    except (ValueError, sqlite3.Error) as exc:
        return ExportResult(success=False, error="corrupt", message=str(exc))
    try:
        written = write_new_file(path, data)
    except (FileError, OSError) as exc:
        return ExportResult(success=False, error="file_error", message=str(exc))
    return ExportResult(success=True, path=str(written), format=format, counts=counts)


def _readable(conn: sqlite3.Connection, format: str) -> tuple[bytes, dict[str, int]]:
    from tools.jobs_store import get_job, list_jobs

    jobs = list_jobs(limit=1_000_000, fields="full").jobs
    details = {j.id: get_job(id=j.id) for j in jobs}
    countries = [
        r["country_raw"]
        for r in conn.execute(
            "SELECT country_raw FROM work_authorizations WHERE country_raw != '' "
            "ORDER BY country_raw"
        )
    ]
    versions = conn.execute(
        "SELECT v.id, v.label, v.kind, v.created_at, v.job_id, f.filename "
        "FROM resume_versions v LEFT JOIN resume_files f ON f.version_id = v.id "
        "ORDER BY v.created_at"
    ).fetchall()

    if format == "csv":
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(
            [
                "company",
                "title",
                "status",
                "score",
                "recommendation",
                "applied",
                "last_activity",
                "saved",
                "country",
                "url",
                "custom_title",
                "missing_skills",
                "required_missing",
                "resume_versions_sent",
                "files_sent",
            ]
        )
        for job in jobs:
            d = details[job.id]
            writer.writerow(
                [
                    job.company,
                    job.title,
                    job.status,
                    job.score,
                    job.recommendation,
                    job.applied_at,
                    job.last_activity_at,
                    (job.analyzed_at or "")[:10],
                    job.country,
                    job.url,
                    job.custom_title,
                    "; ".join(m.skill for m in d.skills.missing),
                    "; ".join(m.skill for m in d.skills.missing if m.required),
                    "; ".join(v.label for v in d.resume_versions),
                    "; ".join(doc.filename for doc in d.sent_documents),
                ]
            )
        return out.getvalue().encode("utf-8"), {"jobs": len(jobs)}

    lines = [
        "# Runway export",
        "",
        f"Exported {datetime.now(timezone.utc):%Y-%m-%d} · {len(jobs)} jobs · "
        f"{len(versions)} resume versions",
        "",
        "## Where you can work",
        "",
        ", ".join(countries) if countries else "_Not declared._",
        "",
        "## Jobs",
        "",
    ]
    for job in jobs:
        d = details[job.id]
        lines.append(f"### {job.title} · {job.company}")
        lines.append("")
        facts = [f"**Status:** {job.status}"]
        if job.score is not None:
            facts.append(f"**Score:** {job.score} ({job.recommendation or '-'})")
        if job.url:
            facts.append(f"**Link:** {job.url}")
        lines.append(" · ".join(facts))
        lines.append("")
        for event in d.timeline:
            note = f": {event.note}" if event.note else ""
            lines.append(f"- {event.occurred_at} {event.status}{note}")
        if d.skills.missing:
            missing = ", ".join(
                m.skill + (" (required)" if m.required else "")
                for m in d.skills.missing
            )
            lines += ["", f"Missing from the resume: {missing}"]
        if d.resume_versions or d.sent_documents:
            sent = [v.label for v in d.resume_versions] + [
                doc.filename for doc in d.sent_documents
            ]
            lines += ["", f"Sent: {', '.join(sent)}"]
        if job.notes:
            lines += ["", job.notes]
        lines.append("")
    lines += ["## Resume versions", ""]
    for v in versions:
        source = f", from {v['filename']}" if v["filename"] else ""
        lines.append(f"- {v['created_at'][:10]} {v['label']} ({v['kind']}{source})")
    return ("\n".join(lines) + "\n").encode("utf-8"), {"jobs": len(jobs)}


def import_data(path: str) -> ImportResult:
    """Restore a JSON export into an EMPTY database.

    For a new computer or a fresh start: export_data(format="json") on the old
    one, import_data here. Refuses a database that already holds jobs, resume
    versions or countries (merging two histories is not something to guess
    at), and an export from a newer Runway. Everything is restored in one
    transaction: all of it, or nothing. This tool NEVER raises.
    """
    source = Path((path or "").strip()).expanduser()
    if not source.is_absolute() or not source.is_file():
        return ImportResult(
            success=False,
            error="file_error",
            message=f"No export file at {path!r} (absolute path).",
        )
    try:
        document = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return ImportResult(
            success=False, error="invalid_input", message=f"Not a Runway export: {exc}"
        )
    if not isinstance(document, dict) or document.get("format") != EXPORT_MARKER:
        return ImportResult(
            success=False,
            error="invalid_input",
            message="Not a Runway JSON export (made by export_data).",
        )
    if document.get("schema_version", 0) > _SCHEMA_VERSION:
        return ImportResult(
            success=False,
            error="too_new",
            message=(
                f"This export is from Runway {document.get('runway_version')}, newer than "
                f"this one ({package_version()}). Update Runway, then import."
            ),
        )
    tables = document.get("tables") or {}
    counts: dict[str, int] = {}
    try:
        with connect(write=True) as conn:
            for table in ("jobs", "resume_versions", "work_authorizations"):
                if (
                    conn.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone()
                    is not None
                ):
                    return ImportResult(
                        success=False,
                        error="not_empty",
                        message=(
                            "This database already has data. Import only into an empty "
                            "database: point the Database file setting at a new path first."
                        ),
                    )
            for table in _TABLES:
                rows = tables.get(table, [])
                known = set(_columns(conn, table))
                if table == "resume_versions":
                    rows = _parents_first(rows)
                for row in rows:
                    record = {k: v for k, v in row.items() if k in known}
                    for column in record:
                        if (table, column) in _BLOB_COLUMNS and record[
                            column
                        ] is not None:
                            record[column] = base64.b64decode(record[column])
                    names = ", ".join(record)
                    marks = ", ".join("?" for _ in record)
                    conn.execute(
                        f"INSERT INTO {table} ({names}) VALUES ({marks})",
                        list(record.values()),
                    )
                counts[table] = len(rows)
    except ValueError as exc:
        return ImportResult(success=False, error="corrupt", message=str(exc))
    except (sqlite3.Error, TypeError) as exc:
        return ImportResult(
            success=False,
            error="invalid_input",
            message=f"The export couldn't be restored: {exc}",
        )
    return ImportResult(success=True, counts=counts)


def _parents_first(rows: list[dict]) -> list[dict]:
    """resume_versions in an order where every parent is inserted before its children."""
    by_id = {r["id"]: r for r in rows}
    ordered, placed = [], set()

    def place(row):
        if row["id"] in placed:
            return
        parent = row.get("parent_id")
        if parent in by_id:
            place(by_id[parent])
        placed.add(row["id"])
        ordered.append(row)

    for row in rows:
        place(row)
    return ordered

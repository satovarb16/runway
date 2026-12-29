"""Resume version store: save_resume_version, get_resume_version, list_resume_versions.

The conversation-side Claude drafts and tailors resume text. This module
PERSISTS and RETRIEVES that raw text — it never parses, structures, scores,
or judges resume content, and it never calls back to the model. This is the
project's third persistence shape: unlike jobs_store.py's upsert-by-key,
resume versions must COEXIST, so this store is append-only with parent_id
lineage.

SQLite-backed (design D1/D2/D3/D6/D8). Append-only is now enforced by the
database, not merely by application discipline: `resume_versions` has
BEFORE UPDATE/DELETE triggers (see tools/_db.py's schema, and test_db.py's
direct-SQL proof that INSERT OR REPLACE is also blocked via
recursive_triggers=ON). `job_id` is a real FOREIGN KEY against jobs.id,
replacing the prior job_url string convention that nothing server-side ever
validated — an unknown job_id is rejected with error="job_not_found", never
a raw sqlite3.IntegrityError and never a generic "invalid_input" (design D8:
SQL owns the referential-integrity invariant, the tool boundary translates
its failure into an actionable message).

`legacy_job_url` is a migration-only column (see tools/_db.py's
_migrate_legacy_stores): never written by save_resume_version, it holds a
pre-0.3.0 job_url string that matched no job at migration time, so that
orphan is excluded from the general-resume selection (SC-46) rather than
being silently promoted to "general" by falling through to job_id=NULL.
"""

from __future__ import annotations

import sqlite3
import uuid
from contextlib import nullcontext
from datetime import datetime, timezone

from pydantic import BaseModel, ConfigDict, ValidationError

from tools._db import connect
from tools.files import FileError, read_local_file

# ---------------------------------------------------------------------------
# Pydantic models
# ---------------------------------------------------------------------------


class ResumeVersion(BaseModel):
    """A single saved resume version. Content is raw text, stored verbatim."""

    model_config = ConfigDict(extra="forbid")

    id: str  # uuid4().hex, server-generated
    label: str
    content: str  # raw text — sole source of truth, no format/length validation
    # No default: parent_id=None carries the special meaning "this is the
    # base/root" version, so every construction site must decide explicitly.
    parent_id: str | None
    job_id: str | None = None  # FK -> jobs.id; replaces the prior job_url string
    legacy_job_url: str | None = None  # migration-only, never written here
    created_at: str  # ISO-8601 UTC, server-stamped
    kind: str = "general"  # "general" | "tailored", fixed at save time


class SourceFile(BaseModel):
    """The original file a version was read from (0.8.0), without its bytes."""

    filename: str
    size: int
    sha256: str


class SaveResumeVersionResult(BaseModel):
    """Return value for save_resume_version."""

    success: bool
    id: str | None = None
    label: str | None = None
    parent_id: str | None = None
    job_id: str | None = None
    kind: str | None = None
    source_file: SourceFile | None = None
    error: str | None = (
        # "invalid_parent" | "parent_not_found" | "job_not_found" | "file_error"
        # | "invalid_input" | "write_error" | "corrupt"
        None
    )
    message: str | None = None


class GetResumeVersionResult(BaseModel):
    """Return value for get_resume_version."""

    success: bool
    version: ResumeVersion | None = None
    source_file: SourceFile | None = None  # the original PDF/Word file, if one was kept
    error: str | None = None  # "not_found" | "corrupt"
    message: str | None = None


class ResumeVersionSummary(BaseModel):
    """A resume version WITHOUT its content, for listing."""

    id: str
    label: str
    parent_id: str | None
    job_id: str | None
    created_at: str
    kind: str = "general"


class ListResumeVersionsResult(BaseModel):
    """Return value for list_resume_versions."""

    success: bool
    versions: list[ResumeVersionSummary] = []
    count: int = 0
    error_message: str | None = None


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _row_to_version(row: sqlite3.Row) -> ResumeVersion:
    return ResumeVersion.model_validate(dict(row))


def _general_resume(
    job_id: str | None = None, conn: sqlite3.Connection | None = None
) -> ResumeVersion | None:
    """Select the GENERAL (non-job-tailored) resume for analyze_job (design D6).

    Order: a version the user pinned with set_general_resume, then the
    newest version saved as kind='general'. `kind` is fixed when a version
    is saved — never derived from job_id, which delete_job sets to NULL when
    it unlinks a tailored version (the 0.4.0 bug this replaced).

    Historically, "general" meant job_id IS NULL AND legacy_job_url IS NULL — the second
    condition is what keeps a migration-orphaned resume (job_url matched no
    saved job at migration time) from being silently promoted to the
    scoring baseline for every future job (SC-46). Among general candidates,
    the most recently created one wins: a user who refreshes their general
    resume saves it as a new version, and returning the root instead would
    silently ignore every update.

    Fallback, reachable only if no version has job_id IS NULL AND
    legacy_job_url IS NULL — every version, including the first, was saved
    against some job: return the most recently created root, excluding one
    tailored for `job_id` specifically (never hand back a resume already
    written for the very job being analyzed — that would score it against
    itself). The fallback ALSO requires legacy_job_url IS NULL: a lone
    migration orphan (job_id IS NULL, legacy_job_url set) is a root too, and
    without this clause it would be the fallback's answer — silently
    becoming the general/scoring-baseline resume the migration's own stderr
    message says it was excluded from.

    Args:
        job_id: The job id about to be analyzed, so the fallback branch can
                refuse a resume tailored to it. None disables that exclusion.
        conn:   An already-open connection to read on. None opens one for
                the duration of this call.

    Returns:
        The selected ResumeVersion, or None when nothing usable exists.
    """
    with nullcontext(conn) if conn is not None else connect() as c:
        pinned = _pinned_general_id(c)
        if pinned is not None:
            row = c.execute(
                "SELECT * FROM resume_versions WHERE id = ? AND kind = 'general'",
                (pinned,),
            ).fetchone()
            if row is not None:
                return _row_to_version(row)

        row = c.execute(
            "SELECT * FROM resume_versions WHERE kind = 'general' AND "
            "legacy_job_url IS NULL ORDER BY created_at DESC LIMIT 1"
        ).fetchone()
        if row is not None:
            return _row_to_version(row)

        root_row = c.execute(
            "SELECT * FROM resume_versions WHERE parent_id IS NULL AND "
            "legacy_job_url IS NULL AND (? IS NULL OR job_id IS NULL OR job_id != ?) "
            "ORDER BY created_at DESC LIMIT 1",
            (job_id, job_id),
        ).fetchone()
        return _row_to_version(root_row) if root_row is not None else None


_GENERAL_PIN_KEY = "general_resume_id"


def _pinned_general_id(conn: sqlite3.Connection) -> str | None:
    row = conn.execute(
        "SELECT value FROM settings WHERE key = ?", (_GENERAL_PIN_KEY,)
    ).fetchone()
    return row["value"] if row is not None else None


# ---------------------------------------------------------------------------
# Public tool functions
# ---------------------------------------------------------------------------


def save_resume_version(
    content: str,
    label: str,
    parent_id: str | None = None,
    job_id: str | None = None,
    source_path: str | None = None,
) -> SaveResumeVersionResult:
    """Append a new resume version to the store. Never mutates or deletes.

    The store enforces a single-root tree: the first saved version's
    parent_id MUST be None; every subsequent version's parent_id MUST
    reference an existing version id. `job_id`, when given, MUST reference
    an existing job — call save_job_analysis first and pass the id it
    returns (the FK is real now, D1/D8). Content is stored raw and verbatim.
    This tool NEVER raises.

    Args:
        content:   Raw resume text, stored verbatim.
        label:     Caller-supplied human-readable label.
        parent_id: id of the version this one derives from. None only on the
                   very first save (establishes the base).
        job_id:    Optional job id this version was tailored for.
        source_path: Optional absolute path of the original file (PDF, Word,
                   text) the content was read from. A copy (name, size,
                   sha256, bytes) is stored with the version and never
                   changes, so the version traces back to the exact file.
                   The text in `content` is still what's stored and scored.

    Returns:
        SaveResumeVersionResult with success=True, id, label, parent_id,
        job_id on success; success=False with error/message on failure
        ("invalid_parent", "parent_not_found", "job_not_found",
        "invalid_input", "corrupt", "write_error").
    """
    source = None
    if source_path is not None:
        try:
            source = read_local_file(source_path)
        except FileError as exc:
            return SaveResumeVersionResult(
                success=False, error="file_error", message=str(exc)
            )
        except OSError as exc:
            return SaveResumeVersionResult(
                success=False,
                error="file_error",
                message=f"Couldn't read {source_path!r}: {exc}",
            )
    try:
        with connect(write=True) as conn:
            # Emptiness test, never a real count: COUNT(*) walks the whole
            # covering index to answer a question the first row settles.
            store_is_empty = (
                conn.execute("SELECT 1 FROM resume_versions LIMIT 1").fetchone() is None
            )

            if store_is_empty:
                if parent_id is not None:
                    return SaveResumeVersionResult(
                        success=False,
                        error="invalid_parent",
                        message=(
                            "The store is empty; the first saved version must "
                            "have parent_id=None."
                        ),
                    )
            else:
                if parent_id is None:
                    return SaveResumeVersionResult(
                        success=False,
                        error="invalid_parent",
                        message=(
                            "A base version already exists; parent_id is "
                            "required for subsequent versions."
                        ),
                    )
                parent_row = conn.execute(
                    "SELECT id FROM resume_versions WHERE id = ?", (parent_id,)
                ).fetchone()
                if parent_row is None:
                    return SaveResumeVersionResult(
                        success=False,
                        error="parent_not_found",
                        message=f"No resume version exists with id {parent_id!r}.",
                    )

            if job_id is not None:
                job_row = conn.execute(
                    "SELECT id FROM jobs WHERE id = ?", (job_id,)
                ).fetchone()
                if job_row is None:
                    return SaveResumeVersionResult(
                        success=False,
                        error="job_not_found",
                        message=(
                            f"No job exists with id {job_id!r}. Call "
                            f"save_job_analysis first and pass the id it "
                            f"returns as job_id."
                        ),
                    )

            try:
                record = ResumeVersion(
                    id=uuid.uuid4().hex,
                    label=label,
                    content=content,
                    parent_id=parent_id,
                    job_id=job_id,
                    legacy_job_url=None,
                    created_at=datetime.now(timezone.utc).isoformat(),
                    kind="tailored" if job_id is not None else "general",
                )
            except ValidationError as exc:
                return SaveResumeVersionResult(
                    success=False, error="invalid_input", message=str(exc)
                )

            try:
                conn.execute(
                    "INSERT INTO resume_versions (id, label, content, parent_id, "
                    "job_id, legacy_job_url, created_at, kind) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        record.id,
                        record.label,
                        record.content,
                        record.parent_id,
                        record.job_id,
                        record.legacy_job_url,
                        record.created_at,
                        record.kind,
                    ),
                )
                if source is not None:
                    filename, size, sha256, data = source
                    conn.execute(
                        "INSERT INTO resume_files (version_id, filename, size, sha256, "
                        "content, stored_at) VALUES (?, ?, ?, ?, ?, ?)",
                        (record.id, filename, size, sha256, data, record.created_at),
                    )
                if record.kind == "general":
                    # A new CV supersedes any pin: "I updated my CV" must
                    # take effect, never be silently overridden by an old pin.
                    conn.execute(
                        "DELETE FROM settings WHERE key = ?", (_GENERAL_PIN_KEY,)
                    )
            except sqlite3.IntegrityError as exc:
                return SaveResumeVersionResult(
                    success=False, error="write_error", message=str(exc)
                )

            return SaveResumeVersionResult(
                success=True,
                id=record.id,
                label=record.label,
                parent_id=record.parent_id,
                job_id=record.job_id,
                kind=record.kind,
                source_file=SourceFile(
                    filename=source[0], size=source[1], sha256=source[2]
                )
                if source
                else None,
            )
    except ValueError as exc:
        return SaveResumeVersionResult(success=False, error="corrupt", message=str(exc))
    except sqlite3.Error as exc:
        # The IntegrityError clause inside the block catches the expected
        # write failures; this catches the rest (a full disk, an append-only
        # trigger firing from an unexpected path) so none of them escape as
        # a raw traceback past "This tool NEVER raises".
        return SaveResumeVersionResult(
            success=False, error="write_error", message=str(exc)
        )


def get_resume_version(id: str) -> GetResumeVersionResult:
    """Retrieve a single resume version by id, or the most recent via "latest".

    `source_file` names the original file the version was read from, when one
    was kept (export_file writes it back out). This tool NEVER raises.

    Args:
        id: Exact version id, or the literal string "latest" for the most
            recently created version in the store.

    Returns:
        GetResumeVersionResult with success=True and version on success;
        success=False with error="not_found" or error="corrupt".
    """
    try:
        with connect() as conn:
            if id == "latest":
                row = conn.execute(
                    "SELECT * FROM resume_versions ORDER BY created_at DESC LIMIT 1"
                ).fetchone()
                missing = "No resume versions have been saved yet."
            else:
                row = conn.execute(
                    "SELECT * FROM resume_versions WHERE id = ?", (id,)
                ).fetchone()
                missing = f"No resume version exists with id {id!r}."
            if row is None:
                return GetResumeVersionResult(
                    success=False, error="not_found", message=missing
                )
            file_row = conn.execute(
                "SELECT filename, size, sha256 FROM resume_files WHERE version_id = ?",
                (row["id"],),
            ).fetchone()
    except (ValueError, sqlite3.Error) as exc:
        return GetResumeVersionResult(success=False, error="corrupt", message=str(exc))
    result = GetResumeVersionResult(success=True, version=_row_to_version(row))
    if file_row is not None:
        result.source_file = SourceFile(**dict(file_row))
    return result


def list_resume_versions(
    job_id: str | None = None,
    limit: int | None = None,
) -> ListResumeVersionsResult:
    """Return stored resume versions, newest-first, with optional filtering.

    Pipeline order: FILTER -> SORT -> LIMIT. This tool NEVER raises.

    Args:
        job_id: When provided, only versions linked to this exact job id are
                returned.
        limit:  Maximum number of records to return (after sort).

    Returns:
        ListResumeVersionsResult with success=True and filtered/sorted
        SUMMARIES (no resume text); success=False with error_message.
    """
    if limit is not None and limit <= 0:
        return ListResumeVersionsResult(
            success=False, error_message="limit must be a positive integer"
        )

    # Summary columns only, never SELECT * — the same finding get_job's
    # linked-version query already fixes. This builds ResumeVersionSummary,
    # which has no `content` field, so SELECT * would read every listed
    # version's full resume text off disk purely to discard it.
    sql = "SELECT id, label, parent_id, job_id, created_at, kind FROM resume_versions"
    params: list[object] = []
    if job_id is not None:
        sql += " WHERE job_id = ?"
        params.append(job_id)
    sql += " ORDER BY created_at DESC"
    if limit is not None:
        sql += " LIMIT ?"
        params.append(limit)

    try:
        with connect() as conn:
            rows = conn.execute(sql, params).fetchall()
    except (ValueError, sqlite3.Error) as exc:
        return ListResumeVersionsResult(success=False, error_message=str(exc))

    summaries = [
        ResumeVersionSummary(
            id=r["id"],
            label=r["label"],
            parent_id=r["parent_id"],
            job_id=r["job_id"],
            created_at=r["created_at"],
            kind=r["kind"],
        )
        for r in rows
    ]
    return ListResumeVersionsResult(
        success=True, versions=summaries, count=len(summaries)
    )


class SetGeneralResumeResult(BaseModel):
    """Return value for set_general_resume."""

    success: bool
    id: str | None = None
    label: str | None = None
    pinned: bool = False
    error: str | None = None  # "not_found" | "not_general" | "corrupt" | "write_error"
    message: str | None = None


def set_general_resume(id: str | None) -> SetGeneralResumeResult:
    """Choose which saved resume analyze_job scores jobs against.

    Normally the newest general (untailored) version is used automatically,
    and saving a new general version clears this choice. Use this to go back
    to an older general version, or to repair a database where the wrong
    version is being used. Only general versions can be chosen: to base
    scoring on a tailored version, save its text as a new general version.
    Pass id=None to clear the choice. Never raises.
    """
    try:
        with connect(write=True) as conn:
            if id is None:
                conn.execute("DELETE FROM settings WHERE key = ?", (_GENERAL_PIN_KEY,))
                current = _general_resume(conn=conn)
                return SetGeneralResumeResult(
                    success=True,
                    id=current.id if current else None,
                    label=current.label if current else None,
                    pinned=False,
                    message="Cleared. The newest general version is used.",
                )
            row = conn.execute(
                "SELECT id, label, kind FROM resume_versions WHERE id = ?", (id,)
            ).fetchone()
            if row is None:
                return SetGeneralResumeResult(
                    success=False,
                    error="not_found",
                    message=f"No resume version exists with id {id!r}.",
                )
            if row["kind"] != "general":
                return SetGeneralResumeResult(
                    success=False,
                    error="not_general",
                    message=(
                        f"{row['label']!r} was tailored for a specific job, so "
                        f"it cannot be the general resume. Save its text as a "
                        f"new general version instead."
                    ),
                )
            conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (_GENERAL_PIN_KEY, id),
            )
            return SetGeneralResumeResult(
                success=True,
                id=row["id"],
                label=row["label"],
                pinned=True,
                message=f"Jobs are now scored against {row['label']!r}.",
            )
    except ValueError as exc:
        return SetGeneralResumeResult(success=False, error="corrupt", message=str(exc))
    except sqlite3.Error as exc:
        return SetGeneralResumeResult(
            success=False, error="write_error", message=str(exc)
        )

"""Files you keep (0.8.0): your original CV, and what you actually sent.

Runway used to know only the text Claude drafted. People send PDFs and Word
files, so "the exact resume you sent" was true only for a draft. Here the
server copies a local file the user names into the database: name, size,
sha256 and bytes, plus its text where that can be read with the standard
library alone (.md, .txt, .docx). A PDF keeps its checksum and bytes; its text
comes from Claude, who reads PDFs well, so the server needs no PDF dependency.

Nothing here touches the network: the only files read are local paths the
user gave, and the only files written are paths the user asked for.
"""

from __future__ import annotations

import hashlib
import re
import sqlite3
import uuid
import zipfile
from datetime import date, datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree

from pydantic import BaseModel

from tools._db import connect

MAX_FILE_BYTES = 10 * 1024 * 1024
_TEXT_SUFFIXES = {".md", ".markdown", ".txt", ".text"}
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class FileError(ValueError):
    """A file the user named can't be used; the message says why, plainly."""


def read_local_file(path: str) -> tuple[str, int, str, bytes]:
    """(filename, size, sha256, bytes) of a local file, or FileError.

    Absolute paths only: the server's working directory isn't the user's, so
    a relative path would quietly read the wrong file or none.
    """
    if not path or not path.strip():
        raise FileError("path is empty.")
    target = Path(path.strip()).expanduser()
    if not target.is_absolute():
        raise FileError(f"path must be absolute, got {path!r}.")
    if not target.exists():
        raise FileError(f"No file at {str(target)!r}.")
    if not target.is_file():
        raise FileError(f"{str(target)!r} is not a file.")
    size = target.stat().st_size
    if size > MAX_FILE_BYTES:
        raise FileError(
            f"{target.name} is {size // 1024 // 1024} MB; the limit is "
            f"{MAX_FILE_BYTES // 1024 // 1024} MB."
        )
    data = target.read_bytes()
    return target.name, len(data), hashlib.sha256(data).hexdigest(), data


def extract_text(filename: str, data: bytes) -> str | None:
    """The file's text for .md, .txt and .docx; None for anything else (PDFs)."""
    suffix = Path(filename).suffix.lower()
    if suffix in _TEXT_SUFFIXES:
        return data.decode("utf-8", errors="replace")
    if suffix == ".docx":
        return _docx_text(data)
    return None


def _docx_text(data: bytes) -> str | None:
    """Paragraph text from a .docx, with the zip and XML modules only."""
    try:
        with zipfile.ZipFile(BytesIO(data)) as archive:
            xml = archive.read("word/document.xml")
        root = ElementTree.fromstring(xml)
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError):
        return None
    paragraphs = []
    for paragraph in root.iter(f"{_W}p"):
        parts = []
        for node in paragraph.iter():
            if node.tag == f"{_W}t" and node.text:
                parts.append(node.text)
            elif node.tag == f"{_W}tab":
                parts.append("\t")
            elif node.tag in (f"{_W}br", f"{_W}cr"):
                parts.append("\n")
        paragraphs.append("".join(parts))
    text = "\n".join(paragraphs).strip()
    return re.sub(r"\n{3,}", "\n\n", text) or None


def write_new_file(path: str, data: bytes) -> Path:
    """Write bytes to a new absolute path; never overwrite an existing file."""
    if not path or not path.strip():
        raise FileError("path is empty.")
    target = Path(path.strip()).expanduser()
    if not target.is_absolute():
        raise FileError(f"path must be absolute, got {path!r}.")
    if target.exists():
        raise FileError(
            f"{str(target)!r} already exists; Runway never overwrites a file."
        )
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("xb") as handle:  # x: fail rather than overwrite, even in a race
        handle.write(data)
    return target


# ---------------------------------------------------------------------------
# Sent documents
# ---------------------------------------------------------------------------


class SentDocumentSummary(BaseModel):
    """A sent file without its bytes or text, for listings (get_job)."""

    id: str
    filename: str
    size: int
    sha256: str
    sent_on: str  # YYYY-MM-DD
    resume_version_id: str | None = None
    has_text: bool = False


class RecordSentDocumentResult(BaseModel):
    success: bool
    document: SentDocumentSummary | None = None
    already_recorded: bool = False  # the same file was already recorded for this job
    error: str | None = (
        None  # "invalid_input" | "not_found" | "file_error" | "corrupt" | "write_error"
    )
    message: str | None = None


class GetSentDocumentResult(BaseModel):
    success: bool
    document: SentDocumentSummary | None = None
    job_id: str | None = None
    path: str | None = None  # where the file was when it was recorded
    # The file's text for .md, .txt and .docx. None for a PDF: export it with
    # export_file and read the PDF itself.
    text: str | None = None
    error: str | None = None  # "not_found" | "corrupt"
    message: str | None = None


class ExportFileResult(BaseModel):
    success: bool
    path: str | None = None  # the new file
    filename: str | None = None  # the original's name
    sha256: str | None = None
    error: str | None = None  # "invalid_input" | "not_found" | "file_error" | "corrupt"
    message: str | None = None


def _today() -> date:
    return datetime.now(timezone.utc).date()


def _summary(row: sqlite3.Row) -> SentDocumentSummary:
    return SentDocumentSummary(
        id=row["id"],
        filename=row["filename"],
        size=row["size"],
        sha256=row["sha256"],
        sent_on=row["sent_on"],
        resume_version_id=row["resume_version_id"],
        has_text=row["text"] is not None,
    )


def sent_documents_for(
    conn: sqlite3.Connection, job_id: str
) -> list[SentDocumentSummary]:
    rows = conn.execute(
        "SELECT id, filename, size, sha256, sent_on, resume_version_id, text "
        "FROM sent_documents WHERE job_id = ? ORDER BY sent_on, recorded_at",
        (job_id,),
    ).fetchall()
    return [_summary(r) for r in rows]


def record_sent_document(
    job_id: str,
    path: str,
    resume_version_id: str | None = None,
    sent_on: str | None = None,
) -> RecordSentDocumentResult:
    """Keep a copy of the file the user sent for a job.

    Reads the local file at `path` (absolute, up to 10 MB) and stores its name,
    size, sha256 and bytes, plus its text for .md, .txt and .docx. Link the
    resume version it was made from with `resume_version_id`. `sent_on` is the
    day it was sent (YYYY-MM-DD, default today). Recording the same file for
    the same job twice returns the first record. This tool NEVER raises.
    """
    day = _today()
    if sent_on:
        try:
            day = date.fromisoformat(sent_on.strip()[:10])
        except ValueError:
            return RecordSentDocumentResult(
                success=False,
                error="invalid_input",
                message=f"sent_on must be a date like 2026-12-14, got {sent_on!r}.",
            )
        if day > _today() + timedelta(days=1):
            return RecordSentDocumentResult(
                success=False,
                error="invalid_input",
                message=f"sent_on {day} is in the future.",
            )
    try:
        filename, size, sha256, data = read_local_file(path)
    except FileError as exc:
        return RecordSentDocumentResult(
            success=False, error="file_error", message=str(exc)
        )
    except OSError as exc:
        return RecordSentDocumentResult(
            success=False, error="file_error", message=f"Couldn't read {path!r}: {exc}"
        )
    try:
        with connect(write=True) as conn:
            if (
                conn.execute("SELECT 1 FROM jobs WHERE id = ?", (job_id,)).fetchone()
                is None
            ):
                return RecordSentDocumentResult(
                    success=False,
                    error="not_found",
                    message=f"No job exists with id {job_id!r}.",
                )
            if (
                resume_version_id is not None
                and conn.execute(
                    "SELECT 1 FROM resume_versions WHERE id = ?", (resume_version_id,)
                ).fetchone()
                is None
            ):
                return RecordSentDocumentResult(
                    success=False,
                    error="not_found",
                    message=f"No resume version exists with id {resume_version_id!r}.",
                )
            existing = conn.execute(
                "SELECT id, filename, size, sha256, sent_on, resume_version_id, text "
                "FROM sent_documents WHERE job_id = ? AND sha256 = ?",
                (job_id, sha256),
            ).fetchone()
            if existing is not None:
                return RecordSentDocumentResult(
                    success=True,
                    document=_summary(existing),
                    already_recorded=True,
                    message="This exact file is already recorded for this job.",
                )
            doc_id = uuid.uuid4().hex
            text = extract_text(filename, data)
            conn.execute(
                "INSERT INTO sent_documents (id, job_id, resume_version_id, path, filename, "
                "size, sha256, content, text, sent_on, recorded_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    doc_id,
                    job_id,
                    resume_version_id,
                    str(Path(path.strip()).expanduser()),
                    filename,
                    size,
                    sha256,
                    data,
                    text,
                    day.isoformat(),
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
            row = conn.execute(
                "SELECT id, filename, size, sha256, sent_on, resume_version_id, text "
                "FROM sent_documents WHERE id = ?",
                (doc_id,),
            ).fetchone()
            return RecordSentDocumentResult(success=True, document=_summary(row))
    except ValueError as exc:
        return RecordSentDocumentResult(
            success=False, error="corrupt", message=str(exc)
        )
    except sqlite3.Error as exc:
        return RecordSentDocumentResult(
            success=False, error="write_error", message=str(exc)
        )


def get_sent_document(id: str) -> GetSentDocumentResult:
    """A sent file's details and its text, as stored when it was recorded.

    Read-only. `text` is there for .md, .txt and .docx files (Claude Code's
    file reader can't open Word files, so this is how to read one). For a
    PDF, `text` is None: write it out with export_file and read that.
    This tool NEVER raises.
    """
    try:
        with connect() as conn:
            row = conn.execute(
                "SELECT id, job_id, path, filename, size, sha256, sent_on, resume_version_id, "
                "text FROM sent_documents WHERE id = ?",
                (id,),
            ).fetchone()
    except (ValueError, sqlite3.Error) as exc:
        return GetSentDocumentResult(success=False, error="corrupt", message=str(exc))
    if row is None:
        return GetSentDocumentResult(
            success=False,
            error="not_found",
            message=f"No sent document with id {id!r}.",
        )
    return GetSentDocumentResult(
        success=True,
        document=_summary(row),
        job_id=row["job_id"],
        path=row["path"],
        text=row["text"],
    )


def export_file(
    path: str, sent_document_id: str | None = None, resume_version_id: str | None = None
) -> ExportFileResult:
    """Write a stored original back out to a new file at `path`.

    Exactly one of: sent_document_id (a file recorded with
    record_sent_document; get_job lists them) or resume_version_id (the
    original CV file a version was saved from). `path` must be absolute and
    must not exist yet: nothing is ever overwritten. Read the new file to
    show it. This tool NEVER raises.
    """
    if (sent_document_id is None) == (resume_version_id is None):
        return ExportFileResult(
            success=False,
            error="invalid_input",
            message="Pass exactly one of sent_document_id or resume_version_id.",
        )
    try:
        with connect() as conn:
            if sent_document_id is not None:
                row = conn.execute(
                    "SELECT filename, sha256, content FROM sent_documents WHERE id = ?",
                    (sent_document_id,),
                ).fetchone()
                missing = f"No sent document with id {sent_document_id!r}."
            else:
                row = conn.execute(
                    "SELECT filename, sha256, content FROM resume_files WHERE version_id = ?",
                    (resume_version_id,),
                ).fetchone()
                missing = (
                    f"Resume version {resume_version_id!r} has no stored original file "
                    "(it was saved from text, or doesn't exist)."
                )
    except (ValueError, sqlite3.Error) as exc:
        return ExportFileResult(success=False, error="corrupt", message=str(exc))
    if row is None:
        return ExportFileResult(success=False, error="not_found", message=missing)
    try:
        written = write_new_file(path, row["content"])
    except (FileError, OSError) as exc:
        return ExportFileResult(success=False, error="file_error", message=str(exc))
    return ExportFileResult(
        success=True, path=str(written), filename=row["filename"], sha256=row["sha256"]
    )

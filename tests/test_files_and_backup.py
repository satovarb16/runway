"""Files you keep and data you can take with you (0.8.0)."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import sqlite3
import zipfile
from pathlib import Path

import pytest

from tools import files
from tools._db import connect
from tools.backup import _dump, export_data, import_data
from tools.files import export_file, extract_text, read_local_file, record_sent_document
from tools.jobs_store import (
    delete_job,
    get_job,
    save_job_analysis,
    set_application_status,
)
from tools.resumes import get_resume_version, save_resume_version, set_general_resume
from tools.work_auth import set_work_authorization


def _docx(*paragraphs: str) -> bytes:
    """A minimal real .docx, as Word writes the parts that matter."""
    ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
    xml = f'<?xml version="1.0"?><w:document xmlns:w="{ns}"><w:body>{body}</w:body></w:document>'
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", xml)
        archive.writestr("[Content_Types].xml", "<Types/>")
    return buffer.getvalue()


def _file(tmp_path: Path, name: str, data: bytes | str) -> str:
    target = tmp_path / name
    target.write_bytes(data.encode() if isinstance(data, str) else data)
    return str(target)


def _job(n: int = 1) -> str:
    return save_job_analysis(
        title=f"Backend {n}",
        company=f"Acme {n}",
        country="US",
        url=f"https://j.test/{n}",
    ).id


# --- reading files -------------------------------------------------------------------


def test_read_local_file_returns_name_size_checksum_and_bytes(tmp_path):
    path = _file(tmp_path, "cv.pdf", b"%PDF-1.7 bytes")
    name, size, sha, data = read_local_file(path)
    assert (name, size, data) == ("cv.pdf", 14, b"%PDF-1.7 bytes")
    assert sha == hashlib.sha256(b"%PDF-1.7 bytes").hexdigest()


@pytest.mark.parametrize("bad", ["cv.pdf", "", "/nope/missing.pdf"])
def test_read_local_file_refuses_relative_empty_and_missing(bad):
    with pytest.raises(files.FileError):
        read_local_file(bad)


def test_read_local_file_refuses_folders_and_big_files(tmp_path, monkeypatch):
    with pytest.raises(files.FileError, match="not a file"):
        read_local_file(str(tmp_path))
    monkeypatch.setattr(files, "MAX_FILE_BYTES", 10)
    with pytest.raises(files.FileError, match="limit"):
        read_local_file(_file(tmp_path, "big.txt", "x" * 11))


def test_text_comes_from_markdown_text_and_word_but_not_pdf():
    assert extract_text("cv.md", b"# Jane\nGo") == "# Jane\nGo"
    assert extract_text("cv.docx", _docx("Jane Doe", "Backend engineer")) == (
        "Jane Doe\nBackend engineer"
    )
    assert extract_text("cv.pdf", b"%PDF") is None
    assert extract_text("broken.docx", b"not a zip") is None


# --- the original CV file ------------------------------------------------------------


def test_a_resume_keeps_its_original_file(db_path, tmp_path):
    path = _file(tmp_path, "Jane CV.pdf", b"%PDF original")
    saved = save_resume_version(content="Jane, Go", label="General", source_path=path)
    assert saved.success and saved.source_file.filename == "Jane CV.pdf"
    read = get_resume_version(id=saved.id)
    assert read.source_file.sha256 == hashlib.sha256(b"%PDF original").hexdigest()
    out = export_file(
        path=str(tmp_path / "out" / "copy.pdf"), resume_version_id=saved.id
    )
    assert out.success and Path(out.path).read_bytes() == b"%PDF original"


def test_a_bad_source_path_saves_nothing(db_path):
    result = save_resume_version(content="cv", label="General", source_path="cv.pdf")
    assert not result.success and result.error == "file_error"
    assert not get_resume_version(id="latest").success


def test_a_stored_cv_file_can_never_change_or_go(db_path, tmp_path):
    saved = save_resume_version(
        content="cv", label="General", source_path=_file(tmp_path, "cv.pdf", b"%PDF")
    )
    with connect(write=True) as conn:
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            conn.execute(
                "UPDATE resume_files SET content = x'00' WHERE version_id = ?",
                (saved.id,),
            )
    with connect(write=True) as conn:
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            conn.execute("DELETE FROM resume_files")


# --- the file you sent ----------------------------------------------------------------


def test_recording_a_sent_word_file_keeps_its_text(db_path, tmp_path):
    job = _job()
    version = save_resume_version(content="cv", label="General").id
    path = _file(tmp_path, "Jane - Acme.docx", _docx("Jane Doe", "Go, Kubernetes"))
    result = record_sent_document(
        job_id=job, path=path, resume_version_id=version, sent_on="2026-12-14"
    )
    assert (
        result.success
        and result.document.has_text
        and result.document.sent_on == "2026-12-14"
    )
    (listed,) = get_job(id=job).sent_documents
    assert (listed.filename, listed.resume_version_id) == ("Jane - Acme.docx", version)


def test_the_same_file_twice_is_recorded_once(db_path, tmp_path):
    job = _job()
    path = _file(tmp_path, "cv.pdf", b"%PDF")
    first = record_sent_document(job_id=job, path=path)
    again = record_sent_document(job_id=job, path=path)
    assert again.already_recorded and again.document.id == first.document.id
    assert len(get_job(id=job).sent_documents) == 1


@pytest.mark.parametrize(
    "kwargs, error",
    [
        ({"job_id": "nope"}, "not_found"),
        ({"resume_version_id": "nope"}, "not_found"),
        ({"sent_on": "last week"}, "invalid_input"),
        ({"sent_on": "2099-01-01"}, "invalid_input"),
        ({"path": "relative.pdf"}, "file_error"),
    ],
)
def test_bad_sent_documents_are_refused(db_path, tmp_path, kwargs, error):
    args = {"job_id": _job(), "path": _file(tmp_path, "cv.pdf", b"%PDF")}
    args.update(kwargs)
    result = record_sent_document(**args)
    assert not result.success and result.error == error


def test_export_file_writes_the_original_and_never_overwrites(db_path, tmp_path):
    job = _job()
    doc = record_sent_document(
        job_id=job, path=_file(tmp_path, "cv.pdf", b"%PDF sent")
    ).document
    target = tmp_path / "copy.pdf"
    assert export_file(path=str(target), sent_document_id=doc.id).success
    assert target.read_bytes() == b"%PDF sent"
    again = export_file(path=str(target), sent_document_id=doc.id)
    assert not again.success and "never overwrites" in again.message
    assert not export_file(
        path=str(tmp_path / "x"), sent_document_id=doc.id, resume_version_id="v"
    ).success
    assert export_file(path="rel.pdf", sent_document_id=doc.id).error == "file_error"


def test_deleting_a_job_removes_its_sent_files_and_names_them(db_path, tmp_path):
    job = _job()
    record_sent_document(job_id=job, path=_file(tmp_path, "cv.pdf", b"%PDF"))
    receipt = delete_job(id=job)
    assert receipt.deleted_sent_documents == ["cv.pdf"]
    with connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM sent_documents").fetchone()[0] == 0


# --- export and import ---------------------------------------------------------------


def _fill(tmp_path: Path) -> dict:
    """Everything Runway stores, at least once."""
    general = save_resume_version(
        content="Jane, Go",
        label="General",
        source_path=_file(tmp_path, "cv.pdf", b"%PDF cv"),
    ).id
    second = save_resume_version(
        content="Jane, Go, AWS", label="General v2", parent_id=general
    ).id
    set_general_resume(id=general)
    set_work_authorization(countries=["USA", "Deutschland"])
    job = save_job_analysis(
        title="Senior Backend",
        company="Lumen Health",
        country="US",
        url="https://jobs.ashbyhq.com/lumen/1?utm_source=x",
        jd_text="The posting",
        score=72,
        recommendation="APPLY",
        notes="Missing Terraform",
        matched_skills=["Go"],
        missing_skills=["Terraform", "K8s"],
        required_missing=["Terraform"],
        scored_by="claude-x",
    ).id
    save_job_analysis(
        title="Senior Backend",
        company="Lumen Health",
        country="US",
        id=job,
        score=80,
        recommendation="APPLY",
        scored_by="claude-y",
    )
    set_application_status(
        status="applied", id=job, occurred_at="2026-12-14", notes="portal"
    )
    tailored = save_resume_version(
        content="Jane, HIPAA", label="Lumen", parent_id=second, job_id=job
    ).id
    record_sent_document(
        job_id=job,
        path=_file(tmp_path, "Jane - Lumen.docx", _docx("Jane", "HIPAA")),
        resume_version_id=tailored,
        sent_on="2026-12-14",
    )
    save_job_analysis(
        title="Data Engineer", company="Contoso", country="US", custom_title="Referral"
    )
    return {"job": job}


def test_a_json_export_restores_exactly(db_path, tmp_path, monkeypatch):
    _fill(tmp_path)
    with connect() as conn:
        before = _dump(conn)
    export = export_data(format="json", path=str(tmp_path / "backup.json"))
    assert export.success and export.counts["sent_documents"] == 1

    fresh = tmp_path / "fresh" / "runway.db"
    monkeypatch.setattr("tools._db._DB_PATH", fresh)
    restored = import_data(path=export.path)
    assert restored.success, restored.message
    with connect() as conn:
        after = _dump(conn)
    assert after == before  # every table, row for row, files byte for byte


def test_a_restored_database_works(db_path, tmp_path, monkeypatch):
    ids = _fill(tmp_path)
    path = export_data(format="json", path=str(tmp_path / "backup.json")).path
    monkeypatch.setattr("tools._db._DB_PATH", tmp_path / "fresh" / "runway.db")
    import_data(path=path)
    job = get_job(id=ids["job"])
    assert job.job.status == "applied" and job.job.applied_at == "2026-12-14"
    assert [m.skill for m in job.skills.missing] == ["Terraform", "K8s"]
    assert [h.scored_by for h in job.score_history] == ["claude-x", "claude-y"]
    doc = job.sent_documents[0]
    assert export_file(
        path=str(tmp_path / "again.docx"), sent_document_id=doc.id
    ).success


def test_import_refuses_a_database_with_data(db_path, tmp_path):
    _fill(tmp_path)
    path = export_data(format="json", path=str(tmp_path / "backup.json")).path
    result = import_data(path=path)
    assert not result.success and result.error == "not_empty"


def test_import_refuses_what_isnt_a_runway_export_or_is_too_new(db_path, tmp_path):
    other = _file(tmp_path, "other.json", json.dumps({"hello": 1}))
    assert import_data(path=other).error == "invalid_input"
    newer = _file(
        tmp_path,
        "newer.json",
        json.dumps({"format": "runway-export", "schema_version": 999, "tables": {}}),
    )
    assert import_data(path=newer).error == "too_new"
    assert import_data(path="backup.json").error == "file_error"


def test_a_failed_import_leaves_nothing_behind(db_path, tmp_path):
    broken = _file(
        tmp_path,
        "broken.json",
        json.dumps(
            {
                "format": "runway-export",
                "schema_version": 1,
                "tables": {
                    "jobs": [
                        {"id": "a", "title": "t", "company": "c", "analyzed_at": "x"},
                        {"id": "a", "title": "dup", "company": "c", "analyzed_at": "x"},
                    ]
                },
            }
        ),
    )
    assert not import_data(path=broken).success
    with connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 0


def test_csv_is_one_row_per_job(db_path, tmp_path):
    _fill(tmp_path)
    path = export_data(format="csv", path=str(tmp_path / "jobs.csv")).path
    rows = list(csv.DictReader(open(path, encoding="utf-8")))
    assert len(rows) == 2
    lumen = next(r for r in rows if r["company"] == "Lumen Health")
    assert lumen["status"] == "applied" and lumen["required_missing"] == "Terraform"
    assert lumen["files_sent"] == "Jane - Lumen.docx"


def test_markdown_is_a_readable_report(db_path, tmp_path):
    _fill(tmp_path)
    text = Path(
        export_data(format="markdown", path=str(tmp_path / "r.md")).path
    ).read_text()
    assert "### Senior Backend · Lumen Health" in text
    assert "2026-12-14 applied: portal" in text and "Terraform (required)" in text
    assert "USA, Deutschland" in text or "Deutschland, USA" in text
    assert "from cv.pdf" in text


def test_export_never_overwrites_and_checks_its_format(db_path, tmp_path):
    existing = _file(tmp_path, "taken.json", "{}")
    assert export_data(format="json", path=existing).error == "file_error"
    assert (
        export_data(format="xml", path=str(tmp_path / "x.xml")).error == "invalid_input"
    )


def test_get_sent_document_returns_word_text_but_not_pdf_text(db_path, tmp_path):
    from tools.files import get_sent_document

    job = _job()
    word = record_sent_document(
        job_id=job,
        path=_file(tmp_path, "cv.docx", _docx("Jane Doe", "HIPAA claims API")),
    ).document
    pdf = record_sent_document(
        job_id=job, path=_file(tmp_path, "cv.pdf", b"%PDF")
    ).document
    read = get_sent_document(id=word.id)
    assert (
        read.success
        and read.text == "Jane Doe\nHIPAA claims API"
        and read.job_id == job
    )
    assert get_sent_document(id=pdf.id).text is None
    assert get_sent_document(id="nope").error == "not_found"

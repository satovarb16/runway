"""runway_status, and what the server tells Claude about itself."""

from __future__ import annotations

import asyncio
import json

import pytest

import server
from tools._db import _SCHEMA_VERSION
from tools.analyze import analyze_job
from tools.jobs_store import save_job_analysis, set_application_status
from tools.resumes import save_resume_version, set_general_resume
from tools.status import runway_status
from tools.work_auth import set_work_authorization


def test_empty_database_is_not_ready_and_asks_for_a_resume(db_path):
    status = runway_status()
    assert status.success
    assert status.setup.ready is False
    assert status.setup.next_step == "save_resume"
    assert status.setup.work_authorization.declared is False
    assert status.jobs.total == 0
    assert status.schema_version == _SCHEMA_VERSION
    assert status.db_path == str(db_path)


def test_resume_only_asks_for_countries(db_path):
    save_resume_version(content="cv", label="General")
    status = runway_status()
    assert status.setup.next_step == "declare_countries"
    assert status.setup.general_resume.label == "General"


def test_fully_set_up_reports_everything(db_path):
    g = save_resume_version(content="cv", label="General")
    set_work_authorization(countries=["United States", "Germany"])
    job = save_job_analysis(
        title="SWE", company="Acme", country="US", url="https://a/1"
    )
    save_job_analysis(title="SWE", company="Beta", country="US", url="https://b/1")
    set_application_status(id=job.id, status="applied")
    set_general_resume(id=g.id)

    status = runway_status()
    assert status.setup.ready and status.setup.next_step is None
    assert status.setup.general_resume.pinned is True
    assert status.setup.work_authorization.countries == ["United States", "Germany"]
    assert status.jobs.total == 2
    assert status.jobs.by_status["applied"] == 1
    assert status.jobs.by_status["not_applied"] == 1
    assert status.jobs.by_status["ghosted"] == 0


@pytest.mark.parametrize("state", ["empty", "resume", "ready"])
def test_next_step_always_agrees_with_analyze_job(db_path, state):
    if state in ("resume", "ready"):
        save_resume_version(content="cv", label="General")
    if state == "ready":
        set_work_authorization(countries=["United States"])
    expected_error = {
        "save_resume": "no_resume",
        "declare_countries": "no_work_authorization",
        None: None,
    }[runway_status().setup.next_step]
    assert analyze_job(title="x", company="y", country="US").error == expected_error


def test_status_never_contains_resume_or_posting_text(db_path):
    save_resume_version(content="SECRET RESUME TEXT", label="General")
    set_work_authorization(countries=["US"])
    save_job_analysis(
        title="SWE",
        company="Acme",
        country="US",
        url="https://a/1",
        jd_text="SECRET JD",
    )
    dumped = runway_status().model_dump_json()
    assert "SECRET" not in dumped


def test_status_stays_small_at_300_jobs(db_path):
    save_resume_version(content="cv", label="General")
    for i in range(300):
        save_job_analysis(
            title=f"SWE {i}", company=f"C{i}", country="US", url=f"https://x/{i}"
        )
    assert len(runway_status().model_dump_json()) < 2000


def test_corrupt_database_is_an_error_envelope(db_path):
    db_path.write_bytes(b"not a database" * 100)
    status = runway_status()
    assert status.success is False and status.error == "corrupt"


@pytest.mark.parametrize(
    "raw,expected,warns",
    [
        ("", 10, False),
        ("14", 14, False),
        ("14.0", 14, False),
        ("0", 10, True),
        ("-3", 10, True),
        ("abc", 10, True),
        ("${user_config.follow_up_after_days}", 10, False),
    ],
)
def test_follow_up_setting(db_path, monkeypatch, raw, expected, warns):
    monkeypatch.setenv("RUNWAY_FOLLOW_UP_DAYS", raw)
    status = runway_status()
    assert status.settings.follow_up_after_days == expected
    assert bool(status.warnings) is warns


# --- what Claude reads ---------------------------------------------------------


def _tools():
    return asyncio.run(server.mcp.list_tools())


def test_tool_descriptions_fit_the_token_budget():
    total = sum(len(t.description) + len(json.dumps(t.inputSchema)) for t in _tools())
    # ~4 chars per token; budget 1.5k tokens for descriptions, plus schemas.
    descriptions = sum(len(t.description) for t in _tools())
    assert descriptions < 6000, descriptions
    assert total < 12000, total


def test_descriptions_carry_no_design_doc_references():
    import re

    for t in _tools():
        assert not re.search(r"\b(SC-\d+|D\d+|R\d+|Guard \d|PR\d)\b", t.description), (
            t.name
        )


def test_every_tool_is_annotated_and_only_delete_is_destructive():
    for t in _tools():
        a = t.annotations
        assert a is not None and a.readOnlyHint is not None, t.name
        assert bool(a.destructiveHint) == (t.name == "delete_job"), t.name
        if t.name.startswith(("get_", "list_")) or t.name in (
            "runway_status",
            "analyze_job",
        ):
            assert a.readOnlyHint is True, t.name


def test_server_reports_runway_and_its_own_version():
    from tools.status import package_version

    assert server.mcp.name == "runway"
    assert server.mcp._mcp_server.version == package_version()
    assert "runway_status" in server.mcp.instructions

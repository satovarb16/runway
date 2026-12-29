"""Every tool's result passes the output-schema check a real MCP client runs.

The server publishes an output schema per tool, and clients (Claude Code
among them) reject a result that doesn't match it. Calling the functions
directly, or through FastMCP in-process, skips that check, which is how 0.6.0
shipped compact list_jobs rows that failed in every real session. This test
goes through the official client over stdio, with the kinds of inputs real use
produces.
"""

from __future__ import annotations

import asyncio
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _ago(days: int) -> str:
    return (datetime.now(timezone.utc).date() - timedelta(days=days)).isoformat()


def _seed(db_path: Path) -> dict:
    os.environ["RUNWAY_DB_PATH"] = str(db_path)
    try:
        from tools.jobs_store import save_job_analysis, set_application_status
        from tools.resumes import save_resume_version
        from tools.work_auth import set_work_authorization

        general = save_resume_version(content="cv", label="General").id
        set_work_authorization(countries=["United States"])
        job = save_job_analysis(
            title="Backend",
            company="Acme",
            country="US",
            url="https://x.test/1",
            score=70,
            recommendation="APPLY",
            notes="analysis",
        ).id
        set_application_status(
            status="applied", id=job, occurred_at=_ago(20), notes="portal"
        )
        save_job_analysis(
            title="No link", company="Beta", country="US", custom_title="Beta role"
        )
        tailored = save_resume_version(
            content="cv+", label="Tailored", parent_id=general, job_id=job
        ).id
        return {"job": job, "general": general, "tailored": tailored}
    finally:
        os.environ.pop("RUNWAY_DB_PATH", None)


async def _call_all(db_path: Path, ids: dict, out_dir: Path) -> dict[str, str | None]:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    env = {**os.environ, "RUNWAY_DB_PATH": str(db_path)}
    calls = [
        ("runway_status", {}),
        ("analyze_job", {"title": "t", "company": "c", "country": "Berlin, Germany"}),
        ("analyze_job", {"title": "t", "company": "c", "country": ["US", "Canada"]}),
        ("list_jobs", {}),
        ("list_jobs", {"fields": "full"}),
        ("list_jobs", {"stale_for_days": 5, "sort_by": "last_activity_at"}),
        ("list_jobs", {"query": "nothing matches this"}),
        ("get_job", {"id": ids["job"]}),
        ("get_job", {"custom_title": "Beta role", "include_description": True}),
        ("get_job", {"id": "missing"}),
        (
            "save_job_analysis",
            {
                "title": "New",
                "company": "Gamma",
                "country": "US",
                "url": "https://x.test/2?utm_source=x",
            },
        ),
        (
            "save_job_analysis",
            {
                "title": "Bad",
                "company": "G",
                "country": "US",
                "url": "https://x.test/3",
                "score": 250,
            },
        ),
        (
            "set_application_status",
            {"status": "interviewing", "id": ids["job"], "occurred_at": _ago(2)},
        ),
        (
            "set_application_status",
            {"status": "applied", "id": ids["job"], "occurred_at": "soon"},
        ),
        ("list_resume_versions", {}),
        ("get_resume_version", {"id": "latest"}),
        ("set_general_resume", {"id": ids["general"]}),
        ("get_work_authorization", {}),
        ("set_work_authorization", {"countries": ["Canada"], "mode": "add"}),
        ("set_work_authorization", {"countries": ["France"], "mode": "remove"}),
        ("job_stats", {}),
        ("show_dashboard", {"path": str(out_dir / "dash.html")}),
        ("skill_gaps", {"group_by": "outcome"}),
        (
            "record_sent_document",
            {
                "job_id": ids["job"],
                "path": ids["sent_file"],
                "resume_version_id": ids["tailored"],
            },
        ),
        ("record_sent_document", {"job_id": ids["job"], "path": "relative.pdf"}),
        ("get_sent_document", {"id": "missing"}),
        (
            "save_resume_version",
            {
                "content": "cv v2",
                "label": "General v2",
                "parent_id": ids["general"],
                "source_path": ids["sent_file"],
            },
        ),
        ("get_resume_version", {"id": "latest"}),
        (
            "export_file",
            {"path": str(out_dir / "copy.pdf"), "resume_version_id": ids["general"]},
        ),
        ("export_data", {"format": "json", "path": str(out_dir / "backup.json")}),
        ("export_data", {"format": "csv", "path": str(out_dir / "jobs.csv")}),
        ("import_data", {"path": str(out_dir / "backup.json")}),
        ("delete_job", {"id": ids["job"]}),
    ]
    problems: dict[str, str | None] = {}
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "server"], env=env, cwd=str(ROOT)
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            for n, (tool, args) in enumerate(calls):
                result = await session.call_tool(tool, args)
                text = result.content[0].text if result.content else ""
                schema_failure = result.isError and "validation error" in text.lower()
                problems[f"{n:02d} {tool} {args}"] = (
                    text[:200] if schema_failure else None
                )
    return problems


def test_every_tool_result_passes_client_side_schema_validation(tmp_path):
    db_path = tmp_path / "runway.db"
    ids = _seed(db_path)
    sent = tmp_path / "sent.pdf"
    sent.write_bytes(b"%PDF sent")
    ids["sent_file"] = str(sent)
    problems = asyncio.run(_call_all(db_path, ids, tmp_path))
    failing = {call: why for call, why in problems.items() if why}
    assert not failing, failing

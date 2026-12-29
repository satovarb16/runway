"""job_stats and the dashboard (0.6.0): right numbers, safe page, renders offline."""

from __future__ import annotations

import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from tools._db import connect
from tools.jobs_store import save_job_analysis, set_application_status
from tools.stats import dashboard_data, job_stats, show_dashboard, render_html

_TEMPLATE = Path(__file__).parent.parent / "tools" / "templates" / "dashboard.html"


def _today():
    return datetime.now(timezone.utc).date()


def _ago(days: int) -> str:
    return (_today() - timedelta(days=days)).isoformat()


def _job(n: int, saved_days_ago: int = 60, **kw) -> str:
    args = {
        "title": kw.pop("title", f"Engineer {n}"),
        "company": kw.pop("company", f"Company {n}"),
        "country": "US",
        "url": f"https://jobs.test/{n}",
    }
    job_id = save_job_analysis(**args).id
    with connect(write=True) as conn:
        conn.execute(
            "UPDATE status_events SET occurred_at = ? WHERE job_id = ? AND source = 'saved'",
            (_ago(saved_days_ago), job_id),
        )
    return job_id


def _log(job_id: str, status: str, days_ago: int) -> None:
    assert set_application_status(
        status=status, id=job_id, occurred_at=_ago(days_ago)
    ).success


# --- numbers -----------------------------------------------------------------


def test_an_empty_database_gives_zeros_not_errors(db_path):
    stats = job_stats()
    assert stats.success
    assert (stats.total_jobs, stats.applied, stats.reached_interview) == (0, 0, 0)
    assert stats.interview_rate is None and stats.median_days_to_reply is None
    assert len(stats.weekly) == 8 and all(w.applied == 0 for w in stats.weekly)
    assert stats.needs_attention == [] and stats.small_sample is True


def test_rates_weeks_and_reply_times_come_from_event_dates(db_path):
    a, b, c, d = (_job(n) for n in range(4))
    _job(9)  # saved, never applied
    _log(a, "applied", 20)
    _log(a, "interviewing", 12)  # replied after 8 days
    _log(b, "applied", 20)
    _log(b, "rejected", 16)  # replied after 4 days
    _log(c, "applied", 2)
    _log(d, "applied", 100)  # outside the 8-week chart, still counted
    stats = job_stats()
    assert stats.total_jobs == 5 and stats.applied == 4
    assert stats.reached_interview == 1 and stats.interview_rate == 0.25
    assert stats.median_days_to_reply == 6  # median of 8 and 4
    assert stats.replies_counted == 2
    assert sum(w.applied for w in stats.weekly) == 3
    assert stats.by_status["interviewing"] == 1 and stats.by_status["not_applied"] == 1
    assert stats.small_sample is True


def test_needs_attention_uses_the_follow_up_setting(db_path, monkeypatch):
    monkeypatch.setenv("RUNWAY_FOLLOW_UP_DAYS", "5")
    quiet = {}
    for n, days in ((1, 3), (2, 8), (3, 19)):
        quiet[days] = _job(n)
        _log(quiet[days], "applied", days)
    done = _job(4)
    _log(done, "rejected", 30)  # not active: never needs attention
    stats = job_stats()
    assert stats.follow_up_after_days == 5
    groups = {a.id: (a.group, a.days_quiet) for a in stats.needs_attention}
    assert groups == {quiet[19]: ("possibly_ghosted", 19), quiet[8]: ("follow_up", 8)}
    assert [a.days_quiet for a in stats.needs_attention] == [19, 8]  # quietest first


def test_the_page_shows_the_same_numbers_as_job_stats(db_path):
    for n in range(6):
        _log(_job(n), "applied", n * 3)
    stats = job_stats()
    data = dashboard_data(stats)
    assert data["figures"]["applied"] == stats.applied == 6
    assert [w["n"] for w in data["weekly"]] == [w.applied for w in stats.weekly]
    assert sum(p["n"] for p in data["pipeline"]) == stats.total_jobs
    assert data["small_sample"] is False


# --- the page is safe and self-contained ---------------------------------------


def test_a_hostile_company_name_stays_text(db_path):
    hostile = "</script><img src=x onerror=alert(1)>"
    _log(_job(1, company=hostile), "applied", 40)
    html = render_html(job_stats())
    data_block = re.search(r'id="runway-data"[^>]*>(.*?)</script>', html, re.S).group(1)
    assert "<" not in data_block and ">" not in data_block
    assert "\\u003c/script\\u003e" in data_block


def test_the_template_loads_nothing_from_the_network():
    text = _TEMPLATE.read_text(encoding="utf-8")
    urls = re.findall(r"https?://[^\s'\"<>)]+", text)
    assert urls == ["http://www.w3.org/2000/svg"]  # an XML namespace, never fetched
    assert not re.search(r"<(link|img|iframe)\b|@import|fetch\(|XMLHttpRequest", text)


def test_the_page_stays_small_at_300_jobs(db_path):
    for n in range(300):
        _log(_job(n), "applied", n % 60)
    assert len(render_html(job_stats()).encode()) < 100_000


# --- show_dashboard ----------------------------------------------------------


def test_default_path_is_next_to_the_database(db_path):
    result = show_dashboard()
    assert result.success
    assert Path(result.path) == db_path.parent / "dashboard.html"
    assert Path(result.path).read_text(encoding="utf-8").startswith("<!DOCTYPE html>")


def test_a_relative_path_is_refused(db_path):
    result = show_dashboard(path="dash.html")
    assert not result.success and result.error == "invalid_input"


def test_a_folder_path_gets_dashboard_html(db_path, tmp_path):
    result = show_dashboard(path=str(tmp_path / "out"))
    assert result.path == str(tmp_path / "out" / "dashboard.html")


# --- it renders ----------------------------------------------------------------


# Skipped where Playwright isn't installed. CI's dashboard job installs it; locally:
#   uv run --extra dev --with playwright pytest tests/test_stats.py
def _render(page_path: Path, scheme: str):
    playwright = pytest.importorskip("playwright.sync_api")
    errors: list[str] = []
    with playwright.sync_playwright() as p:
        # RUNWAY_CHROMIUM: an already-installed Chromium, when the one this
        # Playwright version expects isn't there (CI installs its own).
        browser = p.chromium.launch(
            executable_path=os.environ.get("RUNWAY_CHROMIUM") or None
        )
        page = browser.new_page(color_scheme=scheme)
        page.on(
            "console", lambda m: errors.append(m.text) if m.type == "error" else None
        )
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on(
            "request",
            lambda r: (
                errors.append("request " + r.url)
                if not r.url.startswith("file:")
                else None
            ),
        )
        page.goto(page_path.as_uri())
        page.wait_for_load_state("load")
        info = {
            "tiles": page.locator("#figures .tile").count(),
            "applied": page.locator("#figures .tile.hero .value").inner_text(),
            "bars": page.locator("#weekly path.bar").count(),
            "attention_rows": page.locator("#attention tr").count(),
            "attention_text": page.locator("#attention").inner_text(),
            "skills_visible": page.locator("#skills-card").is_visible(),
            "imgs": page.locator("img").count(),
        }
        browser.close()
    return errors, info


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("jobs", [0, 1, 300])
def test_renders_without_errors(db_path, scheme, jobs):
    for n in range(jobs):
        _log(
            _job(
                n,
                company="</script><img src=x onerror=alert(1)>" if n == 0 else f"C{n}",
            ),
            "applied",
            15 + n % 40,
        )
    result = show_dashboard()
    errors, info = _render(Path(result.path), scheme)
    assert errors == []
    assert info["tiles"] == 5 and info["bars"] == 8
    assert info["applied"] == str(jobs)
    assert info["skills_visible"] is False  # these jobs were saved without skill data
    assert info["imgs"] == 0  # the hostile name never became an element
    if jobs == 0:
        assert "Nothing is overdue" in info["attention_text"]
    else:
        assert info["attention_rows"] >= 2
    if jobs == 1:
        assert "</script><img" in info["attention_text"]  # shown as text


# --- inside the chat (MCP Apps) ------------------------------------------------


def _listed_tool(name: str):
    import asyncio

    import server

    return next(t for t in asyncio.run(server.mcp.list_tools()) if t.name == name)


def test_show_dashboard_points_hosts_at_the_app_page():
    tool = _listed_tool("show_dashboard")
    assert tool.meta == {"ui": {"resourceUri": "ui://runway/dashboard"}}


def test_the_app_page_is_served_with_the_app_mime_type():
    import asyncio

    import server

    (resource,) = [
        r
        for r in asyncio.run(server.mcp.list_resources())
        if str(r.uri) == "ui://runway/dashboard"
    ]
    assert resource.mimeType == "text/html;profile=mcp-app"
    (content,) = asyncio.run(server.mcp.read_resource("ui://runway/dashboard"))
    page = content.content
    assert '<script id="runway-data" type="application/json">null</script>' in page
    assert "globalThis.runwayApps = { App:" in page
    assert "<!--RUNWAY_SDK-->" not in page


def test_the_file_page_carries_no_app_code(db_path):
    html = (Path(show_dashboard().path)).read_text(encoding="utf-8")
    assert "runwayApps = {" not in html and "RUNWAY_SDK" not in html
    assert len(html.encode()) < 100_000


def test_the_vendored_bundle_is_the_published_one():
    """templates/ext-apps-app-with-deps-2.2.0.js is @modelcontextprotocol/ext-apps 2.2.0's
    dist/src/app-with-deps.js, unchanged. Replace both together when upgrading."""
    import hashlib

    bundle = (
        Path(__file__).parent.parent
        / "tools"
        / "templates"
        / "ext-apps-app-with-deps-2.2.0.js"
    )
    digest = hashlib.sha256(bundle.read_bytes()).hexdigest()
    assert digest == "be6f5bafeff83ef89d8722df37714f462e87704cd9ed9ea01e9cb289ae40b3f2"
    assert (bundle.parent / "EXT_APPS_LICENSE").exists()


_HOST = """<!DOCTYPE html><html><body>
<iframe id="f" src="app.html" style="width:1100px;height:1400px"></iframe>
<script>
const RESULT = %s;
window.seen = [];
const frame = document.getElementById('f');
window.addEventListener('message', (e) => {
  if (e.source !== frame.contentWindow) return;
  const m = e.data; window.seen.push(m.method || 'response');
  if (m.method === 'ui/initialize') {
    frame.contentWindow.postMessage({jsonrpc: '2.0', id: m.id, result: {
      protocolVersion: m.params.protocolVersion, hostInfo: {name: 'test-host', version: '1'},
      hostCapabilities: {}, hostContext: {}}}, '*');
  } else if (m.method === 'ui/notifications/initialized') {
    frame.contentWindow.postMessage({jsonrpc: '2.0', method: 'ui/notifications/tool-result',
      params: {content: [], structuredContent: RESULT}}, '*');
  }
});
</script></body></html>"""


def test_inside_a_chat_the_page_draws_the_tool_result(db_path, tmp_path):
    """A minimal host speaks the MCP Apps handshake to the real in-chat page."""
    import asyncio
    import json

    import server

    playwright = pytest.importorskip("playwright.sync_api")
    for n in range(3):
        _log(_job(n), "applied", 20 + n)
    _blocks, structured = asyncio.run(server.mcp.call_tool("show_dashboard", {}))
    (content,) = asyncio.run(server.mcp.read_resource("ui://runway/dashboard"))
    (tmp_path / "app.html").write_text(content.content, encoding="utf-8")
    (tmp_path / "host.html").write_text(
        _HOST % json.dumps(structured), encoding="utf-8"
    )

    errors: list[str] = []
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path=os.environ.get("RUNWAY_CHROMIUM") or None
        )
        page = browser.new_page()
        page.on(
            "console", lambda m: errors.append(m.text) if m.type == "error" else None
        )
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on(
            "request",
            lambda r: (
                errors.append("request " + r.url)
                if not r.url.startswith("file:")
                else None
            ),
        )
        page.goto((tmp_path / "host.html").as_uri())
        frame = page.frame_locator("#f")
        frame.locator("#figures .tile.hero .value").wait_for(timeout=10_000)
        hero = frame.locator("#figures .tile.hero .value").inner_text()
        tiles = frame.locator("#figures .tile").count()
        seen = page.evaluate("window.seen")
        browser.close()
    assert errors == []
    assert seen[:2] == ["ui/initialize", "ui/notifications/initialized"]
    assert tiles == 5 and hero == "3"


def test_the_missing_skills_panel_shows_once_jobs_have_skill_data(db_path):
    playwright = pytest.importorskip("playwright.sync_api")
    for n in range(6):
        job = save_job_analysis(
            title=f"Engineer {n}",
            company=f"C{n}",
            country="US",
            url=f"https://s.test/{n}",
            missing_skills=["Terraform"] + (["Kafka"] if n < 2 else []),
        ).id
        _log(job, "applied", 10 + n)
    stats = job_stats()
    assert [s.skill for s in stats.top_missing_skills] == ["Terraform", "Kafka"]
    assert stats.jobs_with_skills == 6
    data = dashboard_data(stats)
    assert (
        data["skills"][0] == {"skill": "Terraform", "n": 6} and data["skills_base"] == 6
    )
    page_path = Path(show_dashboard().path)
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path=os.environ.get("RUNWAY_CHROMIUM") or None
        )
        page = browser.new_page()
        page.goto(page_path.as_uri())
        visible = page.locator("#skills-card").is_visible()
        text = page.locator("#skills-card").inner_text()
        browser.close()
    assert visible and "Terraform" in text and "of the 6 with skill data" in text

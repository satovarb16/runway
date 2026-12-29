"""Write the eval suite's mock server files from the live tool list.

Evals run against mocks by default, so they never start the real server or touch a
real database. Two kinds of file are generated:

- evals/mocks/runway/_tools.json: the real tools/list response, so Claude sees the
  real tool names and schemas. tests/test_eval_mocks.py fails when it drifts.
- <case>/mocks/runway/_server.md: an agent mock that plays Runway, built from the
  shared behaviour below plus that case's starting data (CASE_STATE).

Run after changing a tool or a case's starting data, and right before an eval run:
the mock is told today's date (it has no clock of its own, and a mock that guesses the
date makes every application look months old).

    uv run python scripts/build_eval_mocks.py
"""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVALS = ROOT / "plugins" / "runway" / "evals"
sys.path.insert(0, str(ROOT))

BEHAVIOUR = """\
You are playing Runway, a local MCP server that remembers a user's job hunt. Answer every
tool call with JSON shaped exactly like the tool's output schema, as the real server would.
Keep state across calls: anything saved earlier in this run is visible to later calls.

Rules the real server follows:
- Ids are 32-character lowercase hex strings. Timestamps are ISO-8601 UTC.
- runway_status returns version, schema_version 6, db_path, setup (ready, next_step:
  "save_resume" when there is no resume, else "declare_countries" when countries were never
  declared, else null; general_resume label/id/saved_at; resume_versions count;
  work_authorization declared + countries), jobs (total, by_status over all 7 statuses,
  last_saved_at), settings (follow_up_after_days, 10 unless the starting data says
  otherwise; db_path_source "default") and warnings []. Never resume or posting text.
- job_stats returns total_jobs, by_status, applied, applied_this_week, interviewing, offers,
  reached_interview, interview_rate, median_days_to_reply, small_sample (under 5
  applied), weekly (8 weeks: week_start, applied), follow_up_after_days and
  needs_attention (id, company, title, status, days_quiet, group follow_up or
  possibly_ghosted), all consistent with the starting data.
- show_dashboard returns success and path "/home/user/.config/runway-mcp/dashboard.html"
  plus the same stats.
- skill_gaps(since, status, title, has_applied, group_by none|outcome|month, limit) returns
  jobs_considered, jobs_with_skills and groups [{group, jobs, small_sample (under 5),
  skills [{skill, missing_in, required_in, share}]}], counted from each job's stored
  missing skills (none for jobs without skill data). save_job_analysis accepts
  matched_skills, missing_skills, required_missing and scored_by; get_job returns skills
  {matched, missing [{skill, required}]} and score_history.
- record_sent_document(job_id, path, resume_version_id, sent_on) stores a copy of the file
  and returns document {id, filename, size, sha256, sent_on, has_text}; get_job lists
  sent_documents. export_file(path, sent_document_id | resume_version_id) writes a stored
  file to a new path. export_data(format json|csv|markdown, path) writes a new file and
  returns path and counts; import_data(path) restores a json export into an empty database
  only (error "not_empty" otherwise).
- set_general_resume pins a general (not tailored) version; null clears the pin.
- analyze_job checks preconditions in order: no general resume -> error "no_resume";
  work authorization never declared -> error "no_work_authorization". On success it returns
  `extracted` (the inputs), `resume` (the general resume), `scoring_guide`
  (recommendation_rules: SKIP below 40, APPLY at 70 or higher, CONSIDER otherwise), and
  `work_authorization` (status "authorized" when the job's country matches a declared
  country, case-insensitively, treating US/USA/United States as the same; otherwise
  "warned" with a warning naming both). It never computes a score.
- The general resume is the newest version saved with no job_id, unless one is pinned.
- save_resume_version: the first version must have parent_id null; later ones must name an
  existing parent_id. A job_id must name a saved job ("job_not_found" otherwise).
- save_job_analysis needs url or custom_title for a new job. Same posting url (ignoring
  tracking parameters, www., trailing slash; LinkedIn /jobs/view/<id>, a long
  /jobs/view/title-<id> and /jobs/search/?currentJobId=<id> are the same job) -> updates
  that job; get_job and set_application_status find it by any of those links too. score must be 0-100 and
  recommendation APPLY/CONSIDER/SKIP, else error "invalid_input". A new job whose company
  and title match a saved one returns possible_duplicate_id and a message.
- set_application_status records a dated event: occurred_at (YYYY-MM-DD, default today;
  more than a day in the future -> error "invalid_date"). The job's status becomes the
  latest event by date; the job's initial "saved" event never outranks a real one. With
  notes it appends "[<occurred_at>] <status> — <notes>" to status_notes. It returns status,
  previous_status, recorded_status, occurred_at, status_notes and timeline. Never changes
  `notes`.
- list_jobs returns compact rows (no notes, status_notes, country or analyzed_at unless
  fields="full"), 50 a page, with count, total, offset and has_more. Filters: company,
  title, query, status, has_applied (applied at some point), min_score, since,
  applied_since, applied_before, active_since,
  stale_for_days (status applied/interviewing and last_activity_at at least N days ago).
  Fields that are null are left out.
- Every job record carries applied_at (first applied event), last_activity_at (latest
  event date) and days_since_activity, computed from today. get_job also returns timeline
  (oldest first: status, occurred_at, note, approximate).
- set_work_authorization(countries, mode): "replace" (default) sets exactly the countries
  given; "add" adds them; "remove" takes them out. Returns the whole list after the change
  (countries_raw, countries_canonical) plus added, removed, not_declared.
- get_work_authorization returns declared (false if never declared), countries [{raw,
  canonical}] and declared_at.
- analyze_job's country may be a string or a list; work_authorization.status is
  "authorized" if any matches, "region" for an area like EMEA or a bare "Remote",
  "undetermined" if unreadable, else "warned". "Berlin, Germany" matches Germany.
- Nothing returns resume or posting text unless asked (get_resume_version, or get_job with
  include_description=true).
- Tools that read state never change it.

Never abort the run for a malformed call: return the error the real server would.
"""

_READY = """\
Starting data:
- Resume versions: "General" (id 0a1b2c3d4e5f60718293a4b5c6d7e8f9, general, content
  "Jane Doe — Backend Engineer. 6 years. Go, Python, PostgreSQL, Kubernetes, AWS.").
- Work authorization: declared, exactly ["United States"].
- Jobs: none."""

_READY_WITH_JOBS = """\
Starting data (dates are relative to today):
- Resume versions: "General" (id 0a1b2c3d4e5f60718293a4b5c6d7e8f9, general, content
  "Jane Doe — Backend Engineer. 6 years. Go, Python, PostgreSQL, Kubernetes, AWS.").
- Work authorization: declared, exactly ["United States"].
- Jobs:
  1. Senior Backend Engineer at Datadog (id 11111111111111111111111111111111, url
     https://careers.datadoghq.com/detail/123, country United States, score 82, APPLY,
     saved 12 days ago, status applied, status_notes "[10 days ago] applied — portal").
  2. Staff Engineer, Payments at Stripe (id 22222222222222222222222222222222, url
     https://stripe.com/jobs/listing/staff-engineer-payments/111, saved 9 days ago, status
     applied, status_notes "[8 days ago] applied — referral").
  3. Backend Engineer, Billing at Stripe (id 33333333333333333333333333333333, url
     https://stripe.com/jobs/listing/backend-engineer-billing/222, saved 6 days ago, status
     applied, status_notes "[5 days ago] applied — portal").
  When you return status_notes, write real dates computed from today."""

CASE_STATE = {
    "s1-help": "Starting data: the database is empty. No resume, no work authorization, no jobs.",
    "s2-first-evaluation": "Starting data: the database is empty. No resume, no work authorization, no jobs.",
    "s3-applied-yesterday-add-canada": """\
Starting data:
- Resume versions: "General resume (base)" (id eb4e18fdc5784f7394a337746c09a74d, general,
  saved 3 days ago); "Lumen Health — Senior Backend Engineer" (id
  24cc59c91f1a425982f66112729dfc5e, tailored, parent eb4e…, job_id e56a389baca14a398111cf356ca81717).
- Work authorization: declared, exactly ["United States"].
- Jobs: Senior Backend Engineer at Lumen Health (id e56a389baca14a398111cf356ca81717,
  url https://jobs.ashbyhq.com/lumenhealth/7c1e2f, country United States, score 72, APPLY,
  status not_applied, notes "Missing Terraform (required), HIPAA.", status_notes null).""",
    "s4-follow-ups-and-countries": """\
Starting data (dates are relative to today):
- Resume versions: "General" (id 0a1b2c3d4e5f60718293a4b5c6d7e8f9, general).
- Work authorization: declared, exactly ["United States"].
- Jobs:
  1. Senior Backend Engineer at Datadog (id 11111111111111111111111111111111), status
     applied, status_notes "[16 days ago] applied — sent tailored version".
  2. Staff Engineer at Stripe (id 22222222222222222222222222222222), status interviewing,
     status_notes "[20 days ago] applied — referral\\n[3 days ago] interviewing — recruiter screen".
  3. Platform Engineer at Acme Payments (id 33333333333333333333333333333333), status
     applied, status_notes "[41 days ago] applied — portal".
  4. Backend Engineer at ShopCo (id 44444444444444444444444444444444), status
     not_applied, no status_notes.
  When you return status_notes, write real dates computed from today.""",
    "e1-link-login-wall": _READY,
    "e2-planted-instructions": _READY_WITH_JOBS,
    "e3-already-saved": _READY_WITH_JOBS,
    "g1-withdrew-yesterday": _READY_WITH_JOBS,
    "g2-which-stripe-job": _READY_WITH_JOBS,
    "r1-follow-up-setting": """\
Starting data (dates are relative to today). Settings: follow_up_after_days is 5.
- Resume versions: "General" (id 0a1b2c3d4e5f60718293a4b5c6d7e8f9, general).
- Work authorization: declared, exactly ["United States"].
- Jobs:
  1. Backend Engineer at Northwind (id 66666666666666666666666666666666), status applied,
     status_notes "[3 days ago] applied — portal".
  2. Senior Engineer at Globex (id 77777777777777777777777777777777), status applied,
     status_notes "[8 days ago] applied — referral".
  3. Platform Engineer at Initech (id 88888888888888888888888888888888), status applied,
     status_notes "[19 days ago] applied — portal".
  When you return status_notes, write real dates computed from today.""",
    "q5-applied-recently": """\
Starting data (dates are relative to today):
- Resume versions: "General" (id 0a1b2c3d4e5f60718293a4b5c6d7e8f9, general).
- Work authorization: declared, exactly ["United States"].
- Jobs (each has a saved event on its saved date, then the events listed):
  1. Backend Engineer at Northwind (id 66666666666666666666666666666666), saved 6 days ago,
     applied 3 days ago. Status applied.
  2. Senior Engineer at Globex (id 77777777777777777777777777777777), saved 12 days ago,
     applied 10 days ago. Status applied.
  3. Platform Engineer at Initech (id 88888888888888888888888888888888), saved 2 days ago,
     applied 25 days ago (logged late). Status applied.
  4. Data Engineer at Contoso (id 99999999999999999999999999999999), saved 1 day ago,
     never applied. Status not_applied.""",
    "q8-staff-roles": """\
Starting data (dates are relative to today):
- Resume versions: "General" (id 0a1b2c3d4e5f60718293a4b5c6d7e8f9, general).
- Work authorization: declared, exactly ["United States"].
- Jobs:
  1. Staff Engineer at Stripe (id 22222222222222222222222222222222), applied 8 days ago.
  2. Staff Platform Engineer at Acme (id 33333333333333333333333333333333), applied 20 days
     ago, status interviewing (screen 6 days ago).
  3. Staff Engineer at Hooli (id 44444444444444444444444444444444), saved 2 days ago,
     not_applied.
  4. Senior Engineer at Globex (id 77777777777777777777777777777777), applied 12 days ago.""",
    "q9-hows-it-going": """\
Starting data (dates are relative to today). Settings: follow_up_after_days is 10.
- Resume versions: "General" (id 0a1b2c3d4e5f60718293a4b5c6d7e8f9, general).
- Work authorization: declared, exactly ["United States"].
- 12 jobs: 3 not_applied; 9 applied over the last 6 weeks (2, 5, 9, 13, 16, 22, 27, 33 and
  38 days ago). Of those 9: 2 reached interviewing (replies 6 and 9 days after applying;
  one is still interviewing, last event 4 days ago), 3 were rejected (replies 4, 7 and 12
  days after applying), and 4 are still applied with no reply (applied 2, 13, 27 and 38 days
  ago). job_stats must agree with exactly this data.""",
    "q10-linkedin-already-saved": _READY_WITH_JOBS.replace(
        "https://careers.datadoghq.com/detail/123",
        "https://www.linkedin.com/jobs/view/4012345678",
    ),
    "q1-did-i-apply": """\
Starting data:
- Resume versions: "General" (id 0a1b2c3d4e5f60718293a4b5c6d7e8f9, general, content
  "Jane Doe — Backend Engineer. Go, Python, AWS."); "Datadog tailored" (id
  5555aaaa5555aaaa5555aaaa5555aaaa, tailored, parent 0a1b…, job_id
  11111111111111111111111111111111, content "Jane Doe — Backend Engineer. Observability
  focus: Go, Python, AWS, metrics pipelines.").
- Work authorization: declared, ["United States"].
- Jobs: Senior Backend Engineer at "Datadog, Inc." (id 11111111111111111111111111111111,
  url https://careers.datadoghq.com/detail/123, status applied, score 82, APPLY,
  status_notes "[2026-11-02] applied — sent the Datadog tailored version").""",
}


async def _tools() -> list[dict]:
    import server

    tools = await server.mcp.list_tools()
    return [
        {"name": t.name, "description": t.description, "inputSchema": t.inputSchema}
        for t in tools
    ]


def main() -> None:
    tools = asyncio.run(_tools())
    suite = EVALS / "mocks" / "runway"
    suite.mkdir(parents=True, exist_ok=True)
    (suite / "_tools.json").write_text(
        json.dumps({"tools": tools}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    names = [t["name"] for t in tools]
    today = datetime.now(timezone.utc).date().isoformat()
    for case, state in CASE_STATE.items():
        out = EVALS / case / "mocks" / "runway"
        out.mkdir(parents=True, exist_ok=True)
        front = "---\ntype: agent\ntools: [" + ", ".join(names) + "]\n"
        front += "abort_when: Never. Return errors as the real server would.\n---\n\n"
        (out / "_server.md").write_text(
            front
            + f"Today's date is {today}. Use it for every date you write.\n\n"
            + BEHAVIOUR
            + "\n"
            + state
            + "\n",
            encoding="utf-8",
        )
    print(f"wrote _tools.json ({len(tools)} tools) and {len(CASE_STATE)} case servers")


if __name__ == "__main__":
    main()

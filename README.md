# Runway

[![Release](https://img.shields.io/github/v/tag/satovarb16/runway?label=release)](https://github.com/satovarb16/runway/releases)
[![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-blue)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

Runway is a memory for your job hunt. You paste a job description (or share its link);
Claude scores it and, if you want, tailors your resume, and Runway remembers which jobs you applied to, what
state each one is in, and — the part that matters most — **which resume version you sent for
each job**. Ask "did I apply to Datadog?" months later and get back "yes, and here's the exact
resume you sent."

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/week-dark.png">
  <img alt="A week with Runway: on Monday you share your CV and countries; on Tuesday Claude scores a job link 72 out of 100 and saves a tailored resume; on Thursday you say you applied yesterday and Runway records Wednesday's date; three weeks later Runway tells you what's gone quiet and which resume you sent." src="docs/images/week-light.png" width="100%">
</picture>

**See how it's going.** Ask "how's my search going?" and Claude answers with the numbers and
offers a dashboard: applications per week, where every job stands, and what's gone quiet. In
Claude Desktop it appears right in the conversation; in Claude Code it opens as a page.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/dashboard-dark.png">
  <img alt="The Runway dashboard: 34 applications sent, 4 interviewing, a 12% interview rate and a median of 3.5 days to a reply; a weekly bar chart of applications over 8 weeks; a bar per status; and a table of applications that need a follow-up." src="docs/images/dashboard-light.png" width="100%">
</picture>

<sub>Sample data. Everything stays in one file on your computer; the server never goes online.</sub>

## Quick install

### Option A: Claude Code plugin (recommended — two commands)

**Requires [`uv`](https://docs.astral.sh/uv/getting-started/installation/)** — the plugin
starts the server with `uvx`. Without it the server fails to start, silently. Check with
`uvx --version`; install with `pip install uv` if it's missing.

```
/plugin marketplace add satovarb16/runway
/plugin install runway@satovarb
```

Claude Code wires up the MCP server for you — no JSON to edit.

**Updating:** new releases arrive through the normal plugin flow — no need to touch PyPI.

```
/plugin marketplace update satovarb
/plugin update runway@satovarb
```

Then run `/reload-plugins` (or restart Claude Code) to load the new version. The plugin
pins an exact release version, so updating it pulls the matching server release.

**You will not be told a new version exists.** Claude Code can update plugins on its own
and announce it — `Plugins updated: runway` — but by default that only happens for
marketplaces on its built-in allowlist, which covers Anthropic's own and nothing else.
Every third-party marketplace, this one included, stays on whatever version you installed
until you run the two commands above. No banner, no prompt, no notice.

To get the announcement instead of the silence, turn auto-update on once:

```
/plugin
```

Pick the `satovarb` marketplace, then **Enable auto-update**. Claude Code then refreshes
this marketplace and its installed plugins for you, and tells you when it did.

That switch lives on your machine, not in this repo — a plugin author cannot enable it for
you, which is exactly why it is written down here.

### Option B: Claude Desktop (one file)

Download `runway-<version>.mcpb` from the
[latest release](https://github.com/satovarb16/runway/releases/latest) and open it; Claude
Desktop installs it and asks for the same two settings as the plugin. It also needs `uv`.
In Claude Desktop, `show_dashboard` draws the dashboard right in the conversation.

### Option C: manual `.mcp.json`

Create a `.mcp.json` file in the directory where you run Claude Code:

```json
{
  "mcpServers": {
    "runway": {
      "command": "uvx",
      "args": ["--from", "runway-mcp==0.6.0", "runway-mcp"]
    }
  }
}
```

That's it. Open Claude Code — `uvx` downloads and runs the server automatically.

> **Don't have `uv`?** Install it: `pip install uv` (or see [uv docs](https://docs.astral.sh/uv/getting-started/installation/))

### Alternative: install from source

```bash
git clone https://github.com/satovarb16/runway
cd runway
pip install -e ".[dev]"
```

Then use `python -m server` in place of the `uvx` command and its `--from` arguments in
your `.mcp.json`, and add `"cwd": "/path/to/runway"`.

<!-- historical:start -->
## Why Runway doesn't fetch job postings, and never checked visa sponsorship this way

Earlier versions of this server fetched job postings from Greenhouse/Ashby/Lever
(`fetch_job_posting`) and checked H-1B sponsorship history against USCIS data
(`check_visa_sponsorship`). Both tools, along with the read-only `get_profile` migration
hatch, are **removed as of this release** — not deprecated, deleted.

The fetch/scrape approach was fragile by construction: every job board changes its markup on
its own schedule (and increasingly blocks headless scraping outright), so a server that parses
HTML is permanently one layout change — or one anti-bot update — away from silently returning
garbage. Claude, on the other hand, already reads the job posting you paste into the
conversation. It does not need the server to fetch a second copy of the same text over HTTP.
The server's job is to **persist and shape data**, not to scrape it.

The USCIS H-1B sponsorship lookup went with it. It's replaced by something smaller and more
honest: `set_work_authorization` lets you declare, once, the countries you may legally work in,
and `analyze_job` compares each job's country against that declaration live, on every call —
never a stored, staleness-prone verdict. See [Work authorization](#step-0b-required-declare-your-work-authorization)
below.
<!-- historical:end -->

### If Runway doesn't respond

Run `/mcp` in Claude Code. If `runway` shows as failed, the usual cause is a missing `uv`
(see above): install it and restart Claude Code. The first start after installing or
updating downloads the server, which can take a few seconds.

## Getting started: four commands

The plugin adds four commands. You can type them, or just say what you want and Claude picks
the right one.

| Command | Use it when you say... | What it does |
|---|---|---|
| `/runway:start` | "help", "how do I start", "what's in Runway" | Sets up Runway (your resume, then your countries), or shows what it holds |
| `/runway:evaluate` | a pasted posting or a job link, "should I apply?" | Scores the job against your resume, asks before saving it, tailors on request |
| `/runway:log` | "I applied yesterday", "I got an interview", "they rejected me" | Finds the job and records the new status with the date it happened |
| `/runway:review` | "what should I follow up on?" | Groups active applications into follow up now, waiting, and possibly ghosted |

Start with `/runway:start`. It walks you through the two steps below, one at a time. Nothing is
saved or changed without asking you first, and deleting a job is never part of a command.

### Settings

Change them with `/plugin configure runway@satovarb`, then restart Claude Code.

| Setting | Default | What it does |
|---|---|---|
| Database file | `~/.config/runway-mcp/runway.db` | Where your data lives. Must be an absolute path; a folder gets `runway.db` added. |
| Follow up after (days) | `10` | How long an application waits before `/runway:review` suggests a follow-up |

Changing the database file starts a new, empty database at that path. Your data is **not**
moved: to keep it, copy the old file to the new path first. `runway_status` (or
`/runway:start`) shows which file is in use.

## Step 0 (required): save your resume

**Do this once before anything else.** The easy way is `/runway:start` (or just "help me
set up Runway"): it walks you through this step and the next one. `analyze_job` needs a
stored resume — without one it returns a `no_resume` error asking you to save one first.

```
You: "Here's my CV, save it as my general resume: /path/to/resume.pdf"
```

A PDF, a Word file or plain text all work: Claude reads the file, shows you a short summary
to confirm, and saves the text with `save_resume_version` (see [Tools](#tools) below for the full reference).
Resume versions are **raw text, versioned, and append-only** — nothing is ever
overwritten or deleted. The first version you save (`parent_id=None`) establishes the
base of the tree. Later, when you decide to apply somewhere, Claude saves a version
*tailored* for that job pointing back at an existing one (`parent_id=<some version's
id>`, `job_id=<the id save_job_analysis returned for that job>`) without touching it —
`analyze_job` never scores a job against a resume already rewritten for that same job,
since that would just be scoring the resume against itself.

**Your "general" resume is the most recent version saved without a `job_id`** — not
necessarily the first one. Those are the same thing until you update your CV, and
different afterwards. Whether a version is general or tailored is fixed when it's saved,
so deleting a job never turns its tailored resume into your general one. To score against
an older general version, ask Claude to pin it (`set_general_resume`); saving a new
general version clears the pin.

Updated your CV? Save it as a new version with `parent_id` set to any existing version's
id and **no `job_id`**. It becomes your general resume by being the most recent
untailored one. Passing `parent_id=None` a second time is rejected — there is only ever
one root.

## Step 0b (required): declare your work authorization

`analyze_job` also needs to know where you're allowed to work — without it, it returns a
`no_work_authorization` error asking you to declare this first.

```
You: "I can legally work in the United States and Germany."
Claude: set_work_authorization(countries=["United States", "Germany"])
```

Later changes don't need the whole list again:

```
You: "I got my Canadian work permit."
Claude: set_work_authorization(countries=["Canada"], mode="add")

You: "Which countries do I have on file?"
Claude: get_work_authorization()
```

From then on, every `analyze_job` call compares that job's country against your current
declaration **live** (never cached, never stored on the job record) and returns one of four
outcomes in `work_authorization.status`:

- `"authorized"` — the job's country matches a declared one. No warning. For a posting open
  in several countries (`country=["United States", "Canada"]`, or `"US or Canada"`), one match
  is enough.
- `"region"` — the posting names an area, not a country (`"EMEA"`, `"Remote, Europe"`, a bare
  `"Remote"`). The warning says so and Claude asks which countries it hires in, instead of
  raising a false alarm.
- `"warned"` — it doesn't match. `work_authorization.warning` names both the job's country
  and your declared list, exactly as you and the job posting stated them, so a false warning
  caused by an unrecognized spelling is self-diagnosing.
- `"undetermined"` — the job's country couldn't be read at all (empty, or something like
  `"..."`). Never silently treated as authorized or as a mismatch.

The warning is advisory only — it never blocks `analyze_job` from returning a result.

Matching is forgiving about how postings write places: `"Berlin, Germany"` uses the part after
the comma, `"Austin, TX"` is the United States, `"Remote (US only)"` is the United States,
accents and local names match (`"Deutschland"`, `"México"`, `"Österreich"`). It's a small
table, not geocoding, and nothing is looked up online. A city with no country (`"Paris"`)
still warns, and the warning shows exactly what was compared.

## Usage: paste a job, or share its link

Paste the description into the conversation, or share the link and Claude opens the page with
its own web tool. The Runway server itself never fetches anything. If the page can't be read
(a login wall such as LinkedIn, or an expired posting), Claude asks you to paste it instead;
it never scores a job from a link or a title alone.

```
You: "Evaluate this for me — [paste the full job description, or a link]"
Claude:
  1. Extracts title, company, and country from the posting text
  2. analyze_job(title=..., company=..., country=..., url=<link, if you have one>)
     → your general resume + a scoring guide + a work-authorization check
  3. Scores the match against the posting text already in this conversation
     → APPLY / CONSIDER / SKIP + reasoning
  4. Asks before saving the job
     → save_job_analysis(..., jd_text=<the full posting>) returns an id
  5. If APPLY or CONSIDER, offers to tailor your resume
     → save_resume_version(..., job_id=<that id>)
```

**`url` is optional.** If the posting has no URL (a referral, a screenshot, a DM), give it a
`custom_title` instead — a short, memorable label like `"Acme referral role"`. **You need to
remember that title**, because unlike a URL it isn't unique: two jobs can share the same
`custom_title`, and a later lookup by title alone can be ambiguous (`get_job` or `analyze_job`
will refuse to guess and ask you to specify an `id` instead). Claude will remind you of this
the first time you save a job with no URL.

The job's full pasted text (`jd_text`) is stored only if you pass it to `save_job_analysis` —
`analyze_job` itself never sees or stores it, and a job you analyze but never save leaves no
trace.

## Tracking applications

```
You: "I applied to that Datadog role yesterday, sent the one-page version."
Claude: set_application_status(id=<job id>, status="applied", occurred_at="2026-12-16",
                               notes="sent the one-page version")

You: "Did I apply to Datadog?"
Claude: list_jobs(company="Datadog")
        → get_job(id=<the match>) → linked resume version summaries
        → get_resume_version(id=<that version>) → the exact text you sent
```

Application status is one of 7 values: `not_applied`, `applied`, `interviewing`, `offer`,
`rejected`, `withdrawn`, `ghosted`. Transitions are deliberately unvalidated — any status can
move to any other (a reopened process is real), and `list_jobs(status=...)` takes either a
single value or a list, so "what's currently in progress" (`applied`, `interviewing`, `offer`)
is one call, not three.

**Every status change is a dated event.** `occurred_at` is the day it happened, which is
often not the day you tell Claude. A job's status is its latest event by that date, so
logging "applied on Dec 1" after "interview on Dec 10" keeps it `interviewing`. Saving a job
counts as an event too, but never outranks a real one: apply first, save later, and the job
is still `applied`. Each job carries `applied_at`, `last_activity_at` and
`days_since_activity`, and `get_job` returns the whole timeline. Jobs from before 0.6.0 get
their timeline rebuilt from `status_notes` on upgrade; a status change that was never
dated shows as `approximate`.

### Two kinds of notes, and why they're separate

Each job carries **two** note fields, written by different tools:

- **`notes`** — the analysis. Why the score is what it is, what matched, what's missing.
  Written by `save_job_analysis`, and nothing else ever touches it.
- **`status_notes`** — the application timeline. `set_application_status` appends one dated
  line per update and never replaces what's already there.

```
notes         Score 78. Matched: Python, agents, production evidence.
              Missing: Docker, AWS. The wall is the 3–5 years.

status_notes  [2026-09-17] applied — sent the one-page version
              [2026-09-24] interviewing — recruiter screen, 30 min
              [2026-10-02] rejected — call, no reason given
```

These were one field until 0.4.0, and the collision was not theoretical: recording "applied
on the 17th" overwrote the analysis, so the highest-scoring jobs in a store were exactly the
ones whose reasoning had been destroyed. Splitting them makes that structurally impossible
instead of a rule you have to remember. To revise the analysis itself, call
`save_job_analysis` with the job's `id` — omitted fields keep their previous values.

### Deleting a job

`delete_job(id=...)` is for a record that should never have existed — a mistyped entry, a
duplicate, leftover test data. It is **not** the same as the `withdrawn` status, which says
you pulled out of a live process: that's a real event worth keeping, and treating the two as
interchangeable poisons every later query.

The job and its captured posting are deleted. **Tailored resume versions are kept**, with
their `job_id` set to `NULL` — a resume you actually sent outlives the posting it was aimed
at, so the append-only tree stays intact and only the pointer dies. There's no undo, so the
result is a receipt: it names the job and every resume version that was unlinked.

## Storage and migration

All data lives in one local SQLite database at `~/.config/runway-mcp/runway.db` (or the
**Database file** you chose in [Settings](#settings)). The dashboard is written next to it, as
`dashboard.html`. If you're
upgrading from a pre-0.3.0 install with `jobs.json`/`resumes.json`, the **first** tool call
after upgrading migrates both files into the database automatically — a `.bak` copy of each
original is written first, and the JSON files themselves are left untouched. Nothing to run,
nothing to configure.

**Schema upgrades are automatic, additive, and run once.** When a release adds something to
the database schema, the first tool call after upgrading applies it to your existing file
inside a single transaction and stamps the new schema version, so it never runs twice.
Upgrades only ever *add*: nothing is dropped or reordered, and values you saved are never
changed. When an upgrade adds a column, it may fill that column for existing rows (0.4.1 marks
each resume version general or tailored this way). Going the other way is refused rather than attempted: a database written by a
**newer** runway-mcp than the one you're running raises an error telling you to upgrade the
package, because the file is fine and silently rewriting it to an older shape is not.

If you have an even older, pre-0.2.0 `~/.config/runway-mcp/profile.json` (a structured profile
from before resume versioning existed), it is **not** migrated automatically — the tool that
used to read it back out, and the whole structured-profile system it belonged to, are gone in
this release with no replacement. Read the file yourself (or ask Claude to), and save its
content as your general resume:

```
You: "Here's my old profile.json content — save it as my general resume text."
Claude: save_resume_version(content=<rewritten as resume text>, label="General", parent_id=None)
```

The server never reads, writes, or deletes `profile.json` — delete it yourself once you've
migrated by hand.

## How it works

```mermaid
flowchart LR
    you(["You"]) <-->|"chat"| claude["Claude<br/>reads postings, scores, tailors, drafts"]
    claude -->|"opens a job link<br/>with its own web tool"| web["Job posting<br/>(a web page)"]
    claude <-->|"runway commands and tools"| server["Runway server<br/>stores and shapes, never goes online"]
    server <--> db[("runway.db<br/>on your computer")]
    server -.->|"show_dashboard"| page["Dashboard<br/>in the chat or as a page"]
```

Claude Code (or Claude Desktop) launches this server on your computer and calls its tools
when relevant. You don't invoke the tools directly: Claude decides when to call them based on
the conversation, and the four `/runway:` commands give it the workflow for each moment of a
job hunt.

The tools **persist and shape data**; Claude does the reasoning. The server never calls
back to the model (no MCP sampling), so it works on any MCP host — including Claude Code,
which does not support sampling. Claude drafts and tailors your resume text itself, scores
the job-vs-resume match using the rubric `analyze_job` returns, and decides what to save;
the server only persists what Claude gives it.

## Status

| Tool | Status |
|------|--------|
| `runway_status` | Working — whether setup is done, what Runway holds, and its settings |
| `analyze_job` | Working — loads your general resume, a scoring guide, and a live work-authorization check |
| `save_job_analysis` | Working — persists an analyzed job (upserts by id, then by url) |
| `get_job` | Working — retrieves one job by id/url/custom_title, with linked resume version summaries |
| `list_jobs` | Working — lists stored jobs, filterable by company, status, score, date |
| `set_application_status` | Working — sets a stored job's application status and appends to its timeline |
| `delete_job` | Working — permanently deletes a job by id/url, keeping tailored resume versions |
| `save_resume_version` | Working — saves a resume version (raw text, append-only) |
| `get_resume_version` | Working — retrieves a resume version by id or `"latest"` |
| `list_resume_versions` | Working — lists saved resume versions, newest first |
| `set_work_authorization` | Working — declares the countries you may legally work in, or adds or removes one |
| `get_work_authorization` | Working — reads back the countries you declared |
| `job_stats` | Working — counts, weekly applications, interview rate, time to reply, what's overdue |
| `show_dashboard` | Working — shows those numbers as a page: in the chat in Claude Desktop, and as an offline HTML file |
| `set_general_resume` | Working — pins which general resume jobs are scored against |

## Tools

### `runway_status() -> RunwayStatus`

Read-only. One small call that answers "is Runway set up, what does it hold, and how is it
configured?": the installed version, the database file in use, `setup.ready` and
`setup.next_step` (`"save_resume"`, then `"declare_countries"`, then `null`, the same order
`analyze_job` checks), the general resume's label and date, the declared countries, job
counts by status, and the settings. It never returns resume or posting text, so it stays
small however many jobs you have. `warnings` lists anything worth knowing that isn't an error,
such as an invalid setting that fell back to its default.

### `analyze_job(title: str, company: str, country: str | list[str], url: str | None = None, custom_title: str | None = None) -> AnalyzeJobResult`

Read-only — writes nothing. Loads your **general resume** and a scoring guide so Claude can
score the match against the job posting text in this conversation (pasted, or opened by Claude
from a link; the server itself never fetches anything). Also runs a live work-authorization comparison for `country` against your current
declaration.

Preconditions, checked in order:
- `error="no_resume"` — no usable general resume exists yet. Run `save_resume_version` first.
- `error="no_work_authorization"` — you haven't called `set_work_authorization` yet.
- `error="corrupt"` — the store exists but couldn't be read. Distinct from the two above:
  telling you to run the tool that writes to the same broken file wouldn't help.
- `error="ambiguous_custom_title"` — more than one saved job shares the `custom_title` you
  passed; re-analyze with `url` instead, or use `get_job` with a specific `id` first.

On success, returns:

```json
{
  "extracted": { "title": "...", "company": "...", "country": "...", "url": null, "custom_title": "Acme referral role" },
  "resume": { "id": "...", "label": "...", "content": "...", "parent_id": null, "job_id": null, "created_at": "..." },
  "scoring_guide": { "instructions": "...", "recommendation_rules": ["SKIP if the match score is below 40.", "..."] },
  "work_authorization": { "status": "warned", "warning": "This job's country ('Germany') is not among your declared work-authorized countries (United States)." },
  "notice": null
}
```

**Recommendation rules** (Claude applies these from `scoring_guide`):
- `SKIP` if the match score is below 40.
- `APPLY` if the match score is 70 or higher.
- `CONSIDER` in every other case.

The general resume is selected so it was never written for the job being analyzed: the most
recently saved version with no `job_id`, or — if every version is tailored to some job — the
most recent root version, excluding any tailored to the job you're analyzing now.

### `save_job_analysis(title: str, company: str, country: str, id: str | None = None, url: str | None = None, custom_title: str | None = None, jd_text: str | None = None, score: int | None = None, recommendation: str | None = None, notes: str | None = None) -> SaveJobResult`

Persists an analyzed job record. At least one of `url` or `custom_title` is required — that's
how you (or Claude) find the record again later. Resolution order: `id` given → updates that
exact record (`error="not_found"` if unknown); no `id` but `url` matches an existing record →
upsert by URL, unchanged semantics from prior releases (an omitted optional argument leaves
the existing value in place, so a bare re-save never wipes your score/notes); otherwise → a
new record. **Never matches by title** — editing a title for clarity never silently creates or
merges a duplicate.

**One record per posting, whatever the link.** URLs are matched by a normalized key: tracking
parameters (`utm_*`, `gh_src`, `lever-source`, `trk`, ...), `http`/`https`, `www.`, a trailing
slash or `#fragment`, and LinkedIn's several URL forms for one job id don't make a second
record. Saving a link that points at an already-saved posting updates that job and keeps the
link you saved first. Moving a `url` onto a job when another job already has that posting
returns `error="duplicate_url"`; neither record changes.

**Values are checked.** `score` must be a whole number from 0 to 100, and `recommendation`
one of `APPLY`, `CONSIDER` or `SKIP` (any case); anything else is `error="invalid_input"`.

**Possible duplicates are flagged, never merged.** A new job whose company and title match a
saved one, ignoring case, punctuation and suffixes like "Inc." or "GmbH", comes back with
`possible_duplicate_id` and a message, so Claude asks whether it's the same job. Saving without a `url` returns a `message` reminding you the `custom_title` is now the
only handle to this record — worth surfacing to the user, since they'll need to recall it.

### `get_job(id: str | None = None, url: str | None = None, custom_title: str | None = None, include_description: bool = False) -> GetJobResult`

Retrieves one job by exactly one of `id`, `url`, or `custom_title`, with its dated `timeline`
(oldest first). `has_description` is always
present so you can tell a description exists without paying to load it; pass
`include_description=True` to get the full pasted text back in `description`. Also returns the
linked resume version **summaries** (no content) — this is the headline query: "did I apply to
X?" → "yes, and here's the resume." Fetch the actual text with `get_resume_version`.

Because `custom_title` isn't unique, matching more than one job returns `error="ambiguous"`
naming every matching id, rather than silently picking one. Unknown id/url/custom_title →
`error="not_found"`.

### `list_jobs(since=None, status=None, min_score=None, company=None, limit=50, sort_by="analyzed_at", title=None, query=None, applied_since=None, applied_before=None, active_since=None, stale_for_days=None, offset=0, fields="compact") -> ListJobsResult`

Lists stored jobs, filtered → sorted → paged. Built to stay small however many jobs you
save: 50 compact rows a page (id, url or custom_title, title, company, status, score,
recommendation, `applied_at`, `last_activity_at`, `days_since_activity`), with `total` and
`has_more` so Claude knows when to ask for the next page with `offset`. `fields="full"` adds
the analysis notes, the timeline text, country and the save time; `get_job` has everything for
one job. A default page of 50 stays under about 5k tokens (a test checks it at 300 jobs).

Filters, all combinable:

| Filter | Matches |
|---|---|
| `company`, `title` | case-insensitive substring; "did I apply to Acme?" |
| `query` | one search across title, company, `custom_title` and the analysis notes |
| `status` | one status or a list, so "what's in progress" is one call |
| `min_score` | score at least this |
| `since` | saved on or after this date |
| `applied_since`, `applied_before` | applied in a date range (by `applied_at`) |
| `active_since` | any status event on or after this date |
| `stale_for_days` | still `applied` or `interviewing`, and no event for N days |

`sort_by` is `"analyzed_at"` (default, newest saved first), `"score"` (best first, unscored
last) or `"last_activity_at"` (most recent event first). Job records never include the full
pasted description (`jd_text`); only `get_job(include_description=True)` returns it.

### `set_application_status(status: str, id: str | None = None, url: str | None = None, notes: str | None = None, occurred_at: str | None = None) -> SetStatusResult`

Sets a stored job's application status to one of the 7 values: `not_applied`, `applied`,
`interviewing`, `offer`, `rejected`, `withdrawn`, `ghosted`. **Transitions are deliberately
unvalidated** — any status can move to any other (e.g. `rejected` → `interviewing` succeeds),
because reopened hiring processes are real and the server doesn't get to say otherwise. Prefer
`id` over `url` — it always resolves, even for jobs saved without a URL. Returns
`error="not_found"` for an unknown id/url, `error="invalid_status"` for an unrecognized value
(record left unchanged).

`occurred_at` (`YYYY-MM-DD`, default today) is when it happened. The job's `status` becomes
its latest event by date, so the result's `status` can differ from the `recorded_status` you
sent; the message says so. A date more than a day ahead is refused (`error="invalid_date"`).
The result includes the job's whole `timeline`.

`notes` **appends** one dated line to the job's `status_notes` timeline — `[YYYY-MM-DD] applied
— sent the one-page version` — and **never touches `notes`**, which holds the analysis. Omit it
and the timeline is left alone; only the status changes. These were a single field until the
two purposes collided in practice: recording "applied on the 17th" wiped the reasoning behind
the score, so the highest-scoring jobs in the store were exactly the ones whose analysis was
gone. To edit the analysis, call `save_job_analysis` with an `id` — omitted fields keep their
previous values.

### `delete_job(id: str | None = None, url: str | None = None) -> DeleteJobResult`

Permanently deletes a stored job. For a record that should never have existed — a mistyped
entry, a posting that turned out to be a duplicate, leftover test data. This is **not** the
same as the `withdrawn` status, which says "I pulled out of this process": that's a real event
worth keeping, and conflating the two poisons every later query.

Lookup is by `id` or `url` **only** — deliberately not `custom_title`, which `get_job` does
accept. `custom_title` isn't unique, and deleting by an ambiguous key is precisely how the
wrong record gets destroyed.

What happens to everything pointing at the job:

- The captured job description is **deleted** — it belongs to the job and means nothing without it.
- Tailored resume versions are **kept**, with `job_id` set to `NULL`. A resume you actually sent
  outlives the posting it was aimed at, so the append-only tree stays intact; only the pointer
  dies. This is why the append-only UPDATE trigger guards every column *except* `job_id`.

There is **no confirmation flag and no undo**. The result is a receipt — it names the job and
every resume version that was unlinked, so you can see exactly what disappeared. Returns
`error="invalid_input"` when neither key is given, `error="not_found"` for an unknown id/url.

### `save_resume_version(content: str, label: str, parent_id: str | None = None, job_id: str | None = None) -> SaveResumeVersionResult`

Saves a new resume version as raw text. **Append-only** — no version is ever mutated or
deleted (enforced by the database, not just application discipline), so your history is always
intact. The store enforces a single-root tree:
- The **first** version you ever save must have `parent_id=None` — this establishes your
  general resume.
- Every version after that **must** set `parent_id` to an existing version's id. Passing
  `parent_id=None` again (or an unknown id) is rejected.
- `job_id` is optional — set it when a version is tailored for a specific job. It must
  reference a job that already exists: **call `save_job_analysis` first** and pass the `id` it
  returns. An unknown `job_id` returns `error="job_not_found"`, not a raw database error.

Returns `error="invalid_parent"` (empty store expects `parent_id=None`, non-empty store
requires it) or `error="parent_not_found"` (unknown `parent_id`) on failure — no version is
written in either case.

### `get_resume_version(id: str) -> GetResumeVersionResult`

Retrieves one resume version by its exact `id`, or the most recently *created* version via
`id="latest"` (not necessarily the general one — if the newest version is tailored to some
job, `"latest"` returns that). Returns `error="not_found"` if no such version exists.

### `list_resume_versions(job_id: str | None = None, limit: int | None = None) -> ListResumeVersionsResult`

Lists saved resume versions **newest first**, as summaries — no `content` field, so listing 20
versions doesn't dump 20 full resumes into context. Call `get_resume_version` once you know
which id you want. Filter to versions tailored for one job with `job_id` (the id
`save_job_analysis` returned for that job).

### `set_general_resume(id: str | None) -> SetGeneralResumeResult`

Chooses which saved general resume `analyze_job` scores jobs against. Without a pin, the
newest general version is used; saving a new general version clears the pin, so "I updated
my CV" always takes effect. Only general versions can be pinned (`error="not_general"`
otherwise): to score against a tailored version, save its text as a new general version.
`id=None` clears the pin.

If you used `delete_job` on 0.4.0, a resume tailored for the deleted job may have become your
general resume. Check which one `analyze_job` names, and pin the right one if it's wrong.

### `set_work_authorization(countries: list[str], mode: str = "replace") -> SetWorkAuthorizationResult`

Declares the countries you may legally work in. `mode="replace"` (default) sets the **full**
list; `"add"` adds countries and `"remove"` takes them out, so a change never means restating
the rest. The result is always the whole list after the change, plus `added`, `removed` and
`not_declared` (a country you asked to remove that wasn't there). Pass an empty list to explicitly declare you're authorized
nowhere (distinct from never having called this tool at all — `analyze_job` treats the two
differently). Country names are free text; the server canonicalizes common spellings (`"USA"`,
`"United States"`, `"U.S."` all match) but never rejects an unrecognized one — it echoes back
both the raw text you gave and the canonical form it stored, so a misread is visible
immediately rather than causing a silent false warning later.

### `get_work_authorization() -> GetWorkAuthorizationResult`

Read-only. The countries you've declared, as you wrote them and as matched, with the date of
the last change. `declared=false` means you never declared any (so `analyze_job` would
refuse); `declared=true` with an empty list means "authorized nowhere".

### `job_stats() -> JobStats`

Read-only. How the search is going, from the dates things happened: jobs by status,
applications per week for the last 8 weeks, the interview rate (applied jobs that reached
`interviewing` or `offer`), the median days from applying to a first reply (an interview, an
offer or a rejection), and the applications past your follow-up window, marked `follow_up` or
`possibly_ghosted` (more than three times the window). `small_sample` is true under 5
applications, when rates say little.

### `show_dashboard(path: str | None = None) -> ShowDashboardResult`

Shows the same numbers as `job_stats` on one page. **In Claude Desktop** the page appears inside
the conversation (it's an [MCP App](https://modelcontextprotocol.io/extensions/apps)). **Everywhere**,
including Claude Code in a terminal, it's also written to an HTML file and the path is returned;
by default `dashboard.html` next to your database. The page is fixed (headline numbers,
applications per week, where every job stands, what needs attention), follows your system's
light or dark mode, has "Show as table" under each chart, and loads nothing from anywhere: the
in-chat version carries the official MCP Apps client inside it. It changes no data.

## Tool vs. reasoning boundary

These tools only **persist and shape data**. Claude handles all reasoning:
- Scoring the match between the resume and the pasted posting
- Interpreting the work-authorization warning in context
- Whether the role is a good fit overall

This is intentional — tools that encode judgment make Claude less useful, not more.

## Tests

```bash
pytest -m contract      # fast contract tests
pytest -m integration   # server tool registration
pytest                  # full suite
```

The dashboard is also rendered in a real browser by a few tests that skip unless you install
one; [CONTRIBUTING.md](CONTRIBUTING.md) has the command.

How Claude *uses* Runway is measured separately by the plugin eval suite
(`claude plugin eval plugins/runway`, see [its README](plugins/runway/evals/README.md)). It
runs real Claude sessions, so it costs money and isn't part of CI.

## Contributing

```bash
pip install -e ".[dev]"
pre-commit install       # runs ruff lint + format before every commit
```

PRs welcome. [CONTRIBUTING.md](CONTRIBUTING.md) covers the two things that will otherwise
fail your build — the deliberately split `runway` / `runway-mcp` naming, and the six places
a version number lives — plus what Runway deliberately does not do, so you don't implement
something that gets turned down on scope.

## Releasing

Publishing is driven by a tag. Bump the version in **all six** places listed in
[RELEASING.md](RELEASING.md) — `pyproject.toml`, `manifest.json` (both its `version` and
its `--from` pin), the plugin's `plugin.json`, the plugin's `.mcp.json` pin, and the
manual-install snippet above. Pins are `runway-mcp==X.Y.Z`, resolved from PyPI.
`test_every_version_site_agrees_with_pyproject` fails the build if any of them drift.
Then push the tag **from the release branch, and merge only once the `publish` job is
green**:

```bash
git tag vX.Y.Z
git push origin vX.Y.Z
```

Or on GitHub: *Releases → Draft a new release*, type the tag `vX.Y.Z`, set the target to the
release branch, and publish; that creates the same tag and runs the same workflow.

`.github/workflows/release.yml` takes it from there: it checks that the tag names the same
version as `pyproject.toml` — the remaining five sites are checked against `pyproject.toml`
by `test_every_version_site_agrees_with_pyproject` in the same run, so the two together pin
all six — then runs lint and the full test suite on Python 3.11/3.12/3.13, builds the sdist
and wheel, runs `twine check`, and only then uploads. After a successful upload, the
`desktop-extension` job builds `runway-X.Y.Z.mcpb` (`scripts/build_mcpb.sh`) and attaches it
to the GitHub release, creating the release if the tag was pushed from the command line.
Merge to `master` once that upload is done — the marketplace serves `master`, so a pin that
lands there before PyPI has the version breaks every install until the upload catches up.

Everything that can fail runs *before* the upload on purpose — PyPI never lets a
version number be reused, even after a delete, so a bad publish cannot be undone,
only superseded.

**How the upload authenticates.** The workflow uses [PyPI Trusted
Publishing](https://docs.pypi.org/trusted-publishers/) rather than an API token, so there
is no long-lived secret in the repo to leak or rotate: GitHub signs a short-lived token per
run and PyPI verifies the signature. The `publish` job is additionally gated on the
repository variable `PYPI_PUBLISH_ENABLED` — unset, a tag runs the full verify job and then
*skips* the upload silently rather than failing it.

Both are configured and working; 0.6.0 uploaded cleanly (Dec 28, 2026). This is the state
they are in, which matters because none of it lives in the repo — nothing here can detect
that it drifted:

| Where | Field | Value |
|---|---|---|
| GitHub → Settings → Variables | `PYPI_PUBLISH_ENABLED` | `true` |
| [PyPI publisher](https://pypi.org/manage/project/runway-mcp/settings/publishing/) | Owner | `satovarb16` |
| | Repository name | `runway` |
| | Workflow name | `release.yml` |
| | Environment name | `pypi` |

All four publisher fields must match or PyPI rejects the token — the environment name in
particular, since it is what scopes the trust to the gated job rather than to any workflow
in the repo. **Renaming the GitHub repository breaks the publisher**, because the trust is
bound to the repository name; the next tag dies at the upload with `invalid-publisher`.
That failure happens at the OIDC token exchange, before anything is published, so it does
not burn the version number: delete the tag, fix the publisher, re-cut.

The `pypi` environment itself is created automatically by the first run. Add required
reviewers to it under *Settings → Environments* to gate the upload behind a manual
approval — worth doing, given that a published version can never be reused.

## License

[MIT](LICENSE) © satovarb

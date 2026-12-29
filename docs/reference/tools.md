# Tool reference

Everything the Runway MCP server exposes, for people building on it or debugging it. To *use*
Runway you don't need any of this: Claude calls these tools for you (see the
[README](../../README.md)). The model behind them, such as how resume versions, dated events
and country matching work, is in [How it works](../how-it-works.md).

## Status of each tool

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
| `record_sent_document` | Working — keeps a copy of the exact file you sent for a job |
| `get_sent_document` | Working — reads a sent file's text (Word, Markdown, plain text) |
| `export_file` | Working — writes a stored file back out |
| `export_data` | Working — a full JSON backup, a CSV of your jobs, or a Markdown report |
| `import_data` | Working — restores a JSON backup into an empty database |
| `skill_gaps` | Working — the skills your saved jobs most often found missing, overall, by outcome or by month |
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

### `save_job_analysis(title: str, company: str, country: str, id: str | None = None, url: str | None = None, custom_title: str | None = None, jd_text: str | None = None, score: int | None = None, recommendation: str | None = None, notes: str | None = None, matched_skills: list[str] | None = None, missing_skills: list[str] | None = None, required_missing: list[str] | None = None, scored_by: str | None = None) -> SaveJobResult`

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

**The analysis as data (0.7.0).** `matched_skills` and `missing_skills` are the analysis's
lists; `required_missing` names the missing ones the posting requires (added to the missing
list if absent). Each list given replaces that list for the job; an omitted one is kept.
Skills are stored as written and counted by a normalized key, so "K8s" and "Kubernetes" are
one skill. `scored_by` is the model that produced the score; whenever a score or
recommendation is given, it's stored with the server's rubric version and added to the job's
score history, so re-scoring never overwrites the earlier score.

### `get_job(id: str | None = None, url: str | None = None, custom_title: str | None = None, include_description: bool = False) -> GetJobResult`

Retrieves one job by exactly one of `id`, `url`, or `custom_title`, with its dated `timeline`
(oldest first), its `skills` (`matched`, and `missing` with `required`), and its
`score_history` (every score, with `scored_by` and `rubric_version`; `null` means unknown,
from before 0.7.0), and `sent_documents` (the files recorded as sent, without their bytes). `has_description` is always
present so you can tell a description exists without paying to load it; pass
`include_description=True` to get the full pasted text back in `description`. Also returns the
linked resume version **summaries** (no content) — this is the headline query: "did I apply to
X?" → "yes, and here's the resume." Fetch the actual text with `get_resume_version`.

Because `custom_title` isn't unique, matching more than one job returns `error="ambiguous"`
naming every matching id, rather than silently picking one. Unknown id/url/custom_title →
`error="not_found"`.

### `list_jobs(since=None, status=None, min_score=None, company=None, limit=50, sort_by="analyzed_at", title=None, query=None, applied_since=None, applied_before=None, active_since=None, stale_for_days=None, offset=0, fields="compact", has_applied=None) -> ListJobsResult`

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
| `has_applied` | `true`: applied at some point, whatever the status now; `false`: never applied |
| `min_score` | score at least this |
| `since` | saved on or after this date |
| `applied_since`, `applied_before` | applied in a date range (by `applied_at`) |
| `active_since` | any status event on or after this date |
| `stale_for_days` | still `applied` or `interviewing`, and no event for N days |

`sort_by` is `"analyzed_at"` (default, newest saved first), `"score"` (best first, unscored
last) or `"last_activity_at"` (most recent event first). `mixed_rubrics: true` means the
scored jobs on the page come from different rubric versions (or from before 0.7.0), so their
scores aren't one measurement. Job records never include the full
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

### `save_resume_version(content: str, label: str, parent_id: str | None = None, job_id: str | None = None, source_path: str | None = None) -> SaveResumeVersionResult`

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

**The original file (0.8.0).** `source_path` is the absolute path of the PDF, Word or text file
the content was read from. A copy (name, size, sha256, bytes) is stored with the version and,
like the version, never changes or goes away. `content` is still the text that's stored and
scored: Claude reads the file and passes its text. `get_resume_version` names the original in
`source_file`, and `export_file` writes it back out.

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

### `record_sent_document(job_id: str, path: str, resume_version_id: str | None = None, sent_on: str | None = None) -> RecordSentDocumentResult`

Keeps a copy of the file you actually sent for a job: the local file at `path` (absolute, up to
10 MB) is stored with its name, size, sha256 and bytes, plus its text for `.md`, `.txt` and
`.docx` (read with the standard library; a PDF keeps its bytes and checksum, and Claude reads
its text when needed). `resume_version_id` links the version it was made from; `sent_on`
(`YYYY-MM-DD`, default today) is when it went out. Recording the same file for the same job
again returns the first record (`already_recorded`). `get_job` lists a job's sent files; they're
deleted with the job, and `delete_job`'s receipt names them.

### `get_sent_document(id: str) -> GetSentDocumentResult`

Read-only. A sent file's details and the text stored when it was recorded: there for `.md`,
`.txt` and `.docx`, `null` for a PDF. Claude Code's file reader can't open Word files, so this
is how Claude reads one; for a PDF, `export_file` writes it out and Claude reads that.

### `export_file(path: str, sent_document_id: str | None = None, resume_version_id: str | None = None) -> ExportFileResult`

Writes a stored original back out to a new file at `path`: a sent file (`sent_document_id`) or
the CV file a resume version was saved from (`resume_version_id`). The path must be absolute
and must not exist; nothing is ever overwritten. This is how "show me the file I sent Lumen"
works: Claude exports it, then reads it.

### `export_data(format: str, path: str) -> ExportResult`

Writes everything to a new file at `path` (absolute; never overwrites). `format`:

| Format | What you get |
|---|---|
| `json` | The full backup: every table, row for row, with stored files as base64. `import_data` restores it exactly. |
| `csv` | One row per job: company, title, status, score, dates, missing skills, what was sent. Opens in any spreadsheet. |
| `markdown` | A readable report: countries, each job with its timeline and gaps, every resume version. |

### `import_data(path: str) -> ImportResult`

Restores a `json` export into an **empty** database, for a new computer or a fresh start.
Refuses a database that already has jobs, resume versions or countries (merging two histories
isn't something to guess at), and an export from a newer Runway. Everything is restored in one
transaction: all of it, or nothing.

### `skill_gaps(since=None, status=None, title=None, has_applied=None, group_by="none", limit=10) -> SkillGapsResult`

Read-only. The skills most often missing from your resume across saved jobs: for each, how
many jobs missed it (`missing_in`), how many of those required it (`required_in`), and the
share of the group. Filters work as in `list_jobs`. `group_by` is `"none"`, `"outcome"`
(`rejected`; `reached_interview`, ever interviewing or an offer; `no_answer_yet`, applied and
neither) or `"month"` (month the job was saved). Each group carries its job count and
`small_sample: true` under 5 jobs. `jobs_with_skills` vs. `jobs_considered` shows how many
jobs have skill data (those saved before 0.7.0 don't). The server returns counts only; it
never says a skill caused an outcome.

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


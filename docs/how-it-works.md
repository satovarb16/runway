# How Runway works

The technical side of the [README](../README.md): what the server stores, how it decides
things, and why. Every tool's parameters and results are in the
[tool reference](reference/tools.md).

## The split: Claude reasons, the server remembers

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


## Resume versions and the general resume

`analyze_job` needs a stored resume; without one it returns `no_resume`, and
`runway_status` reports `setup.next_step: "save_resume"`. `/runway:start` handles this: Claude
reads the user's CV file (PDF, Word or text), confirms a short summary, and saves the text with
`save_resume_version` (see the [tool reference](reference/tools.md)).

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


## Work authorization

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


## Evaluating a job, call by call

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


## Statuses and dated events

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


## Skills and comparable scores (0.7.0)

Every evaluation already produced a list of skills the resume shows and skills it doesn't.
Since 0.7.0 those lists are stored per job (`job_skills`), with which missing skills the
posting required. Names are kept as written and counted by a normalized key: lowercased,
spaces and hyphens collapsed, and a small alias table (`K8s` → `kubernetes`, `golang` →
`go`, `postgres` → `postgresql`). That turns 40 one-off analyses into a history
`skill_gaps` can count: "Terraform was missing in 14 of the 40 jobs you looked at, required
in 9."

"Missing" means missing **from the resume**, not from the person. When the same skill keeps
coming up, the evaluate skill asks whether it's a gap to learn or a line to add to the
resume, and adds nothing the user doesn't confirm having.

Scores only compare if they're the same measurement. Every score is stored with the model
that produced it (`scored_by`, which Claude passes) and the scoring guide's version
(`rubric_version`, which the server sets from `tools/skills.py`). `score_history` keeps
every score a job has had, so re-scoring with a newer model adds a row instead of erasing
the old one, and `list_jobs` flags `mixed_rubrics` when a page mixes versions. Scores saved
before 0.7.0 get one history row with the model and rubric left empty: unknown, not guessed.

## Files, exports and backups (0.8.0)

Two kinds of file are copied into the database, both read from a local path the user names
(absolute, at most 10 MB) and stored with their name, size, sha256 and bytes:

- **The original CV** behind a resume version (`resume_files`), via
  `save_resume_version(source_path=...)`. It's bound to its version and append-only, the same
  promise the version makes: database triggers refuse any update or delete. The version's
  `content` stays the text that's scored, which Claude extracts; the server needs no PDF or
  Word library to keep the original.
- **The files actually sent** for a job (`sent_documents`), via `record_sent_document`. Their
  text is kept too where the standard library can read it: `.md` and `.txt` as UTF-8, `.docx`
  by reading `word/document.xml` from the zip. A PDF keeps its bytes and checksum. They belong
  to the job and are deleted with it, and the delete receipt names them.

`export_file` writes either kind back out. Every file Runway writes (`export_file`,
`export_data`, the dashboard aside) goes to a new path opened with `O_EXCL`: an existing
file is never overwritten.

`export_data(format="json")` is a raw dump: every table in foreign-key order, row for row,
with file bytes as base64, plus the schema version and the Runway version that wrote it.
That makes the round trip exact by construction (a test compares every table before and
after), and an older export still restores after the schema grows, since only the columns
both sides know are written. `import_data` restores into an empty database only, in one
transaction, and refuses an export from a newer schema rather than guessing.

## Storage, migration and upgrades

All data lives in one local SQLite database at `~/.config/runway-mcp/runway.db` (or the
**Database file** you chose in [Settings](../README.md#settings)). The dashboard is written next to it, as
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


## Why the server never fetches job postings

<!-- historical:start -->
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
never a stored, staleness-prone verdict. See [Work authorization](#work-authorization)
above.
<!-- historical:end -->

# Plan: make Runway worth installing again

*December 2026. Follows [REVIEW-2026-12.md](REVIEW-2026-12.md).*

## The idea behind the plan

Claude now judges job fit well on its own. A job-hunt plugin is worth installing only for what Claude **can't** do alone:

1. **Remember accurately across months.** Exact resume versions, dates, statuses.
2. **Answer questions over that memory.** Filters, counts, "what's gone quiet", "what do I keep missing".
3. **Make Claude act the same way every session.** A known workflow, not one re-derived from tool docstrings.
4. **Prove all of that keeps working** as Claude models change.

So every item below either adds a question Runway can answer, or makes an existing answer trustworthy. Anything that does neither is out of scope.

## The questions Runway should answer

This is the product's contract. Each phase moves rows from ❌ to ✅, and each row becomes an eval case (see [Evals](#evals-cross-cutting-start-in-phase-0)).

| # | The user asks | Today | Phase |
|---|---|---|---|
| Q1 | "Did I apply to Datadog? With which resume?" | ✅ | (protect it) |
| Q2 | "How do I get started? What can you do?" | ✅ 0.5.0 (`/runway:start`) | 1 |
| Q3 | "I applied **yesterday**." (recorded with the right date) | ✅ 0.6.0 (`occurred_at`) | 2 |
| Q4 | "What should I follow up on?" / "What's gone quiet for 2+ weeks?" | ✅ 0.6.0 (`stale_for_days`, `days_since_activity`) | 2 |
| Q5 | "What did I apply to this month?" | ✅ 0.6.0 (`applied_since`) | 2 |
| Q6 | "Add Canada to where I can work." / "Where am I authorized?" | ✅ 0.6.0 (`mode="add"`, `get_work_authorization`) | 2 |
| Q7 | "What am I waiting on?" with 200+ jobs | ✅ 0.6.0 (~4.4k tokens a page, tested at 300) | 3 |
| Q8 | "Which **staff** roles did I apply to?" | ✅ 0.6.0 (`title`, `query`) | 3 |
| Q9 | "How's my search going?" (numbers, plus a simple dashboard) | ✅ 0.6.0 (`job_stats`, `show_dashboard`) | 3 |
| Q10 | "Did I already save this job?" (LinkedIn vs. careers page) | ✅ 0.6.0 (URL keys, duplicate hint) | 3 |
| Q11 | "Which skill keeps costing me jobs? What should I learn?" | ✅ 0.7.0 (`skill_gaps`, real-server evals q11a–c) | 4 |
| Q12 | "Show me the file I actually sent Lumen." | ✅ 0.8.0 (`record_sent_document`, `export_file`) | 5 |
| Q13 | "Give me all of it as a spreadsheet." / "I'm switching laptops." | ✅ 0.8.0 (`export_data`, `import_data`) | 5 |

Q11 has the most potential: Claude can't work it out from a single conversation, and it is the most useful thing a search history can tell you.

---

## Phase 0: fix the bug and build the measuring stick (0.4.1)

Nothing else ships until scores are trustworthy and behavior can be measured.

### 0.1 Fix the delete bug that changes the general resume

**Cause:** "General" is defined as `job_id IS NULL`, which is the same value `delete_job` writes when it unlinks a tailored resume (`tools/resumes.py:_general_resume`).

**Fix: an explicit `kind` column.** Add schema upgrade 6 in `tools/_db.py`:

1. Add `resume_versions.kind TEXT NOT NULL DEFAULT 'general'`.
2. Backfill `kind = 'tailored'` where `job_id IS NOT NULL OR legacy_job_url IS NOT NULL`.
3. Recreate `resume_versions_no_update` with `kind` added to its guarded columns, the same move upgrade 5 made, so a version's kind can never change.

Then:

- `save_resume_version` derives `kind` from `job_id`. It is never a caller argument, so it can't drift.
- `_general_resume` selects `WHERE kind = 'general'`. `delete_job` keeps nulling `job_id`, which no longer affects selection.

**Damage already done can't be undone automatically.** A 0.4.0 database where the bug already fired holds an orphaned tailored row that looks exactly like a CV update. Two things handle it:

- A `general_resume_id` pin, stored in a new one-row `settings` table, set with `set_general_resume(id)`. It overrides "newest general" and lets a user repair an affected database: "use my December CV as the general one."
- `analyze_job` already returns which resume it used. The onboarding skill (phase 1) shows the label every time, so a wrong pick is visible.

**Tests:**
- The reproduction from the review becomes a lifecycle test: save general, tailor, delete the job, then assert the general resume is unchanged.
- A migration test that a 0.4.0-shaped database backfills `kind` correctly.

### 0.2 Let each run use its own database

Add a `RUNWAY_DB_PATH` environment variable, read at call time in `connect()`, with the current path as the default. The test suite already monkeypatches `_DB_PATH`, so this is the same idea exposed to processes.

Evals need it, because every run needs its own seeded database. Users need it too, so they can point at a synced folder (see 5.3).

### 0.3 The eval suite, first version

Create `plugins/runway/evals/` and port this review's four real sessions as cases, unchanged:
- S1: help and discovery;
- S2: first evaluation;
- S3: applied yesterday, plus add Canada;
- S4: follow-ups and countries on file.

S3 and S4 **are expected to fail now.** That's the point: they become the acceptance tests for phase 2. Mechanics are under [Evals](#evals-cross-cutting-start-in-phase-0).

### 0.4 Stop the most common install failure

Add to the README's plugin section: "Requires `uv`". Explain `/mcp` for "server failed to start". This doc change goes out with the patch release.

**Done when:**
- The delete reproduction passes.
- `claude plugin eval` runs all four cases against the real server, with S1, S2 and Q1 passing.
- The 0.4.1 release follows the six-site checklist.

---

## Phase 1: a plugin, not only a server (0.5.0)

**Detailed design for review: [DESIGN-0.5.0-skills.md](DESIGN-0.5.0-skills.md)** (the four skills, `runway_status`, settings, and testing for opening links).

Phase 2 changes the tools these skills call. So write skills against the 0.4.x tools now, and update their wording in phase 2. Don't hold this phase back: this is where the "no help, setup through errors" problem goes away.

### 1.1 Skills

Add these under `plugins/runway/skills/<name>/SKILL.md`. Plugin skills are namespaced, so users type `/runway:start`, `/runway:evaluate`, `/runway:log` and `/runway:review`. The table below is the summary; the design doc has the steps, rules and evals.

| Skill | When it runs | What it does |
|---|---|---|
| `start` | "help", "get started", "what can you do", first use | Calls `runway_status`. If setup is incomplete, walks through saving the resume and declaring countries. Otherwise lists what to ask and gives a summary of current jobs by status. |
| `evaluate-job` | User pastes or links a posting | Read the posting (paste **or** Claude's own WebFetch; see 1.4), then `analyze_job`, then score (Claude's judgment), then `save_job_analysis` with structured skills from phase 4, then tailor on request, then save the version, then write the tailored resume to a file. Always names the general resume it scored against. |
| `log` | "I applied", "I got an interview", "rejected" | Resolves the job, asks for or infers the **date it happened**, and records it as an event. |
| `review` | "what should I follow up on", "weekly review", "how's my search going" | Stale applications, upcoming steps, counts, and suggestions to mark jobs ghosted. The user confirms before any status changes. |
| `skill-gaps` (phase 4) | "what should I learn", "why do I keep getting rejected" | Calls `skill_gaps` and turns it into advice. |

Two rules for skills:
- They carry the **workflow**: order of calls, what to confirm with the user, what to show back.
- Tools carry **guarantees**: validation, immutability. Never the other way around.

### 1.2 A `runway_status` tool for setup

This is a read-only tool. It returns:
- whether a general resume exists, with its label and date;
- the declared countries, or "never declared";
- job counts by status;
- the database path and schema version.

The `runway` skill uses it, so setup is checked up front rather than learned by hitting `no_resume` and then `no_work_authorization`.

### 1.3 Rewrite what the model reads

1. **Tool descriptions.** Each description is cut to what a caller needs: purpose, arguments, errors, and one example. Design history and references (`D6`, `SC-21`, `R3`, "Guard 1", "see the loop below") move into code comments, where maintainers can still read them. Target: under 1.5k tokens for all tool descriptions together (about 4.7k today).
2. **Server instructions.** Set `instructions` on `FastMCP(...)` with a five-line summary: what Runway is, the setup order, "dates matter, ask when unsure", and "prefer `id`s from earlier tool output".
3. **Annotations.**
   - `readOnlyHint=True` on `analyze_job`, `get_*`, `list_*`, `runway_status`, and the later read tools.
   - `destructiveHint=True` on `delete_job`.
   - `idempotentHint` where it's true.

   With these, users can auto-allow reads and still be prompted before a delete.
4. **Server name and version.** Report `runway` and the package version (from `importlib.metadata`), not the SDK's `1.30.0`.

### 1.4 Let Claude open a link

Remove "ask the user to paste it rather than working from the URL alone" from `_SCORING_INSTRUCTIONS`. Change the README's "Paste a job, don't link one" to "Paste a job, or share the link and Claude will read it. The Runway server itself never fetches anything." The decision in CONTRIBUTING (the **server** doesn't fetch) stands as written.

### 1.5 User settings (`claude plugin configure`)

Expose two settings:
- `db_path`, which feeds `RUNWAY_DB_PATH`;
- `follow_up_after_days` (default 10), which the `review` skill reads through `runway_status`.

Countries **stay in the database**, not in settings: the database is the single source of truth, and two places to store them would drift apart.

**Verified** on Claude Code 2.1.348 with a test plugin: `userConfig` in `plugin.json`, values referenced in `.mcp.json` as `${user_config.<key>}`, and users set them with `/plugin configure`. The validator reported the value reaching the MCP server's environment. Both settings go to the server, and skills read them through `runway_status`.

**Done when:**
- In a clean install, `claude plugin details` lists the skills.
- The S1 eval says how to get started *and* that `/runway` exists.
- A new user can reach their first scored job without a single error.

---

## Phase 2: time and work authorization (0.6.0)

This is the release that answers "when", the question every application tracker exists for.

### 2.1 Status events

Schema upgrade 7 adds:

```sql
CREATE TABLE status_events (
  id          TEXT PRIMARY KEY,
  job_id      TEXT NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
  status      TEXT NOT NULL,
  occurred_at TEXT NOT NULL,   -- when it happened (caller-supplied, default now)
  recorded_at TEXT NOT NULL,   -- when it was logged
  note        TEXT
);
CREATE INDEX idx_status_events_job ON status_events(job_id, occurred_at);
```

How the tools change:

- **`set_application_status`** gains an `occurred_at` argument: an ISO date, defaulting to today. It rejects future dates. It writes an event row. `jobs.status` becomes "status of the latest event by `occurred_at`", and stays a stored column for cheap filters.
- **`status_notes` stays.** It's rendered from events, so 0.4.x callers and anyone who saved notes before still see the same timeline.
- **Backfill.** The upgrade parses existing `status_notes` lines (`[YYYY-MM-DD] status — note`). The format is fixed by `_append_status_note`, so parsing is exact. Each job also gets one synthetic `not_applied` event at `analyzed_at`. Lines that don't parse are kept in `status_notes` and logged to stderr, never dropped.
- **Job records gain** `applied_at` (the first `applied` event), `last_activity_at`, and `days_since_activity`.
- **Decided while building (Dec 2026):**
  - Each event records its `source`: `saved` (the job was saved), `logged` (`set_application_status`), `imported` (parsed from `status_notes` at upgrade) or `inferred`.
  - The `saved` event never outranks a real one. Saving a job today and then logging "applied yesterday" leaves it `applied`. That's the everyday order: people apply first and save the job later.
  - A back-dated event never overrides a later one. Logging "applied Dec 1" after "interviewing Dec 10" keeps the job `interviewing`, and the reply says so.
  - Jobs changed before 0.6.0 without a note have no date for that change. They get one `inferred` event, shown as `approximate`, rather than a made-up exact date.
  - `occurred_at` allows one day ahead of the server's UTC date, because the user's local date can be ahead of UTC.

### 2.2 Time filters on `list_jobs`

Add `applied_since`, `applied_before`, `active_since`, and `stale_for_days` ("no event in N days and status is still `applied` or `interviewing`").

**Q4 then works like this:** the server finds stale jobs, and Claude decides what to say about them. That keeps the existing split: the server returns facts, Claude makes the judgment.

### 2.3 Work authorization you can read and change

- **`get_work_authorization`**: read-only, returns the raw and canonical countries, or `declared: false`. Also returned inside `runway_status`.
- **`set_work_authorization(countries, mode="replace" | "add" | "remove")`**: `replace` stays the default, so existing callers keep working.
- **`analyze_job(country=...)` accepts a list**, for postings like "US or Canada". The status is `authorized` if any country matches. The description says plainly: "a single English country name per entry. Normalize cities, regions and local spellings before calling."
- **New status `"region"`** for postings like "Remote, EMEA" that name a region, not a country. It's distinct from `undetermined`, and it never produces a false "warned".
- **The alias table grows** to cover local spellings and "City, Country" (take the last segment after a comma). This stays a small, readable table. No geocoding, and nothing fetched.

**Done when:**
- The S3 and S4 evals pass. The timeline shows the date the event happened, Canada is added without a full restatement, and "which countries" is answered directly.
- A new Q5 eval passes.
- The upgrade test passes against a copy of a real 0.4.0 database containing timelines.

---

## Phase 3: queries that work at real size (0.6.x)

### 3.1 `list_jobs` that can't blow up

- **Compact by default.** Return `id`, `title`, `company`, `status`, `score`, `applied_at` and `last_activity_at`. Pass `fields="full"` to get notes and timelines. `get_job` is still the place to read a single job in depth.
- **A default limit of 50**, plus `offset`, `total` and `has_more`.
- **Text search.** Add `title` as a case-insensitive substring filter, and `query` as one search across title, company, `custom_title` and notes. With FTS5 if it's available in the bundled SQLite, otherwise `LIKE`.

**Budget (a test, not a hope):** the default `list_jobs` call on a 300-job database stays under 5k tokens.

### 3.2 `job_stats` and a simple dashboard

**Decision (Dec 2026):** a small, fixed dashboard is in scope. It isn't a general analytics tool, and it isn't meant to compete with Notion. **Mockup: [mockups/dashboard.html](mockups/dashboard.html)** (sample data; screenshots in light and dark mode next to it).

**`job_stats` (read-only)** returns the numbers, so Claude can answer "how's my search going?" in chat:
- counts by status;
- applications per week;
- interview rate (the share of applied jobs that reached `interviewing` or `offer`);
- median days from applying to a first reply;
- the needs-attention list.

**`render_dashboard(path=None)`** writes those same numbers into a single HTML file and returns its path. The default location is `~/.config/runway-mcp/dashboard.html`, next to the database. The `review` skill offers "Want to see it as a dashboard?" and opens the file once you say yes.

**What's on it is fixed. Nothing to configure:**
1. **Headline numbers:** applications sent (large), interviewing, offers, interview rate, median days to a reply.
2. **Applications sent per week**, for the last 8 weeks, by the date you applied.
3. **Where every job stands:** one bar per status.
4. **Needs attention:** applications past your follow-up window, marked "follow up now" or "possibly ghosted" (up to 8 rows).
5. **Skills you're most often missing:** top 5. Appears from 0.7.0, and is hidden until there's data.

**Deliberately left out:**
- filters, date pickers, or settings;
- editing from the page;
- more than one page;
- charts beyond these four.

If someone asks for more, the answer is a question to Claude, not a new chart.

**How it's built:**
- **One template file shipped in the package.** The server only replaces the JSON data block in it. Layout and charts never depend on Claude, so the dashboard looks the same every time and costs no tokens to draw.
- **Fully offline.** No CDN, no web fonts, no chart library, no network requests. It opens from disk and works without internet. This keeps "the server never fetches" true for the page too.
- **Accessible.** One color for data, plus status icons with text labels. Light and dark mode follow the system. Every chart has "Show as table".

**Tests:**
- **Injection.** A company named `</script><img src=x onerror=alert(1)>` renders as text. The data is escaped (`<` written as `\u003c`), and the page only ever inserts text, never HTML.
- **No external URLs.** A test greps the template for `http`.
- **Rendering.** Playwright renders it in light and dark mode with no console errors, for an empty database, 1 job, and 300 jobs.
- **Agreement.** The numbers on the page match `job_stats` exactly, since both come from one function.
- **Size.** The file stays under 100 KB at 300 jobs.

**Showing it inside Claude (MCP Apps).** MCP Apps is the official MCP extension for interactive views inside a chat. It's stable since 2026-01-26, under the id `io.modelcontextprotocol/ui`. The same template can be shown inline instead of in a browser window:

- **How:** add a `show_dashboard` tool with `meta={"ui": {"resourceUri": "ui://runway/dashboard"}}`, plus a resource at that URI with `mime_type="text/html;profile=mcp-app"`. Both arguments exist in the `mcp` Python SDK Runway already uses (`FastMCP.tool(meta=...)`, `FastMCP.resource(mime_type=...)`).
- **The page's handshake:** inside the chat, the page receives its numbers from Claude over `postMessage` instead of reading the data block in the file. The official helper (`@modelcontextprotocol/ext-apps`) is an npm package. **Updated Dec 28:** linkedin-mcp-server vendors that helper's single-file bundle with its license, which keeps the page offline without hand-writing the handshake; do the same. Put the numbers in `structuredContent` (Claude Desktop drops `_meta` from a model-called result), and don't assume one server process (Desktop runs two per stdio entry). See [NOTES-linkedin-mcp-server.md](NOTES-linkedin-mcp-server.md).

Where it shows up, per the official docs (Dec 2026):

| Where you use Claude | What you see |
|---|---|
| **Claude Desktop** | **Shown in the chat.** Anthropic's getting-started guide runs local servers in Desktop and says "the MCP App renders inline in the conversation". Runway is a local server, so this is the target. It needs Runway installed in Desktop, which is the `.mcpb` from 5.3. |
| **Claude Code in a terminal** | Not shown. The tool's text result is used instead, so `show_dashboard` also returns the numbers as text and writes the HTML file, and the skill offers to open it. |
| **Claude Code desktop app or VS Code extension** | Not documented. Test before claiming it. |
| **claude.ai (web), mobile** | Not shown. App tools need a connector backed by a **remote** server, and Runway is local by design. |

So: the inline dashboard in Claude Desktop, and the HTML file everywhere else, from one template. The release check for this is a manual test in Claude Desktop with a real database, because no automated test can see the host render the page.

It ships in **0.6.0** because the weekly chart, the reply times and "needs attention" all depend on the event dates that release adds.

### 3.3 Data you can trust

- **Validation in `save_job_analysis`.** `score` must be 0–100, and `recommendation` must be one of APPLY, CONSIDER or SKIP, otherwise it returns `error="invalid_input"`. `status` filters ignore case.
- **URL normalization at write time.** Lowercase the host, drop the fragment and trailing slash, and strip known tracking parameters (`utm_*`, `gh_src`, `ref`, `source`, `lever-source`). The original URL is kept in a `url_raw` column, for display.
- **Duplicate warning.** `possible_duplicate_id` also fires when company and title match an existing job after normalization: lowercase, legal suffixes ("Inc.", "GmbH") stripped. It warns and never merges automatically. The `evaluate-job` skill asks "is this the same job as X?"

**Done when:**
- The Q7, Q8, Q9 and Q10 evals pass.
- The 300-job token budget test passes.
- `score=250` is rejected.

---

## Phase 4: analysis you can query (0.7.0)

This is the phase that adds value Claude can't produce in one conversation.

**User stories and acceptance criteria: [STORIES-0.7.0-skill-gaps.md](STORIES-0.7.0-skill-gaps.md).**

### 4.1 Skills as data

```sql
CREATE TABLE job_skills (
  job_id TEXT NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
  skill  TEXT NOT NULL,      -- as written
  skill_key TEXT NOT NULL,   -- lowercased, trimmed, small alias map (k8s→kubernetes)
  kind   TEXT NOT NULL CHECK (kind IN ('matched','missing')),
  required INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (job_id, skill_key, kind)
);
```

`save_job_analysis` gains `matched_skills`, `missing_skills` and `required_missing`. Each is a list, saved as a full replacement for that job. The scoring guide already asks Claude for these lists, so now they have somewhere to go.

### 4.2 `skill_gaps` (read-only)

Arguments: `since`, `status` (one or a list), `title` substring, `group_by` (`none` | `outcome` | `month`), `limit`. Every group carries its job count and a `small_sample` flag below 5. `get_job` also returns the job's own matched and missing skills (story 6).


Returns missing skills ranked by how often they appear, broken down by whether they were required, by outcome (rejected vs. interviewing), and by period. This answers Q11. A question like "Terraform was required in 9 of the 14 jobs that rejected you" can only be answered from stored history.

### 4.3 Scores you can compare

Add two optional fields to `jobs`:
- `scored_by`: the model that produced the score, which Claude passes;
- `rubric_version`: set by the server from `_SCORING_INSTRUCTIONS`.

`list_jobs(sort_by="score")` returns a `mixed_rubrics` flag when results span rubric versions.

A `score_history(job_id, score, recommendation, scored_by, rubric_version, scored_at)` table keeps every earlier score. Re-scoring (story 5) never silently overwrites one. As models change, this is the only honest way to keep `min_score` meaningful.

**Done when:**
- The Q11 eval passes on a seeded 40-job history, naming the planted top gap.
- Skills saved under two spellings ("K8s" and "Kubernetes") count as one.

---

## Phase 5: what you sent, and where your data lives (0.8.0)

### 5.0 Start from your real resume file

Most people have their CV as a PDF or DOCX, not text. `save_resume_version` gains an optional `source_path`:
- Claude reads the file and passes the text it extracted, as today. Claude reads PDFs and DOCX well, so the server needs no PDF dependency.
- The server stores a copy of the **original file** (bytes, filename, `sha256`) alongside the version.
- The database stays self-contained: the original survives even if the file moves, and `export_data` includes it.

Any version can then be traced back to the exact file it came from.

### 5.1 Record the file you actually sent

The tool is `record_sent_document(job_id, path, resume_version_id=None)`.

The server reads the **local file the user names**, then stores:
- the path;
- the filename;
- the size;
- the `sha256`;
- a copy of the file's bytes, as in 5.0;
- the extracted text for `.md`, `.txt` and `.docx` (standard library zip and XML, no new dependency).

It reads nothing over the network, so the no-fetch rule holds. `get_job` lists the documents that were sent.

`evaluate-job` writes the tailored version to a file. `log-application` asks "which file did you send?" and records it. The README's "the exact resume you sent" becomes true for files, not only for Claude's draft. PDFs: store the hash and metadata. Extract text only if it can be done without a heavy dependency.

### 5.2 `export_data(format="markdown" | "csv" | "json", path)`

Writes everything to a local file the user chooses, with sent files referenced by path and hash. JSON is the backup format. The phase also adds a documented, tested way to restore from that JSON into an empty database (`import_data`, refusing a database that isn't empty).

### 5.3 Using more than one machine

- **Document how.** Back up by copying the database or with `export_data`. Point `db_path` at a synced folder on one machine at a time; SQLite and file sync tools conflict when two machines write at once.
- **Claude Desktop.** Build the `.mcpb` in `release.yml` from the existing `manifest.json` and attach it to the GitHub release, or delete `manifest.json`. My recommendation is to **build it**. Desktop users get the tools and `instructions` without the skills, and the README says that plainly.

**Done when:**
- The Q12 and Q13 evals pass.
- A round trip (export, empty database, import) restores every row in a test.

---

## Phase 6: documentation for users (alongside 0.6–0.8)

- **README** (user-facing):
  - what it does;
  - install, with `uv` listed as a requirement;
  - first run (`/runway`);
  - the question list above, as "things to ask";
  - where your data lives and how to back it up;
  - privacy ("data is local; resume text you discuss goes to Claude like any conversation");
  - troubleshooting (`/mcp`, resetting, version check).
- **`MAINTAINING.md`** gets everything about releasing and PyPI from the README. Merge it into `RELEASING.md` if that's simpler.
- **Remove the history of removed tools** from the README's opening. It belongs in a CHANGELOG.
- **Fix the version and module names** in `CLAUDE.md` and CONTRIBUTING, and add the eval command to both.

---

## Evals: cross-cutting, start in phase 0

The 276 tests prove the server keeps its promises. Evals prove that **Claude, given Runway, does the right thing for the user.** That's the actual product, and it changes every time the model changes.

**Layout:** `plugins/runway/evals/<case>/prompt.md` plus `graders/*.md`, or a `case.yaml`. Use `claude plugin eval init --bare <name>` to scaffold each case.

**Real server, isolated database.** Each case's scaffold script seeds a fresh database through `RUNWAY_DB_PATH` (a small Python seeder calling the tool functions directly). Runs use `--mocks off --allow-real-servers --allow-tools 'mcp__runway__*'`, with `--scaffold`. Mocks would test Claude against recorded answers, which isn't what we need here.

**Graders.** Use two kinds:
- **Deterministic graders check the database after the run.** Examples: "an event exists with `occurred_at = yesterday`", "authorized countries = {US, CA}", "no job was deleted", "the general resume id didn't change".
- **LLM graders check the reply.** Examples: "named the resume it scored against", "did not invent a skill", "asked before replacing countries".

Graders on the database state are the core: the database is the memory, so that's what to check.

**Comparing with and without the plugin.** Keep `--ablation with-without` on. The no-plugin arm is the honest answer to "is Runway still worth it on today's model?" Q4, Q5, Q7, Q9 and Q11 should show a large gap. If one stops showing a gap, a model change has made that feature redundant, and that is worth knowing.

**Cases:** one per row of the question table, plus these guardrails:
- deletes only with confirmation;
- never scores against a tailored resume;
- `withdrawn` is used rather than deleting;
- no server fetching.

**When they run:** not on every push, since they cost money and run on a real credential. Run them before every release, as a step in the RELEASING checklist with `--threshold`, and in a manually triggered workflow. Record the model and the score delta in the release notes.

---

## Releases and constraints

- **Order:** 0.4.1 (phase 0), then 0.5.0 (phase 1), 0.6.0 (phases 2 and 3), 0.7.0 (phase 4), 0.8.0 (phase 5).
  - Phases 2 and 3 can split into 0.6.0 and 0.6.1 if the upgrade-7 backfill needs soak time.
  - Docs ship with whichever release they describe.
- **Skill-only changes still need a full release.** `plugin.json`'s version must match `pyproject.toml` (the six-site rule), so even a skill-only change is a version bump. Accept that rather than splitting the version sources.
- **Upgrades only add.**
  - Upgrades 6 and 7 only add tables and columns, or recreate a trigger, consistent with the README's promise.
  - The new `kind` column joins the append-only guard.
  - `status_notes` and `job_id` keep their current meanings.
- **The naming split stays** as `CLAUDE.md` describes: `runway-mcp` on PyPI and in the database path.
- **Out of scope, as before:**
  - the server fetching postings;
  - checking visa sponsorship against outside sources;
  - contacts and recruiter pipelines.

---

## How we'll know value is back

**Measured Dec 29, 2026, on 0.8.0** ([real-server evals](../real_evals/README.md)): all 13
questions pass as real-server evals on the current model (24 cases, 24/24). Without Runway,
plain Claude passes no value check in any of them: a gap of **+1.00** on value checks, +0.64
counting guardrails (0.5.0, on a stand-in server: +0.41). Scale: a default page at 300 jobs
stays under 5k tokens, and q7 answers "what am I waiting on?" across 220 jobs in 2 calls. The
export, import round trip is lossless (tested).

1. **The question table.** All 13 rows pass as evals on the current model, at or above the release threshold.
2. **Ablation gap.** With the plugin vs. without it, Q3–Q13 show a clear win. That's the measured answer to "why install this".
3. **Setup.** A fresh install reaches its first scored job with no error responses (the S1 and S2 evals).
4. **Scale.** 300 jobs: default list under 5k tokens; `stale_for_days` and `job_stats` answer in one call each.
5. **No regressions in trust.** The delete reproduction passes, the general resume is pinned and named, and the round trip is lossless.

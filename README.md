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

## What you can ask

Talk to Claude the way you'd talk to a friend helping with your search. Runway is what lets
it remember.

| You say | What happens |
|---|---|
| "Here's my CV" (a PDF, Word file or text) | Claude checks it with you, then saves it as your **general resume** |
| "Should I apply?" with a posting or its link | A fit score against your resume, a check that you can work in that country, and the job saved when you agree |
| "Tailor my resume for this one" | A version written for that job, saved and linked to it; nothing you don't have is ever added |
| "I applied yesterday" | Recorded with **yesterday's** date, plus which resume you sent |
| "Did I apply to Datadog? With which resume?" | Yes or no, when, and the exact version you sent |
| "What did I apply to in the last two weeks?" | Your applications, by the date you applied |
| "Which staff roles did I apply to?" | A search across everything you've saved |
| "What should I follow up on?" | What's gone quiet past your follow-up window, and what looks ghosted |
| "How's my search going?" | The numbers, and a dashboard if you want it |
| "What should I learn next?" | The skills your saved jobs most often found missing from your resume, and how often they were required |
| "Why do I keep getting rejected?" | What was missing in the jobs that turned you down vs. the ones that interviewed you: a pattern to act on, never a verdict |
| "I've got the Lumen interview tomorrow" | What that job asked for and where you fell short, from when you evaluated it |
| "Show me the file I sent Lumen" | The exact PDF or Word file, as you sent it |
| "Give me all of it as a spreadsheet" / "I'm switching laptops" | A CSV of your jobs, or a full backup you can restore on the new computer |
| "I got a Canadian work permit" / "Where can I work?" | Your countries, updated or read back |

## Install

All three options need [`uv`](https://docs.astral.sh/uv/getting-started/installation/)
(check with `uvx --version`; install with `pip install uv`). Without it the server can't
start.

### Option A: Claude Code plugin (recommended — two commands)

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
In Claude Desktop the dashboard appears right in the conversation.

### Option C: manual `.mcp.json`

Create a `.mcp.json` file in the directory where you run Claude Code:

```json
{
  "mcpServers": {
    "runway": {
      "command": "uvx",
      "args": ["--from", "runway-mcp==0.8.0", "runway-mcp"]
    }
  }
}
```

That's it. Open Claude Code — `uvx` downloads and runs the server automatically.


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
moved: to keep it, copy the old file to the new path first. `/runway:start` shows which file is in use.

## Setting up

Two things, once. `/runway:start` walks you through both.

**Your resume.** Give Claude your CV as a file (PDF or Word) or paste it. Claude shows you a
short summary to confirm, then saves it as your *general resume*: the one every job is scored
against. When you update your CV, save the new one the same way and it takes over. Nothing is
ever overwritten: every version you've saved, and every version tailored for a job, stays on
file.

**Where you can work.** Tell Claude the countries you can work in without sponsorship. From
then on, every job you evaluate is checked against them, so a role you can't take is flagged
before you spend an evening on it. Add or remove a country any time ("I got my Canadian work
permit"), and ask "which countries do I have on file?" to see them. Postings are read the way
they're written: "Berlin, Germany", "Remote (US only)", "Austin, TX" and "US or Canada" all
work, and a posting that only names a region ("EMEA", "Remote") gets a question rather than
a false alarm. The check is a heads-up, never a block.

## Day to day

**Evaluating a job.** Paste the posting or share its link; Claude opens the page itself. If it
can't read it (LinkedIn's login wall, an expired posting), it asks you to paste the text, and
it never scores a job from a link or a title alone. You get a fit score from 0 to 100, what
matches and what's missing, and APPLY, CONSIDER or SKIP. Claude asks before saving anything,
and if you've already saved that posting (even under a different link), it tells you instead
of making a second copy. No link at all, like a referral? Give the job a short name you'll
remember, such as "Acme referral role".

**Tailoring.** For jobs worth applying to, Claude offers a version of your resume written for
that role. It never adds a skill you haven't confirmed having. The tailored version is saved
and linked to the job, so months later you can still see exactly what you sent.

**Logging what happened.** Say it the way you would to a friend: "I applied", "I have a phone
screen Thursday", "they rejected me", "I got an offer", "I pulled out", "never heard back".
Runway records the status with the date it **happened**, which is often not the day you tell
it, and keeps the whole timeline. Withdrawing and being rejected are part of your history and
stay on record; deleting is only for jobs saved by mistake.

**Learning from your history.** Every evaluation records which skills the job asked for that
your resume shows, and which it doesn't. After a few dozen jobs, Runway can tell you which
gap keeps coming up, whether it shows up more in rejections than in interviews, and whether
it's a skill to learn or one you have but never put on your resume. It reports counts and
how many jobs they come from; it never claims to know why a company said no. If your scores
came from different versions of Claude or of Runway's scoring guide, it says so before
comparing them.

**Following up and seeing progress.** `/runway:review` (or "what should I follow up on?")
sorts your open applications into *follow up now*, *waiting* and *possibly ghosted*, using
your follow-up window (10 days unless you change it in [Settings](#settings)). It suggests
status changes and never makes them without your yes. "How's my search going?" gives you
applications per week, your interview rate and how long replies take, and offers the
dashboard.

## Your data

Everything lives in **one file on your computer**, `~/.config/runway-mcp/runway.db`, or
wherever you pointed the **Database file** setting. Nothing is uploaded anywhere, and the
Runway server never goes online: when a job link needs opening, Claude does that itself. The
dashboard is saved next to your data as `dashboard.html`.

- **Your real files are kept.** When you give Claude your CV as a PDF or Word file, Runway
  keeps a copy of that exact file next to the text. When you tell Claude which file you sent
  for a job, Runway keeps a copy of that too, so months later you can get back the very file
  that went out, not a reconstruction.
- **Take it with you.** Ask for a backup and you get one file with everything, your files
  included. Ask for a spreadsheet and you get a CSV with one row per job. Ask for a report and
  you get a readable Markdown file. Runway only writes new files, never over existing ones.
- **Moving to a new computer:** make a backup, copy the file across, install Runway on the new
  computer, and ask Claude to restore it. Restoring only works into an empty Runway, so it can
  never mix two histories by accident.
- **Two computers at once:** don't point both at the same synced file (Dropbox, iCloud,
  OneDrive). Two copies of Runway writing at once can clash. Use one computer, or move with a
  backup.
- **Upgrades keep your data.** New versions update the file automatically the first time they
  run, and only ever add to it.
- **Nothing you saved is ever rewritten.** Resume versions and the original files are never
  changed or deleted. Deleting a job you saved by mistake removes the job and the files you
  recorded for it, but any resume you tailored for it stays on file.

## What Runway doesn't do

- **It doesn't go online.** The server never fetches pages or looks anything up; Claude opens
  the links you share. ([Why](docs/how-it-works.md#why-the-server-never-fetches-job-postings))
- **It doesn't check visa sponsorship** against outside data. It compares a job's country with
  the countries *you* said you can work in, which is something it can actually get right.
- **It doesn't apply for you**, message recruiters or track contacts. It remembers what you
  did, so you don't have to.

## How it works

```mermaid
flowchart LR
    you(["You"]) <-->|"chat"| claude["Claude<br/>reads postings, scores, tailors, drafts"]
    claude -->|"opens a job link<br/>with its own web tool"| web["Job posting<br/>(a web page)"]
    claude <-->|"runway commands and tools"| server["Runway server<br/>stores and shapes, never goes online"]
    server <--> db[("runway.db<br/>on your computer")]
    server -.->|"dashboard"| page["Dashboard<br/>in the chat or as a page"]
```

Claude does the thinking: reading postings, scoring, tailoring and drafting. Runway does the
remembering. The technical details are in [`docs/`](docs/README.md).

## More

- [How Runway works](docs/how-it-works.md): resume versions, dates, country matching, storage.
- [Tool reference](docs/reference/tools.md): every tool, its parameters and results.
- [Contributing](CONTRIBUTING.md) and [releasing](RELEASING.md).
- [The plan](docs/PLAN-2027-value.md) for what comes next.

## License

[MIT](LICENSE) © satovarb

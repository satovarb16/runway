# Contributing to Runway

PRs are welcome. This file covers only what you would otherwise have to discover by having
a PR sent back to you.

## Setup

```bash
git clone https://github.com/satovarb16/runway
cd runway
pip install -e ".[dev]"
pre-commit install       # ruff lint + format, before every commit
```

To run your checkout instead of the PyPI release, use `python -m server` in place of the
`uvx` command and its `--from` arguments in your `.mcp.json`, and add
`"cwd": "/path/to/runway"`.

Where things are: the user guide is the [README](README.md); the technical docs are in
[`docs/`](docs/README.md), including the [tool reference](docs/reference/tools.md) and
[how it works](docs/how-it-works.md).

Tests: `pytest -m contract` (fast output-shape tests), `pytest -m integration` (server
registration), `pytest` (everything). How Claude *uses* Runway is measured two ways, both with real Claude sessions (so they cost
money and aren't part of CI): the plugin eval suite,
[`plugins/runway/evals`](plugins/runway/evals/README.md), against a stand-in server, and the
[real-server evals](real_evals/README.md), which run this checkout's server on a seeded
database and check what ends up in it. Run the real-server ones before a release.

## Before you open a PR

```bash
uv run --extra dev pytest -q
ruff check . && ruff format --check .
claude plugin validate .
```

**If you touch the dashboard** (`tools/stats.py`, `tools/templates/`), also run its browser
tests. They render the page in Chromium in light and dark mode, and play an MCP Apps host for
the in-chat version. CI runs them in its `dashboard` job; locally they skip unless Playwright
is installed. It's deliberately not a package extra: the server itself never uses a browser.

```bash
uv run --extra dev --with playwright pytest tests/test_stats.py
```

If Playwright can't find its browser, point it at one you have with
`RUNWAY_CHROMIUM=/path/to/chrome`. After a visible change, re-render the README images
(`docs/images/README.md`).

Conventional commit messages (`feat:`, `fix:`, `docs:`, `refactor!:`). No AI attribution
lines in commits.

## Two things that will fail your build if you don't know them

**The name is split on purpose.** The project is **Runway**, but the PyPI distribution is
`runway-mcp` and the database lives in `~/.config/runway-mcp/`. Both were deliberately left
alone during the 0.4.x rename — renaming the distribution means publishing a new one for no
user-visible gain, and renaming the database directory orphans every existing user's data.
If you see `runway-mcp` in `pyproject.toml`, `tools/_db.py`, or a `--from` pin, it is
correct. `CLAUDE.md` has the full table.

**A version number lives in six places.** `pyproject.toml` is the source of truth;
`manifest.json` (its `version` *and* its `--from` pin), the plugin's `plugin.json`, the
plugin's `.mcp.json` pin, and README's manual-install snippet must all agree.
`tests/test_docs_audit.py` fails the build if any of them drift. See
[RELEASING.md](RELEASING.md).

## What this project deliberately does not do

Two are the most common feature requests, and both are settled product decisions rather
than missing work:

- **It never fetches a job posting from a URL.** You paste the description. README explains
  why.
- **It never checks visa sponsorship against an external source.** It only reports the work
  authorization *you* declared.

The server persists and shapes data; Claude does the judgment — scoring, tailoring,
drafting. No MCP sampling is used, so Runway works on any MCP host.

If you want to propose something that crosses one of those lines, open a discussion first
rather than a PR — it will save you the implementation.

## Scope

Runway tracks jobs, their status, and which resume version went to each. It is not a CRM:
no contacts, no recruiter pipelines, no cover letters. It has one small, fixed dashboard of
your own search (a local HTML file, no filters or settings). It is not a general analytics
tool: a new chart needs a strong case, and "ask Claude" is usually the answer.

# Pending: things that couldn't be done from the cloud session

These steps were blocked from the cloud session, not skipped. The cloud session's GitHub access only allows pushes
to its working branch (`claude/sharp-hypatia-co6sdn`): pushing a tag and creating one through
the GitHub API were both refused (HTTP 403, "Write access to this GitHub API path is not
permitted through this proxy"). Try again from a session or a clone that can push tags and
to `master`. Tick each item off here when it's done.

## Release 0.6.0 (decided Dec 28: skip 0.5.0)

**Done on Dec 28, 2026.** Released from the GitHub website (tag `v0.6.0` on the branch, at
`bb5442b`, which is `8926a63` plus this notes file). All Release jobs passed; PyPI has
`runway-mcp` 0.6.0; `runway-0.6.0.mcpb` is attached to the release; PR #59 merged it into
`master`. Checked after publishing: `uvx --from runway-mcp==0.6.0 runway-mcp` starts, reports
0.6.0 with 15 tools, and answers `runway_status` and `show_dashboard`.

0.4.1 and 0.5.0 are never published on their own: 0.6.0 contains both. The release commit
is **`8926a63`** on `claude/sharp-hypatia-co6sdn`: the 0.6.0 code (`f78dfd5`) plus the README
visuals, which only add docs. At that commit: all six version sites
say 0.6.0, 442 tests pass (plus 7 browser tests that need Playwright, also passing), lint
passes, `claude plugin validate` passes for the repo and the plugin, a wheel built from it
works from a clean install, and `master` can fast-forward to it. The 8 eval cases 0.6.0
changes pass (`plugins/runway/evals/README.md`).

- [x] **Tag and publish** from your own clone (below), or on GitHub: Releases → Draft a new
  release → tag `v0.6.0` → Target: **Recent commits** → `8926a63` → Publish. Either one
  starts the Release workflow: tests, then the PyPI upload,
  then the `desktop-extension` job, which attaches `runway-0.6.0.mcpb` to the GitHub release.
  ```
  git fetch origin claude/sharp-hypatia-co6sdn
  git tag v0.6.0 8926a63
  git push origin v0.6.0
  ```
- [x] **Wait for `publish` and `desktop-extension` to go green** (Actions → Release), and
  check the `.mcpb` is attached to the release. PyPI must have `runway-mcp==0.6.0` before the
  next step, or every install gets a pin to a version that doesn't exist yet (`RELEASING.md`,
  step 5).
- [x] **Merge `8926a63` into `master`, not the whole branch.** Later commits on the branch are
  0.7.0 work whose skills may not match the 0.6.0 server.
  ```
  git checkout master && git pull
  git merge --ff-only 8926a63
  git push origin master
  ```
- [ ] **Run the evals against the real server** once 0.6.0 is on PyPI. The pre-release runs
  used mocks, because the pinned version didn't exist yet. Record it in
  `plugins/runway/evals/README.md`.
- [x] **Write the GitHub release notes** for v0.6.0. Since it's the first release after 0.4.0,
  they cover three: from 0.4.1, the general resume survives `delete_job`; from 0.5.0, the four
  commands, two settings, job links and opt-in tailoring; from 0.6.0, real event dates, work
  authorization you can read and change (and `region`), `list_jobs` at real size, one record
  per posting, `job_stats` and the dashboard (in the chat in Claude Desktop), and the `.mcpb`.

## Release 0.6.1 (ready)

A bug-fix release. In 0.6.0 the default `list_jobs` call failed in every real Claude Code
session ("Output validation error: 'analyzed_at' is a required property"); Claude recovered
by re-asking for full rows, so nothing broke visibly, but every list cost far more than it
should. Found by the new real-server evals. Also: `has_applied` on `list_jobs`, a leaner
review skill, and a tailoring order that saves one version instead of a draft plus a fix.

Release it the same way as 0.6.0, from the head of `claude/sharp-hypatia-co6sdn` once the
PR for it is open and green:

- [ ] **Publish** on GitHub: Releases → Draft a new release → tag `v0.6.1` → Target: the
  branch → Publish. Wait for `publish` and `desktop-extension` to go green.
- [ ] **Merge the PR** into `master` only after PyPI has 0.6.1.

## Release 0.7.0 (ready after 0.6.1 is merged)

Skills as data: `skill_gaps`, each job's matched and missing skills, `scored_by` and
`rubric_version` on every score with a full score history, the dashboard's missing-skills
panel. 495 tests; real-server evals 19/19. Built on top of 0.6.1, so release 0.6.1 first.

- [ ] After 0.6.1 is published and PR #61 merged: open the 0.7.0 PR, publish `v0.7.0`
  from Releases with the branch as target, then merge.

## Skipped on purpose

- **0.4.1 and 0.5.0 are never published separately.** 0.6.0 contains both. Nothing to do.

## Checks that need a person

- [ ] **GitHub repo description and topics** (`CLAUDE.md`: nothing diffs these). The current
  description is still accurate: "A memory for your job hunt: which jobs you applied to,
  what state each is in, and which resume version you sent — plus a live
  work-authorization warning." Optionally add a `claude-code-skills` topic now that the
  plugin ships skills. Editing them needs repository settings access.
- [ ] **Plugin icon.** `claude plugin validate plugins/runway` warns `ICON_MISSING`. It
  matters only for a developer-portal listing, and the icon is taken only the first time
  the plugin is submitted there, so add `.claude-plugin/icon.png` (512–2048 px, square)
  before any submission.
- [ ] **Claude Desktop check (0.6.0).** Install the 0.6.0 `.mcpb` in Claude Desktop with a
  real database: the two settings appear, and "show my dashboard" draws it in the
  conversation. The handshake is tested against the official client in a browser
  (`tests/test_stats.py`), but no automated test can see Claude Desktop render it.

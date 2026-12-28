# Pending: things that couldn't be done from the cloud session

These steps were blocked, not skipped. The cloud session's GitHub access only allows pushes
to its working branch (`claude/sharp-hypatia-co6sdn`): pushing a tag and creating one through
the GitHub API were both refused (HTTP 403, "Write access to this GitHub API path is not
permitted through this proxy"). Try again from a session or a clone that can push tags and
to `master`. Tick each item off here when it's done.

## Release 0.5.0

The release commit is **`6e13e4c`** on `claude/sharp-hypatia-co6sdn`. It was verified on its
own on 2026-12-17: all six version sites say 0.5.0, 332 tests pass, lint passes,
`claude plugin validate .` passes, and `master` can fast-forward to it.

- [ ] **Tag and publish.** This starts the Release workflow, which uploads to PyPI.
  ```
  git fetch origin claude/sharp-hypatia-co6sdn
  git tag v0.5.0 6e13e4c
  git push origin v0.5.0
  ```
- [ ] **Wait for the `publish` job to go green** (Actions → Release). PyPI must have
  `runway-mcp==0.5.0` before the next step, or every install gets a pin to a version that
  doesn't exist yet (see `RELEASING.md`, step 5).
- [ ] **Merge `6e13e4c` into `master`, not the whole branch.** The branch also carries
  0.6.0 work whose skills don't match the 0.5.0 server.
  ```
  git checkout master && git pull
  git merge --ff-only 6e13e4c
  git push origin master
  ```
- [ ] **Run the evals against the real server** once 0.5.0 is on PyPI. The 0.5.0 run used
  mocks, because the pinned version didn't exist yet; the design doc's release checklist
  asks for a run with real servers. Record it in `plugins/runway/evals/README.md`.
- [ ] **Write the GitHub release notes** for v0.5.0: the four commands, the two settings,
  job links, opt-in tailoring, and that 0.4.1's fixes (the general resume surviving
  `delete_job`) ship here for the first time.

## Release 0.6.0 (ready, after 0.5.0)

0.6.0 is built on the same branch, on top of 0.5.0: dated status events, work authorization
you can read and change, `list_jobs` at real size, `job_stats` and the dashboard (also inside
Claude Desktop), and the Claude Desktop extension. Its release commit is the one titled
"release: 0.6.0" on `claude/sharp-hypatia-co6sdn` (tests: 449; evals: the 8 cases it changes
pass, see `plugins/runway/evals/README.md`).

- [ ] **Decide the order.** Either publish 0.5.0 first (steps above) and then 0.6.0, or skip
  straight to 0.6.0, which contains everything 0.5.0 does. Skipping is simpler; publishing
  both gives 0.5.0 users a smaller step. Your call.
- [ ] **Tag and publish** `v0.6.0` on the release commit, then wait for `publish` to go green.
  This release also attaches `runway-0.6.0.mcpb` to the GitHub release (the
  `desktop-extension` job); check it's there.
- [ ] **Merge that commit into `master`** (`--ff-only`), only after PyPI has 0.6.0.

## Skipped on purpose

- **0.4.1 was never published,** and doesn't need to be. 0.5.0 contains all of it.
  Nothing to do.
- **A local `v0.5.0` tag** exists only in the cloud session's clone. It was never pushed
  and goes away with the session.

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

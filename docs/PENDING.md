# Pending: things that couldn't be done from the cloud session

These steps were blocked from the cloud session, not skipped. The cloud session's GitHub access only allows pushes
to its working branch (`claude/sharp-hypatia-co6sdn`): pushing a tag and creating one through
the GitHub API were both refused (HTTP 403, "Write access to this GitHub API path is not
permitted through this proxy"). Try again from a session or a clone that can push tags and
to `master`. Tick each item off here when it's done.

## Releases

Nothing is waiting to be released. 0.6.0, 0.7.0 and 0.8.0 are published and merged, each
checked after release (tag, GitHub release with its `.mcpb`, PyPI upload, merge after the
upload, CI on `master`, a fresh plugin install). Real-server evals run on every release; see
`real_evals/README.md`.

## Skipped on purpose

- **0.4.1, 0.5.0 and 0.6.1 were never published on their own.** 0.6.0 contains the first two
  and 0.7.0 the third. Nothing to do.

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
- [ ] **Claude Desktop check.** Install the latest `.mcpb` (from the newest release) in
  Claude Desktop with a real database: the two settings appear, and "show my dashboard" draws it in the
  conversation. The handshake is tested against the official client in a browser
  (`tests/test_stats.py`), but no automated test can see Claude Desktop render it.

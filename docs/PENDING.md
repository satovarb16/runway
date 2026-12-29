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

- [ ] **GitHub repo description and topics** (repo page → the gear next to "About"). Paste
  this description, the same text the plugin, marketplace and Desktop manifest now use (a
  test keeps those three equal; the GitHub copy is the one that can drift):

  > A memory for your job hunt in Claude: what you applied to and when, the exact resume you sent, what to follow up on, and which missing skills keep costing you jobs. Local and private.

  Topics to add to the current ten: `claude-code-skills`, `claude-desktop`, `mcp-apps`,
  `job-tracker`.
- [ ] **Claude Desktop check.** Install the latest `.mcpb` (from the newest release) in
  Claude Desktop with a real database: the two settings appear, and "show my dashboard" draws it in the
  conversation. The handshake is tested against the official client in a browser
  (`tests/test_stats.py`), but no automated test can see Claude Desktop render it.

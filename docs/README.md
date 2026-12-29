# Runway docs

The [README](../README.md) is the user guide. This folder is for everything behind it.

## Reference

- [How Runway works](how-it-works.md): what the server stores and decides, and why.
  Resume versions and the general resume, work-authorization matching, dated status events,
  the two kinds of notes, deleting, storage and upgrades.
- [Tool reference](reference/tools.md): every MCP tool, with its parameters, results and
  errors.

## Building and shipping

- [Contributing](../CONTRIBUTING.md): setup, tests, and what Runway deliberately doesn't do.
- [Releasing](../RELEASING.md): the version checklist and the release workflow.
- [Eval suite](../plugins/runway/evals/README.md): how Claude's use of Runway is measured, with
  results per release.
- [Real-server evals](../real_evals/README.md): this checkout's server, a seeded database, and
  checks on what ends up in it.
- [Pending](PENDING.md): steps that need a person (release, Claude Desktop check, icon).

## Plans and history

- [Plan](PLAN-2027-value.md): the roadmap, and the questions Runway should answer.
- [Review, Dec 2026](REVIEW-2026-12.md): the user-journey review the plan came from.
- [0.5.0 design](DESIGN-0.5.0-skills.md): the four commands, `runway_status`, settings, links.
- [0.7.0 stories](STORIES-0.7.0-skill-gaps.md): use cases for "which skill keeps costing me jobs?".
- [Notes on linkedin-mcp-server](NOTES-linkedin-mcp-server.md): what we borrowed, and why we
  don't integrate it.
- [`images/`](images/README.md) and [`mockups/`](mockups/dashboard.html): README images and the
  dashboard mockup.

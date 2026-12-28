# Notes: stickerdaniel/linkedin-mcp-server (read Dec 28, 2026)

Repo: https://github.com/stickerdaniel/linkedin-mcp-server (PyPI `mcp-server-linkedin`,
v4.33.0, Apache-2.0). Read from a shallow clone at commit `3e1baf7`.

## What it is

A local MCP server that drives a real Chromium browser (Patchright) logged in with the
user's own LinkedIn session. About 30 tools: read profiles, companies and posts; search and
save jobs; read a job's details; read and **submit** Easy Apply forms; read the inbox and
send messages and connection requests. It ships as uvx, a Claude Desktop `.mcpb`, a Claude
Code plugin, Codex and Cursor plugins, and Docker.

## Is it a competitor?

No. It's a LinkedIn client: it finds jobs and acts on LinkedIn. Runway is a memory: what you
evaluated, applied to, sent, and when. Someone could use both: find a job with it, then
evaluate and save it with Runway.

## Should Runway integrate with it or recommend it?

**No, for three reasons:**

1. **Account risk.** Its own README says LinkedIn's User Agreement prohibits automated
   access, and that accounts using automated tools "can be restricted or banned". A job
   hunt is the worst time to lose a LinkedIn account. Runway shouldn't steer users there.
2. **It contradicts Runway's rule.** The Runway server never fetches anything
   (`CONTRIBUTING.md`, `README.md`); this one is built on a stealth browser that does
   nothing else. Depending on it would make that rule meaningless.
3. **No integration is needed.** If a user already has it, or any other tool that can read
   a posting, Claude can pass that text to Runway like a paste. The `evaluate` skill now
   says so in one generic line, without naming a product.

## What's worth borrowing

- **A working MCP App in Python.** Its in-chat login view (`linkedin_mcp_server/login_app.py`)
  is the same mechanism planned for the dashboard (plan 3.2). Two facts from its comments
  matter for us:
  - Claude Desktop hands the app the tool result's `structuredContent` but drops `_meta`
    from a model-called result. So the dashboard's numbers go in `structuredContent`.
  - Claude Desktop runs one stdio entry as **two server processes**. Fine for Runway (the
    dashboard reads SQLite, no in-memory state), but nothing may assume a single process.
  - It **vendors the official `@modelcontextprotocol/ext-apps` bundle** (one JS file, with
    its license) instead of loading it from npm or a CDN. That keeps the page offline,
    which is a better option than the hand-written handshake the plan assumed.
- **An "Ask your agent" README section**: three example prompts, each naming the tools it
  uses, before any install steps. A good shape for the user README split (plan phase 6).
- **One-click Claude Desktop install via `.mcpb`**, already planned for 0.6.0.

## Not worth borrowing

- Auto-submitting applications (`submit_easy_apply`). Runway records what the user did;
  it doesn't act for them.
- Sponsor banners and a hosted upsell in the README.

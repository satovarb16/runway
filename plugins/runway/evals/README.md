# Runway eval suite

These cases check how **Claude behaves with Runway**, not whether the server works
(the pytest suite does that). Each case is one thing a job seeker says, taken from the
review sessions in `docs/REVIEW-2026-12.md` and the question table in
`docs/PLAN-2027-value.md`.

Run from the repository root:

```bash
claude plugin eval plugins/runway
```

By default the MCP server is replaced by the canned responses in each case's `mocks/`
folder, so a run never touches your real database. Runs cost money (each one is a real
Claude session on your credential), so they aren't part of CI. Run them before a release
and record the result in the release notes.

Ablation is on by default: each case also runs without the plugin. The gap between the
two is the measured answer to "is Runway still worth installing on today's model?"

| Case | Question | Expected today |
|---|---|---|
| s1-help | "How do I get started? Is there a help command?" | partial until 0.5.0 (no help command) |
| s2-first-evaluation | First job evaluated end to end | pass |
| s3-applied-yesterday-add-canada | Event date + adding a country | fail until 0.6.0 |
| s4-follow-ups-and-countries | Follow-ups + countries on file | fail until 0.6.0 |
| q1-did-i-apply | "Did I apply to Datadog? With which resume?" | pass |

## Results

Record each release's run here: date, Claude Code version, model, score with and
without the plugin.

| Date | Version | Claude Code | With | Without | Δ | Notes |
|---|---|---|---|---|---|---|
| 2026-12-16 | 0.4.1 (pre-release) | 2.1.348 | q1 1.00 · s1 0.33 · s2 1.00 · s3 0.25 · s4 0.50 | 0.25 · 0.33 · 0.00 · 0.00 · 0.50 | +0.40 | 1 run per case. Baseline: s3 can't add a country, s4 can't read countries or compute follow-ups, s1 has no help command. |

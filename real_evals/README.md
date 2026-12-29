# Real-server evals

`plugins/runway/evals/` measures how Claude *talks* to Runway, against a stand-in server.
This folder measures what actually ends up in your database: each case starts headless
Claude with the plugin's skills and the **local** Runway server (this checkout, not the
PyPI release), pointed at a fresh database seeded for that case. After the run it checks:

1. **the database**, through Runway's own functions (the memory is the product);
2. the **tool calls** Claude made;
3. the **reply**, leniently (names that must appear, not wording). Where a pattern can't
   judge it ("makes no causal claim", "says nothing stands out"), a Sonnet grader votes three
   times; each such criterion was tested against a planted bad reply.

```bash
uv run --extra dev python -m real_evals.run                 # all cases, 2 at a time
uv run --extra dev python -m real_evals.run --case 's3*'    # some cases
uv run --extra dev python -m real_evals.run -j 3 --model haiku
uv run --extra dev python -m real_evals.run --ablation -j 3    # with vs. without Runway
```

**`--ablation`** runs every case a second time as plain Claude: no plugin, no Runway server,
same prompt, same files, same checks. It reports both scores and the gap, twice: on all
checks, and on value checks alone. Guardrails ("nothing changes", "no …") pass for free
without Runway, since nothing can be written, so the value-only gap is the honest measure of
what Runway adds. A case where plain Claude passes a value check is worth reading: either
the model can now do that on its own, or the check is too easy.

Every case is a real Claude session on your credential (about $0.15 each, $2 for all 13 on
the default model), so it isn't part of CI. Run it before a release and record the result in
the table below. Results are written to `real_evals/results/` (gitignored).

`tests/test_real_eval_cases.py` runs in CI for free: it seeds every case and checks that a
Claude that does nothing fails it, so no case can pass vacuously.

**Adding a case:** a seed function built from `seed.py` helpers, a prompt, and checks in
`cases.py`. Prefer a database check to a tool-call check, and a tool-call check to a reply
check.

**Why not `claude plugin eval` with real servers?** It starts the plugin's own server, which
is pinned to the PyPI release, so it can't test unreleased code, and its setup scripts were
not usable from this setup in Dec 2026. Starting the server ourselves also lets each case
own its database.

## Results

| Date | Code | Model | Passed | Cost | Notes |
|---|---|---|---|---|---|
| 2026-12-29 | 0.6.0 | default | 13/13 | $2.17 | First run. Found that the default `list_jobs` call failed schema validation in every real session (Claude recovered by re-asking with `fields="full"`); 10 such re-fetches. |
| 2026-12-29 | 0.6.1 | default | 13/13 | $2.04 | After the fix, `has_applied`, and the leaner review skill: tool calls 73 → 60, full re-fetches 10 → 1. s2 re-run with the strict "exactly one tailored version" check: passes once the cloud-only `SendUserFile` tool is hidden, as it is for users. |
| 2026-12-29 | 0.7.0 | default | 19/19 | $3.18 + judge | The 13 earlier cases plus 6 for skills as data: what to learn (dbt planted in 40 jobs), a rejection pattern without a causal claim, no pattern, a recurring gap the user doesn't have (no resume edit), interview prep, mixed rubrics. Three checks use a Sonnet judge (majority of 3); Haiku was tried first and failed good replies. |
| 2026-12-29 | 0.8.0 | default | 23/23 | $3.88 + reruns | 4 new cases: the file you sent (q12), a spreadsheet (q13a, the CSV is opened and checked), a new-laptop backup (q13b, the backup is restored into an empty database and compared), applying with a file (g3). q12 first failed: Claude Code can't open Word files, so `get_sent_document` now returns the text Runway extracted; rerun passed at half the cost. q8's check was too specific (it demanded server-side title search; Claude answered correctly with one `has_applied` call) and now checks efficiency instead. |
| 2026-12-29 | 0.8.0 | default | 24/24 | $8.04 | **Ablation: with 24/24; without, 0 of 24 cases pass any value check. Gap +1.00 on value checks, +0.64 on all checks** (0.5.0, mocked: +0.41). New q7 (220 jobs, 44 open: right count from 2 calls). The first ablation showed two weak checks, both fixed: q10's "already saved" matched any "already" (now judged: must say saved and applied); q11a's planted gap was dbt, which general advice names anyway (now Rust). |

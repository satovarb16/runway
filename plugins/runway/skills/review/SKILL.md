---
name: review
description: Review the user's job search in Runway and say what needs attention. Use when the user asks what to follow up on, for a weekly review, how their search is going, for their stats or a dashboard, or what they are still waiting on.
---

# Runway: review

## Steps

1. Call `runway_status`. Note `settings.follow_up_after_days` (call it N) and today's date.
2. Call `list_jobs(status=["applied","interviewing","offer"])`. If `has_more` is true, fetch the next page with `offset`.
3. Each job carries `days_since_activity` (days since its latest dated event) and `applied_at`. Use those; don't count days yourself. (`list_jobs(stale_for_days=N)` returns only the quiet ones, if that's all you need.)
4. Show three groups, oldest first in each:
   - **Follow up now:** more than N days quiet.
   - **Waiting:** N days or fewer.
   - **Possibly ghosted:** more than 3×N days quiet.
   For each job: title, company, status, days quiet.
5. For "how's my search going", call `job_stats`: applications per week, interview rate, median days to a reply. If `small_sample` is true, say the rates are early. Then offer: "Want to see it as a dashboard?" On yes, call `show_dashboard`. Where the chat can show it (Claude Desktop), it appears in the conversation; otherwise open the file it returns, or give the path.
6. **Suggest, never apply.** For example: "Mark these 3 as `ghosted`?". Change statuses only after an explicit yes, and only the jobs they agreed to.
7. If asked, draft a short follow-up message for one job. Runway stores nothing for this.

## Never

- Change a status without a yes.
- Delete anything.

---
name: review
description: Review the user's job search in Runway and say what needs attention. Use when the user asks what to follow up on, for a weekly review, how their search is going, or what they are still waiting on.
---

# Runway: review

## Steps

1. Call `runway_status`. Note `settings.follow_up_after_days` (call it N) and today's date.
2. Call `list_jobs(status=["applied","interviewing","offer"])`.
3. For each job, find the last activity date: the latest date in its `status_notes` timeline, or a date written at the start of a note ("Applied on 2026-12-14"), whichever is later. Count the days since then.
4. Show three groups, oldest first in each:
   - **Follow up now:** more than N days quiet.
   - **Waiting:** N days or fewer.
   - **Possibly ghosted:** more than 3×N days quiet.
   For each job: title, company, status, days quiet.
5. Add one line of counts from `runway_status` (saved, applied, interviewing, offers).
6. **Suggest, never apply.** For example: "Mark these 3 as `ghosted`?". Change statuses only after an explicit yes, and only the jobs they agreed to.
7. If asked, draft a short follow-up message for one job. Runway stores nothing for this.

## Never

- Change a status without a yes.
- Delete anything.

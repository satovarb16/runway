---
name: review
description: Review the user's job search in Runway. Use when the user asks what to follow up on, for a weekly review, how their search is going, for stats or a dashboard, what they are waiting on, what they should learn next, why they keep getting rejected, or whether their scores are comparable.
---

# Runway: review

## Steps

1. Call `job_stats`. It has the follow-up window (`follow_up_after_days`, call it N), the counts, and `needs_attention`: every active application quiet for more than N days, already grouped as `follow_up` or `possibly_ghosted`.
2. For the **Waiting** group, call `list_jobs(status=["applied","interviewing","offer"])` once and keep the jobs with `days_since_activity` of N or less. If `has_more` is true, fetch the next page with `offset`.
3. Use the dates the tools give (`days_since_activity`, `days_quiet`, `applied_at`); don't count days yourself, and don't re-fetch with `fields="full"` unless you need a job's notes. For one job's history, `get_job` has its timeline.
4. Show three groups, oldest first in each:
   - **Follow up now:** more than N days quiet.
   - **Waiting:** N days or fewer.
   - **Possibly ghosted:** more than 3×N days quiet.
   For each job: title, company, status, days quiet.
5. For "how's my search going", the `job_stats` result from step 1 is enough: applications per week, interview rate, median days to a reply. If `small_sample` is true, say the rates are early. Then offer: "Want to see it as a dashboard?" On yes, call `show_dashboard`. Where the chat can show it (Claude Desktop), it appears in the conversation; otherwise open the file it returns, or give the path.
6. **Patterns across jobs.** For "what should I learn next?" call `skill_gaps` (filter by `title` if they're aiming at one kind of role). For "why do I keep getting rejected?" call `skill_gaps(group_by="outcome")` and compare `rejected` with `reached_interview`.
   - Always say how many jobs the numbers come from (`jobs_with_skills`), and that jobs saved before 0.7.0 have no skill data.
   - If a group has `small_sample: true`, say the numbers are early.
   - **Counts, not causes.** "Kubernetes was missing in 7 of 9 rejections but 1 of 5 interviews" is a pattern worth acting on, never proof of why. If nothing separates the groups clearly, say nothing stands out.
   - "Missing" means missing from the resume. Ask whether a top gap is a skill to learn or one to add to the resume.
   - When comparing or ranking by score and `list_jobs` returns `mixed_rubrics: true`, say the scores come from different models or rubrics before showing the ranking, and offer to re-score the older ones from their saved posting text (`get_job(include_description=true)`, then `save_job_analysis` with the job's `id`).
7. **Suggest, never apply.** For example: "Mark these 3 as `ghosted`?". Change statuses only after an explicit yes, and only the jobs they agreed to.
8. If asked, draft a short follow-up message for one job. Runway stores nothing for this.

## Never

- Change a status without a yes.
- Delete anything.

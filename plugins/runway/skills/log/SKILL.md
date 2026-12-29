---
name: log
description: Record what happened with a job application in Runway. Use when the user says they applied, sent their resume, got a screen or interview, got rejected, got an offer, withdrew, or never heard back.
---

# Runway: log what happened

## Steps

1. **Find the job.** Call `list_jobs(company=...)`.
   - One match: use it.
   - Several: list them (title, date saved) and ask which.
   - None: say so and offer `/runway:evaluate` with the posting. Don't create a job without one.
2. **Map the words to a status.**
   - "applied", "sent it" → `applied`
   - "phone screen", "interview", "next round" → `interviewing`
   - "offer" → `offer`
   - "they said no", "rejected" → `rejected`
   - "I pulled out", "withdrew" → `withdrawn`
   - "never heard back" → `ghosted`
   - If it's ambiguous, ask.
3. **Get the date.** If the user said when ("yesterday", "on Monday"), turn it into a calendar date, pass it as `occurred_at` (YYYY-MM-DD) and repeat it back: "Monday, Dec 14". If they didn't, leave `occurred_at` out (today) and say so.
4. **For `applied`,** ask which resume they sent: the tailored version linked to this job (`list_resume_versions(job_id=...)`), the general one, or a file.
   - If they name a file (a PDF or Word file), record it: `record_sent_document(job_id, path, resume_version_id, sent_on)` with the file's absolute path, the version it came from if they know, and the same date as the status. That's what makes "which exact file did I send?" answerable later.
   - Put which version they sent in the note too.
5. **Call `set_application_status`** with the job's `id`, `occurred_at` and a short note, then show the job's timeline from the result. If the result's `status` differs from what you recorded, a later event already exists: tell the user, using the result's message.

## Never

- Use `delete_job` for a rejection or a withdrawal. Those are statuses worth keeping.
- Change the job's analysis notes, score or posting.
- Change a status the user didn't state.

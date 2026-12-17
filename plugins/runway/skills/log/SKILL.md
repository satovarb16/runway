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
3. **Get the date.** If the user said when ("yesterday", "on Monday"), turn it into a calendar date and repeat it back: "Monday, Dec 14". If they didn't, assume today and say so.
   The timeline line is stamped with today's date, so when the event happened on another day, start the note with the real date: "Applied on 2026-12-14 ...".
4. **For `applied`,** ask which resume they sent. Offer the tailored version linked to this job (`list_resume_versions(job_id=...)`), or the general one. Put the answer in the note.
5. **Call `set_application_status`** with the job's `id` and the note, then show the job's timeline from the result.

## Never

- Use `delete_job` for a rejection or a withdrawal. Those are statuses worth keeping.
- Change the job's analysis notes, score or posting.
- Change a status the user didn't state.

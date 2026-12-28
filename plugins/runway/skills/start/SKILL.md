---
name: start
description: Runway help, setup and status. Use when the user asks for help with Runway, how to start, what Runway can do or what it holds, wants to save or update their general resume or the countries they can work in, or when runway_status says setup is not done.
---

# Runway: start

Runway is the user's job-hunt memory. This skill gets it set up and shows what it holds.

## Steps

1. Call `runway_status`.
2. If `setup.ready` is false, walk through `setup.next_step`, one step at a time:
   - **`save_resume`**: ask for their CV. A file path to a PDF, DOCX or text file is best; pasted text works too.
     Read the file with your own file tools. If you can't read the format, ask them to export it as PDF or paste the text.
     Show a short summary (years of experience, main skills, last two roles) and ask "Is this right?".
     Only after a yes, or if they already asked you to save it, call `save_resume_version` with the full text, a label such as "General v1", and no `parent_id` if it is the first version (otherwise the id of the current general resume).
   - **`declare_countries`**: ask "Which countries can you legally work in without needing visa sponsorship?"
     Call `set_work_authorization` with every country they named, then repeat back the stored names so a misread shows up now.
3. If setup is done, show a short status:
   - the general resume's label and date;
   - the declared countries;
   - job counts by status (skip zeros);
   - three example questions they can ask, such as "What did I apply to last week?", "Which version of my resume went to Stripe?", "What should I follow up on?".
4. End with one line each for the other commands:
   - `/runway:evaluate`: paste a job or share its link to assess it and save it;
   - `/runway:log`: tell Runway what happened ("I applied", "I got an interview");
   - `/runway:review`: what needs a follow-up.

## Updating

- "Update my resume": read the new file, show what changed in a few lines, then save it with `parent_id` set to the current general resume's id. The newest general version is used from then on.
- "Add a country" or "remove a country": `set_work_authorization` with `mode="add"` or `mode="remove"` and just that country, then show the whole list from the result.

## Never

- Analyze or score a job here. If the user pastes a posting, use `/runway:evaluate`.
- Save a resume the user hasn't confirmed.
- Invent skills or experience in the summary.

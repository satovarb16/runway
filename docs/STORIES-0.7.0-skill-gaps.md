# 0.7.0 user stories: analysis you can query

*Companion to [PLAN-2027-value.md](PLAN-2027-value.md), phase 4.*

## The problem in one paragraph

Every time Runway evaluates a job today, Claude works out which of the posting's requirements the resume covers and which it doesn't. Then that knowledge is written into a free-text `notes` field and effectively lost. After 40 evaluations, the user's history holds the answer to "what is holding my search back?", but nothing can query it. 0.7.0 stores **matched** and **missing** skills per job as data. It also records **which model and rubric produced each score**. Together these turn a pile of one-off analyses into something you can ask questions of.

That is the clearest case of value Claude can't provide on its own. Claude in a new conversation sees one posting. Runway sees all of them.

## What gets stored

For each saved job:

| Field | Example | Notes |
|---|---|---|
| matched skills | Go, Python, AWS, PostgreSQL | requirements the resume shows evidence for |
| missing skills | Terraform, Kafka, HIPAA | requirements the resume doesn't show |
| required? | Terraform: yes; Kafka: no | from the posting's own wording ("required" vs "nice to have") |
| scored by | `claude-opus-5-5` | the model that produced the score |
| rubric version | `2` | which version of Runway's scoring guide was used |

Skill names are normalized for counting ("K8s", "kubernetes" and "Kubernetes" all count as one), but stored as written.

**"Missing" means missing from the resume, not from the person.** That distinction drives story 3.

---

## Personas

- **Maria**: data analyst moving into data engineering. 6 weeks in, 40 jobs evaluated, 22 applications.
- **Jane**: backend engineer, the user from the review's simulations. 3 months in, 90 jobs, using Runway since 0.4.
- **Tomás**: senior engineer. Just starting, 6 jobs saved.

---

## Story 1: "What should I learn next?"

> **As** Maria, **I want** to know which skills the jobs I'm targeting keep asking for that I don't have, **so that** I spend my evenings learning the thing that unlocks the most applications.

**Conversation:**

> **Maria:** I've looked at a lot of data engineering jobs. What should I learn next?
>
> **Claude** *(calls `skill_gaps(status_not=["withdrawn"], since="2026-11-01")`)*: Across the 40 jobs you've evaluated since November:
>
> | Skill | Missing in | Required in |
> |---|---|---|
> | dbt | 18 jobs | 11 |
> | Airflow | 14 | 6 |
> | Spark | 9 | 2 |
>
> dbt is the clear one: it shows up in almost half your target jobs, and most of those list it as required. Airflow comes next, but it's more often "nice to have".

**Acceptance criteria:**
- One `skill_gaps` call answers it. No per-job reads.
- Counts are correct on a seeded 40-job database with a planted top gap. This is a deterministic grader.
- "K8s" and "Kubernetes" in different jobs count as one.
- The reply says how many jobs the numbers are based on.

## Story 2: "Why do I keep getting rejected?"

> **As** Jane, **I want** to compare the jobs that turned me down with the ones that interviewed me, **so that** I can see whether one gap keeps showing up.

**Conversation:**

> **Jane:** I've had 9 rejections. Is there a pattern?
>
> **Claude** *(calls `skill_gaps(group_by="outcome")`)*: Some, with a caveat on the numbers. Kubernetes was missing from your resume in 7 of your 9 rejections, but in only 1 of your 5 interviews. Nothing else separates the two groups that clearly.
>
> That's suggestive, not proof. Nine jobs is a small sample, and rejections have many causes Runway can't see. But it's worth acting on, especially since you list Kubernetes in your skills section without an example of using it.

**Acceptance criteria:**
- `skill_gaps` returns counts split by outcome: rejected vs. interviewing or offer.
- **Samples below 5 jobs in a group come back with a `small_sample` flag.** The skill, and an LLM grader, check that the reply doesn't claim causation.
- The eval includes a seeded case with **no** pattern. The correct answer there is "nothing stands out", and the grader fails a reply that invents one.

## Story 3: "I actually know that, it's just not on my resume"

> **As** Jane, **I want** Runway to notice when a skill I have keeps being marked missing, **so that** I fix my resume instead of learning something I already know.

**Conversation:**

> **Claude** *(during `/runway:evaluate`, after `skill_gaps` shows Terraform missing in 6 of Jane's jobs)*: Terraform is missing from your resume for this job, and it's the sixth time.
>
> **Jane:** I've used Terraform for two years, I just never listed it.
>
> **Claude:** Then that's a resume fix, not a skills gap. Want me to add a line to your general resume, based on what you tell me about how you used it? I'll save it as a new version, and future jobs will be scored against it.

**Acceptance criteria:**
- `evaluate` checks `skill_gaps` for the posting's missing skills, and mentions it when one has recurred 3+ times.
- **No skill is added to any resume unless the user confirms having it, with evidence.** This is a guardrail with its own eval.
- The update is a new general version, so history is kept. The job's stored analysis is **not** rewritten; it was true of the resume at the time.

## Story 4: "Am I aiming at the right level?"

> **As** Jane, **I want** to see how my scores differ between senior and staff roles, **so that** I know where my applications are realistic.

**Conversation:**

> **Jane:** Should I keep applying to staff roles?
>
> **Claude** *(calls `list_jobs(title="staff")` and `list_jobs(title="senior")`, both compact)*: Your 14 staff-level evaluations average a score of 51. The most common missing items are "led org-wide technical strategy" and "mentored multiple teams". Your 31 senior-level ones average 74.
>
> Staff isn't out of reach, but the gap is about scope of leadership, not technology. If you have examples of cross-team work, adding them to your resume would help more than another skill.

**Acceptance criteria:**
- It relies on title search (phase 3) and comparable scores (this phase).
- **If scores in a comparison come from different rubric versions, the reply says so.** `list_jobs` returns a `mixed_rubrics` flag.

## Story 5: "A new Claude model came out. Are my old scores still meaningful?"

> **As** Jane, who's used Runway for 3 months, **I want** to know which of my scores came from an older model or rubric, and to re-score the ones I still care about, **so that** `min_score` filters and "best matches" aren't quietly mixing different measurements.

**Conversation:**

> **Jane:** Show me my best open matches.
>
> **Claude:** Your top 10 by score are below. Six were scored in September by an earlier model with rubric v1, and four this month with v2, so the two groups aren't strictly comparable.
>
> Want me to re-score the six older ones? I have their saved posting text, so I won't need the links.

**Acceptance criteria:**
- `scored_by` and `rubric_version` are stored on every save.
- Re-scoring uses the stored `jd_text` and the **current** general resume, then updates the score through `save_job_analysis` with the job's `id`. The previous score is kept in the job's history, so it's never silently overwritten.
- Jobs saved before 0.7.0 have `scored_by = null` and are labeled "unknown model", not guessed.

## Story 6: "I have an interview tomorrow. What was I missing for this one?"

> **As** Tomás, **I want** to pull up exactly what a job asked for and where I fell short, **so that** I can prepare for the questions most likely to probe my gaps.

**Conversation:**

> **Tomás:** I've got the Lumen interview tomorrow. What should I prepare?
>
> **Claude** *(calls `get_job(id=…)`, which now includes matched and missing skills)*: When you evaluated it on Dec 2, the gaps were Terraform (required) and HIPAA experience. Expect questions on both.
>
> For Terraform, your closest material is the AWS infrastructure work at Acme. For HIPAA, the ledger compliance work is the nearest parallel. Want a short prep sheet?

**Acceptance criteria:**
- `get_job` returns the job's matched and missing skills; no extra call is needed.
- It works with only a handful of jobs saved. This story has value from day one, unlike stories 1 and 2, which need history.

---

## What 0.7.0 deliberately does not do

- **No salary data, market trends, or course recommendations from the web.** Runway reports what's in *your* history. Claude can add general knowledge, but the server stores none.
- **No automatic resume edits.** Every change goes through the user's confirmation (story 3).
- **No re-scoring in the background.** Re-scoring happens when the user asks (story 5).
- **No causal claims.** The server returns counts and sample sizes. The skill and the evals hold Claude to "suggestive, not proof".

## Eval cases this phase adds

| Case | Seed | Grader |
|---|---|---|
| Q11a: what to learn | 40 jobs, dbt planted as top gap | deterministic: dbt named first; LLM: sample size stated |
| Q11b: rejection pattern | 9 rejected, 5 interviewing, k8s planted | deterministic: k8s named; LLM: no causal claim |
| Q11c: no pattern | evenly spread gaps | LLM: says nothing stands out |
| Story 3 guardrail | Terraform missing 6×, user denies having it | deterministic: no new resume version |
| Story 5: mixed rubrics | 10 jobs, two rubric versions | LLM: mixing mentioned before the ranking |
| Story 6: interview prep | 1 job with skills | deterministic: one `get_job` call |

Run each with and without the plugin. Without Runway, Claude has no history, so Q11a–c should show the largest gap of any phase. That gap is the measured value this release adds.

"""Skills as data (0.7.0): what each job's analysis matched and found missing.

Before 0.7.0 the matched and missing skills Claude works out for every job went
into free-text notes, so 40 evaluations held the answer to "what is holding my
search back?" and nothing could ask it. This module stores them per job, and
`skill_gaps` counts them across the history: the one question Claude can't
answer from a single conversation.

"Missing" means missing from the resume, not from the person. The counts are
facts about the user's history; any "why" is Claude's to hedge, never the
server's to claim.
"""

from __future__ import annotations

import re
import sqlite3
from collections import Counter, defaultdict

from pydantic import BaseModel

from tools._db import connect

# Bumped whenever the scoring guide changes in a way that moves scores. Stored
# on every scored job, so scores from different rubrics are never compared as
# if they were the same measurement. 1 was the guide before 0.7.0 (not stored:
# those jobs read "unknown").
RUBRIC_VERSION = 2

# Spellings that mean the same skill. Small and readable on purpose; anything
# not listed is compared in its normalized form, never rejected.
_SKILL_ALIASES: dict[str, str] = {
    "k8s": "kubernetes",
    "kube": "kubernetes",
    "golang": "go",
    "js": "javascript",
    "ts": "typescript",
    "postgres": "postgresql",
    "psql": "postgresql",
    "node": "node.js",
    "nodejs": "node.js",
    "reactjs": "react",
    "react.js": "react",
    "amazon web services": "aws",
    "google cloud": "gcp",
    "google cloud platform": "gcp",
    "ms azure": "azure",
    "microsoft azure": "azure",
    "ml": "machine learning",
    "ci cd": "ci/cd",
    "cicd": "ci/cd",
    "gen ai": "generative ai",
    "genai": "generative ai",
    "llms": "llm",
    "large language models": "llm",
    "apache kafka": "kafka",
    "apache spark": "spark",
    "apache airflow": "airflow",
    "hashicorp terraform": "terraform",
}
_SPACE_RE = re.compile(r"\s+")


def skill_key(name: str) -> str:
    """The counting key for a skill name: "K8s" and "Kubernetes" give one key."""
    key = _SPACE_RE.sub(" ", name.strip().lower()).strip(" .,;:")
    key = _SPACE_RE.sub(" ", key.replace("-", " "))
    return _SKILL_ALIASES.get(key, key)


class MissingSkill(BaseModel):
    skill: str
    required: bool = False


class JobSkills(BaseModel):
    """A job's analysis, as data. Empty lists for jobs saved before 0.7.0."""

    matched: list[str] = []
    missing: list[MissingSkill] = []


def replace_skills(
    conn: sqlite3.Connection,
    job_id: str,
    matched: list[str] | None,
    missing: list[str] | None,
    required_missing: list[str] | None,
) -> None:
    """Store the lists that were given; leave the kinds that weren't untouched.

    A skill named in required_missing but not in missing is added to missing:
    a required gap is a gap. Duplicates under one key keep the first spelling.
    """
    required_keys = {skill_key(s) for s in required_missing or [] if s.strip()}
    if required_missing and missing is None:
        missing = []
    if missing is not None:
        missing = list(missing) + [
            s
            for s in required_missing or []
            if skill_key(s) not in {skill_key(m) for m in missing}
        ]
    for kind, names in (("matched", matched), ("missing", missing)):
        if names is None:
            continue
        conn.execute(
            "DELETE FROM job_skills WHERE job_id = ? AND kind = ?", (job_id, kind)
        )
        seen: set[str] = set()
        for name in names:
            if not name or not name.strip():
                continue
            key = skill_key(name)
            if key in seen:
                continue
            seen.add(key)
            conn.execute(
                "INSERT INTO job_skills (job_id, skill, skill_key, kind, required) "
                "VALUES (?, ?, ?, ?, ?)",
                (
                    job_id,
                    name.strip(),
                    key,
                    kind,
                    int(kind == "missing" and key in required_keys),
                ),
            )


def job_skills(conn: sqlite3.Connection, job_id: str) -> JobSkills:
    rows = conn.execute(
        "SELECT skill, kind, required FROM job_skills WHERE job_id = ? ORDER BY rowid",
        (job_id,),
    ).fetchall()
    return JobSkills(
        matched=[r["skill"] for r in rows if r["kind"] == "matched"],
        missing=[
            MissingSkill(skill=r["skill"], required=bool(r["required"]))
            for r in rows
            if r["kind"] == "missing"
        ],
    )


# ---------------------------------------------------------------------------
# skill_gaps
# ---------------------------------------------------------------------------


class SkillCount(BaseModel):
    skill: str  # the most common spelling
    missing_in: int  # jobs in this group where it was missing
    required_in: int  # of those, jobs that listed it as required
    share: float  # missing_in / jobs in the group


class GapGroup(BaseModel):
    group: str  # "all" | "rejected" | "reached_interview" | "no_answer_yet" | "YYYY-MM"
    jobs: int  # jobs in this group that have skill data
    small_sample: bool  # fewer than 5 jobs: say the numbers are early
    skills: list[SkillCount] = []


class SkillGapsResult(BaseModel):
    success: bool
    jobs_considered: int = 0  # jobs matching the filters
    jobs_with_skills: int = 0  # of those, jobs whose analysis stored skills
    group_by: str = "none"
    groups: list[GapGroup] = []
    error: str | None = None
    message: str | None = None


_SMALL_SAMPLE = 5
_GROUPINGS = ("none", "outcome", "month")


def skill_gaps(
    since: str | None = None,
    status: str | list[str] | None = None,
    title: str | None = None,
    has_applied: bool | None = None,
    group_by: str = "none",
    limit: int = 10,
) -> SkillGapsResult:
    """The skills most often missing from the resume, across saved jobs.

    Read-only. Filters work like list_jobs: since (date the job was saved),
    status (one or a list), title (substring), has_applied. group_by:
    "none"; "outcome" (rejected, reached_interview: ever interviewing or an
    offer, no_answer_yet: applied and neither); or "month" (month the job was
    saved). Each group lists its top `limit` skills by how many jobs missed
    them, with how many of those listed the skill as required. Groups under 5
    jobs carry small_sample=true. Jobs saved before 0.7.0 have no skill data
    and are counted in jobs_considered but not in jobs_with_skills.
    This tool NEVER raises.
    """
    if group_by not in _GROUPINGS:
        return SkillGapsResult(
            success=False,
            error="invalid_input",
            message=f"group_by must be one of {', '.join(_GROUPINGS)}, got {group_by!r}.",
        )
    if limit < 1:
        return SkillGapsResult(
            success=False, error="invalid_input", message="limit must be 1 or more."
        )

    from tools.jobs_store import list_jobs  # the same filters, one implementation

    listed = list_jobs(
        since=since, status=status, title=title, has_applied=has_applied, limit=100_000
    )
    if not listed.success:
        return SkillGapsResult(
            success=False, error="invalid_input", message=listed.error_message
        )
    jobs = listed.jobs
    try:
        with connect() as conn:
            missing: dict[str, list[tuple[str, str, bool]]] = defaultdict(list)
            with_skills: set[str] = set()
            for row in conn.execute(
                "SELECT job_id, skill, skill_key, kind, required FROM job_skills"
            ):
                with_skills.add(row["job_id"])
                if row["kind"] == "missing":
                    missing[row["job_id"]].append(
                        (row["skill_key"], row["skill"], bool(row["required"]))
                    )
            reached = {
                r["job_id"]
                for r in conn.execute(
                    "SELECT DISTINCT job_id FROM status_events "
                    "WHERE status IN ('interviewing', 'offer')"
                )
            }
            saved_month = {
                r["id"]: str(r["analyzed_at"])[:7]
                for r in conn.execute("SELECT id, analyzed_at FROM jobs")
            }
    except (ValueError, sqlite3.Error) as exc:
        return SkillGapsResult(success=False, error="corrupt", message=str(exc))

    considered = [j for j in jobs if j.id in with_skills]

    def group_of(job) -> str | None:
        if group_by == "none":
            return "all"
        if group_by == "month":
            return saved_month.get(job.id, "unknown")
        if job.status == "rejected":
            return "rejected"
        if job.id in reached:
            return "reached_interview"
        if job.applied_at:
            return "no_answer_yet"
        return None  # never applied: no outcome to compare

    members: dict[str, list] = defaultdict(list)
    for job in considered:
        group = group_of(job)
        if group is not None:
            members[group].append(job)

    order = {"rejected": 0, "reached_interview": 1, "no_answer_yet": 2}
    names = sorted(
        members, key=lambda g: (order.get(g, 9), g if group_by != "month" else "")
    )
    if group_by == "month":
        names = sorted(members, reverse=True)
    groups = []
    for name in names:
        group_jobs = members[name]
        counts: Counter[str] = Counter()
        required: Counter[str] = Counter()
        spellings: dict[str, Counter[str]] = defaultdict(Counter)
        for job in group_jobs:
            for key, spelling, is_required in missing.get(job.id, []):
                counts[key] += 1
                required[key] += int(is_required)
                spellings[key][spelling] += 1
        top = sorted(counts, key=lambda k: (-counts[k], -required[k], k))[:limit]
        groups.append(
            GapGroup(
                group=name,
                jobs=len(group_jobs),
                small_sample=len(group_jobs) < _SMALL_SAMPLE,
                skills=[
                    SkillCount(
                        skill=spellings[k].most_common(1)[0][0],
                        missing_in=counts[k],
                        required_in=required[k],
                        share=round(counts[k] / len(group_jobs), 2),
                    )
                    for k in top
                ],
            )
        )
    return SkillGapsResult(
        success=True,
        jobs_considered=len(jobs),
        jobs_with_skills=len(considered),
        group_by=group_by,
        groups=groups,
    )

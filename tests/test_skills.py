"""Skills as data and comparable scores (0.7.0)."""

from __future__ import annotations

import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from tools._db import connect
from tools.analyze import analyze_job
from tools.jobs_store import (
    delete_job,
    get_job,
    list_jobs,
    save_job_analysis,
    set_application_status,
)
from tools.resumes import save_resume_version
from tools.skills import RUBRIC_VERSION, skill_gaps, skill_key
from tools.work_auth import set_work_authorization

_FIXTURE_040 = Path(__file__).parent / "fixtures" / "runway-0.4.0.db"


def _ago(days: int) -> str:
    return (datetime.now(timezone.utc).date() - timedelta(days=days)).isoformat()


_n = 0


def _job(missing=(), matched=("Python",), required=(), title="Backend Engineer", **kw):
    global _n
    _n += 1
    args = {
        "title": title,
        "company": f"Co {_n}",
        "country": "US",
        "url": f"https://jobs.test/{_n}",
        "score": 60,
        "recommendation": "CONSIDER",
        "matched_skills": list(matched),
        "missing_skills": list(missing),
        "required_missing": list(required),
        "scored_by": "claude-test",
    }
    args.update(kw)
    result = save_job_analysis(**args)
    assert result.success, result.message
    return result.id


# --- normalization ----------------------------------------------------------------


@pytest.mark.parametrize(
    "a, b",
    [
        ("K8s", "Kubernetes"),
        ("kubernetes ", "KUBERNETES"),
        ("Golang", "Go"),
        ("Postgres", "PostgreSQL"),
        ("CI-CD", "CI/CD"),
        ("Node.js", "nodejs"),
        ("Amazon Web Services", "AWS"),
        ("Apache Kafka", "Kafka"),
    ],
)
def test_spellings_of_one_skill_share_a_key(a, b):
    assert skill_key(a) == skill_key(b)


def test_different_skills_keep_different_keys():
    assert skill_key("Java") != skill_key("JavaScript")
    assert skill_key("Go") != skill_key("Google Cloud")


# --- storage ------------------------------------------------------------------------


def test_skills_are_stored_as_written_and_returned_by_get_job(db_path):
    job = _job(
        missing=["Terraform", "Kafka"], matched=["Go", "AWS"], required=["Terraform"]
    )
    skills = get_job(id=job).skills
    assert skills.matched == ["Go", "AWS"]
    assert [(m.skill, m.required) for m in skills.missing] == [
        ("Terraform", True),
        ("Kafka", False),
    ]


def test_a_required_skill_not_listed_as_missing_is_added(db_path):
    job = _job(missing=["Kafka"], required=["HIPAA"])
    assert {(m.skill, m.required) for m in get_job(id=job).skills.missing} == {
        ("Kafka", False),
        ("HIPAA", True),
    }


def test_two_spellings_in_one_job_are_stored_once(db_path):
    job = _job(missing=["K8s", "Kubernetes"])
    assert [m.skill for m in get_job(id=job).skills.missing] == ["K8s"]


def test_omitted_lists_are_kept_and_given_lists_replace(db_path):
    job = _job(missing=["Terraform"], matched=["Go"])
    save_job_analysis(
        title="Backend Engineer", company="x", country="US", id=job, notes="n"
    )
    assert [m.skill for m in get_job(id=job).skills.missing] == ["Terraform"]
    save_job_analysis(
        title="Backend Engineer",
        company="x",
        country="US",
        id=job,
        missing_skills=["Kafka"],
    )
    skills = get_job(id=job).skills
    assert [m.skill for m in skills.missing] == ["Kafka"]
    assert skills.matched == ["Go"]


def test_deleting_a_job_removes_its_skills_and_score_history(db_path):
    job = _job(missing=["Terraform"])
    assert delete_job(id=job).success
    with connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM job_skills").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM score_history").fetchone()[0] == 0


# --- skill_gaps -----------------------------------------------------------------------


def test_the_planted_top_gap_comes_first_and_spellings_count_as_one(db_path):
    for n in range(40):
        missing = ["Airflow"] if n % 3 == 0 else []
        if n < 18:
            missing.append("dbt" if n % 2 else "DBT")  # two spellings, one skill
        if n < 9:
            missing.append("Spark")
        _job(missing=missing, required=["dbt"] if n < 11 else [])
    result = skill_gaps()
    assert result.success and result.jobs_with_skills == 40
    (group,) = result.groups
    assert group.group == "all" and group.jobs == 40 and group.small_sample is False
    top = group.skills[0]
    assert (top.skill.lower(), top.missing_in, top.required_in) == ("dbt", 18, 11)
    assert [s.skill for s in group.skills[:3]] == [top.skill, "Airflow", "Spark"]
    assert top.share == 0.45


def test_outcome_groups_compare_rejections_with_interviews(db_path):
    rejected, interviewed = [], []
    for n in range(9):
        job = _job(missing=["Kubernetes" if n < 7 else "Kafka", "Terraform"])
        set_application_status(status="applied", id=job, occurred_at=_ago(30))
        set_application_status(status="rejected", id=job, occurred_at=_ago(20))
        rejected.append(job)
    for n in range(5):
        job = _job(missing=["K8s" if n < 1 else "Rust", "Terraform"])
        set_application_status(status="applied", id=job, occurred_at=_ago(30))
        set_application_status(status="interviewing", id=job, occurred_at=_ago(10))
        interviewed.append(job)
    _job(missing=["Kubernetes"])  # never applied: no outcome to compare
    result = skill_gaps(group_by="outcome")
    groups = {g.group: g for g in result.groups}
    assert set(groups) == {"rejected", "reached_interview"}
    assert groups["rejected"].jobs == 9 and groups["rejected"].small_sample is False
    assert (
        groups["reached_interview"].jobs == 5
        and groups["reached_interview"].small_sample is False
    )
    k8s = {
        g: next(s for s in groups[g].skills if s.skill.lower() in ("kubernetes", "k8s"))
        for g in groups
    }
    assert k8s["rejected"].missing_in == 7 and k8s["reached_interview"].missing_in == 1


def test_small_groups_are_flagged(db_path):
    for _ in range(3):
        job = _job(missing=["Terraform"])
        set_application_status(status="applied", id=job, occurred_at=_ago(5))
    (group,) = skill_gaps(group_by="outcome").groups
    assert (
        group.group == "no_answer_yet"
        and group.jobs == 3
        and group.small_sample is True
    )


def test_month_groups_newest_first(db_path):
    old = _job(missing=["Terraform"])
    with connect(write=True) as conn:
        conn.execute(
            "UPDATE jobs SET analyzed_at = '2026-10-03T10:00:00+00:00' WHERE id = ?",
            (old,),
        )
    _job(missing=["Kafka"])
    groups = skill_gaps(group_by="month").groups
    assert [g.group for g in groups][-1] == "2026-10"
    assert groups[-1].skills[0].skill == "Terraform"


def test_filters_narrow_the_jobs_and_jobs_without_skills_are_counted_apart(db_path):
    _job(missing=["Leadership"], title="Staff Engineer")
    _job(missing=["Terraform"], title="Senior Engineer")
    save_job_analysis(
        title="Staff Engineer", company="Old", country="US", url="https://o.test"
    )
    result = skill_gaps(title="staff")
    assert (result.jobs_considered, result.jobs_with_skills) == (2, 1)
    assert [s.skill for s in result.groups[0].skills] == ["Leadership"]


@pytest.mark.parametrize(
    "kwargs", [{"group_by": "company"}, {"limit": 0}, {"status": "maybe"}]
)
def test_bad_arguments_are_refused(db_path, kwargs):
    result = skill_gaps(**kwargs)
    assert not result.success and result.error == "invalid_input"


# --- comparable scores ---------------------------------------------------------------


def test_every_score_is_stored_with_its_model_and_rubric(db_path):
    job = _job()
    record = get_job(id=job)
    assert (record.job.scored_by, record.job.rubric_version) == (
        "claude-test",
        RUBRIC_VERSION,
    )
    assert [(h.score, h.scored_by) for h in record.score_history] == [
        (60, "claude-test")
    ]


def test_rescoring_keeps_the_earlier_score(db_path):
    job = _job()
    save_job_analysis(
        title="Backend Engineer",
        company="x",
        country="US",
        id=job,
        score=81,
        recommendation="APPLY",
        scored_by="claude-newer",
    )
    record = get_job(id=job)
    assert record.job.score == 81 and record.job.scored_by == "claude-newer"
    assert [(h.score, h.scored_by) for h in record.score_history] == [
        (60, "claude-test"),
        (81, "claude-newer"),
    ]


def test_an_update_without_a_score_leaves_scoring_alone(db_path):
    job = _job()
    save_job_analysis(
        title="Backend Engineer", company="x", country="US", id=job, notes="later"
    )
    record = get_job(id=job)
    assert record.job.scored_by == "claude-test" and len(record.score_history) == 1


def test_mixed_rubrics_are_flagged(db_path):
    a = _job()
    _job()
    assert list_jobs().mixed_rubrics is False
    with connect(write=True) as conn:
        conn.execute(
            "UPDATE jobs SET rubric_version = NULL, scored_by = NULL WHERE id = ?", (a,)
        )
    assert list_jobs().mixed_rubrics is True


def test_the_scoring_guide_names_its_rubric_version(db_path):
    save_resume_version(content="cv", label="General")
    set_work_authorization(countries=["United States"])
    guide = analyze_job(title="t", company="c", country="US").scoring_guide
    assert guide.rubric_version == RUBRIC_VERSION
    assert "missing_skills" in guide.instructions and "scored_by" in guide.instructions


def test_scores_from_before_070_are_kept_as_unknown(db_path):
    shutil.copyfile(_FIXTURE_040, db_path)
    (job,) = list_jobs(fields="full").jobs
    history = get_job(id=job.id).score_history
    if job.score is not None:
        assert [(h.score, h.scored_by, h.rubric_version) for h in history] == [
            (job.score, None, None)
        ]
    assert job.rubric_version is None and get_job(id=job.id).skills.missing == []

"""Data you can trust (0.6.0): valid values, one record per posting, duplicate hints."""

from __future__ import annotations

import shutil
import sqlite3
from pathlib import Path

import pytest

from tools._urls import url_key
from tools.jobs_store import (
    delete_job,
    get_job,
    list_jobs,
    save_job_analysis,
    set_application_status,
)

_FIXTURE_040 = Path(__file__).parent / "fixtures" / "runway-0.4.0.db"


@pytest.mark.parametrize(
    "a, b",
    [
        ("https://jobs.ashbyhq.com/acme/7c1e", "https://jobs.ashbyhq.com/acme/7c1e/"),
        (
            "https://jobs.ashbyhq.com/acme/7c1e",
            "http://www.JOBS.ashbyhq.com/acme/7c1e#apply",
        ),
        (
            "https://boards.greenhouse.io/acme/jobs/123",
            "https://boards.greenhouse.io/acme/jobs/123?gh_src=abc&utm_source=linkedin",
        ),
        (
            "https://jobs.lever.co/acme/9f2",
            "https://jobs.lever.co/acme/9f2?lever-source=LinkedIn&ref=x",
        ),
        (
            "https://www.linkedin.com/jobs/view/4012345678",
            "https://www.linkedin.com/jobs/view/senior-engineer-at-acme-4012345678/?trk=abc",
        ),
        (
            "https://www.linkedin.com/jobs/view/4012345678",
            "https://www.linkedin.com/jobs/search/?currentJobId=4012345678&keywords=go",
        ),
    ],
)
def test_links_to_one_posting_share_a_key(a, b):
    assert url_key(a) == url_key(b)


@pytest.mark.parametrize(
    "a, b",
    [
        ("https://acme.com/jobs/1", "https://acme.com/jobs/2"),
        ("https://acme.com/careers?id=1", "https://acme.com/careers?id=2"),
        ("https://acme.com/Jobs/A", "https://acme.com/jobs/a"),  # path case is kept
    ],
)
def test_different_postings_keep_different_keys(a, b):
    assert url_key(a) != url_key(b)


def _save(**kw):
    args = {"title": "Backend Engineer", "company": "Acme", "country": "US"}
    args.update(kw)
    return save_job_analysis(**args)


def test_a_tracking_link_updates_the_saved_job_and_keeps_its_clean_url(db_path):
    first = _save(url="https://jobs.lever.co/acme/9f2", score=60)
    again = _save(url="https://jobs.lever.co/acme/9f2?lever-source=LinkedIn", score=75)
    assert again.updated is True and again.id == first.id
    assert again.url == "https://jobs.lever.co/acme/9f2"
    assert list_jobs().total == 1


def test_every_url_lookup_finds_the_posting_by_any_of_its_links(db_path):
    job = _save(url="https://www.linkedin.com/jobs/view/4012345678")
    other_link = "https://www.linkedin.com/jobs/view/backend-at-acme-4012345678/?trk=x"
    assert get_job(url=other_link).job.id == job.id
    assert set_application_status(status="applied", url=other_link).id == job.id


def test_moving_a_url_onto_another_job_is_refused(db_path):
    a = _save(url="https://acme.com/jobs/1")
    b = _save(url="https://acme.com/jobs/2", title="Other")
    clash = _save(id=b.id, url="https://acme.com/jobs/1/?utm_source=x", title="Other")
    assert not clash.success and clash.error == "duplicate_url"
    assert a.id in clash.message


def test_delete_by_url_prefers_the_exact_link(db_path):
    """Two jobs sharing a key can only exist from before 0.6.0; exact wins."""
    a = _save(url="https://acme.com/jobs/1")
    b = _save(url="https://acme.com/jobs/1-copy", title="Copy")
    from tools._db import connect

    with connect(write=True) as conn:  # simulate a pre-0.6.0 pair
        conn.execute(
            "UPDATE jobs SET url = ?, url_key = ? WHERE id = ?",
            ("https://acme.com/jobs/1/", url_key("https://acme.com/jobs/1"), b.id),
        )
    assert delete_job(url="https://acme.com/jobs/1/").id == b.id
    assert get_job(id=a.id).success


@pytest.mark.parametrize("score", [250, -1, 101, True])
def test_score_outside_0_to_100_is_refused(db_path, score):
    result = _save(url="https://acme.com/j", score=score)
    assert not result.success and result.error == "invalid_input"
    assert list_jobs().total == 0


def test_recommendation_is_one_of_three_and_case_is_ignored(db_path):
    assert not _save(url="https://acme.com/a", recommendation="DEFINITELY").success
    saved = _save(url="https://acme.com/b", recommendation="apply")
    assert get_job(id=saved.id).job.recommendation == "APPLY"


def test_same_company_and_title_under_another_link_is_flagged(db_path):
    first = _save(
        url="https://boards.greenhouse.io/datadog/jobs/1",
        company="Datadog, Inc.",
        title="Senior Backend Engineer",
    )
    second = _save(
        url="https://careers.datadoghq.com/detail/1",
        company="datadog",
        title="Senior Backend  Engineer",
    )
    assert second.success and second.possible_duplicate_id == first.id
    assert "same company and title" in second.message
    assert list_jobs().total == 2  # flagged, never merged


def test_status_values_ignore_case(db_path):
    job = _save(url="https://acme.com/j")
    assert set_application_status(status="Applied", id=job.id).status == "applied"
    assert list_jobs(status="APPLIED").total == 1


def test_upgrading_a_040_database_fills_url_keys(db_path):
    shutil.copyfile(_FIXTURE_040, db_path)
    (job,) = list_jobs(fields="full").jobs
    raw = sqlite3.connect(db_path)
    (key,) = raw.execute("SELECT url_key FROM jobs WHERE id = ?", (job.id,)).fetchone()
    raw.close()
    assert key == url_key(job.url)

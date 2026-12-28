"""Work authorization you can read and change, and matching real postings (0.6.0)."""

from __future__ import annotations

import pytest

from tools._country import classify_location
from tools._db import connect
from tools.analyze import analyze_job
from tools.resumes import save_resume_version
from tools.work_auth import (
    _check_work_authorization,
    _declared_authorizations,
    get_work_authorization,
    set_work_authorization,
)


def _declare(*countries: str):
    set_work_authorization(countries=list(countries))
    with connect() as conn:
        return _declared_authorizations(conn)


# --- the review's table (docs/REVIEW-2026-12.md): US and Germany declared ------------

_REVIEW_TABLE = [
    ("USA", "authorized"),
    ("U.S.A.", "authorized"),
    ("Berlin, Germany", "authorized"),  # warned in 0.4.0
    ("Deutschland", "authorized"),  # warned in 0.4.0
    ("America", "authorized"),  # warned in 0.4.0
    ("Remote (US)", "authorized"),  # warned in 0.4.0
    ("Remote - US only", "authorized"),  # warned in 0.4.0
    ("New York, NY", "authorized"),  # warned in 0.4.0
    ("United States or Canada", "authorized"),  # warned in 0.4.0
    ("EMEA", "region"),  # warned in 0.4.0
    ("Remote", "region"),  # warned in 0.4.0
]


@pytest.mark.parametrize("posting, expected", _REVIEW_TABLE)
def test_the_review_table_no_longer_warns_falsely(db_path, posting, expected):
    declared = _declare("US", "Germany")
    assert _check_work_authorization(posting, declared).status == expected


@pytest.mark.parametrize(
    "posting, expected",
    [
        ("Toronto, Canada", "warned"),
        ("Canada", "warned"),
        ("München, Deutschland", "authorized"),
        ("Remote, Europe", "region"),
        ("EMEA (Remote)", "region"),
        ("US/Canada", "authorized"),
        ("", "undetermined"),
        ("...", "undetermined"),
        ("Trinidad and Tobago", "warned"),  # "and" never splits a name
    ],
)
def test_more_real_postings(db_path, posting, expected):
    declared = _declare("US", "Germany")
    assert _check_work_authorization(posting, declared).status == expected


def test_a_region_warning_names_the_region_and_the_declared_countries(db_path):
    check = _check_work_authorization("Remote, EMEA", _declare("US", "Germany"))
    assert check.status == "region"
    assert "EMEA" in check.warning and "US, Germany" in check.warning


def test_a_list_is_authorized_if_any_country_is(db_path):
    declared = _declare("Germany")
    assert (
        _check_work_authorization(["Canada", "Germany"], declared).status
        == "authorized"
    )
    warned = _check_work_authorization(["Canada", "Mexico"], declared)
    assert warned.status == "warned" and "Canada" in warned.warning
    assert _check_work_authorization(["Canada", "EMEA"], declared).status == "region"


def test_accents_and_case_are_ignored():
    assert (
        classify_location("México")
        == classify_location("MEXICO")
        == ("country", "MEXICO")
    )
    assert classify_location("Österreich") == ("country", "AUSTRIA")


def test_a_state_needs_a_comma_before_it():
    assert classify_location("Austin, TX") == ("country", "UNITED STATES")
    assert classify_location("CA") == ("country", "CA")  # not California
    assert classify_location("Georgia") == ("country", "GEORGIA")  # the country


def test_analyze_job_takes_a_list(db_path):
    save_resume_version(content="cv", label="General")
    set_work_authorization(countries=["Canada"])
    result = analyze_job(title="t", company="c", country=["United States", "Canada"])
    assert result.error is None
    assert result.work_authorization.status == "authorized"
    assert result.extracted.country == ["United States", "Canada"]


# --- add, remove, read ---------------------------------------------------------------


def test_add_keeps_what_was_declared(db_path):
    set_work_authorization(countries=["United States"])
    result = set_work_authorization(countries=["Canada"], mode="add")
    assert result.success
    assert result.countries_raw == ["United States", "Canada"]
    assert result.added == ["Canada"]


def test_add_of_a_declared_country_changes_nothing(db_path):
    set_work_authorization(countries=["United States"])
    result = set_work_authorization(countries=["USA"], mode="add")
    assert result.countries_raw == ["United States"] and result.added == []


def test_add_on_a_never_declared_store_is_a_first_declaration(db_path):
    assert get_work_authorization().declared is False
    set_work_authorization(countries=["Canada"], mode="add")
    assert [c.raw for c in get_work_authorization().countries] == ["Canada"]


def test_remove_takes_out_only_what_was_named(db_path):
    set_work_authorization(countries=["United States", "Germany", "Canada"])
    result = set_work_authorization(countries=["Deutschland"], mode="remove")
    assert result.countries_raw == ["United States", "Canada"]
    assert result.removed == ["Germany"]


def test_remove_of_an_undeclared_country_is_reported(db_path):
    set_work_authorization(countries=["United States"])
    result = set_work_authorization(countries=["France"], mode="remove")
    assert result.success
    assert result.not_declared == ["France"]
    assert "France" in result.message
    assert result.countries_raw == ["United States"]


def test_removing_the_last_country_leaves_a_declared_empty_list(db_path):
    set_work_authorization(countries=["United States"])
    set_work_authorization(countries=["US"], mode="remove")
    read = get_work_authorization()
    assert read.declared is True and read.countries == []


@pytest.mark.parametrize(
    "kwargs", [{"countries": ["US"], "mode": "merge"}, {"countries": [], "mode": "add"}]
)
def test_bad_mode_use_is_refused(db_path, kwargs):
    result = set_work_authorization(**kwargs)
    assert not result.success and result.error == "invalid_input"


def test_get_returns_raw_names_and_the_date(db_path):
    set_work_authorization(countries=["USA", "Deutschland"])
    read = get_work_authorization()
    assert read.declared is True
    assert [c.raw for c in read.countries] == ["USA", "Deutschland"]
    assert [c.canonical for c in read.countries] == ["UNITED STATES", "GERMANY"]
    assert read.declared_at


def test_a_declaration_stored_before_the_new_table_matches_now(db_path):
    """Raw text is re-read on every check, so old declarations benefit too."""
    set_work_authorization(countries=["Deutschland"])
    with connect(write=True) as conn:
        conn.execute(
            "UPDATE work_authorizations SET country_canonical = 'DEUTSCHLAND' "
            "WHERE country_raw = 'Deutschland'"
        )
        declared = _declared_authorizations(conn)
    assert _check_work_authorization("Germany", declared).status == "authorized"

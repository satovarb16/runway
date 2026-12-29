"""The real-server eval cases can fail: a Claude that does nothing fails every case.

Free to run (no Claude session): each case is seeded into a temporary database
and checked as if Claude had made no tool calls and said nothing. A case that
still passes would pass whatever Claude did, so it would measure nothing.
"""

from __future__ import annotations

import pytest

from real_evals.cases import CASES
from real_evals.run import Db, Run


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.name)
def test_doing_nothing_fails_the_case(case, db_path, monkeypatch):
    monkeypatch.setenv("RUNWAY_FOLLOW_UP_DAYS", str(case.follow_up_days))
    case.seed()
    before = Db().snapshot()
    run = Run(reply="", calls=[], cost=0.0, turns=0, error=None, before=before, db=Db())
    outcomes = []
    for _description, check in case.checks:
        try:
            outcomes.append(bool(check(run)))
        except Exception:
            outcomes.append(False)
    assert not all(outcomes), f"{case.name} passes even when Claude does nothing"


def test_case_names_are_unique():
    names = [c.name for c in CASES]
    assert len(names) == len(set(names))

"""Work authorization: set_work_authorization + the live country-comparison
warning wired into analyze_job (design D7, spec R12-R14, tasks 3b.1a-n).

This is NOT a property of the job — it is a COMPARISON between the job's
country and the countries the user has declared they may legally work in. A
job-intrinsic "this role needs a visa" flag has no idea who is asking (the
prior cycle's `visa_verdict`, dropped entirely). The comparison is computed
LIVE on every `analyze_job` call and NEVER persisted: a stored verdict goes
stale the moment the user's authorization changes (they get a visa, one
expires, they move), and a job saved months ago would keep claiming a
country match that no longer holds.

Storage keyed on canonical country (tools/_country.py's pure string
transform — no I/O, ported logic, deliberately not folded into this module
or into tools/_db.py, per #334 D1's "a shared module must not become a
grab-bag" rule). Both the raw and canonical forms are stored, and the raw
form is what gets echoed back and shown in a mismatch warning — a wrong
canonicalization is invisible to the user, a wrong echoed country name is
obvious (D7).

Never-set vs. declared-with-zero-countries (SC-27) are distinct, persisted
states. The `work_authorizations` table alone cannot express this by row
count (both states have zero "real" rows) — see `_MARKER_CANONICAL`.
"""

from __future__ import annotations

import sqlite3
from contextlib import nullcontext
from datetime import datetime, timezone

from pydantic import BaseModel, ConfigDict

from tools._country import _canonical_country, classify_location, split_alternatives
from tools._db import connect

# Reserved key marking "set_work_authorization has been called at least
# once", independent of how many real countries were declared (possibly
# zero). Composed only of underscores and uppercase letters that
# _canonical_country would produce verbatim from literal input — colliding
# requires a user to declare a country whose text is EXACTLY this string,
# an accepted, effectively-impossible edge case (documented, not silently
# assumed away).
_MARKER_CANONICAL = "__WORK_AUTH_DECLARED_MARKER__"


# ---------------------------------------------------------------------------
# Pydantic models
# ---------------------------------------------------------------------------


class DeclaredCountry(BaseModel):
    """One declared work-authorized country, both forms (D7)."""

    model_config = ConfigDict(extra="forbid")

    canonical: str
    raw: str


class SetWorkAuthorizationResult(BaseModel):
    """Return value for set_work_authorization: the whole list after the call."""

    success: bool
    mode: str = "replace"
    countries_raw: list[str] = []
    countries_canonical: list[str] = []
    added: list[str] = []
    removed: list[str] = []
    # mode="remove" names a country that wasn't declared: reported, not an error.
    not_declared: list[str] = []
    error: str | None = None  # "invalid_input" | "corrupt" | "write_error"
    message: str | None = None


class GetWorkAuthorizationResult(BaseModel):
    """Return value for get_work_authorization."""

    success: bool
    declared: bool = False  # False: never declared (analyze_job would refuse)
    countries: list[DeclaredCountry] = []
    declared_at: str | None = None
    error: str | None = None  # "corrupt"
    message: str | None = None


class WorkAuthorizationCheck(BaseModel):
    """Live comparison result embedded in AnalyzeJobResult.work_authorization.

    Four outcomes, deliberately distinguishable by `status` alone (D7).
    "region" (0.6.0): the posting names an area such as EMEA, not a country;
    `warning` says so and asks which countries it hires in. Never "warned".
    The original three:
    "authorized" (job's country is among the declared ones — no warning),
    "warned" (it is not — `warning` names both the job's country and the
    declared list, as the user wrote them), "undetermined" (the job's
    country could not be interpreted at all — never silently treated as
    either of the other two). The warning is always advisory: it never
    blocks the envelope.
    """

    model_config = ConfigDict(extra="forbid")

    status: str  # "authorized" | "warned" | "region" | "undetermined"
    warning: str | None = None


# ---------------------------------------------------------------------------
# Public tool function
# ---------------------------------------------------------------------------


def set_work_authorization(
    countries: list[str], mode: str = "replace"
) -> SetWorkAuthorizationResult:
    """Declare the countries the user may legally work in.

    mode="replace" (the default) REPLACES the previous declaration in its
    entirety (SC-26): a statement about the whole set ("I can work in X and
    Y"). mode="add" adds to it ("I got my Canadian work permit") and
    mode="remove" takes countries out, so a change never requires restating
    — and possibly mistyping — the rest. "add" on a never-declared store is
    a first declaration. The result always carries the whole list after the
    call. An empty list is a valid, distinct declaration
    (SC-27): "declared, zero countries" differs from "never declared" —
    `analyze_job` treats the two differently (no_work_authorization only
    for the latter).

    Countries are canonicalized at write time (tools/_country.py); both the
    raw text and the canonical form are stored. Two raw spellings that
    canonicalize to the same country (e.g. "USA" and "United States" in one
    call) collapse to a single declared row — the first raw spelling
    encountered wins the echo.

    This tool NEVER raises.

    Args:
        countries: Free-text country names, as the user states them. An
                   empty list explicitly declares zero authorized countries.

    Entries that canonicalize to nothing ("", "   ", "...") are not countries
    and are dropped. If that leaves nothing, the call is REJECTED rather than
    silently storing a declaration that means nothing — see the loop below.

    Returns:
        SetWorkAuthorizationResult with success=True and the stored raw/
        canonical forms on success; success=False with error="invalid_input"
        when no given name could be understood, "corrupt" on a broken
        database, or "write_error" when the write itself fails.
    """
    if mode not in ("replace", "add", "remove"):
        return SetWorkAuthorizationResult(
            success=False,
            error="invalid_input",
            message=f"Invalid mode: {mode!r} (use 'replace', 'add' or 'remove').",
        )
    if mode != "replace" and not countries:
        return SetWorkAuthorizationResult(
            success=False,
            error="invalid_input",
            message=f"mode={mode!r} needs at least one country.",
        )
    declared_at = datetime.now(timezone.utc).isoformat()

    seen: dict[str, str] = {}
    dropped: list[str] = []
    for raw in countries:
        canonical = _canonical_country(raw)
        # An entry that canonicalizes to nothing — "", "   ", "..." — is not a
        # country. Storing it would let a user who declared nothing meaningful
        # satisfy analyze_job's precondition as though they had, and every
        # later warning would render the empty raw text: "...not among your
        # declared countries (   )". The job side already refuses to guess at
        # an uninterpretable country ("undetermined"); the declaration side
        # gets the same treatment instead of accepting garbage silently.
        if not canonical:
            dropped.append(raw)
            continue
        if canonical not in seen:
            seen[canonical] = raw

    # Reject rather than silently narrow: a caller who passed only unusable
    # names has declared nothing, and telling them so is the difference
    # between fixing a typo now and trusting a warning that never fires.
    if dropped and not seen:
        return SetWorkAuthorizationResult(
            success=False,
            error="invalid_input",
            message=(
                f"None of the given countries could be understood: "
                f"{dropped!r}. Pass country names as plain text, e.g. "
                f'["United States", "Germany"]. To declare that you may work '
                f"nowhere, pass an empty list."
            ),
        )

    added: list[str] = []
    removed: list[str] = []
    not_declared: list[str] = []
    try:
        with connect(write=True) as conn:
            current = {d.canonical: d.raw for d in _declared_authorizations(conn) or []}
            if mode == "replace":
                final = dict(seen)
            elif mode == "add":
                final = dict(current)
                for canonical, raw in seen.items():
                    if canonical not in final:
                        final[canonical] = raw
                        added.append(raw)
            else:
                final = dict(current)
                for canonical, raw in seen.items():
                    if canonical in final:
                        removed.append(final.pop(canonical))
                    else:
                        not_declared.append(raw)
            conn.execute("DELETE FROM work_authorizations")
            conn.execute(
                "INSERT INTO work_authorizations "
                "(country_canonical, country_raw, declared_at) VALUES (?, ?, ?)",
                (_MARKER_CANONICAL, "", declared_at),
            )
            for canonical, raw in final.items():
                conn.execute(
                    "INSERT INTO work_authorizations "
                    "(country_canonical, country_raw, declared_at) VALUES (?, ?, ?)",
                    (canonical, raw, declared_at),
                )
    except ValueError as exc:
        return SetWorkAuthorizationResult(
            success=False, error="corrupt", message=str(exc)
        )
    except sqlite3.Error as exc:
        # connect() translates errors it raises while OPENING the database,
        # but not ones raised by statements inside the yielded block — so this
        # module's own DELETE/INSERT can still throw. Without this clause a
        # UNIQUE collision or a full disk escapes as a raw traceback, breaking
        # the "This tool NEVER raises" contract in the docstring above.
        # jobs_store.py and resumes.py catch the same class from their inserts.
        return SetWorkAuthorizationResult(
            success=False, error="write_error", message=str(exc)
        )

    message = None
    if not_declared:
        message = (
            f"Not declared, so nothing to remove: {', '.join(not_declared)}. The "
            f"list below is everything now declared."
        )
    return SetWorkAuthorizationResult(
        success=True,
        mode=mode,
        countries_raw=list(final.values()),
        countries_canonical=list(final.keys()),
        added=added,
        removed=removed,
        not_declared=not_declared,
        message=message,
    )


def get_work_authorization() -> GetWorkAuthorizationResult:
    """The countries the user has declared, as they wrote them.

    Read-only. `declared=False` means set_work_authorization was never
    called (analyze_job would refuse); `declared=True` with an empty list
    means "I may work nowhere", a real declaration. This tool NEVER raises.
    """
    try:
        with connect() as conn:
            declared = _declared_authorizations(conn)
            stamp = conn.execute(
                "SELECT declared_at FROM work_authorizations WHERE country_canonical = ?",
                (_MARKER_CANONICAL,),
            ).fetchone()
    except (ValueError, sqlite3.Error) as exc:
        return GetWorkAuthorizationResult(
            success=False, error="corrupt", message=str(exc)
        )
    if declared is None:
        return GetWorkAuthorizationResult(success=True, declared=False)
    return GetWorkAuthorizationResult(
        success=True,
        declared=True,
        countries=declared,
        declared_at=stamp["declared_at"] if stamp else None,
    )


# ---------------------------------------------------------------------------
# Internal helpers — used by analyze.py's Step 2 precondition
# ---------------------------------------------------------------------------


def _declared_authorizations(
    conn: sqlite3.Connection | None = None,
) -> list[DeclaredCountry] | None:
    """Return the declared countries, or None if never declared (SC-24).

    Distinguishes "set_work_authorization was never called" from "called
    with countries=[]" (SC-27) via `_MARKER_CANONICAL`, inserted by every
    set_work_authorization call regardless of list length: zero rows at all
    means never called; a marker-only row means called with zero countries.

    Raises:
        ValueError: on a corrupt or unreadable database (SC-32) — propagates
        so analyze_job's precondition can report "corrupt" instead of
        "no_work_authorization", which would send the caller to
        set_work_authorization only to have IT fail identically on the same
        broken database.
    """
    with nullcontext(conn) if conn is not None else connect() as c:
        rows = c.execute(
            "SELECT country_canonical, country_raw FROM work_authorizations"
        ).fetchall()
    if not rows:
        return None
    # Re-canonicalized from the raw text on every read, so a better alias
    # table also fixes declarations stored before it ("Deutschland" saved in
    # 0.5.0 matches "Germany" now). Rows that collapse together keep the
    # first raw spelling, as at write time.
    result: dict[str, DeclaredCountry] = {}
    for r in rows:
        if r["country_canonical"] == _MARKER_CANONICAL:
            continue
        canonical = _canonical_country(r["country_raw"]) or r["country_canonical"]
        result.setdefault(
            canonical, DeclaredCountry(canonical=canonical, raw=r["country_raw"])
        )
    return list(result.values())


def _check_work_authorization(
    job_country: str | list[str], declared: list[DeclaredCountry]
) -> WorkAuthorizationCheck:
    """Live comparison — computed fresh on every call, never persisted (D7).

    `job_country` may be a list, for postings open in several countries
    ("US or Canada"): authorized if ANY of them is declared.

    Order matters:
    1. A declared match anywhere wins ("authorized").
    2. Otherwise, if any entry names a region (EMEA, Remote, ...), the
       answer is "region": the posting doesn't say which countries, so a
       "warned" would be a guess.
    3. Otherwise, if no entry could be read at all ("", "..."), the answer
       is "undetermined" — never silently a match or a mismatch.
    4. Otherwise "warned", naming the job's countries and the declared list
       as the user wrote them.
    """
    given = [job_country] if isinstance(job_country, str) else list(job_country)
    entries = [part for entry in given for part in split_alternatives(entry)]
    kinds = [classify_location(e) for e in entries]
    declared_canonicals = {d.canonical for d in declared}
    declared_raw = ", ".join(d.raw for d in declared) if declared else "(none declared)"

    if any(canonical in declared_canonicals for kind, canonical in kinds if canonical):
        return WorkAuthorizationCheck(status="authorized")
    regions = [e for e, (kind, _) in zip(entries, kinds) if kind == "region"]
    if regions:
        return WorkAuthorizationCheck(
            status="region",
            warning=(
                f"This job names a region ({', '.join(repr(r) for r in regions)}), not "
                f"a country. Check which countries it hires in; your declared "
                f"countries are: {declared_raw}."
            ),
        )
    readable = [e for e, (kind, _) in zip(entries, kinds) if kind == "country"]
    if not readable:
        return WorkAuthorizationCheck(status="undetermined")
    shown = readable[0] if len(readable) == 1 else readable
    return WorkAuthorizationCheck(
        status="warned",
        warning=(
            f"This job's country ({shown!r}) is not among your "
            f"declared work-authorized countries ({declared_raw})."
        ),
    )

"""Pure country-name canonicalization (design D7).

No I/O, no pydantic — deliberately not folded into tools/_db.py (#334 D1's
"a shared module must not become a grab-bag" rule). The canonical spelling
is "UNITED STATES"/"UNITED KINGDOM" rather than "USA"/"UK", so the canonical
form is unambiguous prose.

Free text in, canonicalized for comparison, raw form stored and echoed — see
tools/work_auth.py. Because the raw form is stored, a better table here also
fixes declarations made before it existed: they are re-canonicalized on read.

What this does NOT do, by design: geocode cities, look anything up, or
fetch. It's a small table a person can read. Claude is told to pass one
English country name per entry; this catches the common ways that goes
wrong ("Berlin, Germany", "Deutschland", "Remote (US only)", "México").
"""

from __future__ import annotations

import re
import unicodedata

_ALIASES: dict[str, str] = {
    # English variants
    "US": "UNITED STATES",
    "USA": "UNITED STATES",
    "UNITED STATES OF AMERICA": "UNITED STATES",
    "AMERICA": "UNITED STATES",
    "UK": "UNITED KINGDOM",
    "GB": "UNITED KINGDOM",
    "GREAT BRITAIN": "UNITED KINGDOM",
    "BRITAIN": "UNITED KINGDOM",
    "ENGLAND": "UNITED KINGDOM",
    "SCOTLAND": "UNITED KINGDOM",
    "WALES": "UNITED KINGDOM",
    "NORTHERN IRELAND": "UNITED KINGDOM",
    "THE NETHERLANDS": "NETHERLANDS",
    "HOLLAND": "NETHERLANDS",
    "UAE": "UNITED ARAB EMIRATES",
    "CZECH REPUBLIC": "CZECHIA",
    "SOUTH KOREA": "KOREA",
    "REPUBLIC OF KOREA": "KOREA",
    "TURKIYE": "TURKEY",
    "THE PHILIPPINES": "PHILIPPINES",
    # Local spellings (accents are stripped before lookup)
    "DEUTSCHLAND": "GERMANY",
    "ESPANA": "SPAIN",
    "BRASIL": "BRAZIL",
    "OSTERREICH": "AUSTRIA",
    "SCHWEIZ": "SWITZERLAND",
    "SUISSE": "SWITZERLAND",
    "SVIZZERA": "SWITZERLAND",
    "NEDERLAND": "NETHERLANDS",
    "BELGIQUE": "BELGIUM",
    "BELGIE": "BELGIUM",
    "ITALIA": "ITALY",
    "POLSKA": "POLAND",
    "SVERIGE": "SWEDEN",
    "NORGE": "NORWAY",
    "DANMARK": "DENMARK",
    "SUOMI": "FINLAND",
    "EIRE": "IRELAND",
    "NIPPON": "JAPAN",
    "NIHON": "JAPAN",
}

# Areas bigger than one country. A posting that names one of these never gets
# a "warned" (which would be a false alarm half the time); it gets "region",
# and Claude asks which countries it hires in.
_REGIONS: frozenset[str] = frozenset(
    {
        "EMEA",
        "EUROPE",
        "EU",
        "EUROPEAN UNION",
        "EEA",
        "APAC",
        "ASIA",
        "ASIA PACIFIC",
        "LATAM",
        "LATIN AMERICA",
        "SOUTH AMERICA",
        "CENTRAL AMERICA",
        "NORTH AMERICA",
        "AMERICAS",
        "MIDDLE EAST",
        "MENA",
        "AFRICA",
        "NORDICS",
        "SCANDINAVIA",
        "DACH",
        "BENELUX",
        "WORLDWIDE",
        "ANYWHERE",
        "GLOBAL",
        "INTERNATIONAL",
        "REMOTE",
    }
)

# "City, ST" or "City, State" is a US location. Only checked after a comma, so
# a bare "CA" or "Georgia" is never taken for a state.
_US_STATES: frozenset[str] = frozenset(
    """AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE
    NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC""".split()
    + [
        "ALABAMA",
        "ALASKA",
        "ARIZONA",
        "ARKANSAS",
        "CALIFORNIA",
        "COLORADO",
        "CONNECTICUT",
        "DELAWARE",
        "FLORIDA",
        "HAWAII",
        "IDAHO",
        "ILLINOIS",
        "INDIANA",
        "IOWA",
        "KANSAS",
        "KENTUCKY",
        "LOUISIANA",
        "MAINE",
        "MARYLAND",
        "MASSACHUSETTS",
        "MICHIGAN",
        "MINNESOTA",
        "MISSISSIPPI",
        "MISSOURI",
        "MONTANA",
        "NEBRASKA",
        "NEVADA",
        "NEW HAMPSHIRE",
        "NEW JERSEY",
        "NEW MEXICO",
        "NEW YORK",
        "NORTH CAROLINA",
        "NORTH DAKOTA",
        "OHIO",
        "OKLAHOMA",
        "OREGON",
        "PENNSYLVANIA",
        "RHODE ISLAND",
        "SOUTH CAROLINA",
        "SOUTH DAKOTA",
        "TENNESSEE",
        "TEXAS",
        "UTAH",
        "VERMONT",
        "VIRGINIA",
        "WASHINGTON",
        "WEST VIRGINIA",
        "WISCONSIN",
        "WYOMING",
    ]
)

# "US or Canada", "US/Canada": one string naming several places. Not "and":
# "Trinidad and Tobago" is one country.
_ALTERNATIVES_RE = re.compile(r"\s+or\s+|/|;", re.IGNORECASE)

# Words that say how, not where: "Remote (US only)" is about the US.
_NOISE_WORDS_RE = re.compile(r"\b(REMOTE|ONLY|BASED|HYBRID|ONSITE|ON SITE|FULLY)\b")
_SEPARATORS_RE = re.compile(r"[()\[\]/|–—-]")
_PUNCTUATION_RE = re.compile(r"[.]")
_WHITESPACE_RE = re.compile(r"\s+")


def _fold(text: str) -> str:
    """Uppercase, accents stripped, whitespace collapsed."""
    decomposed = unicodedata.normalize("NFKD", text)
    no_accents = "".join(c for c in decomposed if not unicodedata.combining(c))
    return _WHITESPACE_RE.sub(" ", no_accents).strip().upper()


def classify_location(raw: str) -> tuple[str, str]:
    """Return (kind, canonical) for a free-text location.

    kind is "country", "region" or "empty". For "country", canonical is the
    comparison key; for "region", the region's name; for "empty", "".

    Steps: keep the last comma-separated part ("Berlin, Germany" → "Germany";
    a city with no country stays as it was and simply won't match), fold case
    and accents, drop periods ("U.S." → "US"), and look the result up. If it
    isn't a region or a known alias, try again without the how-words
    ("Remote (US only)" → "US").
    """
    last = raw.split(",")[-1] if "," in raw else raw
    folded = _PUNCTUATION_RE.sub("", _fold(last))
    folded = _WHITESPACE_RE.sub(" ", folded).strip()
    if not folded:
        return "empty", ""
    if "," in raw and folded in _US_STATES:
        return "country", "UNITED STATES"
    for candidate in (folded, _strip_noise(folded)):
        if not candidate:
            continue
        if candidate in _REGIONS:
            return "region", candidate
        if candidate in _ALIASES:
            return "country", _ALIASES[candidate]
    stripped = _strip_noise(folded)
    if not stripped:
        # Only how-words: "Remote" with no place.
        return "region", folded
    return "country", stripped


def split_alternatives(raw: str) -> list[str]:
    """ "US or Canada" -> ["US", "Canada"]. A single place comes back alone."""
    parts = [p.strip() for p in _ALTERNATIVES_RE.split(raw)]
    return [p for p in parts if p] or [raw]


def _strip_noise(text: str) -> str:
    text = _SEPARATORS_RE.sub(" ", text)
    text = _NOISE_WORDS_RE.sub(" ", text)
    return _WHITESPACE_RE.sub(" ", text).strip()


def _canonical_country(raw: str) -> str:
    """Canonical comparison key for a country, or "" if there is none.

    Unknown values pass through as their folded selves — NEVER rejected.
    Rejecting anything not in the table would break for every country nobody
    thought to list; the warning this feeds (design D7) must fail visibly (a
    wrong echoed country name) rather than silently (a rejected input).
    A region comes back as its own name, so it can still be stored and shown.
    """
    return classify_location(raw)[1]

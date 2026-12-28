"""Job-posting URL keys: two links to the same posting get the same key.

Pure string work, no I/O, and nothing is fetched. The key is only for
matching; the URL the user gave is what gets stored and shown.

What makes links to one posting differ in practice: tracking parameters a job
board or a share button adds, `http` vs `https`, `www.`, letter case in the
host, a `#fragment`, a trailing slash, and LinkedIn's many URL shapes for one
job id. Everything else (path case, other query parameters) is kept, because
some boards put the job id there.
"""

from __future__ import annotations

import re
from urllib.parse import parse_qsl, urlencode, urlsplit

# Parameters that never identify a posting.
_TRACKING_PARAMS = frozenset(
    {
        "gh_src",
        "ref",
        "refid",
        "source",
        "src",
        "lever-source",
        "lever-origin",
        "trk",
        "trkinfo",
        "trackingid",
        "lipi",
        "originalsubdomain",
        "fbclid",
        "gclid",
        "mc_cid",
        "mc_eid",
        "ebp",
        "eby",
    }
)

_LINKEDIN_VIEW_ID = re.compile(r"/jobs/view/(?:[^/]*-)?(\d{6,})")


def url_key(url: str | None) -> str | None:
    """The matching key for a job URL, or None for an empty one.

    >>> url_key("https://www.Example.com/jobs/42/?utm_source=x#apply")
    'example.com/jobs/42'
    """
    if url is None or not url.strip():
        return None
    text = url.strip()
    if "://" not in text:
        text = "https://" + text
    parts = urlsplit(text)
    host = parts.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    path = parts.path.rstrip("/")
    query = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not k.lower().startswith("utm_") and k.lower() not in _TRACKING_PARAMS
    ]

    if host.endswith("linkedin.com"):
        # /jobs/view/123, /jobs/view/senior-engineer-at-acme-123 and
        # /jobs/search/?currentJobId=123 are all job 123.
        match = _LINKEDIN_VIEW_ID.search(parts.path)
        job_id = match.group(1) if match else dict(query).get("currentJobId")
        if job_id:
            return f"linkedin.com/jobs/view/{job_id}"

    key = f"{host}{path}"
    if query:
        key += "?" + urlencode(sorted(query))
    return key

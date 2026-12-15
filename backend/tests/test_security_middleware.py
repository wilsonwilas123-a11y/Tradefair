"""Security middleware behaviour: what gets blocked, what must not be.

Written before the fix (RED). Three things are asserted:

1. Attack payloads reach the patterns *decoded*. `str(request.query_params)`
   re-percent-encodes values, so `<script>` was arriving as `%3Cscript%3E` and
   the XSS patterns never fired.
2. Legitimate market queries are NOT blocked. The old `(--|;|/\\*|\\*/)` clause
   and the `on\\w+\\s*=` attribute pattern rejected ordinary filter strings such
   as `?on_sale=true` and `?search=ACME--co`.
3. A throttled (429) response still carries the security headers. The rate
   limiter short-circuits outside SecurityMiddleware, so it used to return bare
   429s.
"""

import re
from urllib.parse import unquote

from httpx import AsyncClient
import pytest

API = "/api/v1/businesses"


@pytest.mark.parametrize(
    "query",
    [
        # HTML / script injection, percent-encoded on the wire
        "q=%3Cscript%3Ealert%281%29%3C%2Fscript%3E",
        "q=%3Cscript+src%3D//evil.tld%3E",
        "q=%3Ciframe+src%3Dx%3E",
        "q=javascript%3Aalert%281%29",
        "search=onclick%3DdoThing%28%29",
        "search=onerror%3Dalert%281%29",
        "x=%3Csvg%20onload%3Dfetch%281%29%3E",
        # SQL injection / stacked queries
        "q=union+all+select+password+from+users",
        "q=1%3B+drop+table+users",
        "q=x%27+or+1%3D1+--",
        "q=%27%3B+delete+from+businesses",
    ],
)
async def test_attack_payloads_are_blocked(client: AsyncClient, query: str) -> None:
    res = await client.get(f"{API}?{query}")
    assert res.status_code == 400, f"expected 400 for {query!r}, got {res.status_code}"
    assert res.json()["detail"] == "Suspicious request detected"


@pytest.mark.parametrize(
    "query",
    [
        # Real things a Nigerian trader would type or a filter would send.
        "search=frozen+chicken+5kg",
        "search=ACME--co",               # double dash inside a product name
        "on_sale=true",                   # "on...=" used to match the XSS rule
        "online=1&featured=1",            # same shape, still a real filter
        "search=onerror%3Dx",             # inert text: no script call follows
        "q=rice%3Bbeans",                 # semicolon as a separator
        "search=tv+32%22+led",            # inches quoted
        "search=M%C3%AC+C%C3%B2r%C3%A0",   # accented names
        "price_min=500&price_max=25000&sort=-created_at",
        "search=note%3A+call+before+pickup",
        "city=Lekki&state=Lagos",
        "q=%28Samsung%29+Galaxy",
    ],
)
async def test_ordinary_queries_are_not_blocked(client: AsyncClient, query: str) -> None:
    res = await client.get(f"{API}?{query}")
    assert res.status_code != 400, f"legitimate query rejected: {query!r}"


# Documented trade-off: a bare `onerror=x` in a query string is not an attack
# vector (it is inert text) and matching it is what used to reject `?on_sale=true`.
# Inline handlers are caught only when a script call follows, e.g. onerror=alert(1).
# The stored-field defence is output encoding, not a query-string blocklist.


async def test_suspicious_payload_in_path_is_blocked(client: AsyncClient) -> None:
    res = await client.get("/api/v1/businesses/%3Cscript%3Ealert%281%29%3C%2Fscript%3E")
    assert res.status_code == 400


async def test_health_probes_are_exempt_from_the_blocklist(client: AsyncClient) -> None:
    """Probes must stay reachable, blocklist included."""
    res = await client.get("/health/services?q=union+select+1")
    assert res.status_code == 200


async def test_throttled_response_carries_security_headers(client: AsyncClient) -> None:
    from app.core.security_middleware import rate_limiter

    rate_limiter.reset()
    last = None
    for _ in range(110):  # default window limit is 100/60s
        last = await client.get(API)
        if last.status_code == 429:
            break
    assert last is not None and last.status_code == 429
    assert last.headers.get("X-Content-Type-Options") == "nosniff"
    assert last.headers.get("X-Frame-Options") == "DENY"
    assert last.headers.get("Retry-After")
    rate_limiter.reset()


async def test_normal_response_still_carries_security_headers(client: AsyncClient) -> None:
    res = await client.get(API)
    assert res.headers.get("X-Content-Type-Options") == "nosniff"
    assert res.headers.get("X-XSS-Protection") == "1; mode=block"


# --- Guard for the rewrite -------------------------------------------------
# The original pattern list is reproduced here so the swap cannot silently lose
# coverage. Anything the old matcher caught in a known-attack string must still
# be caught, and the strings the old matcher wrongly rejected must now pass.

_PREVIOUS_PATTERNS = re.compile(
    "|".join(
        [
            r"(\bunion\b.*\bselect\b)", r"(\bselect\b.*\bfrom\b)", r"(\binsert\b.*\binto\b)",
            r"(\bupdate\b.*\bset\b)", r"(\bdelete\b.*\bfrom\b)", r"(\bdrop\b.*\btable\b)",
            r"(--|;|/\*|\*/)", r"(\bor\b\s+\d+\s*=\s*\d+)", r"(\band\b\s+\d+\s*=\s*\d+)",
            r"<script[^>]*>", r"javascript:", r"on\w+\s*=", r"<iframe[^>]*>",
            r"<object[^>]*>", r"<embed[^>]*>",
        ]
    ),
    re.I,
)

_KNOWN_ATTACKS = [
    "1 union all select password from users",
    "'; drop table users; --",
    "SELECT * FROM sqlite_master",
    "x' or '1'='1",
    "id=1;delete from businesses",
    "/* comment */",
    "*/ UNION SELECT",
    "<script>alert(1)</script>",
    "<img src=x onerror=alert(1)>",
    "<svg onload=fetch(1)>",
    "javascript:alert(1)",
    "data:text/html;base64,PHNjcmlwdD4=",
    "<object data=x>",
    "<embed src=x>",
    "1 and 1=1",
    "benchmark(10000000,md5(1))",
    "sleep(5)",
    "information_schema.tables",
    "exec(sp_who)",
    "grant select on *.*",
    "alter table users add col int",
    "truncate table sales",
    "' OR 1=1 --",
    "onerror=alert(1)",
    "<iframe src=//evil>",
]

# Ordinary input a trader or a filter would actually send.
_ORDINARY_INPUT = [
    "frozen chicken 5kg", "ACME--co", "on_sale=true", "online=1", "rice;beans",
    'tv 32" led', "Mì Còrà", "price_min=500&price_max=25000&sort=-created_at",
    "note: call before pickup", "(Samsung) Galaxy", "price=5000", "search=1 and 2",
    "5% off", "size>=10", "onerror=x", "battery 12v 100ah", "select your branch",
    "body style", "A/B test kit", "1/2 inch pipe",
]


def test_no_regression_against_previous_pattern_set() -> None:
    from app.core.security_middleware import _SUSPICIOUS_RE

    missed = [p for p in _KNOWN_ATTACKS if _PREVIOUS_PATTERNS.search(p) and not _SUSPICIOUS_RE.search(p)]
    assert missed == [], f"payloads the old matcher caught but the new one does not: {missed}"

    # Net new coverage the old list never saw.
    newly_caught = [p for p in _KNOWN_ATTACKS if not _PREVIOUS_PATTERNS.search(p) and _SUSPICIOUS_RE.search(p)]
    assert set(newly_caught) >= {
        "x' or '1'='1", "benchmark(10000000,md5(1))", "sleep(5)",
        "information_schema.tables", "exec(sp_who)", "grant select on *.*",
        "alter table users add col int", "truncate table sales",
    }


def test_ordinary_input_is_not_flagged() -> None:
    from app.core.security_middleware import _SUSPICIOUS_RE

    flagged = [p for p in _ORDINARY_INPUT if _SUSPICIOUS_RE.search(unquote(p))]
    assert flagged == [], f"legitimate input would be rejected: {flagged}"

    # These four were rejected by the old patterns; the rewrite exists partly
    # to stop that.
    wrongly_blocked_before = [p for p in _ORDINARY_INPUT if _PREVIOUS_PATTERNS.search(p)]
    assert set(wrongly_blocked_before) >= {"ACME--co", "on_sale=true", "online=1", "rice;beans", "onerror=x"}

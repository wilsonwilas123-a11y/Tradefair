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


# --- F1: the limiter must not be keyed on anything the caller chooses ---------
# Found by attacking the running server rather than reading it: 130 requests with a
# fixed User-Agent produced 30 throttles, 130 requests with a fresh User-Agent each
# produced none, because get_client_identifier() mixed sha256(user-agent) into the
# key. A budget the caller can rename is a budget that does not exist.

import uuid  # noqa: E402

from starlette.requests import Request  # noqa: E402
from starlette.responses import Response  # noqa: E402

from app.core.security import create_access_token  # noqa: E402
from app.core.security_middleware import (  # noqa: E402
    get_client_identifier,
    get_client_ip,
    get_principal_identifier,
    rate_limit_middleware,
    rate_limiter,
)


def _http_request(
    path: str = "/api/v1/businesses",
    client_ip: str = "102.89.44.7",
    headers: dict[str, str] | None = None,
) -> Request:
    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": "GET",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "root_path": "",
        "scheme": "http",
        "server": ("testserver", 80),
        "client": (client_ip, 51337),
        "headers": [
            (k.lower().encode("latin-1"), v.encode("latin-1"))
            for k, v in (headers or {}).items()
        ],
    }
    return Request(scope)


async def _ok(request: Request) -> Response:
    return Response(status_code=200)


async def test_throttle_survives_user_agent_rotation(client: AsyncClient) -> None:
    """The regression that matters end to end: rotating headers cannot buy budget."""
    rate_limiter.reset()
    try:
        codes = []
        for index in range(130):
            res = await client.get(API, headers={"User-Agent": f"rotating-agent-{index}-{uuid.uuid4().hex}"})
            codes.append(res.status_code)
            if res.status_code == 429:
                break
        assert 429 in codes, (
            "130 requests with a different User-Agent each were never throttled: "
            "the limiter key is still derived from a caller-chosen header"
        )
    finally:
        rate_limiter.reset()


def test_client_identifier_ignores_caller_chosen_headers() -> None:
    base = _http_request(headers={"User-Agent": "TradeFair/1.0 (Android)"})
    rotated = _http_request(headers={"User-Agent": "Mozilla/5.0 (iPhone) pretending"})
    blank = _http_request(headers={})
    other_ip = _http_request(client_ip="197.210.55.6", headers={"User-Agent": "TradeFair/1.0 (Android)"})

    assert get_client_identifier(base) == get_client_identifier(rotated) == get_client_identifier(blank)
    assert get_client_identifier(base) != get_client_identifier(other_ip)
    # X-Forwarded-For is not trusted by default: without it a caller could pick a
    # fresh bucket per request, which is the same bug with a different header.
    spoofed = _http_request(headers={"x-forwarded-for": "1.2.3.4, 5.6.7.8"})
    assert get_client_ip(spoofed) == "102.89.44.7"


def test_proxy_header_trust_is_opt_in(monkeypatch) -> None:
    from app.core.config import get_settings

    monkeypatch.setenv("TRUST_PROXY_HEADERS", "true")
    get_settings.cache_clear()
    try:
        request = _http_request(headers={"x-forwarded-for": "203.0.113.9, 10.0.0.1"})
        assert get_client_ip(request) == "203.0.113.9"
    finally:
        get_settings.cache_clear()


async def test_principal_bucket_comes_from_the_verified_token() -> None:
    token = create_access_token(subject="user-42", session_id="sess-1")
    authed = _http_request(headers={"Authorization": f"Bearer {token}"})
    assert await get_principal_identifier(authed) == "principal:user-42"

    # An unsigned or garbage token is not an identity: no bucket, and no crash.
    forged = _http_request(headers={"Authorization": "Bearer not.a.jwt"})
    assert await get_principal_identifier(forged) is None
    assert await get_principal_identifier(_http_request()) is None


async def test_signed_in_accounts_do_not_share_one_anonymous_budget() -> None:
    """Same origin address, different accounts: each keeps its own allowance.

    Carrier-grade NAT is the normal condition for mobile traders, so the origin
    bucket is widened for authenticated traffic instead of being the binding one.
    """
    rate_limiter.reset()
    a = create_access_token(subject="trader-a", session_id="s-a")
    b = create_access_token(subject="trader-b", session_id="s-b")
    same_ip = "102.89.44.7"
    try:
        # Two anonymous requests fill the origin budget at limit=2, the third is denied.
        assert (await rate_limit_middleware(_http_request(client_ip=same_ip), _ok, 2, 60)).status_code == 200
        assert (await rate_limit_middleware(_http_request(client_ip=same_ip), _ok, 2, 60)).status_code == 200
        assert (await rate_limit_middleware(_http_request(client_ip=same_ip), _ok, 2, 60)).status_code == 429

        # A signed-in trader behind that same saturated address still gets through,
        # charged against their own account bucket.
        assert (await rate_limit_middleware(
            _http_request(client_ip=same_ip, headers={"Authorization": f"Bearer {a}"}), _ok, 2, 60
        )).status_code == 200
        # ... but only their own allowance: the third call for trader A is throttled.
        assert (await rate_limit_middleware(
            _http_request(client_ip=same_ip, headers={"Authorization": f"Bearer {a}"}), _ok, 2, 60
        )).status_code == 200
        blocked = await rate_limit_middleware(
            _http_request(client_ip=same_ip, headers={"Authorization": f"Bearer {a}"}), _ok, 2, 60
        )
        assert blocked.status_code == 429
        # Trader B is untouched by A's budget being spent.
        assert (await rate_limit_middleware(
            _http_request(client_ip=same_ip, headers={"Authorization": f"Bearer {b}"}), _ok, 2, 60
        )).status_code == 200
    finally:
        rate_limiter.reset()


async def test_anonymous_origin_budget_is_not_widened() -> None:
    """The shared-origin factor applies to signed-in traffic only."""
    rate_limiter.reset()
    try:
        codes = [
            (await rate_limit_middleware(_http_request(client_ip="197.210.1.1"), _ok, 3, 60)).status_code
            for _ in range(5)
        ]
        assert codes == [200, 200, 200, 429, 429]
    finally:
        rate_limiter.reset()

"""The tool layer against a fake of the real backend.

The shapes asserted here are not invented: `on_hand`, `revenue_minor`, `top_products`, `receivables_total_minor`
and the rest were read off live responses from the running app (`GET /businesses/{id}/dashboard`,
`/products`, `/debts`, `/businesses/{id}/access`). If a field name changes in the backend, the backend-side
companion test fails; if the tool layer stops forwarding the token or starts issuing writes, these fail.

Every error path the trader can actually hit in a market is a case here, because each one needs a *different*
sentence. "Backend down" and "you have no sales today" are opposite facts, and a system that renders them the
same way loses the trader's money.
"""

import json
from datetime import date

import httpx
import pytest

from ai_service.config import Settings, get_settings
from ai_service import tools as t


def make_settings() -> Settings:
    """The conftest already points both URLs at loopback; this just reads them."""
    return get_settings()


def client_with(handler) -> httpx.Client:
    """A client whose transport is the given handler, so no test can reach a real network."""
    return httpx.Client(base_url=make_settings().api_base_url, transport=httpx.MockTransport(handler))


ACCESS = t.Access(
    business_id="biz-1",
    business_name="Ade Traders",
    user_id="user-1",
    role_name="Owner",
    is_owner=True,
    permissions=frozenset({"financials:read", "inventory:read", "sales:read"}),
    branch_pin=None,
    timezone="Africa/Lagos",
)


def fake_transport(routes: dict[tuple[str, str], tuple[int, object]]):
    """A tiny router keyed on (METHOD, path).

    Query parameters are not part of the key: several tools pass them, and asserting the exact query string
    of every case would make these tests fail on a parameter reorder rather than on a real bug. The cases
    that care about the window (`date_from`, `include_inactive`) read `seen[0].url` directly instead.
    """

    def handler(request: httpx.Request) -> httpx.Response:
        key = (request.method, request.url.path)
        if key not in routes:
            return httpx.Response(599, json={"unmatched": f"{request.method} {request.url.path}"}, request=request)
        status, body = routes[key]
        return httpx.Response(status, json=body, request=request)

    return httpx.MockTransport(handler)


def tools_with(routes) -> tuple[t.Tools, list[httpx.Request]]:
    """A Tools instance backed by `routes`, plus every request it made.

    The recorder is part of the helper because half the interesting assertions are about what went out — the
    bearer token, the Lagos date window — not only about what came back.
    """
    seen: list[httpx.Request] = []
    inner = fake_transport(routes)

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return inner.handle_request(request)

    return t.Tools(make_settings(), client=client_with(handler)), seen


DASHBOARD = {
    "business_id": "biz-1", "currency": "NGN",
    "period": {"from": "2026-12-22", "to": "2026-12-23", "timezone": "Africa/Lagos"},
    "revenue_minor": 37500000, "invoiced_gross_minor": 37500000, "discounts_minor": 0,
    "cogs_minor": 30000000, "gross_profit_minor": 7500000, "expenses_minor": 0,
    "net_profit_minor": 7500000, "cash_received_minor": 10000000, "cash_paid_out_minor": 0,
    "cash_flow_minor": 10000000, "receivables_minor": 27500000, "payables_minor": 0,
    "sales_count": 3, "units_sold": 9.0, "average_sale_minor": 12500000,
    "top_products": [{"product_id": "p-1", "name": "Rice 50kg", "units": 5.0, "revenue_minor": 37500000}],
    "products_below_reorder": [{"product_id": "p-1", "name": "Rice 50kg", "unit": "bag", "on_hand": 7.0, "reorder_level": 10.0}],
    "generated_at": "2026-12-22T22:21:59+00:00",
}

PRODUCTS = [
    {"id": "p-1", "name": "Rice 50kg", "unit": "bag", "on_hand": 7.0, "track_stock": True,
     "reorder_level": 10.0, "sale_price_minor": 7500000, "is_active": True},
    {"id": "p-2", "name": "Garri Ijebu (paint)", "unit": "bag", "on_hand": 0.0, "track_stock": True,
     "reorder_level": None, "sale_price_minor": 160000, "is_active": True},
    {"id": "p-3", "name": "Palm Oil 5L", "unit": "keg", "on_hand": 12.0, "track_stock": False,
     "reorder_level": None, "sale_price_minor": 2000000, "is_active": True},
]

DEBTS = {
    "currency": "NGN",
    "receivables": [
        {"customer_id": "c-1", "name": "Mama Nkechi", "outstanding_minor": 27500000},
        {"customer_id": "c-2", "name": "Musa Ibrahim", "outstanding_minor": 450000},
    ],
    "receivables_total_minor": 27950000,
    "payables": [{"supplier_id": "s-1", "name": "Dangote", "outstanding_minor": 1000000}],
    "payables_total_minor": 1000000,
    "oldest_days": 12,
}


# ---------------------------------------------------------------- the read-only rule


def test_the_tool_layer_issues_get_requests_only() -> None:
    """No POST verb appears in the module, and every call the tools make is a `client.get`.

    An assistant that can write turns a misheard question into a wrong ledger entry. This assertion is the
    cheap way to keep that true after the next person edits this file.
    """
    import inspect

    source = inspect.getsource(t)
    for verb in ("self._client.post", "self._client.patch", "self._client.put", "self._client.delete"):
        assert verb not in source, verb
    assert t.ALLOWED_METHODS == frozenset({"GET"})


# ---------------------------------------------------------------- sales today


def test_get_sales_today_reads_the_dashboard_fields_and_forwards_the_token() -> None:
    route = ("GET", "/api/v1/businesses/biz-1/dashboard")
    tools, seen = tools_with({route: (200, DASHBOARD)})
    result = tools.get_sales_today(ACCESS, "tok-abc", period="today")

    assert result.data["revenue"] == "₦375,000.00"
    assert result.data["sales_count"] == 3
    assert result.data["top_products"][0]["name"] == "Rice 50kg"
    assert result.data["top_products"][0]["revenue"] == "₦375,000.00"
    assert result.business_name == "Ade Traders"
    request = seen[0]
    assert request.headers["Authorization"] == "Bearer tok-abc"
    # The day window is the shop's own, computed in Africa/Lagos, and it travels as a query param.
    query = httpx.QueryParams(request.url.query)
    assert query["date_from"] == query["date_to"] == t.lagos_today("Africa/Lagos")[0].isoformat()


def test_yesterday_period_shifts_the_window_by_one_day() -> None:
    route = ("GET", "/api/v1/businesses/biz-1/dashboard")
    tools, seen = tools_with({route: (200, DASHBOARD)})
    tools.get_sales_today(ACCESS, "tok", period="yesterday")
    query = httpx.QueryParams(seen[0].url.query)
    from datetime import timedelta

    assert query["date_from"] == (t.lagos_today("Africa/Lagos")[0] - timedelta(days=1)).isoformat()


def test_a_day_with_no_sales_says_zero_rather_than_failing() -> None:
    empty = dict(DASHBOARD, revenue_minor=0, sales_count=0, units_sold=0.0, top_products=[],
                 products_below_reorder=[], net_profit_minor=0, cash_received_minor=0, receivables_minor=0)
    tools, _ = tools_with({("GET", "/api/v1/businesses/biz-1/dashboard"): (200, empty)})
    result = tools.get_sales_today(ACCESS, "tok")
    assert result.data["revenue"] == "₦0.00"
    assert result.data["top_products"] == []


# ---------------------------------------------------------------- stock


def test_get_stock_reports_on_hand_and_flags_low_and_out() -> None:
    tools, seen = tools_with({("GET", "/api/v1/businesses/biz-1/products"): (200, PRODUCTS)})
    result = tools.get_stock(ACCESS, "tok")
    names = [p["name"] for p in result.data["products"]]
    assert names[0] == "Garri Ijebu (paint)", "the emptiest product should be first"
    assert result.data["out_of_stock"] == ["Garri Ijebu (paint)"]
    assert result.data["low_stock"] == ["Rice 50kg"]
    # A product that does not track stock is listed as untracked, not as "0 left".
    assert result.data["untracked"] == ["Palm Oil 5L"]
    assert "include_inactive=false" in str(seen[0].url)


def test_a_narrowed_stock_answer_says_nothing_about_products_it_did_not_look_at() -> None:
    """Scoping to one product scopes the warnings too.

    "Do I have rice" must not come back with "and you are out of garri": the trader asked about rice, and a
    warning riding along from a broader view makes the answer impossible to trust at face value. The full
    picture is what the unfiltered call is for.
    """
    tools, _ = tools_with({("GET", "/api/v1/businesses/biz-1/products"): (200, PRODUCTS)})
    result = tools.get_stock(ACCESS, "tok", product_ids=["p-1"])
    assert [p["name"] for p in result.data["products"]] == ["Rice 50kg"]
    assert result.data["out_of_stock"] == []
    assert result.data["low_stock"] == ["Rice 50kg"]


# ---------------------------------------------------------------- debtors


def test_get_debtors_sorts_by_size_and_keeps_the_whole_book_total() -> None:
    tools, _ = tools_with({("GET", "/api/v1/businesses/biz-1/debts"): (200, DEBTS)})
    result = tools.get_debtors(ACCESS, "tok")
    assert [d["name"] for d in result.data["debtors"]] == ["Mama Nkechi", "Musa Ibrahim"]
    assert result.data["total"] == "₦279,500.00"
    assert result.data["debtors"][0]["outstanding"] == "₦275,000.00"
    # The confusion direction the assistant has to be able to state: money coming in vs money going out.
    assert result.data["i_owe"] == "₦10,000.00"


def test_filtering_debtors_does_not_change_the_total() -> None:
    tools, _ = tools_with({("GET", "/api/v1/businesses/biz-1/debts"): (200, DEBTS)})
    result = tools.get_debtors(ACCESS, "tok", customer_ids=["c-2"])
    assert [d["name"] for d in result.data["debtors"]] == ["Musa Ibrahim"]
    assert result.data["total_minor"] == 27950000


# ---------------------------------------------------------------- auth and role failures


def test_expired_token_raises_auth_expired_not_a_generic_failure() -> None:
    tools, _ = tools_with({("GET", "/api/v1/businesses/biz-1/debts"): (401, {"detail": "Expired token"})})
    with pytest.raises(t.AuthExpired) as exc:
        tools.get_debtors(ACCESS, "stale-token")
    assert "Sign in again" in exc.value.trader_message


def test_403_names_the_permission_the_backend_named() -> None:
    tools, _ = tools_with({
        ("GET", "/api/v1/businesses/biz-1/dashboard"): (403, {"detail": "Missing required permission: financials:read"})
    })
    with pytest.raises(t.PermissionDenied) as exc:
        tools.get_sales_today(ACCESS, "tok")
    assert exc.value.permission == "financials:read"


def test_a_limited_role_is_refused_before_the_request_is_made() -> None:
    """Local pre-check: the trader gets the role answer without a round trip, and no data is fetched."""
    cashier = t.Access(**{**ACCESS.__dict__, "role_name": "Counter", "is_owner": False,
                          "permissions": frozenset({"customers:read"})})
    tools, seen = tools_with({("GET", "/api/v1/businesses/biz-1/debts"): (200, DEBTS)})
    with pytest.raises(t.PermissionDenied):
        tools.get_debtors(cashier, "tok")
    assert seen == [], "the tool must not fetch debt data for a role that cannot see it"


def test_stock_needs_inventory_read_even_for_an_ownerless_member() -> None:
    member = t.Access(**{**ACCESS.__dict__, "is_owner": False, "permissions": frozenset({"financials:read"})})
    tools, seen = tools_with({("GET", "/api/v1/businesses/biz-1/products"): (200, PRODUCTS)})
    with pytest.raises(t.PermissionDenied) as exc:
        tools.get_stock(member, "tok")
    assert exc.value.permission == "inventory:read"
    assert seen == []


# ---------------------------------------------------------------- another business's data


def test_a_business_the_caller_does_not_belong_to_is_not_readable() -> None:
    """The backend answers 404 for a stranger (same code as "missing"), and the tool says so plainly.

    The point of this test is what the tool does NOT do: it never falls back to a guessed business, and it
    never re-tries with a different id.
    """
    tools, _ = tools_with({("GET", "/api/v1/businesses/other-shop/access"): (404, {"detail": "Business not found."})})
    with pytest.raises(t.BusinessNotFound):
        tools.resolve_access("tok", "other-shop")


def test_resolve_access_reads_the_backends_answer_verbatim() -> None:
    payload = {
        "business_id": "biz-9", "business_name": "Second Shop", "user_id": "u-9", "role_name": "Manager",
        "is_owner": False, "permissions": ["sales:read", "inventory:read"],
        "branch_id": None, "branch_pin": "branch-3", "timezone": "Africa/Lagos",
    }
    tools, seen = tools_with({("GET", "/api/v1/businesses/biz-9/access"): (200, payload)})
    access = tools.resolve_access("tok", "biz-9")
    assert access.business_id == "biz-9"
    assert access.role_name == "Manager"
    assert access.may("inventory:read") is True
    assert access.may("financials:read") is False
    assert access.branch_pin == "branch-3"
    assert seen[0].headers["Authorization"] == "Bearer tok"


def test_two_businesses_are_answered_by_asking_not_by_choosing() -> None:
    tools, _ = tools_with({("GET", "/api/v1/businesses"): (200, [
        {"id": "biz-a", "name": "Shop A"}, {"id": "biz-b", "name": "Shop B"},
    ])})
    with pytest.raises(t.AmbiguousBusiness) as exc:
        tools.resolve_access("tok")
    assert exc.value.names == ["Shop A", "Shop B"]


def test_one_business_is_resolved_without_asking() -> None:
    routes = {
        ("GET", "/api/v1/businesses"): (200, [{"id": "biz-a", "name": "Shop A"}]),
        ("GET", "/api/v1/businesses/biz-a/access"): (200, {
            "business_id": "biz-a", "business_name": "Shop A", "user_id": "u", "role_name": "Owner",
            "is_owner": True, "permissions": [], "branch_id": None, "branch_pin": None,
            "timezone": "Africa/Lagos"}),
    }
    tools, _ = tools_with(routes)
    assert tools.resolve_access("tok").business_id == "biz-a"


def test_no_business_is_the_setup_error_not_an_empty_answer() -> None:
    tools, _ = tools_with({("GET", "/api/v1/businesses"): (200, [])})
    with pytest.raises(t.BusinessNotFound):
        tools.resolve_access("tok")


# ---------------------------------------------------------------- backend down


def test_connection_error_becomes_backend_unavailable() -> None:
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("nothing listening", request=request)

    tools = t.Tools(make_settings(), client=client_with(boom))
    with pytest.raises(t.BackendUnavailable) as exc:
        tools.get_debtors(ACCESS, "tok")
    assert "could not reach" in exc.value.trader_message.lower()


def test_timeout_becomes_backend_unavailable() -> None:
    def slow(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("too slow", request=request)

    tools = t.Tools(make_settings(), client=client_with(slow))
    with pytest.raises(t.BackendUnavailable):
        tools.get_sales_today(ACCESS, "tok")


def test_a_500_is_not_reported_as_zero_sales() -> None:
    """The dangerous confusion: an outage rendered as an empty answer."""
    tools, _ = tools_with({("GET", "/api/v1/businesses/biz-1/dashboard"): (500, {"detail": "boom"})})
    with pytest.raises(t.BackendUnavailable):
        tools.get_sales_today(ACCESS, "tok")


def test_a_non_json_body_is_an_outage_not_a_crash() -> None:
    def html(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>proxy error</html>", request=request)

    tools = t.Tools(make_settings(), client=client_with(html))
    with pytest.raises(t.BackendUnavailable):
        tools.get_sales_today(ACCESS, "tok")


def test_a_bearer_prefixed_token_is_not_doubled() -> None:
    """A caller that passes "Bearer x" must still authenticate as "Bearer x"."""
    tools, seen = tools_with({("GET", "/api/v1/businesses/biz-1/debts"): (200, DEBTS)})
    tools.get_debtors(ACCESS, "Bearer tok-abc")
    assert seen[0].headers["Authorization"] == "Bearer tok-abc"


# ---------------------------------------------------------------- money and dates


def test_naira_formats_the_way_the_app_does() -> None:
    assert t.naira(0) == "₦0.00"
    assert t.naira(1050) == "₦10.50"
    assert t.naira(37500000) == "₦375,000.00"
    assert t.naira(None) == "₦0.00"


def test_today_is_lagos_today_not_utc_today() -> None:
    """At 23:30 in Lagos the UTC date has already rolled over. The shop's day is the one that matters."""
    day, now = t.lagos_today("Africa/Lagos")
    assert isinstance(day, date)
    assert now.utcoffset().total_seconds() == 3600


def test_an_unknown_timezone_falls_back_to_lagos_inst_of_utc() -> None:
    day_lagos, _ = t.lagos_today("Mars/Phobos")
    assert day_lagos == t.lagos_today("Africa/Lagos")[0]


def test_generated_at_and_period_travel_with_the_result() -> None:
    tools, _ = tools_with({("GET", "/api/v1/businesses/biz-1/debts"): (200, DEBTS)})
    result = tools.get_debtors(ACCESS, "tok")
    assert result.period["timezone"] == "Africa/Lagos"
    assert result.source.endswith("/debts")
    assert result.generated_at

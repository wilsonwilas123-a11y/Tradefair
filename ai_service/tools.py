"""The three tools, and the only way this service talks to the traders' data.

**This file never opens a database connection.** It has no ORM import, no driver, no connection string —
every number comes from the existing backend API, over HTTP, with the *asking user's* bearer token forwarded
unchanged. That is not decoration. The backend already knows how to turn a token into a business, a role, a
permission set and a branch pin, and it has had that logic reviewed, tested and fixed over many commits.
A second implementation here — "the AI service reads the products table directly" — would be a second
answer to "who is allowed to see this", and the two would drift.

Every request is a GET. There is no POST, PATCH, PUT or DELETE anywhere in this module, and the test suite
asserts that. An assistant that can *write* is an assistant where a misheard question becomes a wrong
ledger entry, and a trader cannot afford that.

Timeouts are set per client, not left to defaults: a hanging backend must not park a request thread on a
phone-sized ARM64 box while every other trader queues behind it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Mapping, Optional, Sequence
from zoneinfo import ZoneInfo

import httpx

from .config import Settings

# Read-only by construction. Kept as a constant so the test can assert on the source text rather than
# trusting that nobody will ever add a write.
ALLOWED_METHODS = frozenset({"GET"})


class ToolError(Exception):
    """Base for anything a tool reports back. Carries the trader-facing sentence plus a machine code."""

    code = "tool_error"
    # Where the words came from. A failure carries no figures, so it is never a server *answer* — the app
    # badges replies from this field, and a wrong badge is how an outage ends up looking like a real zero.
    source = "ai_service"

    def __init__(self, message: str, *, detail: str | None = None) -> None:
        super().__init__(message)
        self.trader_message = message
        self.detail = detail


class BackendUnavailable(ToolError):
    """No answer arrived, or the backend said it is broken. Never presented as "you have no sales"."""

    code = "backend_unavailable"

    def __init__(self, detail: str | None = None) -> None:
        super().__init__(
            "I could not reach your TradeFair account just now, so I have no numbers to give you. "
            "Check your connection and try again.",
            detail=detail,
        )


class AuthExpired(ToolError):
    code = "auth_expired"

    def __init__(self) -> None:
        super().__init__("Your session has ended. Sign in again and ask me that once more.")


class PermissionDenied(ToolError):
    code = "permission_denied"

    def __init__(self, permission: str) -> None:
        super().__init__(
            f"Your role at this business cannot see that — it needs the “{permission}” permission. "
            "Ask the shop owner if you need it.",
            detail=permission,
        )
        self.permission = permission


class BusinessNotFound(ToolError):
    code = "business_not_found"

    def __init__(self) -> None:
        super().__init__("I could not find a shop for this account. Finish setting up your business first.")


class AmbiguousBusiness(ToolError):
    code = "business_ambiguous"

    def __init__(self, names: Sequence[str]) -> None:
        super().__init__(
            "You belong to more than one shop: " + ", ".join(names[:4]) + ". Tell me which one you mean.",
        )
        self.names = list(names)


@dataclass(frozen=True)
class Access:
    """What the backend says the caller may do. Nothing here is inferred locally."""

    business_id: str
    business_name: str
    user_id: str
    role_name: str
    is_owner: bool
    permissions: frozenset[str]
    branch_pin: str | None
    timezone: str

    def may(self, permission: str | None) -> bool:
        return permission is None or self.is_owner or permission in self.permissions


@dataclass
class ToolResult:
    """A tool's answer: the numbers, where they came from, and the window they cover.

    `generated_at` and `period` exist so the assistant can say *what day* it is talking about. A trader who
    asks "how market today" at 11pm and gets yesterday's figures has been lied to by rounding, so the window
    is part of the answer rather than an assumption.
    """

    tool: str
    data: dict[str, Any]
    period: dict[str, str]
    business_id: str
    business_name: str
    source: str
    generated_at: str = field(default_factory=lambda: datetime.now(ZoneInfo("UTC")).isoformat())


def naira(minor: int | float | Decimal | None) -> str:
    """Minor units (kobo) to "₦1,234.50", the way every screen in the app renders money."""
    if minor is None:
        return "₦0.00"
    value = Decimal(str(minor)) / Decimal(100)
    return f"₦{value:,.2f}"


def lagos_today(tz_name: str | None = None) -> tuple[date, date]:
    """The shop's own day, from the timezone the backend returned for it.

    `Africa/Lagos` is the default and the requirement; a business that stored another zone is asked in its
    own terms, because a trader in Kano closing at 19:00 means their 19:00, not UTC's.
    """
    name = (tz_name or "Africa/Lagos").strip() or "Africa/Lagos"
    try:
        now = datetime.now(ZoneInfo(name))
    except Exception:  # unknown zone on a slim image: fall back to the stated default, never to UTC
        now = datetime.now(ZoneInfo("Africa/Lagos"))
    return now.date(), now


# How long the window is, and how far back its last day sits. Kept as two numbers because they answer two
# different things: "yesterday" is a one-day window ending one day back, and treating 1 as an offset into a
# window that still ends today quietly returns two days of takings under yesterday's label.
PERIOD_DAYS = {"today": 1, "yesterday": 1, "week": 7, "month": 30}
PERIOD_OFFSET = {"today": 0, "yesterday": 1, "week": 0, "month": 0}


class Tools:
    """The backend's read API, narrowed to the questions the assistant is allowed to answer."""

    def __init__(self, settings: Settings, client: httpx.Client | None = None) -> None:
        self.settings = settings
        # Injectable so tests drive a fake transport; production gets a client with the timeouts set.
        self._client = client or httpx.Client(
            base_url=settings.api_base_url,
            timeout=httpx.Timeout(settings.backend_timeout_seconds, connect=min(3.0, settings.backend_timeout_seconds)),
            headers={"Accept": "application/json"},
        )

    # ---------------------------------------------------------------- plumbing

    def _get(self, path: str, token: str, *, params: Mapping[str, Any] | None = None) -> Any:
        if token.startswith("Bearer "):
            # Defensive: a caller that already formatted the header must not produce "Bearer Bearer x",
            # which the backend would read as a malformed token and answer 401 to.
            token = token[7:]
        try:
            response = self._client.get(path, headers={"Authorization": f"Bearer {token}"}, params=dict(params or {}))
        except httpx.TimeoutException as exc:
            raise BackendUnavailable(f"timeout after {self.settings.backend_timeout_seconds}s: {path}") from exc
        except httpx.HTTPError as exc:
            raise BackendUnavailable(f"{type(exc).__name__} for {path}") from exc

        if response.status_code == 401:
            raise AuthExpired()
        if response.status_code == 403:
            raise PermissionDenied(_permission_from_detail(response.text) or "unknown")
        if response.status_code == 404:
            raise BusinessNotFound()
        if response.status_code >= 400:
            raise BackendUnavailable(f"{path} -> {response.status_code}")
        try:
            return response.json()
        except ValueError as exc:
            raise BackendUnavailable(f"{path} returned a body that is not JSON") from exc

    # ---------------------------------------------------------------- resolution

    def businesses(self, token: str) -> list[dict[str, Any]]:
        rows = self._get("/businesses", token)
        return rows if isinstance(rows, list) else []

    def resolve_access(self, token: str, business_id: str | None = None) -> Access:
        """Ask the backend who this token is. Never decide it locally.

        With no `business_id`, a caller in exactly one shop is resolved automatically and a caller in two is
        *asked* — silently picking the first shop would answer a question about the wrong business, which is
        the one mistake an assistant is not allowed to make quietly.
        """
        if not business_id:
            rows = self.businesses(token)
            if not rows:
                raise BusinessNotFound()
            if len(rows) > 1:
                raise AmbiguousBusiness([str(r.get("name") or r.get("id")) for r in rows])
            business_id = str(rows[0]["id"])

        payload = self._get(f"/businesses/{business_id}/access", token)
        if not isinstance(payload, dict) or "business_id" not in payload:
            raise BackendUnavailable("the /access endpoint did not return an access object")
        return Access(
            business_id=str(payload["business_id"]),
            business_name=str(payload.get("business_name") or ""),
            user_id=str(payload.get("user_id") or ""),
            role_name=str(payload.get("role_name") or ""),
            is_owner=bool(payload.get("is_owner")),
            permissions=frozenset(str(p) for p in payload.get("permissions") or []),
            branch_pin=payload.get("branch_pin"),
            timezone=str(payload.get("timezone") or "Africa/Lagos"),
        )

    def require(self, access: Access, permission: str | None) -> None:
        """Refuse before the request rather than relaying a 403.

        Same answer either way — the backend is still the authority — but a local check means the trader
        gets "your role cannot see that" instead of a network round trip that produces a generic failure.
        """
        if not access.may(permission):
            raise PermissionDenied(permission or "unknown")

    # ---------------------------------------------------------------- the three tools

    def get_sales_today(self, access: Access, token: str, *, period: str = "today") -> ToolResult:
        """Today's takings, from the same dashboard endpoint the app's home screen renders.

        Reads `revenue_minor`, `sales_count`, `units_sold`, `top_products`, `cash_received_minor`,
        `net_profit_minor` — the exact keys `GET /businesses/{id}/dashboard` returns. No field is named
        here that the running API does not send.
        """
        self.require(access, "financials:read")
        day_from, day_to = _period_days(period, access.timezone)
        payload = self._get(
            f"/businesses/{access.business_id}/dashboard",
            token,
            params={"date_from": day_from.isoformat(), "date_to": day_to.isoformat()},
        )
        top = [
            {
                "name": str(row.get("name") or ""),
                "units": float(row.get("units") or 0),
                "revenue_minor": int(row.get("revenue_minor") or 0),
                "revenue": naira(row.get("revenue_minor")),
            }
            for row in (payload.get("top_products") or [])[:5]
        ]
        low = [str(row.get("name") or "") for row in (payload.get("products_below_reorder") or [])[:5]]
        return ToolResult(
            tool="get_sales_today",
            business_id=access.business_id,
            business_name=access.business_name,
            source=f"{self.settings.api_base_url}/businesses/{access.business_id}/dashboard",
            period={"from": day_from.isoformat(), "to": day_to.isoformat(), "timezone": access.timezone},
            data={
                "revenue_minor": int(payload.get("revenue_minor") or 0),
                "revenue": naira(payload.get("revenue_minor")),
                "sales_count": int(payload.get("sales_count") or 0),
                "units_sold": float(payload.get("units_sold") or 0),
                "cash_received_minor": int(payload.get("cash_received_minor") or 0),
                "cash_received": naira(payload.get("cash_received_minor")),
                "net_profit_minor": int(payload.get("net_profit_minor") or 0),
                "net_profit": naira(payload.get("net_profit_minor")),
                "receivables_minor": int(payload.get("receivables_minor") or 0),
                "average_sale": naira(payload.get("average_sale_minor")),
                "top_products": top,
                "below_reorder_names": low,
                "generated_at": str(payload.get("generated_at") or ""),
            },
        )

    def get_stock(
        self,
        access: Access,
        token: str,
        *,
        product_ids: Sequence[str] = (),
        rows: Optional[Sequence[dict[str, Any]]] = None,
    ) -> ToolResult:
        """What is left, by product, straight from the ledger's derived stock figure.

        `GET /businesses/{id}/products` already returns `on_hand` computed from stock movements, so asking
        it is the only correct source: an assistant that recomputed stock from movements would be a second
        answer to "how many bags are in the shop", and the shop can only have one.

        `product_ids` are ids that came out of *this* caller's own product list. The filter is applied
        locally for that reason — the backend's `search` parameter matches on name, and a name the trader
        typed is data, not a credential.

        `rows` lets a caller that already fetched the list reuse it. The brain reads the catalogue to decide
        what a question means, and the answer has to be built from the same rows it decided on; refetching
        between the two would allow a product to be matched in one half of the turn and gone in the other.
        """
        self.require(access, "inventory:read")
        if rows is None:
            rows = self._get(
                f"/businesses/{access.business_id}/products", token, params={"include_inactive": "false"}
            )
        if not isinstance(rows, list):
            raise BackendUnavailable("products returned an unexpected shape")
        wanted = set(product_ids)
        products = [
            {
                "product_id": str(row.get("id")),
                "name": str(row.get("name") or ""),
                "unit": str(row.get("unit") or ""),
                "on_hand": float(row.get("on_hand") or 0),
                "track_stock": bool(row.get("track_stock")),
                "reorder_level": float(row["reorder_level"]) if row.get("reorder_level") is not None else None,
                "sale_price": naira(row.get("sale_price_minor")),
            }
            for row in rows
            if not wanted or str(row.get("id")) in wanted
        ]
        for product in products:
            level = product["reorder_level"]
            product["low"] = level is not None and product["track_stock"] and product["on_hand"] <= level
            product["out"] = product["track_stock"] and product["on_hand"] <= 0
        day, _now = lagos_today(access.timezone)
        return ToolResult(
            tool="get_stock",
            business_id=access.business_id,
            business_name=access.business_name,
            source=f"{self.settings.api_base_url}/businesses/{access.business_id}/products",
            period={"from": day.isoformat(), "to": day.isoformat(), "timezone": access.timezone},
            data={
                "count": len(products),
                "products": sorted(products, key=lambda p: p["on_hand"])[:40],
                "low_stock": [p["name"] for p in products if p["low"]][:10],
                "out_of_stock": [p["name"] for p in products if p["out"]][:10],
                "untracked": [p["name"] for p in products if not p["track_stock"]][:10],
            },
        )

    def get_debtors(self, access: Access, token: str, *, customer_ids: Sequence[str] = ()) -> ToolResult:
        """Who owes what, from the same endpoint the Debt Ledger screen uses.

        `customer_ids` narrow the *displayed* rows only. The totals always describe the whole book, because
        a filtered total is the sort of number a trader repeats to somebody else and gets wrong.
        """
        self.require(access, "financials:read")
        payload = self._get(f"/businesses/{access.business_id}/debts", token)
        receivables = [
            {
                "customer_id": str(row.get("customer_id")),
                "name": str(row.get("name") or "a customer"),
                "outstanding_minor": int(row.get("outstanding_minor") or 0),
                "outstanding": naira(row.get("outstanding_minor")),
            }
            for row in (payload.get("receivables") or [])
        ]
        wanted = set(customer_ids)
        shown = [r for r in receivables if not wanted or r["customer_id"] in wanted]
        day, _now = lagos_today(access.timezone)
        return ToolResult(
            tool="get_debtors",
            business_id=access.business_id,
            business_name=access.business_name,
            source=f"{self.settings.api_base_url}/businesses/{access.business_id}/debts",
            period={"from": day.isoformat(), "to": day.isoformat(), "timezone": access.timezone},
            data={
                # Sorted by size: the person who owes most is the one worth chasing first, and a trader
                # with 40 names on the book needs that order, not an alphabetical list.
                "debtors": sorted(shown, key=lambda r: -r["outstanding_minor"])[:20],
                "shown": len(shown),
                "total_minor": int(payload.get("receivables_total_minor") or 0),
                "total": naira(payload.get("receivables_total_minor")),
                "oldest_days": payload.get("oldest_days"),
                # Payables are included because "who owes me" and "who do I owe" get confused constantly,
                # and having the number here lets the assistant say which one it answered.
                "i_owe_minor": int(payload.get("payables_total_minor") or 0),
                "i_owe": naira(payload.get("payables_total_minor")),
            },
        )

    # ---------------------------------------------------------------- helpers used by the brain

    def product_list(self, access: Access, token: str) -> list[dict[str, Any]]:
        """The caller's own products. The only vocabulary a question is ever matched against.

        Fetched per question rather than cached across users: this list *is* the tenant boundary for product
        matching, and a cache keyed wrongly would hand one shop's product names to another shop's question.
        """
        self.require(access, "inventory:read")
        rows = self._get(f"/businesses/{access.business_id}/products", token, params={"include_inactive": "false"})
        return rows if isinstance(rows, list) else []


def _period_days(period: str, tz_name: str) -> tuple[date, date]:
    """The date window a period word means, in the shop's timezone, as an inclusive pair.

    `date_to` is passed to the dashboard as a day the backend itself extends to the next midnight, so both ends
    of a single-day question are the same date. That is the shape the app's own home screen sends.
    """
    day, _now = lagos_today(tz_name)
    span = PERIOD_DAYS.get(period, 1)
    offset = PERIOD_OFFSET.get(period, 0)
    end = day - timedelta(days=offset)
    return end - timedelta(days=span - 1), end


def _permission_from_detail(body: str) -> str | None:
    """Pull the missing permission key out of the backend's 403 detail.

    The backend answers `Missing required permission: financials:read`. Reusing that string means the
    assistant names the same key the owner would grant, instead of inventing a paraphrase that no role
    screen can act on.
    """
    import json

    try:
        detail = json.loads(body).get("detail")
    except (ValueError, AttributeError):
        detail = body
    text = detail if isinstance(detail, str) else json.dumps(detail)
    marker = "permission:"
    if marker in text:
        return text.split(marker, 1)[1].strip().strip('.').split(",")[0] or None
    for known in ("financials:read", "inventory:read", "sales:read", "reports:read"):
        if known in text:
            return known
    return None

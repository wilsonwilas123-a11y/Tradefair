"""A small OPay checkout client: only the call TradeFair makes.

What is documented and therefore implemented
-------------------------------------------
`POST {base}/cashier/create` — the Express Checkout "cashier create payment" call. Headers
`Authorization: Bearer {public key}` and `MerchantId: {id}`; body carries the merchant reference,
the amount in the smallest unit, `country`, and the return / cancel / callback URLs. The response
gives `data.cashierUrl`, an https link. Opening that link is what puts the buyer in front of OPay,
and on a handset with the OPay app installed OPay's own universal-link handling takes over from
there — the deep link belongs to OPay, not to us, which is why this file never builds an `opay://`
URL of its own.

What is deliberately NOT here
-----------------------------
* **The status-query endpoint.** OPay's docs describe pulling a transaction's status, and a merchant
  should do it, but the exact path depends on which of OPay's two API families an account is issued
  on (`opaycheckout.com` v1 international vs `opayweb.com` v3). I could not confirm the path from the
  published docs, so guessing one is worse than not having it: a wrong path fails at 3 a.m. on the
  only payment a trader is waiting for. Confirmation below therefore rests on the signed callback,
  exactly as the existing Paystack webhook does — signature verified, then amount, currency and
  reference matched, and a mismatch is refused rather than trusted. Once an account is live, add
  the query and call it from `verify()`; the shape of that change is one function.
* **Settlement to the seller.** OPay cashier credits TradeFair's own merchant account; there is no
  sub-account split like Paystack's `bearer`/`subaccount`. So a payment started here is recorded
  `settlement="remit"` and the seller is told the money is with TradeFair until it is paid out. It
  would be wrong to show an OPay charge as if the seller already had it.

Everything else follows `paystack.py`: a module-level TRANSPORT the tests swap for a mock, and a
503 rather than a half-working flow when credentials are absent.
"""

import hashlib
import hmac
import json
from typing import Any

import httpx
from fastapi import HTTPException, status

from app.core.config import get_settings

# Tests replace this with httpx.MockTransport; production leaves it None.
TRANSPORT: httpx.AsyncBaseTransport | None = None

TERMINAL_SUCCESS = "SUCCESS"
TERMINAL_FAILURES = ("FAIL", "CLOSE", "CLOSED")


def configured() -> bool:
    s = get_settings()
    return bool(s.OPAY_MERCHANT_ID and s.OPAY_PUBLIC_KEY and s.OPAY_PRIVATE_KEY)


def require_configured() -> None:
    if not configured():
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "OPay payments are not available right now.")


def canonical_body(payload: dict[str, Any]) -> bytes:
    """The payload OPay signs: keys in alphabetical order, no incidental whitespace.

    Sorted recursively, because nested objects (`amount`, `product`) appear in the request and a
    parent-only sort would produce a body that does not match what OPay recomputes.
    """

    def order(value: Any) -> Any:
        if isinstance(value, dict):
            return {k: order(value[k]) for k in sorted(value)}
        if isinstance(value, list):
            return [order(v) for v in value]
        return value

    return json.dumps(order(payload), separators=(",", ":"), ensure_ascii=False).encode()


def sign(payload: dict[str, Any]) -> str:
    """HMAC-SHA512 of the canonical payload, hex — the scheme OPay's signature section describes."""
    return hmac.new(get_settings().OPAY_PRIVATE_KEY.encode(), canonical_body(payload), hashlib.sha512).hexdigest()


def valid_callback_signature(body: bytes, signature: str) -> bool:
    """A callback proves it came from OPay before it can prove anything was paid.

    The signed text is the body with keys reordered, so both the raw body and the canonical form are
    accepted: whichever the account's API family produces. Anything else returns False.
    """
    key = get_settings().OPAY_PRIVATE_KEY
    if not key or not signature:
        return False
    candidates = [body]
    try:
        parsed = json.loads(body)
    except ValueError:
        parsed = None
    if isinstance(parsed, dict):
        candidates.append(canonical_body(parsed))
    for text in candidates:
        expected = hmac.new(key.encode(), text, hashlib.sha512).hexdigest()
        if hmac.compare_digest(expected, signature):
            return True
    return False


async def call(path: str, payload: dict[str, Any], *, bearer: str | None = None) -> dict[str, Any]:
    """One POST to OPay. Bearer is the public key for cashier/create, the signature elsewhere."""
    require_configured()
    s = get_settings()
    headers = {
        "Authorization": f"Bearer {bearer if bearer is not None else sign(payload)}",
        "MerchantId": s.OPAY_MERCHANT_ID,
        "Content-Type": "application/json",
    }
    try:
        async with httpx.AsyncClient(base_url=s.OPAY_BASE_URL, timeout=15, transport=TRANSPORT) as client:
            res = await client.post(path, headers=headers, content=canonical_body(payload))
    except httpx.HTTPError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Could not reach OPay. Try again.") from exc
    try:
        body = res.json()
    except ValueError:
        body = {}
    if res.status_code >= 400 or str(body.get("code", "")) not in ("00", "00000000") or body.get("status") is False:
        # OPay's message is written for the integrator; it is safe and genuinely useful here.
        raise HTTPException(status.HTTP_502_BAD_GATEWAY if res.status_code >= 500 else status.HTTP_422_UNPROCESSABLE_ENTITY,
                            body.get("message") or "OPay refused the request.")
    return body.get("data") or {}


async def initialize(*, reference: str, amount_minor: int, currency: str, product_name: str,
                     return_url: str, cancel_url: str, callback_url: str,
                     customer_name: str | None = None, customer_phone: str | None = None) -> dict[str, Any]:
    """Create the hosted checkout session and return its `cashierUrl`."""
    payload: dict[str, Any] = {
        "reference": reference,
        "country": "NG",
        "amount": {"total": amount_minor, "currency": currency},
        "returnUrl": return_url,
        "cancelUrl": cancel_url,
        "callbackUrl": callback_url,
        "expireAt": 30,
        "product": {"name": product_name[:120]},
    }
    if customer_name:
        payload["customerName"] = customer_name[:120]
    if customer_phone:
        payload["userPhone"] = customer_phone
    data = await call("/cashier/create", payload, bearer=get_settings().OPAY_PUBLIC_KEY)
    url = data.get("cashierUrl") or data.get("authURL")
    if not url:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "OPay did not return a checkout link.")
    return {"checkout_url": url, "order_no": data.get("orderNo"), "status": data.get("status", "INITIAL")}

"""Provider-independent payment adapter.

The rule this file exists to enforce: **a payment is real only when the backend
has verified it itself.** A mobile client reporting "I paid" changes nothing —
there is no code path here that accepts a client assertion as a subscription
event. Only `verify_webhook()`, which authenticates the provider's signature
and normalizes the payload, may mutate a subscription.

What is implemented
-------------------
* The contract every real adapter must satisfy (`PaymentProvider`).
* `LocalDevelopmentProvider` — a loopback provider for local work and tests. It
  is HMAC-signed, refuses to operate when ``APP_ENV`` is production, and is
  labelled as development-only everywhere it appears.

Live adapters
-------------
* `PaystackProvider` — initializes a Paystack transaction and returns its
  `authorization_url`; verifies webhooks by HMAC-SHA512 over the raw body
  (Paystack's `x-paystack-signature`) and maps `charge.success` onto the same
  verified-event contract. Enabled by setting `PAYSTACK_SECRET_KEY`; without
  it (and without the dev provider) checkout answers 503, never a half-working
  flow. Other rails (Interswitch/Verve, Stripe, OPay) plug in the same way:
  a new `PaymentProvider` subclass selected in `get_provider`, its secrets in
  server env only.

No prices live here either — `Plan` rows carry them, set by the operator.
"""

from dataclasses import dataclass
from datetime import datetime
import hashlib
import hmac
import json
from typing import Any
import uuid

import httpx

from app.core.config import get_settings
from app.core.time import utc_now


class PaymentVerificationError(RuntimeError):
    """Signature/structure check failed. The caller must not change anything."""


class PaymentProviderNotConfigured(RuntimeError):
    """No payment provider is available. Reported, never faked."""

class PaymentProviderError(RuntimeError):
    """The provider was reached but refused/failed the request (502 to the client)."""


@dataclass(frozen=True)
class CheckoutSession:
    reference: str
    provider: str
    plan_key: str
    # What the client needs to continue the payment. Never a credential.
    public_payload: dict[str, Any]


@dataclass(frozen=True)
class VerifiedPaymentEvent:
    provider: str
    provider_event_id: str
    event_type: str            # checkout.completed | subscription.renewed | subscription.canceled
    reference: str | None
    external_reference: str | None
    occurred_at: datetime


class PaymentProvider:
    name: str

    async def create_checkout(self, *, user_id: str, plan_key: str, amount_minor: int | None,
                              currency: str | None, email: str | None = None) -> CheckoutSession:
        raise NotImplementedError

    def verify_webhook(self, body: bytes, signature: str | None) -> VerifiedPaymentEvent:
        raise NotImplementedError


class LocalDevelopmentProvider(PaymentProvider):
    """Development-only provider: HMAC over the raw body with a shared secret.

    Enabled by ``PAYMENTS_DEV_PROVIDER=true`` and refused outright in
    production. It exists so the subscription pipeline (webhook → verified
    event → period end written server-side → entitlements change) can be tested
    end to end without a payment account. It must never be presented as a real
    integration.
    """

    name = "local_dev"

    def __init__(self) -> None:
        settings = get_settings()
        if settings.APP_ENV.lower() in ("production", "prod"):
            raise PaymentProviderNotConfigured(
                "The local development payment provider cannot run in production."
            )
        if not settings.PAYMENTS_DEV_PROVIDER:
            raise PaymentProviderNotConfigured(
                "No payment provider is configured. Set PAYMENTS_DEV_PROVIDER=true for "
                "local work, or add a real adapter in app/core/payments.py."
            )
        self._secret = (settings.PAYMENTS_WEBHOOK_SECRET or "dev-only-payments-secret").encode()
        self._pending: dict[str, dict[str, Any]] = {}

    async def create_checkout(self, *, user_id: str, plan_key: str, amount_minor: int | None,
                              currency: str | None, email: str | None = None) -> CheckoutSession:
        reference = f"dev_{uuid.uuid4().hex}"
        self._pending[reference] = {
            "user_id": user_id,
            "plan_key": plan_key,
            "amount_minor": amount_minor,
            "currency": currency,
            "created_at": utc_now().isoformat(),
        }
        return CheckoutSession(
            reference=reference,
            provider=self.name,
            plan_key=plan_key,
            public_payload={
                "checkout_url": f"/dev/payments/checkout/{reference}",
                "reference": reference,
                "note": "local development provider — no money moves",
            },
        )

    def sign(self, body: bytes) -> str:
        return hmac.new(self._secret, body, hashlib.sha256).hexdigest()

    def verify_webhook(self, body: bytes, signature: str | None) -> VerifiedPaymentEvent:
        if not signature:
            raise PaymentVerificationError("Missing webhook signature.")
        # Constant-time comparison: a timing oracle on payment callbacks is a real bug.
        if not hmac.compare_digest(signature, self.sign(body)):
            raise PaymentVerificationError("Invalid webhook signature.")
        try:
            payload = json.loads(body.decode() or "{}")
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise PaymentVerificationError("Malformed webhook body.") from exc

        event_type = payload.get("event")
        reference = payload.get("reference")
        if event_type not in ("checkout.completed", "subscription.renewed", "subscription.canceled"):
            raise PaymentVerificationError(f"Unknown event type {event_type!r}.")
        if not isinstance(reference, str):
            raise PaymentVerificationError("Missing payment reference.")
        # The merchant reference is "plan_key:user_id:<provider reference>", so the
        # provider's own id is the last segment. A plain reference still works.
        tail = reference.split(":")[-1]
        if tail not in self._pending:
            raise PaymentVerificationError("Unknown payment reference.")
        if payload.get("user_id") != self._pending[tail]["user_id"]:
            raise PaymentVerificationError("Reference belongs to a different account.")

        return VerifiedPaymentEvent(
            provider=self.name,
            provider_event_id=str(payload.get("event_id") or f"{event_type}:{reference}"),
            event_type=event_type,
            reference=reference,
            external_reference=payload.get("external_reference"),
            occurred_at=utc_now(),
        )


class PaystackProvider(PaymentProvider):
    """Paystack (card / transfer / USSD / Verve) via its hosted checkout.

    `create_checkout` initializes a transaction and hands back the hosted
    `authorization_url`; the app opens it and Paystack reports the outcome by
    webhook. `verify_webhook` recomputes HMAC-SHA512 over the raw body with
    the secret key — the signature is the only authority, matching the rule
    every adapter here follows.
    """

    name = "paystack"

    def __init__(self) -> None:
        settings = get_settings()
        if not settings.PAYSTACK_SECRET_KEY:
            raise PaymentProviderNotConfigured(
                "PAYSTACK_SECRET_KEY is not set; online checkout is unavailable."
            )
        self._secret = settings.PAYSTACK_SECRET_KEY
        self._base_url = settings.PAYSTACK_BASE_URL.rstrip("/")

    async def create_checkout(self, *, user_id: str, plan_key: str, amount_minor: int | None,
                              currency: str | None, email: str | None = None) -> CheckoutSession:
        if amount_minor is None:
            raise PaymentProviderError("This plan has no price to charge.")
        if not email:
            raise PaymentProviderError("An email address is required to start a Paystack payment.")
        reference = f"tf_{uuid.uuid4().hex}"
        body = {
            "email": email,
            "amount": int(amount_minor),
            "currency": (currency or "NGN").upper(),
            "reference": reference,
            "metadata": {
                "user_id": user_id,
                "plan_key": plan_key,
                "expected_amount_minor": int(amount_minor),
            },
        }
        try:
            async with httpx.AsyncClient(base_url=self._base_url, timeout=httpx.Timeout(20.0, connect=5.0)) as client:
                response = await client.post(
                    "/transaction/initialize",
                    json=body,
                    headers={"Authorization": f"Bearer {self._secret}"},
                )
        except httpx.HTTPError as exc:
            raise PaymentProviderError(f"Paystack could not be reached ({type(exc).__name__}).") from exc
        try:
            payload = response.json()
        except ValueError as exc:
            raise PaymentProviderError("Paystack returned an unreadable response.") from exc
        data = payload.get("data") or {}
        authorization_url = data.get("authorization_url")
        if response.status_code != 200 or not payload.get("status") or not authorization_url:
            raise PaymentProviderError(str(payload.get("message") or "Paystack refused the payment initialisation."))
        return CheckoutSession(
            reference=reference,
            provider=self.name,
            plan_key=plan_key,
            public_payload={
                "authorization_url": authorization_url,
                "checkout_url": authorization_url,
                "reference": reference,
            },
        )

    def verify_webhook(self, body: bytes, signature: str | None) -> VerifiedPaymentEvent:
        if not signature:
            raise PaymentVerificationError("Missing webhook signature.")
        expected = hmac.new(self._secret.encode(), body, hashlib.sha512).hexdigest()
        if not hmac.compare_digest(str(signature), expected):
            raise PaymentVerificationError("Invalid webhook signature.")
        try:
            payload = json.loads(body.decode() or "{}")
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise PaymentVerificationError("Malformed webhook body.") from exc
        if payload.get("event") != "charge.success":
            raise PaymentVerificationError(f"Unhandled Paystack event {payload.get('event')!r}.")
        data = payload.get("data") or {}
        if data.get("status") != "success":
            raise PaymentVerificationError("Paystack reports the charge did not succeed.")
        metadata = data.get("metadata") or {}
        user_id, plan_key = metadata.get("user_id"), metadata.get("plan_key")
        if not isinstance(user_id, str) or not isinstance(plan_key, str):
            raise PaymentVerificationError("Paystack webhook lacks plan/user metadata.")
        expected_amount = metadata.get("expected_amount_minor")
        if expected_amount is not None and int(data.get("amount", -1)) != int(expected_amount):
            raise PaymentVerificationError("Paystack charge amount does not match the plan price.")
        return VerifiedPaymentEvent(
            provider=self.name,
            provider_event_id=f"charge:{data.get('id')}",
            event_type="checkout.completed",
            reference=f"{plan_key}:{user_id}:{data.get('reference')}",
            external_reference=str(data.get("id")) if data.get("id") is not None else None,
            occurred_at=utc_now(),
        )


_PROVIDER: PaymentProvider | None = None


def get_provider() -> PaymentProvider:
    """The configured provider. Raises rather than pretending to take money.

    Cached per process: the development provider keeps pending checkout
    references in memory, and a fresh instance per request would forget them and
    reject its own callbacks. A real adapter is stateless (the provider holds the
    transaction), so the cache only matters locally. Changing the payment config
    requires a restart, same as any other settings block.
    """
    global _PROVIDER
    if _PROVIDER is None:
        if get_settings().PAYSTACK_SECRET_KEY:
            _PROVIDER = PaystackProvider()
        else:
            _PROVIDER = LocalDevelopmentProvider()
    return _PROVIDER


def reset_provider_cache() -> None:
    """Drop the cached provider. Used by tests that toggle the config."""
    global _PROVIDER
    _PROVIDER = None

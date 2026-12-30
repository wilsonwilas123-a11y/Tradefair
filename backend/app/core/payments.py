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
  verified-event contract.
* `StripeProvider` — Checkout Sessions; webhooks verified by HMAC-SHA256 over
  `timestamp.body` (the `stripe-signature` header).
* `InterswitchProvider` — WebPay form-post checkout with a SHA512 hash; the
  callback is hash-checked against the pending reference recorded at checkout.
  Its field names/hash inputs follow Interswitch's published WebPay contract
  and must be verified against their sandbox before enabling live keys.

Unnamed `get_provider()` precedence is Paystack > Stripe > Interswitch >
local-dev. A named provider (billing checkout `provider` field /
`/billing/webhooks/{name}`) instantiates exactly that adapter: with no key
set it raises `PaymentProviderNotConfigured` and checkout answers 503 —
never a half-working flow. Secrets live in server env only; no adapter ever
sends one to a device.

No prices live here either — `Plan` rows carry them, set by the operator.
"""

from dataclasses import dataclass
from datetime import datetime
import hashlib
import hmac
import json
import secrets
from typing import Any
import uuid

import time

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
        # The dev provider only runs in local environments. Staging is refused as well, since
        # a known signing key there would let anyone forge payment webhooks.
        from app.core.config import LOCAL_ENVIRONMENTS
        if settings.APP_ENV.lower() not in LOCAL_ENVIRONMENTS:
            raise PaymentProviderNotConfigured(
                f"The local development payment provider cannot run in {settings.APP_ENV!r}. "
                "Only local, test and development environments may use it."
            )
        # Never a known constant. Without a configured secret, a random per-process key is used,
        # so webhooks signed by anyone else are rejected.
        self._secret = (settings.PAYMENTS_WEBHOOK_SECRET or secrets.token_hex(32)).encode()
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



class StripeProvider(PaymentProvider):
    """Stripe Checkout Sessions (international cards).

    `create_checkout` posts a form-encoded session to `/v1/checkout/sessions`
    and hands back the hosted `url`. `verify_webhook` recomputes the
    HMAC-SHA256 signature over `timestamp + "." + raw body` (Stripe's
    `stripe-signature` header: `t=...,v1=...`) with a 5-minute tolerance,
    then maps `checkout.session.completed` (paid only) onto the shared
    verified-event contract, including the amount check against metadata.
    """

    name = "stripe"
    SIGNATURE_TOLERANCE_SECONDS = 300

    def __init__(self, transport: Any = None) -> None:
        settings = get_settings()
        if not settings.STRIPE_SECRET_KEY:
            raise PaymentProviderNotConfigured(
                "STRIPE_SECRET_KEY is not set; Stripe checkout is unavailable."
            )
        self._secret = settings.STRIPE_SECRET_KEY
        self._webhook_secret = settings.STRIPE_WEBHOOK_SECRET or ""
        self._base_url = settings.STRIPE_BASE_URL.rstrip("/")
        self._success_url = settings.STRIPE_SUCCESS_URL
        self._cancel_url = settings.STRIPE_CANCEL_URL
        self._transport = transport

    async def create_checkout(self, *, user_id: str, plan_key: str, amount_minor: int | None,
                              currency: str | None, email: str | None = None) -> CheckoutSession:
        if amount_minor is None:
            raise PaymentProviderError("This plan has no price to charge.")
        reference = f"tf_{uuid.uuid4().hex}"
        form = {
            "mode": "payment",
            "success_url": self._success_url,
            "cancel_url": self._cancel_url,
            "client_reference_id": reference,
            "payment_method_types[0]": "card",
            "metadata[user_id]": user_id,
            "metadata[plan_key]": plan_key,
            "metadata[reference]": reference,
            "metadata[expected_amount_minor]": str(int(amount_minor)),
            "line_items[0][quantity]": "1",
            "line_items[0][price_data][currency]": (currency or "USD").lower(),
            "line_items[0][price_data][unit_amount]": str(int(amount_minor)),
            "line_items[0][price_data][product_data][name]": plan_key,
        }
        if email:
            form["customer_email"] = email
        try:
            async with httpx.AsyncClient(base_url=self._base_url, transport=self._transport,
                                         timeout=httpx.Timeout(20.0, connect=5.0)) as client:
                response = await client.post(
                    "/v1/checkout/sessions", data=form,
                    headers={"Authorization": f"Bearer {self._secret}"},
                )
        except httpx.HTTPError as exc:
            raise PaymentProviderError(f"Stripe could not be reached ({type(exc).__name__}).") from exc
        try:
            payload = response.json()
        except ValueError as exc:
            raise PaymentProviderError("Stripe returned an unreadable response.") from exc
        url = payload.get("url")
        if response.status_code != 200 or not url:
            message = ((payload.get("error") or {}).get("message")
                       or "Stripe refused the checkout session creation.")
            raise PaymentProviderError(str(message))
        return CheckoutSession(
            reference=reference,
            provider=self.name,
            plan_key=plan_key,
            public_payload={
                "checkout_url": url,
                "session_id": payload.get("id"),
                "reference": reference,
            },
        )

    def verify_webhook(self, body: bytes, signature: str | None) -> VerifiedPaymentEvent:
        if not self._webhook_secret:
            raise PaymentVerificationError("Stripe webhook secret is not configured.")
        if not signature:
            raise PaymentVerificationError("Missing Stripe signature header.")
        parts: dict[str, str] = {}
        v1_values: list[str] = []
        for pair in str(signature).split(","):
            key, _, value = pair.partition("=")
            if key == "v1":
                v1_values.append(value)
            elif key:
                parts[key] = value
        timestamp = parts.get("t", "")
        try:
            ts = int(timestamp)
        except ValueError as exc:
            raise PaymentVerificationError("Malformed Stripe signature timestamp.") from exc
        if abs(time.time() - ts) > self.SIGNATURE_TOLERANCE_SECONDS:
            raise PaymentVerificationError("Stripe webhook timestamp outside tolerance.")
        signed = f"{timestamp}.".encode() + body
        expected = hmac.new(self._webhook_secret.encode(), signed, hashlib.sha256).hexdigest()
        if not any(hmac.compare_digest(expected, v1) for v1 in v1_values):
            raise PaymentVerificationError("Invalid Stripe webhook signature.")
        try:
            payload = json.loads(body.decode() or "{}")
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise PaymentVerificationError("Malformed Stripe webhook body.") from exc
        if payload.get("type") != "checkout.session.completed":
            raise PaymentVerificationError(f"Unhandled Stripe event {payload.get('type')!r}.")
        session = (payload.get("data") or {}).get("object") or {}
        if session.get("payment_status") != "paid":
            raise PaymentVerificationError("Stripe session is not marked paid.")
        metadata = session.get("metadata") or {}
        user_id, plan_key = metadata.get("user_id"), metadata.get("plan_key")
        reference = metadata.get("reference") or session.get("client_reference_id")
        if not isinstance(user_id, str) or not isinstance(plan_key, str) or not isinstance(reference, str):
            raise PaymentVerificationError("Stripe webhook lacks plan/user metadata.")
        expected_amount = metadata.get("expected_amount_minor")
        if expected_amount is not None and int(session.get("amount_total", -1)) != int(expected_amount):
            raise PaymentVerificationError("Stripe charge amount does not match the plan price.")
        return VerifiedPaymentEvent(
            provider=self.name,
            provider_event_id=str(payload.get("id") or ""),
            event_type="checkout.completed",
            reference=f"{plan_key}:{user_id}:{reference}",
            external_reference=str(session.get("id")) if session.get("id") else None,
            occurred_at=utc_now(),
        )


class InterswitchProvider(PaymentProvider):
    """Interswitch WebPay (Verve / local cards) via its form-post gateway.

    There is no hosted URL to redirect to: the app posts a form (rendered by
    the client from `public_payload["form_fields"]`) to the gateway, whose
    `hash` is SHA512(merchantCode + txnRef + payItemId + amount +
    redirectUrl + secretKey). The gateway then calls the merchant callback
    URL with a form-encoded result; `verify_webhook` recomputes
    SHA512(merchantCode + txnRef + secretKey) over the callback reference
    and requires a success response code, resolving user/plan from the
    pending reference recorded at checkout (the gateway does not echo our
    metadata back).

    The pending map is process-local, like the dev provider's: a server
    restart between checkout and callback loses the link and the callback
    is rejected as unknown rather than guessed. Field names and hash inputs
    follow Interswitch's published WebPay contract — verify them against
    the Interswitch sandbox with test keys before enabling live.
    """

    name = "interswitch"
    CURRENCY_NGN_NUMERIC = "566"  # ISO 4217 numeric for Naira on WebPay

    def __init__(self, transport: Any = None) -> None:
        settings = get_settings()
        missing = [label for label, value in (
            ("INTERSWITCH_MERCHANT_CODE", settings.INTERSWITCH_MERCHANT_CODE),
            ("INTERSWITCH_PAY_ITEM_ID", settings.INTERSWITCH_PAY_ITEM_ID),
            ("INTERSWITCH_SECRET_KEY", settings.INTERSWITCH_SECRET_KEY),
        ) if not value]
        if missing:
            raise PaymentProviderNotConfigured(
                f"{', '.join(missing)} not set; Interswitch checkout is unavailable."
            )
        self._merchant_code = settings.INTERSWITCH_MERCHANT_CODE or ""
        self._pay_item_id = settings.INTERSWITCH_PAY_ITEM_ID or ""
        self._secret = settings.INTERSWITCH_SECRET_KEY or ""
        self._gateway_url = settings.INTERSWITCH_GATEWAY_URL
        self._redirect_url = (
            settings.INTERSWITCH_CALLBACK_URL
            or f"{settings.PUBLIC_BASE_URL.rstrip('/')}/api/v1/billing/webhooks/interswitch"
        )
        self._transport = transport  # reserved for a future requery call
        self._pending: dict[str, dict[str, Any]] = {}

    @staticmethod
    def _checkout_hash(*, merchant_code: str, txn_ref: str, pay_item_id: str,
                       amount: int, redirect_url: str, secret: str) -> str:
        raw = f"{merchant_code}{txn_ref}{pay_item_id}{amount}{redirect_url}{secret}"
        return hashlib.sha512(raw.encode()).hexdigest()

    @staticmethod
    def _callback_hash(*, merchant_code: str, txn_ref: str, secret: str) -> str:
        return hashlib.sha512(f"{merchant_code}{txn_ref}{secret}".encode()).hexdigest()

    async def create_checkout(self, *, user_id: str, plan_key: str, amount_minor: int | None,
                              currency: str | None, email: str | None = None) -> CheckoutSession:
        if amount_minor is None:
            raise PaymentProviderError("This plan has no price to charge.")
        reference = f"tf_{uuid.uuid4().hex}"
        amount = int(amount_minor)
        form_fields = {
            "merchant_code": self._merchant_code,
            "pay_item_id": self._pay_item_id,
            "txn_ref": reference,
            "site_redirect_url": self._redirect_url,
            "amount": str(amount),
            "currency": self.CURRENCY_NGN_NUMERIC,
            "site_name": "TradeFair",
            "hash": self._checkout_hash(
                merchant_code=self._merchant_code, txn_ref=reference,
                pay_item_id=self._pay_item_id, amount=amount,
                redirect_url=self._redirect_url, secret=self._secret,
            ),
        }
        self._pending[reference] = {
            "user_id": user_id, "plan_key": plan_key, "amount_minor": amount,
        }
        return CheckoutSession(
            reference=reference,
            provider=self.name,
            plan_key=plan_key,
            public_payload={
                "checkout_url": self._gateway_url,
                "provider": self.name,
                "reference": reference,
                "form_fields": form_fields,
            },
        )

    def verify_webhook(self, body: bytes, signature: str | None) -> VerifiedPaymentEvent:
        from urllib.parse import parse_qs

        params = {k: v[0] for k, v in parse_qs(body.decode(errors="replace")).items() if v}
        txn_ref = params.get("txnref") or params.get("txn_ref") or ""
        pending = self._pending.get(txn_ref)
        if pending is None:
            raise PaymentVerificationError("Unknown Interswitch transaction reference.")
        provided_hash = signature or params.get("hash") or ""
        expected_hash = self._callback_hash(
            merchant_code=self._merchant_code, txn_ref=txn_ref, secret=self._secret,
        )
        if not provided_hash or not hmac.compare_digest(str(provided_hash).lower(), expected_hash):
            raise PaymentVerificationError("Invalid Interswitch callback hash.")
        response_code = params.get("resp") or params.get("responseCode") or ""
        if response_code != "00":
            raise PaymentVerificationError("Interswitch reports the payment did not succeed.")
        amount_param = params.get("amount")
        if amount_param is not None and int(amount_param) != int(pending["amount_minor"]):
            raise PaymentVerificationError("Interswitch callback amount does not match the plan price.")
        return VerifiedPaymentEvent(
            provider=self.name,
            provider_event_id=f"interswitch:{txn_ref}",
            event_type="checkout.completed",
            reference=f"{pending['plan_key']}:{pending['user_id']}:{txn_ref}",
            external_reference=txn_ref,
            occurred_at=utc_now(),
        )
_PROVIDER: PaymentProvider | None = None


_PROVIDER_CLASSES: dict[str, type[PaymentProvider]] = {
    "paystack": PaystackProvider,
    "stripe": StripeProvider,
    "interswitch": InterswitchProvider,
    "local_dev": LocalDevelopmentProvider,
}
_PROVIDERS: dict[str, PaymentProvider] = {}


def configured_provider_names() -> list[str]:
    """Rails with keys present, in checkout-precedence order. Names only —
    safe to show a client; never carries secret material."""
    settings = get_settings()
    names: list[str] = []
    if settings.PAYSTACK_SECRET_KEY:
        names.append("paystack")
    if settings.STRIPE_SECRET_KEY:
        names.append("stripe")
    if (settings.INTERSWITCH_MERCHANT_CODE and settings.INTERSWITCH_PAY_ITEM_ID
            and settings.INTERSWITCH_SECRET_KEY):
        names.append("interswitch")
    if not names and settings.PAYMENTS_DEV_PROVIDER:
        names.append("local_dev")
    return names


def get_provider(name: str | None = None) -> PaymentProvider:
    """The configured provider, or one named rail. Raises rather than
    pretending to take money.

    Unnamed: precedence Paystack > Stripe > Interswitch > local-dev.
    Named (`paystack`/`stripe`/`interswitch`/`local_dev`): exactly that
    adapter, or `PaymentProviderNotConfigured` when its keys are absent.

    Cached per name: the dev and Interswitch providers keep pending checkout
    references in memory, and a fresh instance per request would forget
    them and reject its own callbacks. Stateless adapters (Paystack, Stripe)
    are unaffected. Changing payment config requires a restart, same as any
    other settings block.
    """
    if name:
        key = name.strip().lower()
        cls = _PROVIDER_CLASSES.get(key)
        if cls is None:
            raise PaymentProviderNotConfigured(f"Unknown payment provider {name!r}.")
        if key not in _PROVIDERS:
            _PROVIDERS[key] = cls()
        return _PROVIDERS[key]
    global _PROVIDER
    if _PROVIDER is None:
        for candidate in ("paystack", "stripe", "interswitch"):
            try:
                _PROVIDER = get_provider(candidate)
                break
            except PaymentProviderNotConfigured:
                continue
        if _PROVIDER is None:
            _PROVIDER = get_provider("local_dev")
    return _PROVIDER


def reset_provider_cache() -> None:
    """Drop the cached provider. Used by tests that toggle the config."""
    global _PROVIDER
    _PROVIDER = None
    _PROVIDERS.clear()

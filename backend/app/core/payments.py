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

What is deliberately NOT implemented
------------------------------------
No live provider adapter is written here. Paystack, Flutterwave and Stripe each
have their own webhook signature schemes, event names and clock-skew rules, and
guessing them from memory would produce a payment integration that looks right
and fails at the worst possible moment. When one is added it must be written
against that provider's current documentation and tested against their sandbox,
and it must implement the same two methods. Until then no plan can be purchased,
which is the honest state of a zero-budget product with no payment account.

No prices live here either — `Plan` rows carry them, set by the operator.
"""

from dataclasses import dataclass
from datetime import datetime
import hashlib
import hmac
import json
from typing import Any
import uuid

from app.core.config import get_settings
from app.core.time import utc_now


class PaymentVerificationError(RuntimeError):
    """Signature/structure check failed. The caller must not change anything."""


class PaymentProviderNotConfigured(RuntimeError):
    """No payment provider is available. Reported, never faked."""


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
                              currency: str | None) -> CheckoutSession:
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
                              currency: str | None) -> CheckoutSession:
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
        _PROVIDER = LocalDevelopmentProvider()
    return _PROVIDER


def reset_provider_cache() -> None:
    """Drop the cached provider. Used by tests that toggle the config."""
    global _PROVIDER
    _PROVIDER = None

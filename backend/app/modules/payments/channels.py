"""Which payment channels exist, and what each one does with the money.

A payment channel is not just a logo at checkout. Paystack can split a charge at source: the seller's
share settles to their own sub-account and TradeFair's fee is deducted on the way through. OPay's
hosted cashier credits TradeFair's merchant account, so the same 1% is still owed to the seller but
the *remainder* has to be paid out by TradeFair afterwards. Showing those two as the same thing —
"paid" — would tell a trader money is in their bank when it is sitting with us. So `settlement` is
part of the channel contract and travels onto the payment row.

Channels answer `configured()` from live settings rather than a boolean in a table, so a channel with
no credentials is absent from the picker instead of failing the buyer mid-checkout.
"""

from dataclasses import dataclass
from typing import Any, Literal

from app.core.config import get_settings
from app.modules.payments import opay, paystack

Settlement = Literal["at_source", "remit_by_tradefair"]


@dataclass(frozen=True)
class Channel:
    id: str
    label: str
    blurb: str
    settlement: Settlement
    # What to say when this rail is known but has no credentials: a 503 ("not available right now,
    # try later") rather than a 422 ("you asked for something that does not exist"). A deployment
    # with payments switched off is a temporary state that must read as one.
    unavailable: str = "Online payments are not available right now."

    def configured(self) -> bool:
        raise NotImplementedError

    def public(self) -> dict[str, Any]:
        return {"id": self.id, "label": self.label, "blurb": self.blurb, "settlement": self.settlement}


class PaystackChannel(Channel):
    def configured(self) -> bool:
        return paystack.configured()


class OpayChannel(Channel):
    def configured(self) -> bool:
        return opay.configured()


CHANNELS: dict[str, Channel] = {
    "paystack": PaystackChannel(
        id="paystack", label="Card or bank transfer",
        blurb="Pay with a debit card or bank transfer. Your money goes straight to the seller's bank, "
              "and TradeFair's fee is taken from it.",
        settlement="at_source"),
    "opay": OpayChannel(
        id="opay", label="OPay wallet",
        blurb="Opens OPay's own secure checkout, where you approve the payment with your PIN. The money "
              "reaches TradeFair first, then TradeFair pays the seller.",
        settlement="remit_by_tradefair",
        unavailable="OPay payments are not available right now."),
}

# PalmPay is deliberately absent. Its merchant API is issued to approved partners rather than
# published (docs.palmpay.com lists Payment Link as a product needing business-development
# activation), so there is no request shape here that I could implement and test honestly. When an
# account exists, adding `PalmpayChannel` plus an adapter modelled on `opay.py` is all it takes —
# the picker, the fee maths and the settlement label already handle a second non-split channel.

ORDER = ("paystack", "opay")


def available() -> list[Channel]:
    return [CHANNELS[c] for c in ORDER if c in CHANNELS and CHANNELS[c].configured()]


def resolve(channel_id: str) -> Channel:
    """An unknown id is a bad request; a known rail without credentials is unavailable."""
    from fastapi import HTTPException, status

    channel = CHANNELS.get(channel_id)
    if channel is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"{channel_id} is not a payment option here.")
    if not channel.configured():
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, channel.unavailable)
    return channel


def settlement_for(provider: str | None) -> Settlement:
    """How a stored payment's money reached (or has yet to reach) the seller."""
    channel = CHANNELS.get(provider or "")
    return channel.settlement if channel else "at_source"


def urls_for(reference: str) -> dict[str, str]:
    """Return / cancel / callback URLs built from the one public base URL setting."""
    base = get_settings().PUBLIC_BASE_URL.rstrip("/")
    return {"return_url": f"{base}/api/v1/checkout/opay/return/{reference}",
            "cancel_url": f"{base}/api/v1/checkout/opay/cancel/{reference}",
            "callback_url": f"{base}/api/v1/webhooks/opay"}

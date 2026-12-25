"""Regional shipping providers behind one interface.

One implementation per region, chosen by the seller's origin country:

* Nigeria  -> Shipbubble (aggregator: GIG, DHL, Kwik, Redstar, Dellyman…)
* South Africa -> Bob Go (ex-uAfrica: The Courier Guy, RAM, Fastway,
  SkyNet, Internet Express; Pargo points + Bob Box lockers)
* Europe (origin list below) -> Sendcloud (160+ carriers)
* USA and every uncovered country -> Easyship (global fallback)

A provider whose keys aren't in the server env reports `configured == False`
and the partners flow falls back to the manual callback flow — the same
honesty rule as payments: never pretend a booking happened. Sendcloud is
stricter: it has no sandbox, so label-buying calls additionally require
`SENDCLOUD_LIVE_LABELS=true` or they refuse (and fall back to manual).

Payload shapes follow each provider's public API contract as documented to
date; endpoint paths are constants per class so a sandbox correction is a
one-line change. Money handling: fields whose names say minor/cents are
taken as-is; major-unit fields (`amount`, `value`) are ×100. Verify against
a real sandbox account before live traffic.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.core.config import get_settings

# Sendcloud supported ship-from origins (panel API). GB included for the UK ISO.
EU_SENDCLOUD_ORIGINS = {
    "AT", "BE", "FR", "DE", "IT", "NL", "ES", "GB", "UK",
    "CZ", "DK", "PL", "PT", "SE",
}


class ShippingError(Exception):
    """Base for provider failures surfaced to the caller/seller."""


class ShippingNotConfigured(ShippingError):
    """No keys for this provider: caller falls back to the manual flow."""


class LiveLabelsDisabled(ShippingNotConfigured):
    """Configured, but buying real labels is disabled on this server (Sendcloud dev guard)."""


class ShippingProviderError(ShippingError):
    """The provider was reached and refused/failed; the booking did not happen."""


@dataclass
class RateParams:
    origin_country: str
    destination_country: str
    pickup_address: str
    dropoff_address: str
    contact_phone: str | None = None
    weight_kg: float | None = None
    pickup_point_code: str | None = None  # Bob Go Pargo/Bob Box out-of-home point
    external_reference: str | None = None  # our tracking code
    # Coordinates captured once by the Maps picker (seller shop pin / buyer
    # saved address) and reused verbatim — never re-geocoded at booking time.
    pickup_lat: float | None = None
    pickup_lng: float | None = None
    dropoff_lat: float | None = None
    dropoff_lng: float | None = None


@dataclass
class ShipmentParams(RateParams):
    rate_raw: dict[str, Any] | None = None  # provider bits from a chosen Rate (e.g. Shipbubble token)
    courier_service: str | None = None


@dataclass
class Rate:
    courier: str
    service: str
    amount_minor: int
    currency: str
    eta_days: int | None = None
    raw: dict[str, Any] | None = None


@dataclass
class Shipment:
    external_id: str
    courier: str | None = None
    amount_minor: int | None = None
    currency: str | None = None
    label_url: str | None = None


@dataclass
class TrackingStatus:
    status: str  # partners FLOW vocabulary
    note: str | None = None


def _amount_minor(payload: dict[str, Any], default_currency: str = "") -> tuple[int | None, str]:
    """Best-effort money extraction: minor-named fields as-is, major ×100."""
    for key in ("amount_minor", "total_minor", "amount_cents", "total_charge", "price_cents"):
        if payload.get(key) is not None:
            return int(payload[key]), str(payload.get("currency") or default_currency)
    for key in ("amount", "total", "price", "value", "cost"):
        value = payload.get(key)
        if isinstance(value, dict):  # Sendcloud-style {"value": "5.99", "currency": "EUR"}
            if value.get("value") is not None:
                return round(float(value["value"]) * 100), str(value.get("currency") or default_currency)
            continue
        if value is not None:
            return round(float(value) * 100), str(payload.get("currency") or default_currency)
    return None, default_currency


def _coords(lat: float | None, lng: float | None) -> dict[str, Any]:
    """Latitude/longitude pair for an address payload, or {} when either
    coordinate is unknown (address-string-only rides stay untouched)."""
    if lat is None or lng is None:
        return {}
    return {"latitude": lat, "longitude": lng}


class ShippingProvider(ABC):
    slug: str = ""

    def __init__(self, settings: Any = None, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.settings = settings or get_settings()
        self._transport = transport

    @property
    @abstractmethod
    def configured(self) -> bool:
        ...

    def _require_configured(self) -> None:
        if not self.configured:
            raise ShippingNotConfigured(f"{self.slug} is not configured (missing API key).")

    async def _request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        auth: tuple[str, str] | None = None,
        json_body: Any = None,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(
                headers=headers or {}, auth=auth, transport=self._transport,
                timeout=httpx.Timeout(20.0, connect=5.0),
            ) as client:
                response = await client.request(method, url, json=json_body, params=params)
        except httpx.HTTPError as exc:
            raise ShippingProviderError(f"{self.slug} could not be reached ({type(exc).__name__}).") from exc
        try:
            payload = response.json()
        except ValueError:
            payload = {}
        if response.status_code >= 400 or payload.get("success") is False or payload.get("status") is False:
            message = (
                payload.get("message") or payload.get("error")
                or f"{self.slug} refused the request (HTTP {response.status_code})."
            )
            raise ShippingProviderError(str(message))
        return payload if isinstance(payload, dict) else {"data": payload}

    @abstractmethod
    async def get_rates(self, params: RateParams) -> list[Rate]:
        ...

    @abstractmethod
    async def create_shipment(self, params: ShipmentParams) -> Shipment:
        ...

    @abstractmethod
    async def track(self, external_id: str) -> TrackingStatus:
        ...

    def verify_webhook(self, body: bytes, headers: dict[str, str]) -> dict[str, Any] | None:
        """Return {"external_id", "status", "note"} or None when this provider
        does not own webhook verification for its slug."""
        return None


# --------------------------------------------------------------------------- Shipbubble

class ShipbubbleProvider(ShippingProvider):
    """Nigeria aggregator. Auth: Bearer API key; webhooks HMAC-SHA512 in
    `x-ship-signature` over the raw body with the webhook secret."""

    slug = "shipbubble"
    RATES_PATH = "/rates"
    SHIPMENTS_PATH = "/shipments"
    STATUS_MAP = {
        "pending": "requested", "created": "requested", "drafted": "requested",
        "accepted": "accepted", "confirmed": "accepted",
        "picked_up": "picked_up", "picked up": "picked_up", "in_transit": "picked_up",
        "on_the_way": "picked_up", "delivered": "delivered",
        "cancelled": "cancelled", "canceled": "cancelled", "failed": "failed",
    }

    @property
    def configured(self) -> bool:
        return bool(self.settings.SHIPBUBBLE_API_KEY)

    @property
    def base_url(self) -> str:
        return (self.settings.SHIPBUBBLE_BASE_URL or "https://api.shipbubble.com/v1").rstrip("/")

    def _headers(self) -> dict[str, str]:
        self._require_configured()
        return {"Authorization": f"Bearer {self.settings.SHIPBUBBLE_API_KEY}", "Content-Type": "application/json"}

    @classmethod
    def _map_status(cls, raw: Any) -> str:
        return cls.STATUS_MAP.get(str(raw or "").strip().lower(), "accepted")

    async def get_rates(self, params: RateParams) -> list[Rate]:
        body = {
            "sender_address": {"name": "TradeFair seller", "address": params.pickup_address,
                               "phone": params.contact_phone or "",
                               **_coords(params.pickup_lat, params.pickup_lng)},
            "recipient_address": {"address": params.dropoff_address, "phone": params.contact_phone or "",
                                  **_coords(params.dropoff_lat, params.dropoff_lng)},
            "weight": params.weight_kg or 1,
            "quantity": 1,
            "item_description": "Order",
        }
        payload = await self._request("POST", f"{self.base_url}{self.RATES_PATH}", headers=self._headers(), json_body=body)
        data = payload.get("data") or {}
        token = data.get("request_token")
        rates: list[Rate] = []
        for item in data.get("couriers") or data.get("rates") or []:
            amount, currency = _amount_minor(item, "NGN")
            if amount is None:
                continue
            rates.append(Rate(
                courier=str(item.get("courier_name") or item.get("name") or item.get("courier_id") or "courier"),
                service=str(item.get("service_code") or item.get("service") or ""),
                amount_minor=amount,
                currency=currency or "NGN",
                eta_days=item.get("delivery_days") or item.get("estimated_days"),
                raw={"request_token": token, "courier_id": item.get("courier_id") or item.get("id"),
                     "service_code": item.get("service_code") or item.get("service")},
            ))
        return rates

    async def create_shipment(self, params: ShipmentParams) -> Shipment:
        raw = params.rate_raw
        rates: list[Rate] = []
        if not raw or not raw.get("request_token"):
            rates = await self.get_rates(params)
            if not rates:
                raise ShippingProviderError("shipbubble returned no courier rates for this route.")
            want = (params.courier_service or "").strip().lower()
            picked = next(
                (r for r in rates if want and want in (r.service.lower(), r.courier.lower())),
                None,
            )
            chosen = picked or min(rates, key=lambda r: r.amount_minor)
            raw = chosen.raw or {}
        else:
            chosen = None
        body = {
            "request_token": raw.get("request_token"),
            "service_code": raw.get("service_code") or params.courier_service,
            "courier_id": raw.get("courier_id"),
        }
        if params.external_reference:
            body["reference"] = params.external_reference
        payload = await self._request("POST", f"{self.base_url}{self.SHIPMENTS_PATH}", headers=self._headers(), json_body=body)
        data = payload.get("data") or payload
        shipment = data.get("shipment") or data
        external_id = shipment.get("id") or shipment.get("reference") or shipment.get("shipment_id")
        if not external_id:
            raise ShippingProviderError("shipbubble booking response carried no shipment id.")
        amount = chosen.amount_minor if chosen else None
        currency = chosen.currency if chosen else "NGN"
        if amount is None:
            amount, currency = _amount_minor(shipment, currency)
        return Shipment(external_id=str(external_id), courier=chosen.courier if chosen else None,
                        amount_minor=amount, currency=currency or "NGN",
                        label_url=shipment.get("label_url") or shipment.get("tracking_url"))

    async def track(self, external_id: str) -> TrackingStatus:
        payload = await self._request("GET", f"{self.base_url}{self.SHIPMENTS_PATH}/{external_id}", headers=self._headers())
        data = payload.get("data") or payload
        shipment = data.get("shipment") or data
        raw_status = shipment.get("status") or shipment.get("current_status")
        return TrackingStatus(status=self._map_status(raw_status), note=str(raw_status) if raw_status else None)

    def verify_webhook(self, body: bytes, headers: dict[str, str]) -> dict[str, Any] | None:
        secret = self.settings.SHIPBUBBLE_WEBHOOK_SECRET
        if not secret:
            return None  # router falls back to the generic partner callback
        signature = (headers.get("x-ship-signature") or headers.get("X-Ship-Signature") or "").strip()
        expected = hmac.new(secret.encode(), body, hashlib.sha512).hexdigest()
        if not signature or not hmac.compare_digest(signature, expected):
            raise ShippingProviderError("Invalid shipbubble webhook signature.")
        try:
            data = json.loads(body.decode() or "{}")
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ShippingProviderError("Malformed shipbubble webhook body.") from exc
        shipment = data.get("data") or data
        external_id = shipment.get("shipment_id") or shipment.get("reference") or shipment.get("id")
        if not external_id:
            return None
        raw_status = shipment.get("status") or shipment.get("current_status")
        return {"external_id": str(external_id), "status": self._map_status(raw_status),
                "note": str(raw_status) if raw_status else None}


# --------------------------------------------------------------------------- Bob Go (ZA)

class BobGoProvider(ShippingProvider):
    """South Africa (ex-uAfrica). Bearer key; sandbox base unless production.
    Amounts handled in cents per the `_amount_minor` convention."""

    slug = "bobgo"
    RATES_PATH = "/rates"
    SHIPMENTS_PATH = "/shipments"
    SANDBOX_URL = "https://api.sandbox.bobgo.co.za/v2"
    PRODUCTION_URL = "https://api.bobgo.co.za/v2"
    STATUS_MAP = {
        "created": "requested", "booked": "accepted", "accepted": "accepted",
        "collected": "picked_up", "picked_up": "picked_up", "in_transit": "picked_up",
        "out_for_delivery": "picked_up", "delivered": "delivered",
        "cancelled": "cancelled", "canceled": "cancelled", "failed": "failed",
    }

    @property
    def configured(self) -> bool:
        return bool(self.settings.BOBGO_API_KEY)

    @property
    def base_url(self) -> str:
        if self.settings.BOBGO_BASE_URL:
            return self.settings.BOBGO_BASE_URL.rstrip("/")
        env = str(getattr(self.settings, "APP_ENV", "") or "").lower()
        return self.PRODUCTION_URL if env == "production" else self.SANDBOX_URL

    def _headers(self) -> dict[str, str]:
        self._require_configured()
        return {"Authorization": f"Bearer {self.settings.BOBGO_API_KEY}", "Content-Type": "application/json"}

    @classmethod
    def _map_status(cls, raw: Any) -> str:
        return cls.STATUS_MAP.get(str(raw or "").strip().lower(), "accepted")

    def _parcel(self, params: RateParams) -> dict[str, Any]:
        parcel: dict[str, Any] = {"weight_kg": params.weight_kg or 1}
        if params.pickup_point_code:
            parcel["pickup_point_code"] = params.pickup_point_code
        return parcel

    async def get_rates(self, params: RateParams) -> list[Rate]:
        body = {
            "origin": {"country": params.origin_country, "address": params.pickup_address,
                       **_coords(params.pickup_lat, params.pickup_lng)},
            "destination": {"country": params.destination_country, "address": params.dropoff_address,
                            **_coords(params.dropoff_lat, params.dropoff_lng)},
            "parcels": [self._parcel(params)],
        }
        payload = await self._request("POST", f"{self.base_url}{self.RATES_PATH}", headers=self._headers(), json_body=body)
        data = payload.get("data") or payload
        items = data.get("rates") or data.get("quotes") or (data if isinstance(data, list) else [])
        rates: list[Rate] = []
        for item in items if isinstance(items, list) else []:
            amount, currency = _amount_minor(item, "ZAR")
            if amount is None:
                continue
            rates.append(Rate(
                courier=str(item.get("courier_name") or item.get("courier") or item.get("name") or "courier"),
                service=str(item.get("service_name") or item.get("service") or ""),
                amount_minor=amount, currency=currency or "ZAR",
                eta_days=item.get("eta_days") or item.get("delivery_days"),
                raw={"service": item.get("service") or item.get("service_name")},
            ))
        return rates

    async def create_shipment(self, params: ShipmentParams) -> Shipment:
        body = {
            "origin": {"country": params.origin_country, "address": params.pickup_address,
                       **_coords(params.pickup_lat, params.pickup_lng)},
            "destination": {"country": params.destination_country, "address": params.dropoff_address,
                            "pickup_point_code": params.pickup_point_code,
                            **_coords(params.dropoff_lat, params.dropoff_lng)},
            "parcels": [self._parcel(params)],
            "contact_phone": params.contact_phone,
        }
        if params.courier_service:
            body["service"] = params.courier_service
        if params.external_reference:
            body["reference"] = params.external_reference
        payload = await self._request("POST", f"{self.base_url}{self.SHIPMENTS_PATH}", headers=self._headers(), json_body=body)
        data = payload.get("data") or payload
        shipment = data.get("shipment") or data
        external_id = shipment.get("id") or shipment.get("shipment_id") or shipment.get("reference")
        if not external_id:
            raise ShippingProviderError("bobgo booking response carried no shipment id.")
        amount, currency = _amount_minor(shipment, "ZAR")
        return Shipment(external_id=str(external_id), courier=shipment.get("courier_name") or params.courier_service,
                        amount_minor=amount, currency=currency or "ZAR")

    async def track(self, external_id: str) -> TrackingStatus:
        payload = await self._request("GET", f"{self.base_url}{self.SHIPMENTS_PATH}/{external_id}", headers=self._headers())
        data = payload.get("data") or payload
        shipment = data.get("shipment") or data
        raw_status = shipment.get("status") or shipment.get("current_status")
        return TrackingStatus(status=self._map_status(raw_status), note=str(raw_status) if raw_status else None)


# --------------------------------------------------------------------------- Sendcloud (EU)

class SendcloudProvider(ShippingProvider):
    """Europe panel API, Basic auth (public:secret). No sandbox exists, so
    `create_shipment` (which buys a real label) refuses unless
    SENDCLOUD_LIVE_LABELS is enabled on this server."""

    slug = "sendcloud"
    ANNOUNCE_PATH = "/shipments/announce"
    SHIPMENTS_PATH = "/shipments"
    METHODS_PATH = "/shipping-methods"
    STATUS_MAP = {
        "announced": "accepted", "accepted": "accepted", "picked_up": "picked_up",
        "in_transit": "picked_up", "out_for_delivery": "picked_up",
        "delivered": "delivered", "cancelled": "cancelled", "canceled": "cancelled",
        "failed": "failed", "error": "failed",
    }

    @property
    def configured(self) -> bool:
        return bool(self.settings.SENDCLOUD_PUBLIC_KEY and self.settings.SENDCLOUD_SECRET_KEY)

    @property
    def base_url(self) -> str:
        return (self.settings.SENDCLOUD_BASE_URL or "https://panel.sendcloud.sc/api/v2").rstrip("/")

    def _auth(self) -> tuple[str, str]:
        self._require_configured()
        return (self.settings.SENDCLOUD_PUBLIC_KEY, self.settings.SENDCLOUD_SECRET_KEY)

    @classmethod
    def _map_status(cls, raw: Any) -> str:
        return cls.STATUS_MAP.get(str(raw or "").strip().lower(), "accepted")

    async def get_rates(self, params: RateParams) -> list[Rate]:
        payload = await self._request(
            "GET", f"{self.base_url}{self.METHODS_PATH}", auth=self._auth(),
            params={"from_country": params.origin_country, "to_country": params.destination_country,
                    "weight": params.weight_kg or 1},
        )
        items = payload.get("shipping_methods") or payload.get("data") or []
        rates: list[Rate] = []
        for item in items if isinstance(items, list) else []:
            amount, currency = _amount_minor(item, "EUR")
            if amount is None:
                continue
            rates.append(Rate(
                courier=str(item.get("courier_name") or item.get("name") or "courier"),
                service=str(item.get("name") or item.get("id") or ""),
                amount_minor=amount, currency=currency or "EUR",
                eta_days=item.get("eta_days"),
                raw={"shipping_method_id": item.get("id")},
            ))
        return rates

    async def create_shipment(self, params: ShipmentParams) -> Shipment:
        if not self.settings.SENDCLOUD_LIVE_LABELS:
            raise LiveLabelsDisabled(
                "sendcloud live labels are disabled on this server "
                "(set SENDCLOUD_LIVE_LABELS=true to buy real labels)."
            )
        body = {
            "shipment": {
                "to": {"name": "Recipient", "address": params.dropoff_address,
                       "country": params.destination_country,
                       **_coords(params.dropoff_lat, params.dropoff_lng)},
                "from": {"address": params.pickup_address, "country": params.origin_country,
                         **_coords(params.pickup_lat, params.pickup_lng)},
                "parcels": [{"weight": {"value": params.weight_kg or 1, "unit": "kilogram"}}],
                "external_reference": params.external_reference,
            }
        }
        if params.rate_raw and params.rate_raw.get("shipping_method_id") is not None:
            body["shipment"]["shipping_method_id"] = params.rate_raw["shipping_method_id"]
        payload = await self._request("POST", f"{self.base_url}{self.ANNOUNCE_PATH}", auth=self._auth(), json_body=body)
        data = payload.get("shipment") or payload.get("data") or payload
        external_id = data.get("id") or data.get("parcel_id")
        if not external_id:
            raise ShippingProviderError("sendcloud announce response carried no shipment id.")
        amount, currency = _amount_minor(data, "EUR")
        return Shipment(external_id=str(external_id), courier=params.courier_service,
                        amount_minor=amount, currency=currency or "EUR")

    async def track(self, external_id: str) -> TrackingStatus:
        payload = await self._request("GET", f"{self.base_url}{self.SHIPMENTS_PATH}/{external_id}", auth=self._auth())
        data = payload.get("shipment") or payload.get("data") or payload
        raw_status = data.get("status")
        return TrackingStatus(status=self._map_status(raw_status), note=str(raw_status) if raw_status else None)


# --------------------------------------------------------------------------- Easyship (US + global fallback)

class EasyshipProvider(ShippingProvider):
    """US provider and the global fallback for any origin without a regional
    provider. Bearer key; amounts in cents."""

    slug = "easyship"
    RATES_PATH = "/rates"
    SHIPMENTS_PATH = "/shipments"
    STATUS_MAP = {
        "processing": "requested", "created": "requested", "pending": "requested",
        "picked_up": "picked_up", "in_transit": "picked_up", "out_for_delivery": "picked_up",
        "delivered": "delivered", "cancelled": "cancelled", "canceled": "cancelled",
        "failed": "failed", "error": "failed", "returned": "failed",
    }

    @property
    def configured(self) -> bool:
        return bool(self.settings.EASYSHIP_API_KEY)

    @property
    def base_url(self) -> str:
        return (self.settings.EASYSHIP_BASE_URL or "https://api.easyship.com/2024-09").rstrip("/")

    def _headers(self) -> dict[str, str]:
        self._require_configured()
        return {"Authorization": f"Bearer {self.settings.EASYSHIP_API_KEY}", "Content-Type": "application/json"}

    @classmethod
    def _map_status(cls, raw: Any) -> str:
        return cls.STATUS_MAP.get(str(raw or "").strip().lower(), "accepted")

    def _addresses(self, params: RateParams) -> dict[str, Any]:
        return {
            "origin_address": {"country": params.origin_country, "address": params.pickup_address,
                                 **_coords(params.pickup_lat, params.pickup_lng)},
            "destination_address": {"country": params.destination_country, "address": params.dropoff_address,
                                    **_coords(params.dropoff_lat, params.dropoff_lng)},
            "parcels": [{"actual_weight": params.weight_kg or 1}],
        }

    async def get_rates(self, params: RateParams) -> list[Rate]:
        payload = await self._request("POST", f"{self.base_url}{self.RATES_PATH}", headers=self._headers(),
                                      json_body=self._addresses(params))
        rates: list[Rate] = []
        for item in payload.get("rates") or []:
            amount, currency = _amount_minor(item, "USD")
            if amount is None:
                continue
            eta = item.get("max_delivery_time") or item.get("min_delivery_time")
            rates.append(Rate(
                courier=str(item.get("courier_name") or item.get("courier") or "courier"),
                service=str(item.get("service_name") or item.get("id") or ""),
                amount_minor=amount, currency=currency or "USD",
                eta_days=int(eta) if isinstance(eta, (int, float)) else None,
                raw={"courier_service_id": item.get("id")},
            ))
        return rates

    async def create_shipment(self, params: ShipmentParams) -> Shipment:
        body = self._addresses(params)
        service_id = (params.rate_raw or {}).get("courier_service_id") or params.courier_service
        if service_id:
            body["courier_service_id"] = service_id
        if params.external_reference:
            body["order_data"] = {"reference": params.external_reference}
        payload = await self._request("POST", f"{self.base_url}{self.SHIPMENTS_PATH}", headers=self._headers(), json_body=body)
        shipment = payload.get("shipment") or payload
        external_id = shipment.get("id") or shipment.get("shipment_id") or shipment.get("tracking_number")
        if not external_id:
            raise ShippingProviderError("easyship booking response carried no shipment id.")
        amount, currency = _amount_minor(shipment.get("shipment_rates") or shipment, "USD")
        return Shipment(external_id=str(external_id), courier=shipment.get("courier_name") or params.courier_service,
                        amount_minor=amount, currency=currency or "USD")

    async def track(self, external_id: str) -> TrackingStatus:
        payload = await self._request("GET", f"{self.base_url}{self.SHIPMENTS_PATH}/{external_id}", headers=self._headers())
        shipment = payload.get("shipment") or payload
        raw_status = shipment.get("tracking_status") or shipment.get("status")
        if isinstance(raw_status, dict):
            raw_status = raw_status.get("state")
        return TrackingStatus(status=self._map_status(raw_status), note=str(raw_status) if raw_status else None)


# --------------------------------------------------------------------------- routing & fees

_PROVIDERS: dict[str, type[ShippingProvider]] = {
    ShipbubbleProvider.slug: ShipbubbleProvider,
    BobGoProvider.slug: BobGoProvider,
    SendcloudProvider.slug: SendcloudProvider,
    EasyshipProvider.slug: EasyshipProvider,
}


def provider_by_slug(slug: str | None, settings: Any = None,
                     transport: httpx.AsyncBaseTransport | None = None) -> ShippingProvider | None:
    """The provider behind a Partner slug, or None for manual partners."""
    cls = _PROVIDERS.get((slug or "").strip().lower())
    return cls(settings=settings, transport=transport) if cls else None


def provider_for_country(country_code: str | None, settings: Any = None,
                         transport: httpx.AsyncBaseTransport | None = None) -> ShippingProvider:
    """Route by the shipment origin (seller) country; Easyship is the fallback."""
    cc = (country_code or "").strip().upper()
    if cc == "NG":
        cls: type[ShippingProvider] = ShipbubbleProvider
    elif cc == "ZA":
        cls = BobGoProvider
    elif cc in EU_SENDCLOUD_ORIGINS:
        cls = SendcloudProvider
    else:
        cls = EasyshipProvider  # US, and every uncovered country
    return cls(settings=settings, transport=transport)


def regional_service_fee(country_code: str | None, settings: Any = None) -> tuple[int, str]:
    """TradeFair's flat service fee by seller country, in that currency's minor
    units. Anchored at the same local "don't-think-about-it" position per
    market (see docs/MONETIZATION.md), configurable via DELIVERY_FEE_* env."""
    s = settings or get_settings()
    cc = (country_code or "").strip().upper()
    if cc == "ZA":
        return int(s.DELIVERY_FEE_ZA_MINOR), "ZAR"
    if cc == "US":
        return int(s.DELIVERY_FEE_US_MINOR), "USD"
    if cc in EU_SENDCLOUD_ORIGINS:
        return int(s.DELIVERY_FEE_EU_MINOR), "EUR"
    if cc == "NG":
        return int(s.DELIVERY_FEE_NG_MINOR), "NGN"
    return int(s.DELIVERY_FEE_FALLBACK_MINOR), "USD"

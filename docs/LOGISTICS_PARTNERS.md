# Logistics partners — who dominates where, and how to plug them in

TradeFair books deliveries through admin-registered `Partner` rows (kind
`delivery`), each with a `region` label, its own fee (flat + bps), and a
`webhook_secret` for signed callbacks. Every booking also records TradeFair's
flat ₦500 platform fee (`PLATFORM_DELIVERY_FEE_MINOR`). The strategy: **one
aggregator per region** (a single API key that reaches the couriers who
dominate that market) plus direct fleets where one company owns a city.

Researched against each provider's current developer docs/onboarding, Dec 2026.

## Nigeria (home market)

| Partner | Type | API | Keys |
|---|---|---|---|
| **Shipbubble** ⭐ | Aggregator, 50+ couriers (GIG, DHL, Kwik, Redstar, Dellyman…) | Rates + booking + labels + tracking + webhooks (`x-ship-signature` HMAC-SHA512) at `api.shipbubble.com/v1` | Self-serve: register, dashboard → API key (test key provided). One account per origin country |
| **Sendbox** | Aggregator (GIGL, Red Star Express, Courier Plus, DHL) | OAuth2 client credentials; rate shop → book → waybill + tracking | Self-serve account; client id/secret |
| **Kwik Delivery** | Own fleet, same-day last-mile, mainly Lagos + Abuja | Live quote + task booking + tracking link | Business account via Kwik |
| **GIG Logistics (GIGL)** | Nigeria's largest courier, direct | REST + Bearer token: create shipment, track | Account code + token (contact GIGL for API access) |
| Sendstack / FEZ | Aggregators/own fleets (Lagos-strong) | Offers/booking/tracking; FEZ by state+weight | app id/secret (Sendstack); user/password (FEZ) |

**Recommendation: Shipbubble first** — one key reaches essentially every
Nigerian courier that matters, rates are comparable per route, and booking
uses a rate token (quote-then-book), which fits our flow: quote at checkout,
book at fulfilment, our ₦500 fee added on our side. Sendbox is the backup
aggregator; Kwik is the direct same-city fleet.

## Europe

| Partner | Coverage | API | Keys |
|---|---|---|---|
| **Sendcloud** ⭐ | 160+ carriers (DHL, DPD, GLS, PostNL, UPS, national posts). Ship **from** AT, BE, FR, DE, IT, NL, ES, UK (+ CZ/DK/PL/PT/SE with own contract) **to** worldwide | Shipments/orders/tracking/returns API; HTTP Basic auth | Self-serve: Integrations → public + secret key. Free tier exists. **No sandbox** — every announce buys a real label from the wallet |

## Global / cross-border

| Partner | Coverage | API | Keys |
|---|---|---|---|
| **Easyship** ⭐ | 550+ carrier services, 55+ origin markets → 200+ countries | Rates, labels, tracking, customs/duties, address validation; Bearer token | Self-serve free plan, key in minutes; pay-as-you-go |
| **Shippo** | US-centric (+ UK/DE/FR/Nordics), USPS/UPS/FedEx/DHL | REST rates + labels | Self-serve API key |

Easyship is the one-integration answer for "ship from anywhere to anywhere";
Shippo is the lighter US-first option. (EasyPost explicitly does **not**
support Nigerian domestic carriers — Sendbox/Shipbubble/GIGL cover that.)

## Middle East & Egypt

| Partner | Coverage | API | Keys |
|---|---|---|---|
| **Aramex** | Broadest MENA network + international (also AU/NZ) | Shipping/rate/tracking APIs (legacy SOAP/WSDL + newer aramexConnect) | Needs an Aramex business account + credentials before you can test |
| **Bosta** | Egypt specialist, COD-strong, published zone prices | REST v2, create/track/label/cancel, webhooks (static auth header — no payload signature) | Self-serve: dashboard API key (viewer/editor/full scopes) after phone OTP |

## Asia-Pacific

| Partner | Coverage | API |
|---|---|---|
| **Shippit / Starshipit** | Australia & NZ (Australia Post, StarTrack, Aramex AU, CouriersPlease) | One aggregator key, no own carrier contracts needed |

## How a partner plugs into TradeFair

Existing flow (`partners` module): admin creates the `Partner` row → business
enables it → seller requests delivery on an approved order → status callbacks
arrive signed with the partner's `webhook_secret`. One `Partner` row per
aggregator (region = its home market); TradeFair's flat service fee is added
at booking regardless of partner.

## Implemented: regional API providers

`backend/app/modules/partners/providers.py` — one `ShippingProvider` interface
(`get_rates`, `create_shipment`, `track`) with an implementation per region,
routed by the seller business's `country_code`:

| Origin | Provider (Partner slug) | Base URL | Aggregates | Auth |
|---|---|---|---|---|
| NG | Shipbubble (`shipbubble`) | `https://app.shipbubble.com/api/v1` (configurable) | GIG, DHL, Kwik, Redstar, Dellyman, Gokada | Bearer |
| ZA | Bob Go (`bobgo`) | sandbox `https://api.sandbox.bobgo.co.za/v2`; production `https://api.bobgo.co.za/v2` | The Courier Guy, RAM, Fastway, SkyNet, Internet Express; Pargo pickup points + Bob Box lockers | Bearer |
| EU (AT BE CZ DE DK ES FR GB IE IT NL PL PT SE) | Sendcloud (`sendcloud`) | `https://panel.sendcloud.sc/api/v2` | DHL, DPD, GLS, PostNL, national posts (160+) | Basic (public+secret) |
| US + all uncovered countries | Easyship (`easyship`) | `https://api.easyship.com/2024-09` | USPS, UPS, FedEx, DHL (550+) | Bearer |

Behaviour:

- **Booking**: seller requests a delivery as before; when the partner is an
  API provider with a key configured, a shipment is booked via the API, the
  courier's real rate is stored as the delivery fee, and the external
  shipment id is recorded. Without a key (or when Sendcloud's live-label
  guard is off) the booking still succeeds through the manual flow with an
  event note saying it was not booked via API — never a fake success.
- **Quotes**: `GET /businesses/{id}/partners/{partner_id}/rates` returns live
  courier options plus TradeFair's regional service fee; `configured: false`
  means manual pricing still applies.
- **Status webhooks**: Shipbubble callbacks are authenticated with their
  endpoint secret (`SHIPBUBBLE_WEBHOOK_SECRET`, HMAC-SHA512 over the raw body,
  header `x-ship-signature`) and then move the delivery through the same
  transition rules as the generic signed callback. Bob Box/Pargo pickup codes
  pass through `pickup_point_code` at booking.
- **Sendcloud has no sandbox** — every label call is a real shipment — so
  `create_shipment` refuses unless `SENDCLOUD_LIVE_LABELS=true`. Rates
  (`get_rates`) work anytime with keys present.
- **Bob Go endpoint** is sandbox unless `APP_ENV=production` (or
  `BOBGO_BASE_URL` is set explicitly).

### TradeFair's delivery service fee (per region)

A flat platform charge layered on top of the real courier rate — *not* the
courier cost. Priced so it sits at the same local "trivial,
don't-think-about-it" position everywhere rather than converted from naira
at an FX rate nobody can predict:

| Region | Fee | Config |
|---|---|---|
| Nigeria | ₦200 flat | `DELIVERY_FEE_NG_MINOR=20000` |
| South Africa | R20 flat | `DELIVERY_FEE_ZA_MINOR=2000` |
| Europe | €2 flat | `DELIVERY_FEE_EU_MINOR=200` |
| USA + fallback | $2 flat | `DELIVERY_FEE_US_MINOR=200`, `DELIVERY_FEE_FALLBACK_MINOR=200` |

### Environment keys (test keys by default; live gated)

| Variable | For | Notes |
|---|---|---|
| `SHIPBUBBLE_API_KEY`, `SHIPBUBBLE_BASE_URL`, `SHIPBUBBLE_WEBHOOK_SECRET` | Shipbubble | Use the dashboard **test** key until go-live; set the webhook secret to verify callbacks |
| `BOBGO_API_KEY`, `BOBGO_BASE_URL` | Bob Go | Sandbox base by default; leave `BOBGO_BASE_URL` empty and set `APP_ENV=production` for live |
| `SENDCLOUD_PUBLIC_KEY`, `SENDCLOUD_SECRET_KEY`, `SENDCLOUD_LIVE_LABELS`, `SENDCLOUD_BASE_URL` | Sendcloud | No sandbox — labels stay off until `SENDCLOUD_LIVE_LABELS=true` |
| `EASYSHIP_API_KEY`, `EASYSHIP_BASE_URL` | Easyship | Free self-serve key |

Admin setup mirrors the existing flow: create one `Partner` per provider with
slug `shipbubble` / `bobgo` / `sendcloud` / `easyship` and its home region,
then set the env keys above. The slugs are the wiring — a partner row with a
matching slug automatically books through that provider API when configured.

> Provider payload shapes follow each vendor's published contract and are
> unit-tested against mocked transports (`backend/tests/test_shipping.py`);
> verify against a real sandbox/test account before live traffic.

## Locations: capture once, reuse at booking

Shipping needs coordinates, but the backend never geocodes. Both sides of a
delivery carry a pin resolved once by the Google Maps location picker
(Places suggestions + Geocoding, in a WebView — `frontend/src/maps/`):

- **Sellers**: shop pin at business setup (optional) or later via
  `PUT /businesses/{id}/location` → `businesses.location_lat/lng/address`.
  The free-text market/street/LGA fields remain the human directions; the
  pin is where on the map. Exposed on seller payloads for buyer-facing maps.
- **Buyers**: default delivery address at profile setup via
  `PUT /auth/me/delivery-address` → `users.default_delivery_lat/lng/address`
  (one address for now; the picker contract allows many later).

At booking, `request_delivery` passes the saved coordinates straight into
`ShipmentParams` (all four providers include `latitude`/`longitude` in their
address payloads) and snapshots them on the delivery row
(`pickup_lat/lng`, `dropoff_lat/lng`). Street-address strings fall back to
the saved formatted address — no re-geocoding anywhere on the server.

Map display reuses the same coordinates: `ShopMap` on the seller page (shop
pin) and on live delivery jobs in the seller delivery screen (pickup +
drop-off pins). If the Maps script cannot load, the picker degrades to
manual address text and maps render pin labels as plain text — never a
fake map.

Cost controls in `LocationPicker`: 300ms-debounced autocomplete,
AutocompleteSessionTokens rotated per selection, and saved pins are never
re-geocoded. The demo key works with no billing for now; before production,
swap in a Standard key restricted to Maps JavaScript API + Places API (New)
+ Geocoding API (by app ID, with daily quota caps) via
`EXPO_PUBLIC_GOOGLE_MAPS_API_KEY` (backend twin: `GOOGLE_MAPS_API_KEY`).

## Recommended integration order

1. **Shipbubble** (Nigeria) — home market, one key, broadest local coverage.
2. **Sendcloud** (Europe) or **Easyship** (global) — first expansion region,
   depending on where sellers/orders actually are.
3. Direct fleets (Kwik for Lagos/Abuja same-day; Bosta for Egypt) where an
   aggregator's rates lose to a local specialist.

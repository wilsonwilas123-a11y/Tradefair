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
arrive signed with the partner's `webhook_secret`. An API adapter adds, per
partner: quote (where the aggregator supports it), book/label, tracking sync,
and callback verification — behind env config, answering honestly
"not configured" until keys exist (same pattern as Paystack). One `Partner`
row per aggregator (region = its home market); the ₦500 TradeFair fee is
added at booking regardless of partner.

## Recommended integration order

1. **Shipbubble** (Nigeria) — home market, one key, broadest local coverage.
2. **Sendcloud** (Europe) or **Easyship** (global) — first expansion region,
   depending on where sellers/orders actually are.
3. Direct fleets (Kwik for Lagos/Abuja same-day; Bosta for Egypt) where an
   aggregator's rates lose to a local specialist.

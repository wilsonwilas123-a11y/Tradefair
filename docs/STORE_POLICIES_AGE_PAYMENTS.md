# Store policies: payments per channel, and age rules for teens (13–17)

Verified against Google Play, Apple App Store, UK/EU/AU/US regulators in
December 2026. **Scope decision (product): Nigeria is excluded from the
strict-age machinery below.** NG accounts keep the pre-existing behaviour
(conservative `is_under_18`, schema-level 13+ minimum) and are never blocked
by the new gates. Everything else follows the strict-country rules.

---

## 1. Which payment rail may we use, where?

Two store policies decide this, and they split the world the same way:
**physical goods/services** vs **digital goods/services consumed in-app**.

### Google Play Payments policy
- Digital goods, subscriptions, and in-app feature unlocks **must** use
  Google Play Billing. Steering users to another payment method inside the
  app is prohibited (outside enrolled alternative-billing programs).
- Physical goods and physical services (marketplace orders, food delivery,
  transport, tickets…) **must not** use Play Billing; use a normal gateway.
- US exception after the Epic injunction (live since 29 Oct 2025; programs
  launched 9 Dec 2025): US users may be offered alternative billing and
  external links. EEA: alternative-billing programs exist for DMA compliance.
- Where Play Billing is unavailable in a country, its mandate doesn't apply.

### Apple App Review Guidelines 3.1.1 / 3.1.3
- Unlocking features/subscriptions/content **must** use In-App Purchase
  (3.1.1). No license keys, no homegrown unlock mechanisms.
- Physical goods/services consumed outside the app **must not** use IAP —
  Apple Pay / card / external rails are required (3.1.3(e)). Real-time
  1-to-1 person-to-person services may use other methods (3.1.3(d));
  TradeFair's features are 1-to-many, so IAP applies to digital goods.
- US storefront exception (court order, Apr–May 2025; litigation ongoing):
  external purchase links/buttons are allowed on US storefronts. It is a
  **link-out to the web checkout**, not an in-app card form. EEA:
  alternative-terms programs exist.

### TradeFair's mapping (implemented in `billing/service.py::payment_routes`)

| Purchase | Channel | Rail |
|---|---|---|
| Marketplace order (physical goods) | any | External gateway (Paystack/Stripe/Interswitch…) |
| Delivery booking fees (physical service) | any | External gateway |
| Plans: AI credits, Chat Saver, Remove Ads, Verified Seller, seller ads (digital) | web | External gateway |
| same | android | **Google Play Billing** (US alt-billing when enrolled) |
| same | ios | **Apple IAP** (US external purchase link-out when enabled) |

`POST /billing/checkout` takes `channel` (`web|android|ios`). On store
channels it answers `required_rail` + `awaiting_store_purchase` (or an honest
503 until store keys exist). After the client completes the store purchase,
`POST /billing/store/{google_play|apple}/verify` confirms the credential with
the store's server API (`app/core/store_billing.py`) and grants through the
same verified-event path as webhooks — idempotent on the store transaction
reference, so replays cannot double-extend a subscription.

**Still to do before launch (operator + app work, not faked here):**
create matching products in Play Console / App Store Connect for every
catalog key; client-side BillingClient/StoreKit purchase flows in the app;
renewal notifications (Play RTDN / Apple Server Notifications) — today's
grant covers the initial purchase; full Apple JWS chain validation against
the Apple Root CA (leaf-signature + bundle/product binding is implemented);
enrol in US alternative-billing / external-purchase programs and flip
`GOOGLE_PLAY_ALT_BILLING_US` / `APPLE_EXTERNAL_PURCHASE_US`.

---

## 2. Age rules: what "strict" actually requires

Self-declared date of birth is **not** sufficient anywhere strict. Four
regimes converge on the same shape:

- **UK Online Safety Act / Ofcom**: services likely accessed by children
  must assess children's access; content risks require *highly effective age
  assurance* (accurate, robust, reliable, fair; a challenge age above the
  threshold plus liveness). Ofcom-recognised methods: photo-ID matching,
  facial age estimation, digital identity services, credit-card checks,
  mobile operator checks, open banking. **Not capable**: self-declaration,
  debit-card payment, T&Cs saying "18+ only".
- **EU GDPR Art. 8**: below the national consent age (13–16, table below),
  consent for information-society services must be given by the holder of
  parental responsibility, and the controller must make *reasonable efforts*
  to verify — a teen ticking "my parent agrees" is not verification.
- **Australia SMMA** (in force Dec 2025): platforms must take reasonable
  steps to prevent under-16 accounts. TradeFair (commerce, not social
  interaction as sole purpose) is likely out of scope, but eSafety doctrine
  is adopted anyway: a "waterfall" of methods, **never government ID as the
  only option**, age data not reused for other purposes.
- **US**: COPPA (<13) makes *actual knowledge* toxic — receiving an
  under-13 signal creates VPC duties, so under-13 accounts are refused
  outright (schema-enforced). State app-store age laws (TX, UT, LA, AL, CO,
  CA…) make stores pass age-category + parental-consent signals; when those
  APIs ship we consume them as an additional consent signal. Texas' SCOPE
  Act is largely enjoined; UT measures land May 2027 — design assumes
  per-transaction parental consent for purchases by minors in those states.

### Consent ages implemented (`app/core/age_policy.py`)

| Age | Countries |
|---|---|
| 13 | BE DK EE FI GB LV MT PT SE, US (COPPA), CA |
| 14 | AT BG CY ES IT LT |
| 15 | CZ FR GR |
| 16 | DE HU IE LU NL PL RO SK (GDPR default) |

Countries in the strict set without a listed age (AU, KR, JP, BR, CN, NZ,
CH, NO, IS, LI, HR, SI…) default to 16.

### How TradeFair applies it

- **Age bands** derived server-side from DOB + signup country:
  `under_13` (refused at registration), `13_15`, `16_17`, `adult`, `unknown`.
- **Below consent age** → account features that create obligations need a
  **verified parental consent** (publishing listings is gated today).
- **18+ services for 13–17** — checkout, store purchases, delivery booking,
  payout account setup, buying seller ads — require age ≥ 18 **or** verified
  parental consent. Browsing, chatting and buying physical goods as a buyer
  are not gated (a teen paying for a physical order pays with a payment
  instrument the gateway/issuer already controls).
- **Parent consent is verified, not declared**: teen requests → parent gets
  a capability link (token hashed at rest) → parent proves adulthood/identity
  in the provider's hosted flow (facial check or photo ID) → server re-fetches
  the outcome and only then marks consent `verified`. An admin manual-review
  path (`POST /admin/parental-consents/{id}/verify`, recorded as
  `manual_review`) covers operations before provider keys are issued.
  Consent can be revoked by teen or parent; revocation re-blocks services.
- **Self age check**: `POST /auth/age-assurance/session` + callback lets a
  user prove 18+ (`age_verified_at/method` recorded). While YOTI keys are
  absent every step answers an honest **503** — the signup notice says
  exactly that instead of pretending a check ran.

### Which ID can a teenager actually present?

The primary route needs **no document at all** — facial age estimation with
liveness (Yoti estimates age from a selfie; the image is discarded and only
the over/under-threshold result returns). Photo ID is the fallback:

| Market | Teen-accessible documents |
|---|---|
| UK | CitizenCard PASS cards issued for **13–15** and **16–17** (free first card routes; referee route needs no other ID), Young Scot NEC, passport, driving licence |
| US | State ID card (issued from ~14–16 depending on state), passport |
| CA | Provincial photo ID / health card, passport |
| EU | National ID card (minors hold them from ~12–15 in BE/DE/ES/GR/LT/MT/NL with own application in several states), passport, residence permit |
| AU | Passport, learner licence, state Photo Card |
| Default | Passport, national ID card, residence permit |

These lists ride in `GET /auth/age-assurance/status` (`methods[].documents`)
so the app's neutral age screen can name them without hardcoding law.

### Guardian verification lives in its own table

A guardian consenting for a teen is not a TradeFair user — they may have
no account, or their own unrelated adult account. Guardian ID checks are
therefore recorded in **`guardian_verifications`**, keyed by the consent
row (`parental_consents`), never by a user id. An adult's own signup age
check (`age_verification_sessions`, which writes `users.age_verified_at`)
is a different table, written only by the signed-in user's self flow.
The callback resolves a provider session id in exactly one ledger and
applies the outcome there only: a guardian check can verify a consent
but can never mark any user age-verified, and a self check can never
verify a consent. Manual admin reviews write a `manual_review` guardian
row. Tests pin this separation
(`test_guardian_verification_own_table_no_collisions` incl. the
same-email adult decoy, `test_self_verification_writes_only_self_table`).

### Same services worldwide; strict-country rules ride on the UI

TradeFair is one product with the same services everywhere. Strict
countries are not forked features — restrictions surface through the UI
(neutral age screen, parental-consent screens, teen-safe ad treatment)
plus backend gates only where the law compels them (consent verification
before restricted services, store payment rails). Everything else —
marketplace, chat, AI, delivery — behaves identically in every country.

### Ads shown to teen accounts (AdMob)

Google Play Families policy and AdMob rules forbid personalised ads for
under-18s **and for unknown-age users**; getting this wrong risks the
app being removed/banned, so the client fails closed
(`frontend/src/ads/adConfig.ts`, `adPrivacyMode`/`resolveServerIsUnder18`;
pinned by `adPolicy.test.ts`):

- Teen (13–17), guest, or any unknown-age viewer ⇒
  `requestNonPersonalizedAdsOnly: true`, UMP consent with
  `tagForUnderAgeOfConsent: true`, `AgeRestrictedTreatment.TEEN`,
  max content rating PG.
- Only a server-confirmed adult (`is_under_18 === false` from the
  backend DOB check) gets standard (personalised-capable) treatment.
- Logout resets to teen-safe immediately; the mode re-derives at every
  login/signup from the server flag — never from client-held values.
- House seller ads (`SellerAdCard`) are first-party placements, not
  AdMob, and are unaffected — they carry no personalisation or tracking
  either, for any viewer.

Operator remainder (consoles, not code): declare the correct target
audience + content rating in Play Console/App Store Connect and set
production AdMob unit IDs (`docs/LAUNCH_AND_KEYS.md`). The code treats
every unknown-age viewer as under-age for ads regardless of console
settings, which is the safe side of both policies.

### Known gaps (tracked, not hidden)

1. **Tracking consent** (`POST /auth/me/tracking-consent`) is still accepted
   from the teen directly; below-consent-age teens should eventually need
   the same verified parent. Needs a legal product decision.
2. Manage-token delivery: the teen relays the token today (no mailer wired);
   email it automatically once outbound mail exists.
3. Store-signal consumption (US state age APIs) and JWS chain validation:
   see §1.
4. Buyer-side purchase of physical goods by 13–17s is intentionally ungated
   (see above) — revisit with counsel if strict-market teen *buying* is
   challenged.

---

## 3. Activation checklist (keys the operator must issue)

See `docs/LAUNCH_AND_KEYS.md`: YOTI_CLIENT_SDK_ID/SECRET +
`AGE_ASSURANCE_PROVIDER=yoti`; Play package + service-account JSON; Apple
bundle ID + App Store Connect key; catalog products in both consoles;
US-program flags when enrolled. Until then: age gates enforce, payment
routing enforces, verifications answer 503 — by design.

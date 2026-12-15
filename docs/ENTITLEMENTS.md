# TradeFair — Eligibility, Entitlements and Subscriptions

Status: **implemented in the backend, tested on SQLite and Postgres, not deployed.**
No live payment provider adapter exists, and no plan rows or prices are seeded —
pricing and the free/premium split are product decisions for the operator, and
inventing them in a migration would have been a fabricated feature.

---

## 1. The rule

| Situation | Access |
|---|---|
| Phone verified by OTP, country code in `FULL_ACCESS_PHONE_PREFIXES` (default `+234`) | **full**, free, no subscription needed |
| Phone typed at signup but **not** verified | limited |
| Phone verified, outside the prefixes | limited, plus whatever a plan or override grants |
| Active subscription whose plan carries `platform:full_access` | **full** — regardless of country |
| Active subscription with ordinary premium features | limited tier + those features |
| Expired / canceled / unpaid subscription | the above disappears on the next request |
| Administrator `grant_full` override | **full** until the override expires or is revoked |
| Administrator `deny_all` override | limited, no features — beats every grant |
| `is_active = false` | limited, nothing |

Three things never participate in the decision, no matter what a request says:
**registration country** (`users.country_code`), **profile country**, and **any client
supplied value** — including claims inside a legitimately signed access token. The
`scope` claim on a token is display metadata; `require_full_access` ignores it and
re-evaluates the database.

### Why verification is mandatory

Before this stage, registration set `is_phone_verified = phone.startswith("+234")`, so
anyone who typed a Nigerian-shaped number got full access without ever receiving an SMS
(gap G1 in `docs/SECURITY.md`). The product rule says eligibility follows the *verified*
number, so that line is gone: registration records the number as self-declared and the
account stays limited until `POST /auth/phone/verify-otp` (or the change flow) proves
control of it. The user chose this stricter option when asked, which means onboarding now
has a visible verification step before the paid-tier-free full access begins.

### Why the prefix test is not `startswith("+234")`

`normalize_phone` must trust the caller's `country_code` hint to expand a local number,
so a Ghanaian national number submitted with `country_code=NG` normalizes to something
like `+2340244123456`. A plain prefix match would hand that account free full access.
`matches_full_access()` compares on digits after the `+`, requires the longest configured
prefix, and refuses when the remainder starts with a trunk `0` or is shorter than
`MIN_NATIONAL_DIGITS`. Covered by
`test_full_access_prefix_rule_is_not_a_plain_startswith`.

---

## 2. Where the decision lives

One evaluator, one file: **`app/core/entitlements.py`**.

```
evaluate(db, user)  ->  EntitlementDecision(tier, features, source, reasons,
                                            plan_key, period_end)
```

Precedence, in order, with the `source` value each branch reports:

1. `account` — inactive user.
2. `disabled` — `ENTITLEMENTS_ENABLED=false`, the incident escape hatch (everyone full).
3. `override` — `deny_all`, then `grant_full` (active, non-expired rows only).
4. `phone_policy` — verified phone matching a configured prefix.
5. `subscription` / `free_plan` — the latest subscription against its plan's features,
   unioned with the default plan's free features. Tier is `full` **only** if the resulting
   feature set contains `platform:full_access`.

Consumers:

| Consumer | How it uses the decision |
|---|---|
| `app/core/deps.py: require_full_access` | 403 with `reasons` when not full — the businesses write paths |
| `app/core/deps.py: require_feature("reports:export")` | gates a single purchased capability, for premium-but-not-full access |
| `app/core/deps.py: require_admin` | `users.is_admin`, which no request schema can set |
| `app/modules/auth/service.py: to_user_out` | `access_tier`, `access_features`, `entitlement_source`; fails **closed** to limited if no decision is supplied |
| `GET /api/v1/billing/entitlements` | the same payload, live, on every app start |

Hiding buttons in the mobile app is not part of this design; the API denies first.

---

## 3. Data model (revision `20261215_04`)

| Table | Purpose | Notable constraint |
|---|---|---|
| `plans` | operator-defined tiers: key, name, interval, price in **minor units** + currency, `is_default`, status | `key` unique |
| `plan_features` | which feature keys a plan grants | `(plan_id, feature_key)` unique |
| `subscriptions` | user ↔ plan, status, `current_period_start/end`, provider, external reference | one active row per user expected |
| `entitlement_overrides` | `grant_full` / `deny_all` with `reason`, `created_by`, `expires_at`, `is_active` | reason required, actor recorded |
| `payment_events` | signature-verified provider callbacks | `(provider, provider_event_id)` unique — the idempotency key |
| `eligibility_audit_logs` | who got what access, when, and why | append-only from the app's side |
| `users.is_admin` | platform administrator | `server_default=false`, set only in the database |

Nothing is seeded: `plans` starts empty, so the free feature set is empty and
`GET /billing/plans` returns `[]`. That is the honest reading of "no operator data yet",
not a bug to paper over with defaults.

Tables remain in `public` — Phase A of the schema separation plan (documented in
`docs/PROJECT_AUDIT.md`) moves them later; this revision deliberately does not.

---

## 4. Endpoints

| Method | Path | Who | Notes |
|---|---|---|---|
| GET | `/api/v1/billing/plans` | anyone | active plans + features + operator prices |
| GET | `/api/v1/billing/entitlements` | authenticated | live decision for the caller |
| POST | `/api/v1/billing/checkout` | authenticated | asks the provider for a handle; **changes nothing** |
| POST | `/api/v1/billing/webhook` | provider | only path that mutates a subscription; HMAC-verified |
| POST | `/api/v1/billing/admin/plans` | admin | define a plan |
| POST | `/api/v1/billing/admin/overrides` | admin | grant/deny with reason and optional expiry |
| DELETE | `/api/v1/billing/admin/overrides/{id}` | admin | revoke |
| GET | `/api/v1/billing/admin/audit/{user_id}` | admin | decision history |
| POST | `/api/v1/auth/phone/change/request-otp` | authenticated | start replacing a verified number |
| POST | `/api/v1/auth/phone/change/confirm-otp` | authenticated | finish it: re-verify, recalculate, audit, re-issue tokens |

## 5. Payments: what exists and what does not

`app/core/payments.py` defines the adapter contract (`create_checkout`,
`verify_webhook`) and one implementation, `LocalDevelopmentProvider`, gated behind
`PAYMENTS_DEV_PROVIDER=true` and refused outright when `APP_ENV=production`. It exists so
the pipeline "signed callback → stored event → period end written server-side →
entitlement changes" is exercised end to end instead of being asserted in prose.

**No Paystack, Flutterwave or Stripe adapter is written.** Each has its own signature
scheme, event vocabulary and replay rules; writing them from memory would produce an
integration that looks complete and fails during a real charge. When one is added it
implements the same two methods, is written against that provider's current docs, and is
tested against their sandbox before it is called real. Until then `POST /billing/checkout`
returns 503 with an explanation, and nothing about access moves.

Properties the code enforces rather than assumes:

- a client reporting "I paid" has no effect — there is no such endpoint;
- the webhook body is verified over the **raw bytes** before parsing, in constant time;
- redelivery is idempotent: the second delivery of an event returns
  `{"applied": false, "reason": "duplicate event"}` and does not extend the period twice;
- the plan and user come from the verified merchant reference, and the provider ties that
  reference to the checkout it issued, so a signed event cannot be pointed at another account;
- period ends are computed server-side from the plan's billing interval.

## 6. Phone changes and abuse resistance

Changing a verified number is a privilege-escalation path in any system where eligibility
follows the phone, so the change flow:

1. keeps the old number active until the new one passes OTP (an unfinished change grants
   nothing);
2. caps completed changes at `PHONE_CHANGE_LIMIT_30_DAYS` (default 3) per account, counted
   from `eligibility_audit_logs`, not from a client-side timer;
3. reuses the existing per-identifier OTP throttler, TTL and attempt limits;
4. recalculates the decision immediately and writes `phone.changed` (or `phone.verified` /
   `phone.reverified`) with the previous number, the new number and the resulting tier;
5. revokes the current session and issues fresh tokens, so no stale scope survives.

Residual risk, stated plainly: whoever receives the SMS is treated as the owner. A SIM swap
therefore remains a real attack, mitigated (not eliminated) by the cap, the audit trail and
the operator's ability to `deny_all`. Closing it fully needs a second channel (email
confirmation, a hold period, or device re-enrolment), which belongs with device identity
(gap G4).

## 7. Operator runbook

```bash
# Grant a verified Nigerian-style onboarding promo for 30 days
curl -X POST $API/api/v1/billing/admin/overrides \
  -H "Authorization: Bearer $ADMIN_TOKEN" -H 'content-type: application/json' \
  -d '{"user_id":"'$USER'","effect":"grant_full","reason":"launch promo","expires_in_days":30}'

# Replay protection: same event twice, second one is a no-op
curl -X POST $API/api/v1/billing/webhook -H "x-tradefair-signature: $SIG" --data-binary @event.json
```

Configuration (`backend/.env.example`): `FULL_ACCESS_PHONE_PREFIXES`,
`ENTITLEMENTS_ENABLED`, `PHONE_CHANGE_LIMIT_30_DAYS`, `PAYMENTS_DEV_PROVIDER`,
`PAYMENTS_WEBHOOK_SECRET`.

## 8. Tests

`backend/tests/test_entitlements.py` — 22 tests, all run against the real ASGI app or the
evaluator itself. The brief's mandatory list maps to:

| Required case | Test |
|---|---|
| unverified +234 does not grant full access | `test_unverified_234_does_not_grant_full_access` |
| selecting Nigeria without verification does not grant full access | `test_selecting_nigeria_in_the_form_does_not_grant_full_access` |
| client-side entitlement manipulation cannot unlock premium | `test_tampered_scope_claim_grants_nothing` |
| expired subscriptions lose premium | `test_expired_subscription_loses_premium_access` |
| verified phone change triggers recalculation | `test_verified_phone_change_recalculates_and_is_audited` |
| +234 full access without subscription | `test_verified_234_grants_full_access_without_any_plan` |
| international verified stays limited | `test_verified_international_phone_stays_limited` |
| subscription path (webhook only) | `test_subscription_is_created_only_by_a_verified_webhook` |
| plan can carry full access | `test_full_access_plan_grants_the_tier_internationally` |
| free feature set empty until configured | `test_no_default_plan_means_no_free_features` |
| overrides, deny-all, admin-only, self-grant refusal | `test_admin_override_grants_then_revokes_full_access`, `test_deny_all_override_beats_a_verified_nigerian_number`, `test_admin_endpoints_reject_ordinary_users_and_self_granting` |
| cancellation, inactive account, provider absent, change cap | `test_cancellation_ends_access_at_once`, `test_inactive_account_is_denied_regardless_of_phone`, `test_checkout_without_a_provider_is_reported_not_faked`, `test_phone_change_attempts_are_capped_and_audited` |

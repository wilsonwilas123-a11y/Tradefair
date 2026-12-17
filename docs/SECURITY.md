# TradeFair — Security

**As of:** 2026-12-15 (commit `981bfa6`). Every "implemented" line below was executed
and observed in this repository; anything else is labelled planned. See
`docs/THREAT_MODEL.md` for the adversary view and `docs/KEY_MANAGEMENT.md` for key
lifecycle.

## 1. Controls in place today

| Control | Implementation | How it was verified |
| --- | --- | --- |
| Password hashing | Argon2id (`argon2-cffi`), never bcrypt/MD5 | stored hash begins `$argon2`; test asserts it |
| PIN hashing | same hasher, separate field | `tests/test_auth.py` PIN flow |
| Token signing | **RS256** with a `kid`; private key never leaves the auth keyset. The HS256 migration window ships **closed** (`JWT_ALLOW_HS256_LEGACY=false`) | `tests/test_auth_keys.py` (24 tests) |
| Algorithm-confusion defence | verification split per algorithm, single-element `algorithms` list each | forged HMAC token built by hand with the *published* public key as secret → rejected |
| `alg: none`, tampered payload | rejected (signature check + explicit algorithm allow-list) | unit tests |
| Audience/issuer pinning | `iss`/`aud` required on RS256 tokens | unit tests; tokens from another audience fail |
| Session binding | every token carries `sid`; `user_sessions` row is the revocation point | refresh + remote logout tests; reset revokes all sessions |
| Refresh rotation | new `jti` per refresh, old row invalidated | `test_register_login_refresh_and_remote_logout` |
| Password reset | single-use RS256 token, Argon2-hashed at rest, 30-min TTL, 5-attempt cap, sessions revoked | `tests/test_password_reset.py` (9 tests) |
| Enumeration resistance | identical message/shape for known and unknown identifiers; dummy Argon2 verify to equalize timing | reset + business-name login tests |
| Tenant isolation | `require_business_access` + membership check; cross-tenant read returns **404**, not 403 | `test_businesses_isolation.py`; live probe → `404 Business not found.` |
| Rate limiting | 100 req/60 s charged to the **verified account subject** when signed in, otherwise to the **observed origin address**. Nothing in the key is caller-chosen; for signed-in traffic the origin bucket is widened by `RATE_LIMIT_SHARED_ORIGIN_FACTOR` (5) because carrier-grade NAT puts a whole market behind one address. `X-RateLimit-*` + `Retry-After` | live server: 130 calls with a **rotating User-Agent** → 30 throttled (was 0/130 while the key mixed in a UA hash); `test_security_middleware.py` |
| Throttled responses hardened | 429 now carries `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy` (+HSTS/CSP in prod) | test asserts headers on the 429 |
| HS256 legacy token | refused unless the window is deliberately opened; and even open, refused outside local environments while `SECRET_KEY` is still the value committed to this repo | unit tests; live probe → HS256 minted with the repo secret returns `401 Invalid or expired access token.` |
| Injection pattern filter (path + query) | matched against **decoded** input; SQLi and HTML/script patterns | `tests/test_security_middleware.py` (35 tests) |
| False-positive guard | ordinary filters (`?on_sale=true`, `?search=ACME--co`, `?search=rice;beans`) reach auth instead of being blocked | same file, plus a regression test diffing against the old pattern list |
| Input validation | Pydantic v2 on every body; phone normalization; email regex; password strength + common-password list | existing auth tests |
| Security headers | nosniff, DENY, XSS-Protection, Referrer-Policy, Permissions-Policy, HSTS + CSP in production | response header assertions |
| Secrets hygiene | only `.env*.example` tracked; `.gitignore` covers `.env`, `keys/`, `*.pem`, `*.key` | `git ls-files` + `git check-ignore` |
| Prod boot guards | refuses the checked-in dev `SECRET_KEY`; refuses to start without a mounted RS256 keyset; refuses to start at all with `JWT_ALLOW_HS256_LEGACY=true` | executed with `APP_ENV=production` |
| Health/probe exemptions | `/health` + `/health/<sub>` and `/.well-known/*` bypass throttling and pattern scanning; `/healthz` does not | parametrized tests |

## 2. The primary controls, in the right order

Pattern scanning is **not** the security model — it is a noisy tripwire. The controls
that actually matter, in priority order:

1. **Parameterized queries.** SQLAlchemy Core/ORM with bound parameters everywhere; no
   string SQL is built from request input. A correct SQLi filter is a bonus, not the
   defence.
2. **Pydantic validation** at every boundary, with typed outputs (`response_model`), so
   a field the client should not control (ids, `access_scope`, ownership) simply is not
   in the schema.
3. **Authentication then authorization.** `get_current_user` → `require_full_access` →
   `require_business_access(business_id, permission)`. Ownership is derived from the
   `business_memberships` row on the server, never from a client header or body field.
4. **Contextual output encoding.** The durable XSS control: any web surface that renders
   stored text must escape at render (React/React Native escape by default; `dangerouslySetInnerHTML`
   is the thing to forbid in review).
5. **Least privilege at the database** — per-service roles with a pinned `search_path`
   (`deploy/infra/init_roles.sql`), verified: `svc_biz` could write in `biz` and was
   denied on `comm` and `public.users`.

## 3. Known gaps (open, by priority)

Closed in the entitlements stage (see `docs/ENTITLEMENTS.md`):

| # | Was | Now |
| --- | --- | --- |
| G1 | Registration set `is_phone_verified = phone.startswith("+234")`, so a typed number granted full access | Registration never verifies a number; full access requires the OTP challenge to complete (`test_unverified_234_does_not_grant_full_access`) |
| G2 | `access_tier` derived from the phone prefix in `to_user_out`, ignoring verification and duplicating the rule | Single evaluator `app/core/entitlements.py:evaluate()`; `to_user_out` fails closed to limited without a decision, and `require_full_access` re-evaluates per request instead of trusting the token's `scope` claim |
| G6 (partial) | No audit log | `eligibility_audit_logs` records every decision change (phone verified/changed, override grant/revoke, payment events) with actor and reasons; a **general** security audit trail for financial actions is still open |

| # | Gap | Why it matters | Fix |
| --- | --- | --- | --- |
| G3 | **Subscription model is scaffolding, not a business**: plans, subscriptions, overrides, verified-webhook application and the audit trail are implemented and tested, but no live payment provider adapter exists | Access can be granted by an operator and by a verified callback; it cannot yet be bought | Write a real adapter against that provider's current docs, test it against their sandbox, then flip `PAYMENTS_DEV_PROVIDER` off. Prices and the free/premium split remain operator decisions |
| G9 | **Eligibility depends on SMS delivery.** Whoever receives the code is treated as the owner, so a SIM swap is still an escalation path (mitigated, not closed: change cap, audit trail, `deny_all`, session revocation) | The +234 grant is only as strong as the carrier | Needs a second factor on number changes — email confirmation, a hold period, or device re-enrolment (ties into G4) |
| G4 | Device identity, request signatures, nonce/replay protection, selective payload encryption | Mobile-to-server integrity beyond TLS | Planned; see `docs/THREAT_MODEL.md` §4 |
| G5 | No request bodies/headers pattern scanning, no WAF | Deliberate: bodies are Pydantic-validated; scanning JSON bodies produces false positives on legitimate product text ("100% juice", "5'10\" tripod") | Keep Pydantic + output encoding as the control |
| G6 | No audit log table | Financial and security actions need an attributable trail | Phase with the business APIs (Stage 5) |
| G7 | No email provider, so email password reset cannot deliver | Users with only an email identifier are stuck | Configure SMTP/provider; until then SMS is the working channel and the gap is logged, not faked |
| G8 | No TLS termination config in repo (nothing is deployed) | HTTPS is mandatory for the mobile app; certificate pinning decision follows | Belongs with deployment; `docs/DEPLOYMENT.md` not yet written |

## 4. What must not be done

- No custom crypto. `cryptography` + PyJWT only, standard algorithms (RS256, Argon2id,
  SHA-256 thumbprints).
- No server private key inside the mobile app, ever. The app may hold public keys only.
- No disabling of certificate validation to make a request succeed.
- No trusting `X-Internal-*` identity headers from clients; the gateway strips them and
  internal calls carry authenticated assertions instead (planned).
- No encryption as authentication: a valid signature and an authorized principal are
  still checked separately.
- No secret in git, including test fixtures — tests generate throwaway keysets in a
  temp directory (`shared_test_keyset` fixture).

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
| Token signing | **RS256** with a `kid`; private key never leaves the auth keyset | `tests/test_auth_keys.py` (18 tests) |
| Algorithm-confusion defence | verification split per algorithm, single-element `algorithms` list each | forged HMAC token built by hand with the *published* public key as secret → rejected |
| `alg: none`, tampered payload | rejected (signature check + explicit algorithm allow-list) | unit tests |
| Audience/issuer pinning | `iss`/`aud` required on RS256 tokens | unit tests; tokens from another audience fail |
| Session binding | every token carries `sid`; `user_sessions` row is the revocation point | refresh + remote logout tests; reset revokes all sessions |
| Refresh rotation | new `jti` per refresh, old row invalidated | `test_register_login_refresh_and_remote_logout` |
| Password reset | single-use RS256 token, Argon2-hashed at rest, 30-min TTL, 5-attempt cap, sessions revoked | `tests/test_password_reset.py` (9 tests) |
| Enumeration resistance | identical message/shape for known and unknown identifiers; dummy Argon2 verify to equalize timing | reset + business-name login tests |
| Tenant isolation | `require_business_access` + membership check; cross-tenant read returns **404**, not 403 | `test_businesses_isolation.py`; live probe → `404 Business not found.` |
| Rate limiting | 100 req/60 s per client fingerprint, `X-RateLimit-*` + `Retry-After` | 130 calls → `429` |
| Throttled responses hardened | 429 now carries `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy` (+HSTS/CSP in prod) | test asserts headers on the 429 |
| Injection pattern filter (path + query) | matched against **decoded** input; SQLi and HTML/script patterns | `tests/test_security_middleware.py` (29 tests) |
| False-positive guard | ordinary filters (`?on_sale=true`, `?search=ACME--co`, `?search=rice;beans`) reach auth instead of being blocked | same file, plus a regression test diffing against the old pattern list |
| Input validation | Pydantic v2 on every body; phone normalization; email regex; password strength + common-password list | existing auth tests |
| Security headers | nosniff, DENY, XSS-Protection, Referrer-Policy, Permissions-Policy, HSTS + CSP in production | response header assertions |
| Secrets hygiene | only `.env*.example` tracked; `.gitignore` covers `.env`, `keys/`, `*.pem`, `*.key` | `git ls-files` + `git check-ignore` |
| Prod boot guards | refuses the checked-in dev `SECRET_KEY`; refuses to start without a mounted RS256 keyset; warns while the HS256 window is open | executed with `APP_ENV=production` |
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

| # | Gap | Why it matters | Fix |
| --- | --- | --- | --- |
| G1 | **Registration marks any `+234` number as verified** (`service.py:136`: `is_phone_verified = payload.phone.startswith("+234")`) without an OTP challenge | Directly violates the server-side eligibility rule: an unverified number grants full access, and a VOIP/fabricated number passes | Needs a product decision (it changes onboarding): issue an OTP at registration, or gate full access until the existing `POST /auth/phone/verify-otp` path confirms it |
| G2 | `access_tier` is computed from the phone prefix alone (`to_user_out`), ignoring `is_phone_verified` and living in two places | Eligibility must have **one** authoritative server-side evaluator | `app/core/entitlements.py` + tests, enforced in `require_full_access` |
| G3 | No entitlement/subscription model at all (plans, feature gates, promo access, admin overrides, audit log) | Required for the international rollout | Next stage; the token layer (RS256 + `iss`/`aud`) is deliberately ready for it |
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

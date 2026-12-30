import re
from pathlib import Path
from functools import lru_cache
from typing import Literal
from pydantic_settings import BaseSettings, SettingsConfigDict

# The checked-in development secret. Named once so every guard that asks "is this
# still the public demo key?" agrees on the answer.
DEV_SECRET_KEY_DEFAULT = "dev-only-insecure-secret-key-change-in-production-32bytes"
# Environments where using it is acceptable, because nothing real is served there.
LOCAL_ENVIRONMENTS = frozenset({"development", "test", "local"})


def secret_is_dev_default(secret: str) -> bool:
    """True when the signing secret is still the one published in this repository.

    A repo-readable attacker can mint HS256 tokens with it, so it must never be
    what a deployed process trusts.
    """
    return secret == DEV_SECRET_KEY_DEFAULT or "dev-only-insecure" in secret or len(secret) < 32


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "TradeFair API"
    APP_ENV: str = "development"
    DEBUG: bool = False
    API_V1_PREFIX: str = "/api/v1"

    SECRET_KEY: str = DEV_SECRET_KEY_DEFAULT
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30
    # Inactivity ceiling, mirrored by the client's twenty-day lock rule. A refresh token is normally
    # rotated on every use and `last_used_at` moves with it, so a session that has not been touched in
    # this many days is one nobody is using -- a handset left in a drawer, or one that changed hands.
    # REFRESH_TOKEN_EXPIRE_DAYS alone cannot express that: with a 30-day token, a user idle for twenty
    # days still gets a fresh session from the server, which is exactly what the client-side rule is
    # asking us to refuse. Set to 0 to disable the idle check and rely on absolute expiry only.
    SESSION_IDLE_LOGOUT_DAYS: int = 20

    # --------------------------------------------------------------------------- recommendations
    # Every threshold the recommendation scorers use lives here, not in the scorers. A half-life or a
    # minimum-history window written as a literal inside a scoring function cannot be retuned without a
    # code change, and cannot be seen as a set — while these numbers have to be reasoned about together
    # (a shorter restock floor and a longer half-life make the same product appear twice in one list).
    # Tests assert against these names, so a change here is a deliberate act, not a drift.

    # Seller "sell it now" list: recency-weighted by exponential decay, score = 0.5 ** (days / half_life).
    REC_QUICKSELL_HALF_LIFE_DAYS: int = 7
    REC_QUICKSELL_MIN_EVENTS: int = 1          # below this there is no signal, so there is no list
    REC_QUICKSELL_LIMIT: int = 8

    # Restock warnings need a rate of sale, and a rate needs enough history to be more than one order.
    # Fourteen days is the floor agreed for this: shorter, and a single bulk sale reads as demand.
    REC_RESTOCK_MIN_HISTORY_DAYS: int = 14
    REC_RESTOCK_LOOKBACK_DAYS: int = 90
    REC_RESTOCK_LIMIT: int = 8

    # Buyer feed weights. Relative, not absolute: what matters is that an order outranks a save, which
    # outranks a view. Distance is a band multiplier, so it cannot outvote a product people actually buy.
    REC_WEIGHT_VIEW: int = 1
    REC_WEIGHT_SAVE: int = 4
    REC_WEIGHT_ORDER: int = 12
    REC_WEIGHT_SALE: int = 10
    REC_FEED_HALF_LIFE_DAYS: int = 14
    REC_FEED_LIMIT: int = 20

    # Collaborative filtering is switched on by two population gates, not by a date. Below these numbers
    # "users like you" is a restatement of one person's history, and it is presented as a suggestion the
    # buyer cannot act on, so the honest answer at this stage is: do not run it.
    REC_COLLABORATIVE_ENABLED: bool = False
    REC_MIN_MONTHLY_ACTIVE_BUYERS: int = 5000
    REC_MIN_ORDERS_90_DAYS: int = 20000
    REC_COLLABORATIVE_LIMIT: int = 10

    # What every scorer falls back to when its own signal is too thin: what is popular nearby. This is
    # the answer that is always available, so no screen has to render an empty state for a new shop.
    REC_FALLBACK_WINDOW_DAYS: int = 30
    REC_FALLBACK_LIMIT: int = 20
    # `nbf` and `iat` are stamped by whichever process minted the token, and
    # `decode_token` enforces them. With no leeway the minting clock and the
    # verifying clock must agree to the second, so two replicas a second apart
    # -- or one container whose clock steps during an NTP correction -- reject a
    # freshly minted token and answer 401 "Invalid or expired access token."
    # The person holding it did nothing wrong; they were just verified by a
    # clock that has not caught up yet. Seconds of slack absorb that without
    # extending any lifetime: `exp` is still measured from the mint.
    JWT_CLOCK_SKEW_SECONDS: int = 5

    # --- Entitlements: server-side eligibility -------------------------------
    # Access is decided by tracking consent plus live plan features (see
    # app/core/entitlements.py). There is deliberately no country-based rule:
    # a phone prefix says nothing about consent.
    # Incident escape hatch. When false every account is treated as full access
    # so broken entitlement data cannot brick the product.
    ENTITLEMENTS_ENABLED: bool = True

    # Payment provider wiring. Nothing here is a credential and nothing here
    # enables a real charge: the dev provider is loopback-only and refuses to
    # run when APP_ENV=production.
    # Anti-abuse for verified-number changes: entitlement follows the phone, so a
    # SIM-swap or a hijacked session that swaps numbers is capped by count per
    # rolling window and recorded in the eligibility audit trail.
    PHONE_CHANGE_LIMIT_30_DAYS: int = 3

    PAYMENTS_DEV_PROVIDER: bool = False
    PAYMENTS_WEBHOOK_SECRET: str = ""

    # --- Token signing: HS256 -> RS256 migration -----------------------------
    # RS256 means only auth needs the private key; other services verify with
    # public keys from JWT_KEYSET_DIR or a cached JWKS document.
    JWT_SIGNING_ALGORITHM: str = "RS256"
    JWT_ISSUER: str = "tradefair"
    JWT_AUDIENCE: str = "tradefair-app"
    # Migration window. Nothing was ever deployed while HS256 was the only signer,
    # so no real session carries an HS256 token and the window starts closed.
    # create_app() refuses to boot with this on in production, and decode_token()
    # refuses HS256 outside local environments while SECRET_KEY is still the value
    # committed to this repository — an open window makes that secret a signing key
    # whose tokens survive an RS256 rotation.
    JWT_ALLOW_HS256_LEGACY: bool = False
    # Directory holding private_<kid>.pem / public_<kid>.pem / keyset.json.
    # Blank uses ./keys/jwt, which is gitignored. Mount a secret here in prod:
    # the app auto-creates a keyset in development only, never in production.
    JWT_KEYSET_DIR: str | None = None
    # For deployments that verify but must never hold a private key.
    JWT_JWKS_URL: str | None = None
    JWT_JWKS_FETCH_TIMEOUT_SECONDS: float = 5.0
    JWT_JWKS_REFRESH_SECONDS: int = 300
    # How long a rotated-out key stays trusted (>= refresh token lifetime).
    JWT_ROTATED_KEY_RETENTION_DAYS: int = 30
    PASSWORD_RESET_TOKEN_TTL_MINUTES: int = 30

    DATABASE_URL: str = "sqlite+aiosqlite:///./tradefair_dev.db"

    DEFAULT_TIMEZONE: str = "Africa/Lagos"
    DEFAULT_CURRENCY: str = "NGN"

    # OAuth settings
    GOOGLE_CLIENT_ID: str | None = None
    APPLE_CLIENT_ID: str | None = None

    # Phone verification (OTP)
    OTP_TTL_SECONDS: int = 600
    OTP_MAX_ATTEMPTS: int = 5
    OTP_RESEND_SECONDS: int = 60
    OTP_REQUESTS_PER_WINDOW: int = 3
    OTP_REQUEST_WINDOW_SECONDS: int = 900

    # Login identifier rate limiting
    # Paystack (online payments). Unset means the pay routes answer 503, never a half-working flow.
    PAYSTACK_SECRET_KEY: str | None = None
    # Payout-account change lifecycle: a changed destination sits pending
    # for this many hours before payouts route to it (owner decision
    # 2026-12-24: 48h). Recent credential changes tighten step-up further.
    PAYOUT_CHANGE_HOLD_HOURS: int = 48
    PAYOUT_STEPUP_RECENT_SENSITIVE_HOURS: int = 72
    PAYOUT_HOLD_REMINDER_HOURS: int = 6
    # Minimum seller withdrawal (minor units; 100_000 = NGN 1,000). Withdrawals
    # pay out remit_by_tradefair balances only — at-source Paystack settlements
    # already land in the seller's bank directly.
    WITHDRAWAL_MIN_MINOR: int = 100_000
    PAYOUT_REMINDER_SWEEP_INTERVAL_SECONDS: int = 300
    # Outbound email (SMTP). Unset host = unconfigured: dev logs instead of
    # sending; non-local envs raise so misconfiguration is loud, mirroring SMS.
    EMAIL_SMTP_HOST: str | None = None
    EMAIL_SMTP_PORT: int = 587
    EMAIL_SMTP_USERNAME: str | None = None
    EMAIL_SMTP_PASSWORD: str | None = None
    EMAIL_USE_TLS: bool = True
    EMAIL_FROM: str = "TradeFair <no-reply@tradefair.local>"
    # Expo push (https://exp.host). Access token optional for the basic API.
    EXPO_PUSH_ACCESS_TOKEN: str | None = None
    PAYSTACK_BASE_URL: str = "https://api.paystack.co"
    # Self-serve seller ads: flat daily rate (minor units) x campaign days,
    # charged through the same billing checkout rails as subscriptions.
    SELLER_AD_DAILY_RATE_MINOR: int = 10000  # N100/day
    SELLER_AD_CURRENCY: str = "NGN"
    # Stripe (international cards). Checkout Sessions API; webhook signed
    # with STRIPE_WEBHOOK_SECRET (whsec_... from the Stripe dashboard).
    STRIPE_SECRET_KEY: str | None = None
    STRIPE_WEBHOOK_SECRET: str | None = None
    STRIPE_BASE_URL: str = "https://api.stripe.com"
    STRIPE_SUCCESS_URL: str = "tradefair://billing/success"
    STRIPE_CANCEL_URL: str = "tradefair://billing/cancel"
    # Interswitch WebPay (Verve / local cards). Form-post gateway; the hash
    # is SHA512 over merchantCode+txnRef+payItemId+amount+redirectUrl+secret.
    INTERSWITCH_MERCHANT_CODE: str | None = None
    INTERSWITCH_PAY_ITEM_ID: str | None = None
    INTERSWITCH_SECRET_KEY: str | None = None
    INTERSWITCH_GATEWAY_URL: str = "https://webpay.interswitchng.com/paydirect/webpay/pay"
    INTERSWITCH_CALLBACK_URL: str = ""
    # OPay hosted checkout. All three are issued from the OPay merchant dashboard; unset means the
    # OPay option is absent from the picker rather than half-working. Keys are `Bearer` material and
    # `PAYMENT`-scoped secrets: never send them to a device.
    OPAY_MERCHANT_ID: str | None = None
    OPAY_PUBLIC_KEY: str | None = None
    OPAY_PRIVATE_KEY: str | None = None
    OPAY_BASE_URL: str = "https://liveapi.opaycheckout.com/api/v1/international"
    # How this deployment is reached from the outside, so a provider can redirect a buyer back.
    PUBLIC_BASE_URL: str = "http://localhost:8000"
    # TradeFair's convenience fee on each online payment: a share of the amount, clamped.
    PLATFORM_FEE_BPS: int = 100
    PLATFORM_FEE_MIN_MINOR: int = 5000       # N50
    PLATFORM_FEE_MAX_MINOR: int = 100000     # N1,000
    # TradeFair's flat fee on every delivery booking, on top of the partner's own fee.
    # Fallback TradeFair service fee per delivery booking (NGN minor). Regional
    # anchors below override it by seller country — see partners/providers.py.
    PLATFORM_DELIVERY_FEE_MINOR: int = 20000  # N200
    # Per-region delivery service fees (minor units of each currency): priced at
    # the same "trivial, don't-think-about-it" position locally, NOT by FX
    # conversion of the naira anchor. Placed on top of the real courier rate.
    DELIVERY_FEE_NG_MINOR: int = 20000   # NGN 200
    DELIVERY_FEE_ZA_MINOR: int = 2000    # ZAR 20
    DELIVERY_FEE_EU_MINOR: int = 200     # EUR 2
    DELIVERY_FEE_US_MINOR: int = 200     # USD 2
    DELIVERY_FEE_FALLBACK_MINOR: int = 200  # USD 2 via the global fallback provider
    # Regional shipping providers (keys are server env only; absent = provider
    # not configured and bookings fall back to the manual partner flow).
    SHIPBUBBLE_API_KEY: str | None = None
    SHIPBUBBLE_BASE_URL: str = "https://api.shipbubble.com/v1"
    SHIPBUBBLE_WEBHOOK_SECRET: str | None = None
    BOBGO_API_KEY: str | None = None
    BOBGO_BASE_URL: str | None = None  # default: sandbox unless APP_ENV=production
    SENDCLOUD_PUBLIC_KEY: str | None = None
    SENDCLOUD_SECRET_KEY: str | None = None
    SENDCLOUD_BASE_URL: str = "https://panel.sendcloud.sc/api/v2"
    # Sendcloud has no sandbox: every announce buys a real label. Label calls
    # stay refused (manual fallback) until this is explicitly enabled.
    SENDCLOUD_LIVE_LABELS: bool = False
    # Google Maps Platform key for the same project the app embeds
    # (EXPO_PUBLIC_GOOGLE_MAPS_API_KEY). The backend does not call Google
    # today — coordinates arrive resolved from the picker and are stored —
    # so this is recorded here for any future server-side geocoding/audit and
    # to keep one env var naming the project. Restrict it in the Cloud
    # Console to Maps JavaScript API, Places API (New) and Geocoding API.
    GOOGLE_MAPS_API_KEY: str = ""
    EASYSHIP_API_KEY: str | None = None
    EASYSHIP_BASE_URL: str = "https://api.easyship.com/2024-09"
    # Chat attachments are stored here. In a container, mount a volume at this path.
    UPLOAD_DIR: str = "./uploads"
    LOGIN_MAX_FAILED_ATTEMPTS: int = 5
    LOGIN_LOCKOUT_SECONDS: int = 900
    # Sign-in failures from one address (across accounts) before the maze is required for that address.
    # The maze is otherwise shown only to requests that look automated (see auth/router.py).
    LOGIN_PUZZLE_IP_FAILURES: int = 20

    # SMS gateway: Termii by default, or any generic webhook via SMS_PROVIDER_URL
    SMS_PROVIDER: str = "termii"
    SMS_PROVIDER_API_KEY: str | None = None
    SMS_SENDER_ID: str = "TradeFair"
    TERMII_BASE_URL: str = "https://v3.api.termii.com"
    SMS_PROVIDER_URL: str | None = None

    # --- Global request throttling ------------------------------------------
    # Budget for the whole-app limiter. The bucket it is charged against is the
    # caller's verified account when there is one, otherwise the network origin
    # (see app/core/security_middleware.py:get_client_identifier).
    RATE_LIMIT_MAX_REQUESTS: int = 100
    RATE_LIMIT_WINDOW_SECONDS: int = 60
    # Traders reach us through carrier-grade NAT, so one origin address can be a
    # whole market. Authenticated traffic therefore gets its own per-account
    # budget and only the shared origin bucket is widened, by this factor.
    RATE_LIMIT_SHARED_ORIGIN_FACTOR: int = 5
    # Only enable when the process sits behind a proxy that *overwrites*
    # X-Forwarded-For. Otherwise the header is attacker-chosen and trusting it
    # re-creates the bypass this replaced. Prefer `uvicorn --proxy-headers
    # --forwarded-allow-ips=<proxy cidr>`, which sets request.client for us.
    TRUST_PROXY_HEADERS: bool = False

    # Shared rate-limit storage (falls back to in-process when unset). In production
    # the in-process fallback is refused at startup: each worker would keep its own
    # lockouts, rate limits and step-up attempts, and they would reset on restart.
    REDIS_URL: str | None = None

    # Origins allowed to call the API from a browser. The defaults are the local dev
    # servers only. Production must list its real origins here, and create_app refuses
    # to start if a localhost origin is still present.
    CORS_ALLOWED_ORIGINS: list[str] = ["http://localhost:3000", "http://localhost:8081"]

    # --- Request signing ("the lock") ---------------------------------------
    # Every request the signed-in app sends carries an HMAC signature made with
    # a per-user key derived from a versioned master secret (see
    # app/core/request_signing.py). The master lives only on the server; the
    # derived per-user key is handed to that user's devices at login and kept
    # in the phone's secure store. Required by default: authenticated and
    # mutating traffic without a valid signature is rejected (guest reads and
    # bootstrap auth stay open). Set false only for local debugging with
    # unsigned clients (curl/Postman) — never in production.
    #
    # Rotation without a hard cutover: set REQUEST_SIGNING_MASTER_SECRETS to
    # a JSON object {"v2": "<new secret>", "v1": "<previous secret>"} (or use
    # REQUEST_SIGNING_SECRET_FILE for the legacy "v1" secret mounted from a
    # secrets manager) and REQUEST_SIGNING_CURRENT_KID to the kid new logins
    # receive. Verifiers accept every configured kid, so devices migrate at
    # their next login/refresh; drop the old kid once the refresh cycle has
    # passed. v1 derivation is frozen (context "tf-signing:v1:<uid>") so
    # existing devices keep verifying throughout.
    REQUEST_SIGNING_SECRET: str | None = None
    REQUEST_SIGNING_SECRET_FILE: str | None = None
    REQUEST_SIGNING_MASTER_SECRETS: str | None = None
    REQUEST_SIGNING_CURRENT_KID: str | None = None
    REQUEST_SIGNING_REQUIRED: bool = True
    REQUEST_SIGNING_MAX_SKEW_SECONDS: int = 300

    # --- Proof-of-work on bootstrap auth (app/core/proof_of_work.py) -------
    # Fast-verify challenge on login/register/password-reset, difficulty
    # tiered by risk score and capped; issuance rate-limited per IP.
    # False = optional mode (absent claim recorded as a weak pow_absent
    # signal, present-but-invalid still refused); flip once the app
    # version carrying the solver is fully rolled out.
    POW_REQUIRED: bool = False
    # Register is enforced on its own flag, default ON. Login and password reset keep the
    # optional rollout above until every shipped build carries the solver.
    POW_REQUIRED_REGISTER: bool = True
    # Register floor: a first attempt is solved at this baseline.
    POW_BITS_REGISTER: int = 18
    # Climb: +1 bit per POW_CLIMB_STEP requests in a 60 s window (per device and per IP), capped.
    POW_CLIMB_STEP: int = 5
    POW_CLIMB_CAP_BITS: int = 20
    # Distinct devices from one IP in the window before the IP adds +1 bit.
    POW_CLIMB_IP_DEVICES: int = 25
    POW_TTL_SECONDS: int = 120
    POW_BITS_LOW: int = 12
    POW_BITS_MID: int = 15
    POW_BITS_HIGH: int = 18
    POW_ISSUE_LIMIT: int = 30
    POW_ISSUE_WINDOW: int = 60
    POW_ISSUE_BLOCK: int = 120

    # --- The maze (decoy endpoints) ----------------------------------------
    # app/core/maze.py: fake-but-plausible routes in front of the real ones.
    # Legit traffic never touches them (proven by tests); flip off only as an
    # emergency kill-switch for the layer itself.
    MAZE_ENABLED: bool = True
    # Maze tuning (app/core/maze.py, read at use time): jitter/tarpit shape,
    # twin-clone cache lifetime + timeout, and the first-trip auto-block TTL
    # in hours. Defaults are the pre-Step-6 hardcoded values; raise the
    # block TTL only with care - it doubles as the false-positive window.
    MAZE_JITTER_MIN_SECONDS: float = 0.015
    MAZE_JITTER_MAX_SECONDS: float = 0.080
    MAZE_TARPIT_PER_HIT_SECONDS: float = 0.06
    MAZE_TARPIT_MAX_SECONDS: float = 1.0
    MAZE_CLONE_TTL_SECONDS: float = 60.0
    MAZE_CLONE_TIMEOUT_SECONDS: float = 3.0
    MAZE_FIRST_BLOCK_HOURS: int = 24
    # A network address is blocked only after this many honeytoken / canary /
    # challenge-replay trips within 24h. These reasons have no legitimate-user
    # false positives. Fingerprint flags do NOT count here at all: they feed the
    # per-fingerprint suspicion score (FP_SUSPICION_*) and never block a shared
    # address. Accounts are blocked on the first trip.
    MAZE_IP_BLOCK_THRESHOLD: int = 3
    # Callers who have tripped the maze are watched for this many hours: their
    # later API requests are recorded in the security feed (never refused).
    MAZE_WATCH_HOURS: int = 24

    # --- Layer 5: adaptive maze depth (failed sign-ins, rolling window) ------
    # IP depth (failures from one address) sets short delays only. Account depth
    # (failures against one identifier) sets the puzzle (3+), tarpit (6+) and
    # account ban (10+). A success clears the account's depth only. Escalation
    # to an IP ban needs MAZE_IP_BAN_DISTINCT_ACCOUNTS distinct accounts.
    MAZE_DEPTH_WINDOW_SECONDS: int = 900
    MAZE_DEPTH_DELAY_PER_LEVEL: float = 0.5
    MAZE_DEPTH_PUZZLE_AT: int = 3
    MAZE_DEPTH_TARPIT_AT: int = 6
    MAZE_DEPTH_TARPIT_SECONDS: float = 5.0
    MAZE_DEPTH_BAN_AT: int = 10
    MAZE_DEPTH_BAN_SECONDS: int = 3600
    # IP-level ban only when one address fails against this many DISTINCT
    # accounts in the window (credential stuffing). Shared IPs stay usable.
    MAZE_IP_BAN_DISTINCT_ACCOUNTS: int = 50

    # --- Layer 2: maze puzzle before every sign-in ----------------------------
    # The server issues a grid maze; the client returns the path from the start
    # to the exit. A puzzle is single-use and expires after this many seconds.
    MAZE_PUZZLE_TTL_SECONDS: int = 60
    MAZE_PUZZLE_WIDTH: int = 12
    MAZE_PUZZLE_HEIGHT: int = 12
    # Off only outside production (the suite turns it off so unrelated tests can
    # sign in). In production the puzzle is always enforced, whatever this says.
    MAZE_PUZZLE_REQUIRED: bool = True

    # --- Layer 4: signed route tokens -----------------------------------------
    # True: authenticated routes answer ONLY at /api/r/{token}/... Direct
    # /api/v1 calls to those routes get the same generic 404 as an unknown path.
    # Keep False until every client sends tokens (see GET /auth/me/route-manifest).
    ROUTE_TOKENS_REQUIRED: bool = False

    # --- Layer 2 hardening: image challenge, PoW gate, rate limits -------------
    CHALLENGE_TTL_SECONDS: int = 120
    CHALLENGE_TOKEN_TTL_SECONDS: int = 120
    CHALLENGE_WIDTH: int = 10
    CHALLENGE_HEIGHT: int = 10
    # Decoy walls change every this many ms (server-side only; the client sees frames).
    CHALLENGE_SHIFT_MS: int = 1000
    CHALLENGE_FRAME_LIMIT_PER_SECOND: int = 2
    CHALLENGE_FP_LIMIT_PER_MINUTE: int = 30
    CHALLENGE_IP_LIMIT_PER_MINUTE: int = 60
    # PoW difficulty. The climb is keyed on the DEVICE FINGERPRINT's request rate
    # (per minute), never on the shared IP, so users behind one carrier NAT do not
    # escalate each other.
    # Ceiling 19 bits. Solve time is geometric: expected = 2^bits / hashes-per-second,
    # and the 95th percentile is about 3x expected. Measured in Chromium (challenge page
    # code, CDP CPU throttling): ~275k/s at 1x, ~51k/s at 4x, ~26k/s at 6x. P95 at 4x
    # is ~31 s for 19 bits but ~62 s for 20 bits, and 26 bits (old cap) is ~22 min
    # median-phone. 19 keeps the 95th percentile under ~45 s on a 4x-throttled device.
    CHALLENGE_POW_BASE_BITS: int = 18
    CHALLENGE_POW_CAP_BITS: int = 19
    CHALLENGE_POW_STEP: int = 5  # +1 bit per this many requests per fingerprint per minute
    # Per-fingerprint suspicion (fingerprint flags, strong or weak). Adds PoW bits for
    # that fingerprint only; counted over MAZE_WATCH_HOURS. Never blocks an IP.
    FP_SUSPICION_MAX_EXTRA_BITS: int = 2
    # Secondary IP signal: escalates the whole address by IP_ESCALATION_BONUS_BITS only
    # when this many DISTINCT fingerprints from it are each escalating (fingerprint rate
    # >= CHALLENGE_POW_STEP) inside the window. A coordinated source fails this; a shared
    # NAT with a few busy users does not.
    CHALLENGE_IP_ESCALATION_FINGERPRINTS: int = 25
    CHALLENGE_IP_ESCALATION_WINDOW_SECONDS: int = 300
    CHALLENGE_IP_ESCALATION_BONUS_BITS: int = 1

    # --- Accessible challenge (keyboard / screen-reader path, WCAG) -----------
    # A short text-question check used instead of the maze. Same PoW gate, single-use
    # token, expiry and rate limits; see docs/ACCESSIBILITY_CHALLENGE.md for the
    # residual bot-resistance gap (text can be answered by software).
    ACCESSIBLE_QUESTIONS: int = 3
    ACCESSIBLE_MAX_ATTEMPTS: int = 3
    ACCESSIBLE_FP_LIMIT_PER_MINUTE: int = 6
    ACCESSIBLE_IP_LIMIT_PER_MINUTE: int = 20

    # --- Movement scoring (pointer telemetry) ---------------------------------
    # The human-likeness scorer's thresholds were tuned on SYNTHETIC input only.
    # False (default): every solve is scored and the result is logged for analysis,
    # but nothing is refused on it. True: enforcing. Requires a documented calibration
    # dataset and date (checked at startup; production refuses to start without them).
    MOVEMENT_SCORING_CALIBRATED: bool = False
    #: Path to the calibration record (template: docs/MOVEMENT_CALIBRATION.md). Relative
    #: paths are tried against the working directory, then the repository root.
    MOVEMENT_CALIBRATION_DOC: str = "docs/MOVEMENT_CALIBRATION.md"
    #: Minimum real human sessions in the calibration dataset before enforcement may be
    #: enabled. 300 sits in the 200-500 range agreed for the first pass; raise it, never lower it.
    MOVEMENT_CALIBRATION_MIN_SESSIONS: int = 300
    MOVEMENT_CALIBRATION_DATASET: str | None = None  # e.g. "real-device-sessions-2027-02", a pointer to the dataset record
    MOVEMENT_CALIBRATION_DATE: str | None = None  # ISO date of the calibration pass, e.g. "2027-02-15"
    # Trip and watch recording runs after the response is decided, in the
    # background, so a recorded request is never slower than an unrecorded one
    # (a latency difference would reveal the tripwire to the caller).
    MAZE_RECORD_IN_BACKGROUND: bool = True

    # --- Encrypted audit log (maze / honeypot / rate-limit events) -----------
    # "asymmetric" (default): the public API holds only AUDIT_LOG_PUBLIC_KEY
    # (hex, 32 bytes) and can write but never read. The admin's offline
    # AUDIT_LOG_PRIVATE_KEY (hex) decrypts with scripts/decrypt_audit_log.py.
    # "symmetric": one AUDIT_LOG_FERNET_KEY (urlsafe base64) encrypts and
    # decrypts; the server can read its own logs.
    AUDIT_LOG_MODE: Literal["asymmetric", "symmetric"] = "asymmetric"
    AUDIT_LOG_PUBLIC_KEY: str | None = None
    AUDIT_LOG_FERNET_KEY: str | None = None
    # The private key must NEVER be set on the public API host. It is read only
    # by the admin decrypt tool.
    AUDIT_LOG_PRIVATE_KEY: str | None = None

    # --- Security alerts (Telegram) -----------------------------------------
    # app/core/alerts.py: honeytoken trips, maze auto-blocks and behavioral
    # scraping flags are posted to a Telegram chat. Honest-off until a bot
    # token + chat id are configured; alerting failures never affect traffic.
    TELEGRAM_ALERTS_ENABLED: bool = False
    TELEGRAM_BOT_TOKEN: str = ""
    TELEGRAM_CHAT_ID: str = ""

    # --- Device attestation (Play Integrity / App Attest) -------------------
    # ON by default (fail-closed): sensitive actions (billing checkout,
    # marketplace order-payment initiation, payout-account change) demand
    # a fresh attestation grant. "Configured" still needs the store keys
    # below in the environment — endpoints answer an honest 503 until
    # then, gated actions refuse — so flipping this default never fakes a
    # pass; the general test suite pins it False (tests/conftest.py) and
    # attestation tests opt in. Identity pinning is part of "configured":
    # a Play token clears only when its package name AND one of its
    # signing-certificate SHA-256 digests match the pinned official
    # values (PLAY_INTEGRITY_CERT_SHA256, comma-separated to survive key
    # rotation). Play configured with NO cert pin fails closed rather
    # than accepting unpinned tokens. The official digest is the Play
    # App Signing certificate SHA-256 from Play Console (App integrity);
    # it is not derivable from this repo (EAS holds the upload key) and
    # the committed debug keystore must never be pinned. Failed
    # attestation attempts are tarpitted (jittered delay + risk signal),
    # maze-style.
    ATTESTATION_REQUIRED: bool = True
    PLAY_INTEGRITY_PACKAGE_NAME: str = "com.wilson10k.tradefair"
    PLAY_INTEGRITY_CERT_SHA256: str = ""
    GOOGLE_SERVICE_ACCOUNT_JSON: str | None = None
    GOOGLE_SERVICE_ACCOUNT_FILE: str | None = None
    APP_ATTEST_APP_ID: str | None = None  # "<TeamID>.<bundle id>"
    APP_ATTEST_ROOT_CA_PATH: str | None = None  # Apple root CA (PEM) file
    # Failed-attestation tarpit bounds (seconds; jittered between them).
    ATTESTATION_FAIL_DELAY_MIN_SECONDS: float = 1.0
    ATTESTATION_FAIL_DELAY_MAX_SECONDS: float = 3.0

    # Admin-facing logs (platform admin audit + request-signing security
    # flags) are operational noise with a short useful life: rows older than
    # this many hours are purged by the retention loop in app/main.py.
    # Set to 0 to disable the sweep and keep the rows indefinitely.
    ADMIN_LOG_RETENTION_HOURS: int = 24

    # Age assurance + store billing (docs/STORE_POLICIES_AGE_PAYMENTS.md).
    # Everything here is off until the operator issues keys; the code paths
    # answer an honest 503 while unconfigured rather than faking a pass.
    # Yoti verifies a teen's own age (facial age estimation or photo ID) and
    # a parent's identity for parental consent.
    AGE_ASSURANCE_PROVIDER: str = ""  # "yoti" once YOTI_* below are issued
    YOTI_CLIENT_SDK_ID: str | None = None
    YOTI_CLIENT_SECRET: str | None = None
    # Google Play Billing (digital goods on Android). The service-account
    # JSON unlocks the Android Publisher API purchase verification.
    GOOGLE_PLAY_PACKAGE_NAME: str | None = None
    GOOGLE_PLAY_SERVICE_ACCOUNT_JSON: str | None = None  # path to the SA key file
    GOOGLE_PLAY_ALT_BILLING_US: bool = False  # enrolled in the US alt-billing program
    # Apple In-App Purchase (digital goods on iOS). The .p8 key from App
    # Store Connect signs App Store Server API requests (ES256 JWT).
    APPLE_BUNDLE_ID: str | None = None
    APPLE_IAP_KEY_ID: str | None = None
    APPLE_IAP_ISSUER_ID: str | None = None
    APPLE_IAP_PRIVATE_KEY: str | None = None  # PEM text; literal \n sequences accepted
    APPLE_EXTERNAL_PURCHASE_US: bool = False  # US storefront link-out enabled

    # Registration abuse control
    SIGNUP_MAX_PER_IP: int = 5
    SIGNUP_WINDOW_SECONDS: int = 3600

    # Service registry (multi-cloud foundation). Leave blank to run co-located.
    AUTH_SERVICE_URL: str | None = None
    BUSINESSES_SERVICE_URL: str | None = None
    MARKETPLACE_SERVICE_URL: str | None = None
    COMMUNICATION_SERVICE_URL: str | None = None
    ANALYTICS_SERVICE_URL: str | None = None
    AI_SERVICE_URL: str | None = None
    AI_SERVICE_SHARED_SECRET: str | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()


_CALIBRATION_START = "<!-- calibration-record:start -->"
_CALIBRATION_END = "<!-- calibration-record:end -->"
_CALIBRATION_LINE = re.compile(r"^-\s*([^:]+?)\s*:\s*(.*?)\s*$")


def _calibration_doc_path(settings: "Settings") -> Path | None:
    raw = Path(settings.MOVEMENT_CALIBRATION_DOC)
    if raw.is_absolute():
        return raw if raw.is_file() else None
    here = Path(__file__).resolve()
    for base in (Path.cwd(), *here.parents):
        candidate = base / raw
        if candidate.is_file():
            return candidate
    return None


def read_calibration_record(path: Path) -> dict[str, str]:
    """The fields between the record markers, keyed by their label (lower case)."""
    text = path.read_text(encoding="utf-8")
    if _CALIBRATION_START not in text or _CALIBRATION_END not in text:
        return {}
    block = text.split(_CALIBRATION_START, 1)[1].split(_CALIBRATION_END, 1)[0]
    fields: dict[str, str] = {}
    for line in block.splitlines():
        match = _CALIBRATION_LINE.match(line.strip())
        if match:
            fields[match.group(1).strip().lower()] = match.group(2).strip()
    return fields


def movement_calibration_problem(settings: "Settings") -> str | None:
    """Why MOVEMENT_SCORING_CALIBRATED=True is not allowed as configured, or None.

    Enforcing the movement scorer needs more than a flag. The config must name a dataset
    and a date, and a calibration record in the repository must back them up with a
    real-session count at or above MOVEMENT_CALIBRATION_MIN_SESSIONS, a reviewed
    score distribution, and thresholds set from that data. Anything less keeps the
    scorer in log-only mode, and production refuses to start.
    """
    import datetime as _dt

    if not settings.MOVEMENT_SCORING_CALIBRATED:
        return None
    missing = [name for name, value in (
        ("MOVEMENT_CALIBRATION_DATASET", settings.MOVEMENT_CALIBRATION_DATASET),
        ("MOVEMENT_CALIBRATION_DATE", settings.MOVEMENT_CALIBRATION_DATE),
    ) if not (value or "").strip()]
    if missing:
        return ("MOVEMENT_SCORING_CALIBRATED=true requires a documented calibration pass; "
                "missing " + ", ".join(missing))
    try:
        config_date = _dt.date.fromisoformat(settings.MOVEMENT_CALIBRATION_DATE.strip())
    except ValueError:
        return "MOVEMENT_CALIBRATION_DATE must be an ISO date (YYYY-MM-DD)"

    doc = _calibration_doc_path(settings)
    if doc is None:
        return (f"MOVEMENT_SCORING_CALIBRATED=true requires the calibration record "
                f"{settings.MOVEMENT_CALIBRATION_DOC!r}, which was not found. The backend image "
                f"is built from backend/ only, so ship the record with it or set "
                f"MOVEMENT_CALIBRATION_DOC to its path in the image")
    record = read_calibration_record(doc)
    if not record:
        return f"{doc} has no calibration-record block between its markers"

    if record.get("dataset reference", "") != settings.MOVEMENT_CALIBRATION_DATASET.strip():
        return "the calibration record's dataset reference does not match MOVEMENT_CALIBRATION_DATASET"
    try:
        record_date = _dt.date.fromisoformat(record.get("calibration date (iso)", ""))
    except ValueError:
        return "the calibration record has no valid ISO calibration date"
    if record_date != config_date:
        return "the calibration record's date does not match MOVEMENT_CALIBRATION_DATE"
    try:
        humans = int(record.get("real human sessions in dataset", "").replace(",", ""))
    except ValueError:
        return "the calibration record has no real-session count"
    if humans < settings.MOVEMENT_CALIBRATION_MIN_SESSIONS:
        return (f"the calibration dataset has {humans} real human sessions; "
                f"MOVEMENT_CALIBRATION_MIN_SESSIONS is {settings.MOVEMENT_CALIBRATION_MIN_SESSIONS}")
    if record.get("score distributions reviewed (yes/no)", "").lower() != "yes":
        return "the calibration record does not confirm that score distributions were reviewed"
    if record.get("thresholds set from this dataset (yes/no)", "").lower() != "yes":
        return "the calibration record does not confirm that thresholds were set from this dataset"
    if not record.get("reviewer", "").strip():
        return "the calibration record names no reviewer"
    return None

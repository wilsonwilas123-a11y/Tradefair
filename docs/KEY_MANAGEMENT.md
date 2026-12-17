# TradeFair — Key Management

**As of:** 2026-12-15 (commit `981bfa6`). Covers the JWT signing keyset, password
reset tokens, and where every other secret belongs. Nothing here has been deployed;
the commands below were executed against local keysets only.

## 1. What keys exist

| Secret | Where it lives | Who may read it | Rotation |
| --- | --- | --- | --- |
| JWT **private** signing key (RSA 2048, PKCS#8 PEM) | `JWT_KEYSET_DIR/private_<kid>.pem`, mode `0600` | the auth service only | `scripts/jwt_keys.py rotate` |
| JWT **public** key | same directory `public_<kid>.pem` + `/.well-known/jwks.json` | anyone (it is public) | follows the private key |
| `SECRET_KEY` (HS256 legacy) | environment / secret manager | monolith today; **to be retired** | n/a (retire, don't rotate) |
| Password hashes, PIN hashes | Postgres, Argon2 | nobody in cleartext | on password change |
| Reset tokens | Postgres as an **Argon2 hash** + expiry + attempt count | single-use, TTL 30 min | per request |
| OTP codes | Postgres as Argon2 hash, TTL + attempt cap | single-use | per request |
| `SMS_PROVIDER_API_KEY` (Termii) | secret manager / env | backend only | per provider policy |
| Google/Apple OAuth client IDs | env (public identifiers) | — | provider-controlled |

**Never** committed: `private_*.pem`, `*.key`, `.env`. Verified — `.gitignore` lines
32–34 cover `backend/keys/`, `*.pem`, `*.key`, and only `.env*` *example* files are
tracked.

## 2. Keyset layout

```
JWT_KEYSET_DIR/            (blank => ./keys/jwt, gitignored)
├── private_<kid>.pem      0600  PKCS#8, unencrypted PEM (the directory is the boundary)
├── public_<kid>.pem       0644  SubjectPublicKeyInfo
└── keyset.json            {"active_kid": "...", "keys": {"<kid>":
                            {"created_at": iso, "not_after": iso|null, "revoked": bool}}}
```

`kid` is the RFC 7638 `x5t#S256`-style thumbprint: base64url(SHA-256 of the DER
SubjectPublicKeyInfo), unpadded. It is stable for a given key, so a rotated keyset
never has two entries for one key.

## 3. Lifecycle

```bash
cd backend
python scripts/jwt_keys.py list     # what is active and what is still trusted
python scripts/jwt_keys.py rotate   # new active key; previous key kept verifiable
python scripts/jwt_keys.py revoke --kid <kid>   # immediate: its tokens stop verifying
python scripts/jwt_keys.py jwks     # the exact public document peers fetch
```

- **Generation** — `cryptography` RSA 2048, exponent 65537, PKCS#8. Development and
  tests auto-create a keyset on first use. **Production does not**: `create_app()`
  raises `RuntimeError` at boot if `JWT_KEYSET_DIR` has no usable key, because a
  key minted at boot disappears on restart and invalidates every token issued with
  it. Verified: `APP_ENV=production JWT_KEYSET_DIR=/tmp/nonexistent-keyset
  create_app()` → `RuntimeError: No usable signing key ...`.
- **Distribution to peers** — other services must never receive the private key.
  Give them either a read-only mount containing only `public_*.pem` + `keyset.json`,
  or set `JWT_JWKS_URL` so they fetch `/.well-known/jwks.json`. The fetch happens at
  startup and on a timer (`JWT_JWKS_REFRESH_SECONDS`, default 300 s); request-time
  verification reads the process cache, so a JWKS outage cannot add latency to
  authentication. A cached document that contains a private key is rejected outright.
- **Retention** — a rotated-out key stays trusted for
  `JWT_ROTATED_KEY_RETENTION_DAYS` (default 30), which must be ≥
  `REFRESH_TOKEN_EXPIRE_DAYS`. Set it lower and refresh tokens issued before the
  rotation stop working: that is the main way this process logs people out.
- **Revocation** — compromised key: `revoke --kid`, which flips `revoked: true`;
  verification fails immediately for tokens signed with it, while other keys keep
  working. Then rotate, and force re-login for any session you believe is abused
  (`POST /auth/logout-all`, or set `is_active = false`).

## 4. The HS256 → RS256 cutover

`JWT_ALLOW_HS256_LEGACY` is the migration lever, and it now **defaults to false**.

Nothing was deployed to real users while HS256 was the only signer, so there is no
population of pre-cutover sessions to protect and the lever has nothing to do. Leaving it
open was an active cost: the HS256 branch verifies against `SECRET_KEY` and never consults
the keyset, so anyone holding that secret can mint tokens that survive a rotation. Two
guards are in force:

- `create_app()` raises if `APP_ENV=production` and the window is open.
- `decode_token()` raises `InvalidKeyError` on an HS256 token in any non-local environment
  while `SECRET_KEY` is still the value committed to this repository.

If a real cutover is ever needed (it is not, today), the steps below are the procedure.

1. Deploy with it **true**. New tokens are RS256; tokens minted before the cutover
   (HS256, no `iss`/`aud`) still verify. Nothing is logged out.
2. Wait out `REFRESH_TOKEN_EXPIRE_DAYS` (30 by default), or force logout-all on
   suspicious sessions. The app already rotates the refresh `jti` on every refresh,
   so rotation replaces HS256 with RS256 as a side effect of normal use.
3. Set it **false** and redeploy. HS256 is then rejected with `InvalidAlgorithmError`.
4. Keep `SECRET_KEY` set for one more release (config validation reads it), then
   retire it and delete it from every non-auth deployment.

Legacy verification deliberately skips `aud`/`iss` checks — pre-migration tokens do
not carry them. That relaxation applies only to the HS256 branch, only while the
flag is on, and never to RS256 tokens.

## 5. Reset and OTP tokens

- Reset token: RS256 JWT, `type=password_reset`, TTL
  `PASSWORD_RESET_TOKEN_TTL_MINUTES` (30), stored as an Argon2 hash in
  `users.password_reset_hash` with `password_reset_expires_at` and
  `password_reset_attempts`.
- Any rejected confirmation increments the counter; at 5 the stored token is burned,
  so a live link cannot be guessed indefinitely. Success clears the token and revokes
  **all** sessions for the account.
- The token is returned in the API response only when `APP_ENV != production` (it is a
  bearer credential). For phone identifiers it is delivered by SMS
  (`app/core/sms.py` → Termii, or `SMS_PROVIDER_URL` webhook); **no email provider is
  configured**, so an email reset logs a warning and the token expires unused rather
  than pretending to send. Wiring email is an open item, not a hidden one.
- OTP codes for phone linking follow the same storage rules
  (`phone_otp_hash`, expiry, attempt cap, resend cooldown).

## 6. Planned keys (not implemented yet)

These come with the mobile request-security stage; recorded so nobody mistakes the
absence for an oversight:

- **Device identity keypair** per installed app — private half in Android
  Keystore / iOS Secure Enclave, public half registered with auth; used to sign
  security-sensitive requests (method, path, body hash, timestamp, nonce, device id).
- **Application payload encryption** — server-side RSA/ECIES public key exposed for
  clients to encrypt sensitive request bodies; authenticated encryption, versioned
  with a key id, rotated with the same discipline as the JWT keyset. Server private
  key stays in the secret store; **never** shipped in the app.
- **Event signing keys** for the outbox/broker once events exist.

## 7. Recovery runbook

| Situation | Action |
| --- | --- |
| Private key leaked | `revoke --kid`, `rotate`, inform affected users, watch for replay until expiry |
| Keyset directory lost (prod) | Restore from the secret manager version; if unrecoverable, generate a new keyset and accept that pre-loss tokens stop verifying — users re-login. This is why the directory must be backed up like any other secret. |
| JWKS peers stale after rotation | Peers refetch on unknown `kid` and on the timer; worst case `JWT_JWKS_REFRESH_SECONDS`. Verify with `curl /.well-known/jwks.json`. |
| Users logged out after cutover | raise `JWT_ROTATED_KEY_RETENTION_DAYS` first. Opening `JWT_ALLOW_HS256_LEGACY` is **not** available as a fix in production — `create_app()` refuses to boot with the window open; users re-login instead |
| `scripts/jwt_keys.py rotate` run against prod by mistake | The CLI refuses when `APP_ENV` is production |

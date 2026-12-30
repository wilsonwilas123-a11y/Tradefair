# Accessible challenge: WCAG framing, accepted trade-off, compensating controls

Code: `backend/app/core/accessible.py`, `backend/app/modules/auth/challenge_router.py`
(`/auth/challenge/accessible`), `backend/app/core/deps.py` (`require_trusted_session`),
`backend/app/modules/auth/session_stepup.py`, `frontend/src/security/challenge-page.html`.

## Why this exists: a WCAG compliance fix

The visual challenge is a drag-through-a-maze check. It needs a pointer, so a keyboard-only
user or a screen-reader user cannot pass it. Without an alternative, those users are
locked out of sign-in. That conflicts with:

- **WCAG 2.1 SC 2.1.1 Keyboard (Level A)**: all functionality must be operable from a keyboard.
- **WCAG 2.1 SC 1.1.1 Non-text Content (Level A)**: the maze is non-text content, so an
  alternative with the same function is required.
- **WCAG 2.1 SC 4.1.2 Name, Role, Value** and **SC 3.3.2 Labels or Instructions**: the
  alternative's controls are labelled, and its instructions and errors are stated in text.

## How a user reaches it

1. The page opens on the maze. The first Tab focuses **"Need an accessible option?"**
   (`#a11y-toggle`, with `aria-expanded` and `aria-controls`).
2. Enter switches to the question panel and focuses the first answer box.
3. Each question has a visible `<label>` tied to its input. Tab moves between answers, and
   Enter in the form submits.
4. Status messages go to a `role="status"` live region. Errors say what to do next.
5. A wrong answer keeps the challenge open while attempts remain, and focus returns to the
   first unanswered box.

## Accepted trade-off

Text questions cannot match the maze's resistance to automation. A script or a language
model can answer "What is 18 plus 22?" without a pointer. This is an inherent cost of
offering a text alternative, and the project accepts it. It is not a gap we are trying to
close fully. The aim is that the accessible path is **no easier to abuse at scale** than
the visual path, and that a sign-in through it **cannot reach sensitive actions** without
a second factor the bot does not hold.

Both paths end in the same signed, fingerprint-bound token, so the accessible path is not
a bypass of the proof-of-work gate. It keeps the same anti-automation properties:

| Property | Visual maze | Accessible questions |
|---|---|---|
| Proof-of-work gate before issuance | Yes | Yes (same seed, single-use) |
| Answers and geometry held on the server | Yes | Yes. Answers are never sent to the client |
| Single-use | Yes | Yes. A spent challenge is refused; a replay is recorded as `maze_challenge_replay` |
| Expiry | `CHALLENGE_TTL_SECONDS` (120 s) | Same |
| Device-bound | Yes | Yes. Answers from another device are refused and spend the challenge |

## Compensating controls (the mitigation)

### (a) A stricter, separate rate limit for accessible challenges

The accessible path has its own budget keys (`acc:fp:` and `acc:ip:`), so using it never
spends the visual budget, and the reverse holds too. Its limits are lower:

| Limit | Visual maze | Accessible path |
|---|---|---|
| Issuance per device, per minute | `CHALLENGE_FP_LIMIT_PER_MINUTE` = 30 | `ACCESSIBLE_FP_LIMIT_PER_MINUTE` = **6** |
| Issuance per address, per minute | `CHALLENGE_IP_LIMIT_PER_MINUTE` = 60 | `ACCESSIBLE_IP_LIMIT_PER_MINUTE` = **20** |
| Answer attempts per challenge | 1 | `ACCESSIBLE_MAX_ATTEMPTS` = **3**, then the challenge is spent |

Each challenge also needs its own proof of work (18-bit floor, climbing per device to a
20-bit ceiling), so a bot pays for every attempt.

### (b) A lower-trust session, with a step-up before sensitive actions

A sign-in through the accessible path is recorded on the **session row** as trust tier
`accessible`. That tier is the server's record, not a claim in the token, and it survives
token refresh. Two gates read it, and they differ on purpose:

- **Admin routes** (`/api/v1/admin/*`, including the billing, partner, perk and payment admin
  routes) use the tier gate. `visual`, `oauth_delegated` and `stepped_up` pass. `accessible`
  is refused until it steps up.
- **Payout and fund-moving routes** (the payout-account change and reads, the withdrawal
  reads, and the withdrawal creation) need the step-up on **every** tier. A `visual`,
  `oauth_delegated` or `accessible` session is refused until it reaches `stepped_up`. The
  rule is universal, not a list of lower tiers, so a new sign-in method cannot skip it.

The refusal is a 403 with an `X-Step-Up-Required: sms` header and a plain-language message.
The header is exposed through CORS (`expose_headers`), so the app and the admin web can read it.

**Client behaviour (built in both clients).** On that 403, the app (`StepUpHost`) and the admin
web (`promptStepUp`) show a code prompt, request the code, verify it, and replay the original
request once. Several refused calls at the same time share one prompt. Verify failures carry a
machine code, so each case gets its own message: `wrong_code` (retype the same code),
`expired`, `too_many_attempts`, and `no_code` (request a new code). A 409 means the session is
already trusted, so the original request is replayed directly. Only the two step-up endpoints
are called from the prompt, so the factor can later change (email or TOTP) behind them.

To lift the session, the user requests a one-time SMS code (`POST /api/v1/auth/session/step-up/request`)
and submits it (`POST /api/v1/auth/session/step-up/verify`). A correct code moves the
session to tier `stepped_up`, which passes every gate for the rest of that session. Details:

- The code goes to the verified phone number on the account. An account without a verified
  number cannot lift the session, so it cannot make payouts. Admin access for a `visual`
  or `oauth_delegated` session does not need the code.
- The code is stored as a hash, on the session row, with `OTP_TTL_SECONDS` expiry, a
  `OTP_MAX_ATTEMPTS` cap that burns the code, and `OTP_REQUESTS_PER_WINDOW` requests per
  window.
- The step-up uses SMS, not another maze, on purpose. A second maze would lock out the
  users this path exists for.
- Payout changes and withdrawals keep their own existing SMS confirmation on top of the
  session gate, so a sensitive money action needs two checks.

Protective actions stay open to a limited session: cancelling a pending payout change, and
reporting a compromise. The public bank list is open too.

### (c) Distinct trust tagging, for logs and for downstream checks

The tier is written in four places, so it can be checked and audited:

- **Token**: the challenge token is signed with its tier (`visual` or `accessible`). A
  client that edits the tier breaks the signature. This is tested.
- **Session**: `user_sessions.trust_level` (`visual`, `accessible`, `oauth_delegated`,
  `stepped_up`), set at sign-in. Admin routes read it through `require_trusted_session`;
  payout routes read it through `require_payout_step_up`, which passes `stepped_up` only.
- **Log**: every accessible attempt writes a `tradefair.trust` line with `trust_tier=accessible`
  and `result=pass` or `result=fail`. A fail line gives a reason: `wrong_answers`,
  `attempts_exhausted`, `replayed`, `missing_or_expired`, `expired`, `signin_rejected`, or the
  fingerprint reason. Each step-up writes `trust_tier=stepped_up`.
- **OAuth sessions** use their own tier, `oauth_delegated`. The provider does the identity and
  anti-bot checks, so no maze applies. The tier passes the admin gate, but every payout route
  still requires the step-up. See the coverage audit below.
- **Security feed**: each accessible pass writes a `accessible_challenge_passed` row. This
  reason is informational. It is **not** in `TRIP_REASONS`, so it never counts toward an
  IP block.

## What the compensating controls do not cover

Be explicit about these, because they are the real residual risk:

- **SMS is only as strong as the phone.** A bot that holds a SIM, or a person whose number
  is compromised, passes the step-up. That is a much higher bar than text questions, but
  not an absolute one.
- **OAuth sign-in has no maze, by decision.** The provider does identity and anti-bot checks,
  so `POST /auth/oauth/login` is exempt from the maze. It is recorded as `oauth_delegated`, not
  `visual`, and it has rate limits and depth scoring at the callback. Its payouts still need the
  SMS step-up, which is the control that covers money movement.
- **The audio alternative is not built.** Text is the only accessible option.

## Testing

- `backend/tests/test_trust_tiers.py`: tier signed into the token; tampering refused; tier
  copied onto the session at login and kept on refresh; admin gate; a structural guard over
  every admin route and every payout route (each carries its own gate); the step-up (SMS sent,
  wrong codes counted, code burned at the cap, verified phone required, available to a visual
  session); the accessible budget is separate from the visual one; accessible passes are
  recorded under their own reason and never count toward a block.
- `backend/tests/test_payout_step_up.py`: payouts refused on every tier until step-up
  (visual, oauth_delegated, accessible); visual and accessible behave the same on payouts;
  oauth_delegated reaches admin without step-up; accessible is refused admin until step-up.
- `backend/tests/test_register_pow.py`: register refuses a missing, bad, or login-purpose
  claim; a valid claim creates the account; the challenge floor is 18 bits; repeated requests
  from one device climb per the window and cap at 20 bits; another device is unaffected; the
  climb decays after the window; a shared IP with several honest devices is not climbed; an
  end-to-end first attempt finishes under 10 s.
- `backend/tests/test_hardening_v2.py`: answer checking, single-use, attempt limit and
  spend, expiry, device binding, per-device rate limit, PoW gate.
- Browser: a keyboard-only run (no mouse events) reaches `Verified.` through the accessible
  path at a 360×560 viewport.
- Frontend: `frontend/src/security/__tests__/stepUpBroker.test.ts` and
  `frontend/src/services/__tests__/register-pow.test.ts` (register sends the register-purpose
  challenge with no identifier and attaches `X-TF-PoW`).
- Not yet done: a screen-reader pass on real devices (tracked with the real-device WebView TODO).

## Other sign-in paths (coverage audit)

| Path | Maze / PoW | Tier on the session | Notes |
|---|---|---|---|
| Password login (`/auth/login`) | Maze required; PoW when the account is at depth | `visual` or `accessible` | Full layer 5 depth and lockout. |
| Register (`/auth/register`) | PoW enforced by default (`POW_REQUIRED_REGISTER=True`), 18-bit floor, per-device climb to 20 bits; no maze | `visual` | Register carries the claim purpose `register`, so a login claim cannot be replayed here. The app sends a register-purpose challenge with no identifier. No maze: a deliberate gap, covered by PoW and rate limits. |
| OAuth (`/auth/oauth/login`) | Exempt (accepted: the provider verifies identity and anti-bot) | `oauth_delegated`, passes admin, payouts need step-up | Rate controls: IP delay from IP depth, rejected tokens (401) and account conflicts (409) feed IP depth and the IP blocker, and an IP ban blocks the callback. Rejected tokens do not count toward the 50-account ban. |
| Phone OTP link and change | No maze or PoW; requires an authenticated session | Carried from the current session | Previously reset every session to `visual`, which let an accessible session exit the gate. Fixed. |


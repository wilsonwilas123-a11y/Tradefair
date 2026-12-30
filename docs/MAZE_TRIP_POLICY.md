# Maze trip policy: which security signals count

Source of truth: `backend/app/core/maze.py` (`TRIP_REASONS`), and
`backend/app/modules/auth/challenge_router.py` (fingerprint, suspicion, and movement
handling). Thresholds and defaults are in `backend/app/core/config.py`.

## Two outputs, one feed

Every signal is written to the security feed (`SecurityEvent`). Only signals listed in
`TRIP_REASONS` count toward an IP block. Recording a signal and counting it are separate
decisions.

## Counted toward an IP block (`TRIP_REASONS`)

| Reason | Meaning | Why it counts |
|---|---|---|
| `maze_honeytoken` | A request hit a decoy credential or path that only an attacker would use. | No normal client reaches it. |
| `maze_canary_token` | A planted canary value was presented back. | Same as above. |
| `maze_challenge_replay` | A spent challenge or spent proof-of-work seed was reused. | Replay is an attack, with one narrow exception (below). |

An IP is blocked after `MAZE_IP_BLOCK_THRESHOLD` (default 3) counted events in 24 hours.

## Decision: these three keep threshold 3 (confirmed)

Honeytoken, canary, and replay trips keep their threshold of 3 for an IP block. They are
**not** folded into the 50-distinct-account rule.

- Honeytoken and canary: a decoy path or planted credential is one no normal client
  reaches. Touching it means probing, not browsing.
- Replay: an attempt to reuse a spent solve or a spent proof-of-work seed.

**Known narrow exception (recorded, not hidden):** a non-page client that resends a solve
after losing the response is counted as a replay. The shipped challenge page never resends
a solve or a seed on its own, so this needs a custom client. If such a client shows up in
the feed, the fix is to move replay to the per-device score, not to raise the threshold.

## Fingerprint signals: watch only, never an IP block

| Reason | Meaning | Effect |
|---|---|---|
| `maze_fingerprint_flagged` | Strong automation marker: `navigator.webdriver` set, or a HeadlessChrome user agent. | Raises that **device's** suspicion. Refused at the PoW stage for that request. |
| `maze_fingerprint_weak` | Weak hints (no `window.chrome`, no plugins). Two or more are needed to flag. | Raises that device's suspicion only. |

Both are recorded, but neither is in `TRIP_REASONS`, so neither can block the shared
address. Suspicion adds up to `FP_SUSPICION_MAX_EXTRA_BITS` (default 2) to that device's
PoW difficulty, and nothing more. These markers are common in privacy-hardened browsers
and Android WebViews, and a shared carrier NAT can hold many such users.

Heuristic and score-based signals are not in `TRIP_REASONS`. Their only IP-level effect is
the Layer 5 rule (50+ distinct accounts failing from one address in the window), which
targets account spraying.

## Recorded, not counted

| Reason | Meaning | Why it does not count |
|---|---|---|
| `maze_telemetry_suspect` | Pointer telemetry scored as not human. | Movement scoring is not yet calibrated on real users. A false reject must not trip a block. |
| `accessible_challenge_passed` | A completed accessible-path pass (informational). | Recorded so the trust tier can be audited. It is not a threat signal. |

## Movement scoring: log-only by default

`MOVEMENT_SCORING_CALIBRATED` defaults to `False`. While it is `False`, every solve is
scored and written to the `tradefair.movement` logger with `calibrated=False`, and the
request is served regardless of the verdict.

Enforcement needs a complete calibration record. Setting the flag to `True` is not enough:
the startup check requires the dataset and date settings, plus `docs/MOVEMENT_CALIBRATION.md`
with at least `MOVEMENT_CALIBRATION_MIN_SESSIONS` real human sessions (default 300),
reviewed distributions, thresholds set from the data, and a reviewer. Production refuses
to start otherwise. Outside production the app logs a warning. The procedure is in
`docs/MOVEMENT_CALIBRATION.md`.

Measured behaviour (synthetic, not real users): with a scripted pointer, log-only mode
verified 3 of 3 runs that enforcement had refused. Log-only is a weaker default against
scripted pointers, and it is accepted until the calibration record is complete.

## Threshold reference (defaults as set in `backend/app/core/config.py`)

| Setting | Default | What it controls |
|---|---|---|
| `MAZE_IP_BLOCK_THRESHOLD` | 3 | Counted maze events (honeytoken, canary, replay) from one IP in 24 h before an IP block. Not used by fingerprint flags. |
| `MAZE_DEPTH_WINDOW_SECONDS` | 900 | Window for failed-attempt counting (Layer 5). |
| `MAZE_DEPTH_DELAY_PER_LEVEL` | 0.5 s | Per-IP depth: a short delay per failure. Mild friction on shared addresses is accepted. |
| `MAZE_DEPTH_PUZZLE_AT` | 3 | Per-account depth at which the visual puzzle becomes required. |
| `MAZE_DEPTH_TARPIT_AT` / `_SECONDS` | 6 / 5.0 s | Per-account depth at which responses are slowed. |
| `MAZE_DEPTH_BAN_AT` / `_SECONDS` | 10 / 3600 s | Per-account depth at which that account is banned. Only that account. |
| IP-level ban | 50 distinct accounts | Failed attempts against 50+ distinct accounts from one IP in the window. The only IP-level ban on the login path. |
| `CHALLENGE_POW_BASE_BITS` | 18 | PoW difficulty for a device with no recent requests. |
| `CHALLENGE_POW_CAP_BITS` | 19 | Hard ceiling on PoW difficulty, chosen so the 95th-percentile solve on a 4x-throttled device stays under about 45 s (see `config.py`). |
| `CHALLENGE_POW_STEP` | 5 | +1 bit per this many requests per device per minute. |
| `FP_SUSPICION_MAX_EXTRA_BITS` | 2 | Maximum extra bits from fingerprint suspicion, per device. |
| `CHALLENGE_IP_ESCALATION_FINGERPRINTS` | 25 | Distinct escalating devices from one IP needed before the IP bonus applies. |
| `CHALLENGE_IP_ESCALATION_WINDOW_SECONDS` | 300 | Window for counting escalating devices. |
| `CHALLENGE_IP_ESCALATION_BONUS_BITS` | 1 | Extra bits for every device on an escalated IP. |
| `CHALLENGE_FP_LIMIT_PER_MINUTE` / `CHALLENGE_IP_LIMIT_PER_MINUTE` | 30 / 60 | Visual challenge issuance limits. |
| `ACCESSIBLE_QUESTIONS` / `ACCESSIBLE_MAX_ATTEMPTS` | 3 / 3 | Questions per accessible challenge, and answer attempts before it is spent. |
| `ACCESSIBLE_FP_LIMIT_PER_MINUTE` / `ACCESSIBLE_IP_LIMIT_PER_MINUTE` | 6 / 20 | Accessible issuance limits, stricter than the visual path and on a separate budget. |
| `CHALLENGE_TTL_SECONDS` / `CHALLENGE_TOKEN_TTL_SECONDS` | 120 / 120 | Lifetime of a challenge and of the token it produces. |
| `OTP_TTL_SECONDS` / `OTP_MAX_ATTEMPTS` / `OTP_REQUESTS_PER_WINDOW` | 600 s / 5 / 3 per 900 s | Also govern the SMS step-up for accessible-path sessions. |
| `MOVEMENT_SCORING_CALIBRATED` | False | When False, movement is logged only. When True, requires the dataset and date settings and a complete calibration record. |
| `MOVEMENT_CALIBRATION_DOC` | `docs/MOVEMENT_CALIBRATION.md` | The calibration record the startup check reads. |
| `MOVEMENT_CALIBRATION_MIN_SESSIONS` | 300 | Minimum real human sessions in the record before enforcement may be enabled. Raise it, never lower it. |

The defaults are the code's values. The test suite overrides several of them (see
`backend/tests/conftest.py`), so test results do not reflect production thresholds unless
the test pins the value.

## Status

- Fingerprint flags are watch-only, with no IP-block effect (done, tested).
- The three counted reasons keep threshold 3 (decision confirmed, see above).
- Movement scoring is log-only by default. Enforcement needs a complete calibration record
  (done, tested).
- Open (tracked TODO, not fixed in this pass): real-device WebView testing, and
  admin-overlay cross-origin testing.

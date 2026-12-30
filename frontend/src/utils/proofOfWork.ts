/**
 * Proof-of-work solver for bootstrap auth (login / register / password
 * reset). The server issues a stateless challenge
 * (POST /auth/pow-challenge → {nonce, difficulty, expires_at, mac});
 * the client finds a counter whose SHA256("<nonce>:<counter>") carries
 * at least `difficulty` leading zero bits and sends the claim as
 * `X-TF-PoW: <nonce>:<counter>:<difficulty>:<expires_at>:<mac>`.
 * Server verification is one HMAC + one hash + a single-use nonce claim
 * (fast-verify by design — see backend app/core/proof_of_work.py).
 *
 * Difficulty is server-tiered by account risk and capped (12/15/18 bits
 * by default ≈ milliseconds-to-a-second of grinding on a phone); past
 * the cap the server refuses issuance and its risk decision takes over.
 * This solver is chunked so the UI never freezes, deadline-bounded so
 * a hostile or absurd challenge can't hang sign-in, and never throws:
 * failure returns null and the caller proceeds without the header
 * (optional rollout mode records a weak pow_absent signal server-side).
 */
import { sha256 } from '@noble/hashes/sha2.js';
import { utf8ToBytes } from '@noble/hashes/utils.js';

export interface PowChallenge {
  nonce: string;
  difficulty: number;
  expires_at: number;
  mac: string;
}

export const POW_HEADER = 'X-TF-PoW';

/** Default wall-clock budget for one solve, measured from the start of the grind.
 *  30 s, measured with the app's own solver in headless Chromium at the 18-bit register floor
 *  (40 trials per throttle, /tmp/powbench/results_d18_n40.json):
 *    4x CPU throttle: median 3.1 s, p90 13.6 s, p95 15.4 s, max 41.0 s, 1 of 40 over 30 s.
 *    6x CPU throttle: median 4.6 s, p90 13.9 s, p95 19.2 s, max 32.4 s, 1 of 40 over 30 s.
 *  The tail is sampled, so these are estimates. A 20 s budget would time out roughly 2.5% of
 *  first attempts at 4x and at 6x; 30 s cuts that tail further. The longer wait is covered by an
 *  interim "still verifying" message at POW_SLOW_HINT_MS. The server's 120 s claim lifetime
 *  (POW_TTL_SECONDS) still comfortably covers it. The difficulty floor is not lowered to meet a
 *  time budget. */
export const POW_SOLVE_BUDGET_MS = 30_000;

/** When a solve is still running after this long, the UI shows the interim status. The
 *  retry alert is shown only once the full POW_SOLVE_BUDGET_MS has been used. */
export const POW_SLOW_HINT_MS = 15_000;

/** Tag carried by a solve that ran out of budget. Callers check `code`, not `instanceof`,
 *  because transpiled Error subclasses do not always keep `instanceof`. */
export const POW_TIMEOUT_CODE = 'pow_timeout';

export class PowSolveTimeoutError extends Error {
  readonly code = POW_TIMEOUT_CODE;
  readonly difficulty: number;
  readonly budgetMs: number;
  readonly elapsedMs: number;

  constructor(difficulty: number, budgetMs: number, elapsedMs: number) {
    super('Proof-of-work solve exceeded its time budget.');
    this.name = 'PowSolveTimeoutError';
    this.difficulty = difficulty;
    this.budgetMs = budgetMs;
    this.elapsedMs = elapsedMs;
  }
}

export function isPowSolveTimeout(error: unknown): error is PowSolveTimeoutError {
  return (error as { code?: unknown } | null)?.code === POW_TIMEOUT_CODE;
}

const MAX_DIFFICULTY = 40;
const CHUNK = 8192;

export function leadingZeroBits(digest: Uint8Array): number {
  let bits = 0;
  for (const byte of digest) {
    if (byte === 0) {
      bits += 8;
      continue;
    }
    bits += Math.clz32(byte) - 24; // leading zeros inside this byte
    break;
  }
  return bits;
}

function meetsDifficulty(digest: Uint8Array, difficulty: number): boolean {
  return leadingZeroBits(digest) >= difficulty;
}

/**
 * Grind `counter` until SHA256("<nonce>:<counter>") meets the difficulty.
 * Returns the counter as a string. Returns null for an invalid or already-expired challenge.
 * Throws PowSolveTimeoutError when the budget runs out, so the caller can say "this is taking
 * longer than expected" instead of sending no claim and getting a generic refusal.
 */

export async function solvePowChallenge(
  challenge: PowChallenge,
  budgetMs: number = POW_SOLVE_BUDGET_MS,
): Promise<string | null> {
  const { nonce, difficulty, expires_at } = challenge ?? ({} as PowChallenge);
  if (!nonce || !Number.isInteger(difficulty) || difficulty < 1 || difficulty > MAX_DIFFICULTY) {
    return null;
  }
  const start = Date.now();
  const deadline = start + budgetMs;
  if (expires_at && expires_at * 1000 <= Date.now()) {
    return null; // already dead — don't burn battery on it
  }
  let counter = 0;
  for (;;) {
    const end = counter + CHUNK;
    for (; counter < end; counter += 1) {
      const digest = sha256(utf8ToBytes(`${nonce}:${counter}`));
      if (meetsDifficulty(digest, difficulty)) {
        return String(counter);
      }
    }
    if (Date.now() > deadline) {
      throw new PowSolveTimeoutError(difficulty, budgetMs, Date.now() - start);
    }
    // Yield so the UI thread stays responsive during the grind.
    await new Promise((resolve) => setTimeout(resolve, 0));
  }
}

/** Assemble the X-TF-PoW header value from a solved challenge. */
export function buildPowHeader(challenge: PowChallenge, counter: string): string {
  return [
    challenge.nonce,
    counter,
    String(challenge.difficulty),
    String(challenge.expires_at),
    challenge.mac,
  ].join(':');
}

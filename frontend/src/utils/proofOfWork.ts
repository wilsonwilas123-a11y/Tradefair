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

/** Default wall-clock budget for one solve; ~100x the expected cost at
 *  the highest server tier on modest hardware, so only a pathological
 *  challenge (buggy server, absurd difficulty) ever hits it. */
export const POW_SOLVE_BUDGET_MS = 10_000;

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
 * Returns the counter as a string, or null on timeout / invalid input.
 */
export async function solvePowChallenge(
  challenge: PowChallenge,
  budgetMs: number = POW_SOLVE_BUDGET_MS,
): Promise<string | null> {
  const { nonce, difficulty, expires_at } = challenge ?? ({} as PowChallenge);
  if (!nonce || !Number.isInteger(difficulty) || difficulty < 1 || difficulty > MAX_DIFFICULTY) {
    return null;
  }
  const deadline = Date.now() + budgetMs;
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
      return null;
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

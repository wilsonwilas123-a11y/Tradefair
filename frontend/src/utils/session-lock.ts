/**
 * The rules behind the lock screen, with no React Native or crypto imports so every one of them can
 * be asserted rather than trusted. The hashing lives in `services/sessionLock.ts`; this file decides
 * *what should happen*, that file does it.
 *
 * The model the user asked for:
 * - A trader who uses the app regularly is recognised on launch and types only a password.
 * - That password is checked on the device when there is no signal, against a **salted, slow hash** —
 *   never the password itself, which is why the verifier lives in this module and the plaintext never
 *   leaves the unlock handler.
 * - Wrong guesses get progressively expensive.
 * - Twenty days without opening the app means the device forgets everything about the session: no
 *   quick unlock, no offline verifier, full login or signup.
 */

/** Twenty days of silence returns the app to the ordinary entry screens. */
export const RETURN_WINDOW_DAYS = 20;

/** Consecutive wrong passwords before the pad locks. Five is low enough to deter a curious hand and
 * high enough that a fat-fingered spouse is not punished. */
export const MAX_ATTEMPTS_BEFORE_LOCK = 5;

/** The first lockout, then doubling per extra failure, capped at a day. */
export const LOCK_BASE_MS = 15 * 60 * 1000;
export const LOCK_CAP_MS = 24 * 60 * 60 * 1000;

export const DAY_MS = 24 * 60 * 60 * 1000;

/** What to show on launch. */
export type EntryPath =
  /** Nothing known about anyone: the usual login and signup screens. */
  | 'first-run'
  /** Recognised trader, recent: type the password. */
  | 'quick-unlock'
  /** Known identity, but too long since the last open: full sign-in, session discarded. */
  | 'expired';

export interface LockIdentity {
  /** Version so a future change to the verifier shape cannot be silently misread. */
  v: 1;
  fullName: string;
  /**
   * The account this device remembers, so an offline unlock can restore the queue scope without asking
   * the server who this is. Held in SecureStore alongside the verifier, and used for nothing else —
   * it is never sent anywhere and never displayed.
   */
  userId?: string;
  businessId?: string;
  /** Reconstructs a readable session offline. See `offlineUserFromIdentity`. */
  phoneVerified?: boolean;
  /** Raw number for the online login. Never shown; the screen shows `maskPhone(this)`. */
  phone: string;
  countryCode: string;
  businessName?: string;
  verifier: PasswordVerifier | null;
  updatedAtMs: number;
}

export interface PasswordVerifier {
  alg: 'pbkdf2-sha256';
  /** Hex, 16 bytes. Not secret — it only has to be unique to this installation. */
  salt: string;
  /** Hex, 32 bytes. This is the only trace of the password that is stored. */
  hash: string;
  iterations: number;
}

export function daysSince(lastOpenedAtMs: number | null, nowMs: number): number | null {
  if (lastOpenedAtMs === null || !Number.isFinite(lastOpenedAtMs)) return null;
  return (nowMs - lastOpenedAtMs) / DAY_MS;
}

/**
 * Which entry screen launch lands on.
 *
 * Anything untrustworthy falls to `expired` (full sign-in), never to `quick-unlock`: a missing or
 * unparseable timestamp, a clock that has run *backwards*, or an identity with no name all mean we
 * cannot prove this person was here recently, and the cheap way to be wrong about that is to let a
 * stranger into someone's books. The cost of the conservative direction is one extra login screen.
 */
export function entryPath(input: {
  identity: Pick<LockIdentity, 'fullName'> | null;
  lastOpenedAtMs: number | null;
  nowMs: number;
  windowDays?: number;
}): EntryPath {
  const window = input.windowDays ?? RETURN_WINDOW_DAYS;
  if (!input.identity || !input.identity.fullName.trim()) return 'first-run';
  const elapsed = daysSince(input.lastOpenedAtMs, input.nowMs);
  if (elapsed === null || elapsed < 0) return 'expired';
  if (elapsed > window) return 'expired';
  return 'quick-unlock';
}

/**
 * How long a failed attempt costs.
 *
 * Free until the fifth consecutive failure, then fifteen minutes, doubling for each one after that up
 * to a day. Escalating rather than fixed, because a single lockout is a deterrent a determined person
 * waits out, and an immediate permanent lock is a denial-of-service against the owner of the phone.
 */
export function lockDurationMs(consecutiveFailures: number): number {
  if (consecutiveFailures < MAX_ATTEMPTS_BEFORE_LOCK) return 0;
  const over = consecutiveFailures - MAX_ATTEMPTS_BEFORE_LOCK;
  return Math.min(LOCK_BASE_MS * 2 ** over, LOCK_CAP_MS);
}

export interface AttemptState {
  locked: boolean;
  /** Milliseconds until the pad accepts another try. 0 when it is open. */
  waitMs: number;
  /** Attempts left before the next lockout, once unlocked. */
  triesLeft: number;
}

export function attemptState(input: {
  failures: number;
  lockedUntilMs: number | null;
  nowMs: number;
}): AttemptState {
  const until = input.lockedUntilMs;
  if (until !== null && Number.isFinite(until) && until > input.nowMs) {
    return { locked: true, waitMs: until - input.nowMs, triesLeft: 0 };
  }
  const failures = Number.isFinite(input.failures) && input.failures > 0 ? input.failures : 0;
  return {
    locked: false,
    waitMs: 0,
    triesLeft: Math.max(0, MAX_ATTEMPTS_BEFORE_LOCK - failures),
  };
}

/** Whole minutes remaining, rounded up, for the "try again in N minutes" line. */
export function waitMinutes(waitMs: number): number {
  return Math.max(waitMs > 0 ? 1 : 0, Math.ceil(waitMs / 60_000));
}

/**
 * "+234 •••• 8890". The last four digits only.
 *
 * The lock screen is looked at in a shop, over a shoulder, and it must identify the account without
 * becoming a way to read a phone number off someone's handset.
 */
export function maskPhone(phone: string | null | undefined, countryCode = '234'): string {
  const digits = (phone ?? '').replace(/\D/g, '');
  if (digits.length < 4) return '';
  const last4 = digits.slice(-4);
  const national = digits.startsWith('00') ? digits.slice(2) : digits.startsWith('0') ? `${countryCode}${digits.slice(1)}` : digits;
  const dial = national.length > 4 && national.startsWith(countryCode) ? countryCode : null;
  return dial ? `+${dial} •••• ${last4}` : `•••• ${last4}`;
}

/** "Tunde Adeyemi" → "Tunde". The greeting uses the given name, which is how the mockup reads. */
export function firstNameOf(fullName: string): string {
  const parts = fullName.trim().split(/\s+/).filter(Boolean);
  return parts.length ? parts[0] : 'there';
}

/** A single letter for the avatar ring. */
export function initialsOf(fullName: string): string {
  const parts = fullName.trim().split(/\s+/).filter(Boolean);
  if (!parts.length) return '?';
  return parts[0][0].toUpperCase();
}

/**
 * Is a stored verifier still usable?
 *
 * A record from a future version, a different algorithm, or a malformed hex string is treated as
 * absent, which forces an online login. Guessing at the format of a credential store is how a subtly
 * broken hash starts accepting a wrong password.
 */
export function verifierUsable(verifier: unknown, minIterations = 10_000): verifier is PasswordVerifier {
  if (!verifier || typeof verifier !== 'object') return false;
  const v = verifier as Partial<PasswordVerifier>;
  if (v.alg !== 'pbkdf2-sha256') return false;
  if (typeof v.salt !== 'string' || !/^[0-9a-f]{32}$/.test(v.salt)) return false;
  if (typeof v.hash !== 'string' || !/^[0-9a-f]{64}$/.test(v.hash)) return false;
  return typeof v.iterations === 'number' && Number.isInteger(v.iterations) && v.iterations >= minIterations;
}

/**
 * Whether the 20-day expiry should be applied on this launch.
 *
 * Split out from `entryPath` because the side effects differ: an expired path must clear tokens *and*
 * the offline verifier, and must not do that on a first run where there was never a session to clear.
 */
export function shouldDiscardSession(path: EntryPath): boolean {
  return path === 'expired';
}

/**
 * After an online login the verifier is rewritten, and after a *rejected* online login it must be
 * dropped: the password changed somewhere else, so the device copy is now a key that opens a door
 * that no longer exists.
 */
export function verifierAfterOnlineLogin(onlinePasswordAccepted: boolean): 'replace' | 'clear' | 'keep' {
  if (onlinePasswordAccepted) return 'replace';
  return 'clear';
}

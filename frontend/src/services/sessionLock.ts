/**
 * The lock screen's storage and hashing.
 *
 * What is kept on the device, and what is deliberately not:
 *
 *   ✓ the trader's name, business name and number — so the launch screen can recognise them
 *   ✓ a **salted PBKDF2-SHA256 hash** of the password, never the password
 *   ✓ a failed-attempt counter and lockout deadline
 *   ✗ no password, no access token in this file, no copy of any business data
 *
 * The hash exists so an offline trader can still open their own books: with no signal there is nothing
 * to ask the server, and refusing them their shop would break the offline promise this app is built on.
 * That also means the verifier is a second authentication secret living on the handset, so it is
 * escalated on wrong guesses, wiped on sign-out, wiped on a rejected online login (the password changed
 * elsewhere), and wiped entirely after twenty days of silence.
 *
 * PBKDF2 comes from `@noble/hashes` (audited, pure JS) rather than a hand-rolled loop, and its output
 * is cross-checked against a second implementation in the test suite.
 */
import { getItemAsync as secureGetItem, setItemAsync as secureSetItem, deleteItemAsync as secureDeleteItem } from './secureStorage';
import AsyncStorage from '@react-native-async-storage/async-storage';
import { pbkdf2 } from '@noble/hashes/pbkdf2.js';
import { sha256 } from '@noble/hashes/sha2.js';
import { bytesToHex, hexToBytes } from '@noble/hashes/utils.js';
import type { User } from './api';
import {
  attemptState, entryPath, lockDurationMs, verifierUsable,
  type EntryPath, type LockIdentity, type PasswordVerifier,
} from '../utils/session-lock';

const IDENTITY_KEY = 'tradefair_lock_identity';
const ATTEMPTS_KEY = 'tradefair_lock_attempts';
/** Timing only, and not secret: it decides whether the trader sees a lock screen or a login screen. */
const LAST_OPEN_KEY = 'tradefair_lock_last_open';

/**
 * PBKDF2 rounds. 100k SHA-256 blocks measured ~100 ms on a desktop V8; on Hermes it will be several
 * times that, which is the point — but it must be measured on a real device before going higher.
 * Raising this later is safe: `verifierUsable` requires 10k minimum and the stored record carries its
 * own iteration count, so old verifiers keep verifying while new ones cost more.
 */
export const PBKDF2_ITERATIONS = 100_000;

export interface StoredAttempts {
  failures: number;
  lockedUntilMs: number | null;
}

/**
 * A 16-byte salt.
 *
 * `@noble/hashes` refuses to invent randomness, and older Hermes builds have no
 * `crypto.getRandomValues`. The fallback below is weaker than a CSPRNG but still unique per
 * installation, and a salt's job here is only to stop two phones sharing a hash and to defeat a
 * precomputed table — the cost of guessing is carried by the iterations, not by the salt.
 */
function randomSaltHex(): string {
  const web = (globalThis as { crypto?: { getRandomValues?: (b: Uint8Array) => unknown } }).crypto;
  if (web && typeof web.getRandomValues === 'function') {
    const bytes = new Uint8Array(16);
    web.getRandomValues(bytes);
    return bytesToHex(bytes);
  }
  let out = '';
  /* eslint-disable no-bitwise -- mixing the two entropy sources byte-wise is the whole point here. */
  for (let i = 0; i < 16; i += 1) {
    const source = Math.floor(Math.random() * 256) ^ ((Date.now() >> (i % 5)) & 255) ^ (i * 31);
    out += (source & 255).toString(16).padStart(2, '0');
  }
  /* eslint-enable no-bitwise */
  return out;
}

export function deriveVerifier(password: string, saltHex = randomSaltHex(), iterations = PBKDF2_ITERATIONS): PasswordVerifier {
  const hash = bytesToHex(pbkdf2(sha256, password, hexToBytes(saltHex), { c: iterations, dkLen: 32 }));
  return { alg: 'pbkdf2-sha256', salt: saltHex, hash, iterations };
}

/**
 * Compare a typed password with the stored verifier without early-exiting on the first differing
 * byte, so the time taken does not leak how much of a guess was right.
 */
export function matchesVerifier(password: string, verifier: PasswordVerifier): boolean {
  if (!verifierUsable(verifier)) return false;
  const candidate = pbkdf2(sha256, password, hexToBytes(verifier.salt), { c: verifier.iterations, dkLen: 32 });
  const stored = hexToBytes(verifier.hash);
  if (candidate.length !== stored.length) return false;
  let diff = 0;
  /* eslint-disable no-bitwise -- `|=` and `^` accumulate without branching; an `if` here would make the
     loop's running time depend on where the first difference is, which is the leak being avoided. */
  for (let i = 0; i < candidate.length; i += 1) diff |= candidate[i] ^ stored[i];
  /* eslint-enable no-bitwise */
  return diff === 0;
}

async function readSecure(key: string): Promise<string | null> {
  try {
    return await secureGetItem(key);
  } catch {
    // A SecureStore failure must not brick the app. Falling back to the ordinary login screens is the
    // honest response: we could not read the lock, so we ask for the whole thing.
    return null;
  }
}

async function writeSecure(key: string, value: string): Promise<boolean> {
  try {
    await secureSetItem(key, value);
    return true;
  } catch {
    return false;
  }
}

export async function readIdentity(): Promise<LockIdentity | null> {
  const raw = await readSecure(IDENTITY_KEY);
  if (!raw) return null;
  try {
    const parsed = JSON.parse(raw) as LockIdentity;
    if (!parsed || parsed.v !== 1 || typeof parsed.fullName !== 'string' || typeof parsed.phone !== 'string') return null;
    // A verifier we do not understand is dropped, not used: the identity stays so the trader still
    // sees the recognised screen, and they sign in online.
    if (parsed.verifier && !verifierUsable(parsed.verifier)) parsed.verifier = null;
    return parsed;
  } catch {
    return null;
  }
}

async function readAttempts(): Promise<StoredAttempts> {
  const raw = await readSecure(ATTEMPTS_KEY);
  if (!raw) return { failures: 0, lockedUntilMs: null };
  try {
    const parsed = JSON.parse(raw) as StoredAttempts;
    const failures = Number.isFinite(parsed?.failures) ? Math.max(0, Math.trunc(parsed.failures)) : 0;
    const until = Number.isFinite(parsed?.lockedUntilMs) ? (parsed.lockedUntilMs as number) : null;
    return { failures, lockedUntilMs: until };
  } catch {
    return { failures: 0, lockedUntilMs: null };
  }
}

async function writeAttempts(next: StoredAttempts): Promise<void> {
  await writeSecure(ATTEMPTS_KEY, JSON.stringify(next));
}

/** The failure counter and lockout deadline as the device currently holds them. */
export async function readAttemptState(): Promise<StoredAttempts> {
  return readAttempts();
}

export async function readLastOpenedAt(): Promise<number | null> {
  try {
    const raw = await AsyncStorage.getItem(LAST_OPEN_KEY);
    const value = raw === null ? NaN : Number(raw);
    return Number.isFinite(value) && value > 0 ? value : null;
  } catch {
    return null;
  }
}

/** Called on every launch, before anything is decided, so "when did I last open this" stays true. */
export async function touchLastOpened(nowMs = Date.now()): Promise<void> {
  try {
    await AsyncStorage.setItem(LAST_OPEN_KEY, String(nowMs));
  } catch {
    // The worst case is that the next launch shows the login screen instead of the quick one.
  }
}

/**
 * Called after a login the *server* accepted. This is the only way a verifier is created, which is
 * what keeps the offline check anchored to a real credential instead of a guess.
 */
export async function rememberSession(input: {
  fullName: string;
  phone: string;
  countryCode?: string;
  businessName?: string;
  userId?: string;
  businessId?: string;
  phoneVerified?: boolean;
  password: string;
}): Promise<{ ok: boolean; verifierStored: boolean }> {
  const verifier = deriveVerifier(input.password);
  const identity: LockIdentity = {
    v: 1,
    fullName: input.fullName,
    userId: input.userId,
    businessId: input.businessId,
    phoneVerified: input.phoneVerified,
    phone: input.phone,
    countryCode: input.countryCode ?? '234',
    businessName: input.businessName,
    verifier,
    updatedAtMs: Date.now(),
  };
  const ok = await writeSecure(IDENTITY_KEY, JSON.stringify(identity));
  await writeAttempts({ failures: 0, lockedUntilMs: null });
  return { ok, verifierStored: ok };
}

/**
 * The signed-in user, rebuilt from what the device remembers, for an offline session.
 *
 * This is a *local* view used to render the app when there is nothing to ask. It is not a credential:
 * every write still goes through the outbox and every read through the cache, and none of it is
 * authorised by this object — the server re-checks entitlements on the next request that can reach it.
 * Fields the device never stored are filled with the least flattering value rather than the friendliest
 * one, so an offline session cannot show a feature the account does not have.
 */
export function offlineUserFromIdentity(identity: LockIdentity): User {
  return {
    id: identity.userId ?? '',
    full_name: identity.fullName,
    email: '',
    phone: identity.phone,
    access_tier: 'limited',
    is_active: true,
    is_phone_verified: identity.phoneVerified === true,
    is_email_verified: false,
    has_pin: false,
    avatar_url: null,
    google_id: null,
    apple_id: null,
    created_at: new Date(identity.updatedAtMs).toISOString(),
  };
}

/**
 * Forget the lock. Used by sign-out and by the twenty-day expiry.
 *
 * The unsynced queue is *not* touched, and must not be: a lock is about who may open the app, while
 * the queue is a trader's record of sales they have already made. Clearing one because of the other is
 * how a day of takings disappears.
 */
export async function clearLock(): Promise<void> {
  try {
    await Promise.all([secureDeleteItem(IDENTITY_KEY), secureDeleteItem(ATTEMPTS_KEY)]);
  } catch {
    // best effort
  }
  try {
    await AsyncStorage.removeItem(LAST_OPEN_KEY);
  } catch {
    // best effort
  }
}

/**
 * Add the shop to a remembered identity without touching the verifier.
 *
 * Login finishes before the business list has been fetched, and re-deriving PBKDF2 to attach a name
 * would cost another second of hashing for nothing. Only the fields the lock screen displays change.
 */
export async function patchIdentity(patch: { businessId?: string; businessName?: string }): Promise<void> {
  if (!patch.businessId && !patch.businessName) return;
  const identity = await readIdentity();
  if (!identity) return;
  await writeSecure(
    IDENTITY_KEY,
    JSON.stringify({ ...identity, ...patch, updatedAtMs: identity.updatedAtMs }),
  );
}

/**
 * Drop only the verifier, keeping the recognised identity.
 *
 * Used when an online login says the password is wrong: the trader may have changed it on the web, and
 * a device that keeps accepting the old password is holding a key to a door that no longer exists.
 */
export async function forgetVerifier(): Promise<void> {
  const identity = await readIdentity();
  if (!identity || !identity.verifier) return;
  await writeSecure(IDENTITY_KEY, JSON.stringify({ ...identity, verifier: null, updatedAtMs: Date.now() }));
}

export async function decideEntryPath(nowMs = Date.now()): Promise<EntryPath> {
  const identity = await readIdentity();
  const lastOpenedAtMs = await readLastOpenedAt();
  return entryPath({ identity, lastOpenedAtMs, nowMs });
}

export type OfflineUnlock =
  | { outcome: 'unlocked' }
  | { outcome: 'locked'; waitMs: number }
  | { outcome: 'wrong'; triesLeft: number; lockedForMs: number }
  /** No verifier on this device (or it is unusable): the server has to answer, so go online. */
  | { outcome: 'needs-online' };

/**
 * Check a password against the device copy.
 *
 * Deliberately does not contact the server — the caller only reaches this when there is no network, or
 * as a convenience ahead of an online check. A successful offline unlock is a *local* decision, which
 * is why the lockout counter exists.
 */
export async function offlineUnlock(password: string, nowMs = Date.now()): Promise<OfflineUnlock> {
  const identity = await readIdentity();
  if (!identity) return { outcome: 'needs-online' };

  const gate = attemptState({ ...(await readAttempts()), nowMs });
  if (gate.locked) return { outcome: 'locked', waitMs: gate.waitMs };
  if (!identity.verifier || !verifierUsable(identity.verifier)) return { outcome: 'needs-online' };

  if (matchesVerifier(password, identity.verifier)) {
    await writeAttempts({ failures: 0, lockedUntilMs: null });
    return { outcome: 'unlocked' };
  }

  // Always increment, including when a previous lockout has just expired. An earlier version of this
  // line reset the counter to 1 once `triesLeft` hit zero, which meant the doubling ladder restarted
  // every time: an attacker could wait out fifteen minutes and get four free guesses again, forever.
  const failures = (await readAttempts()).failures + 1;
  const wait = lockDurationMs(failures);
  await writeAttempts({ failures, lockedUntilMs: wait > 0 ? nowMs + wait : null });
  const left = Math.max(0, failures < 5 ? 5 - failures : 0);
  return { outcome: 'wrong', triesLeft: left, lockedForMs: wait };
}

export { attemptState, lockDurationMs };

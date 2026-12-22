/**
 * The device side of the lock screen: what actually gets written to storage, and what must never be.
 *
 * The headline assertion is the second test in this file — the typed password must not appear anywhere
 * in the stored bytes. Everything else (recognising the trader, counting failures, wiping after twenty
 * days) is worth less if that one leaks, and a leak here is silent: the app keeps working and the
 * handset simply holds a plaintext credential.
 *
 * `expo-secure-store` is faked with an in-memory map so a test can read back exactly what the device
 * would hold. The fakes are strict about the API surface they implement, so a call to a method that
 * does not exist fails loudly instead of resolving to undefined.
 */
// Exported as plain top-level functions, matching how `api-offline.test.ts` mocks the same modules:
// `sessionLock.ts` uses `import * as SecureStore` (so it reads named exports) and a default import for
// AsyncStorage (so Babel's interop hands it the module object). Declaring `__esModule` with only a
// `default` key breaks the first one silently — every read returns null and the lock screen forgets
// everybody. A throwing stub would be worse: the service catches, so the fake must *behave*.
jest.mock('expo-secure-store', () => {
  const store = new Map<string, string>();
  return {
    __store: store,
    getItemAsync: async (k: string) => (store.has(k) ? store.get(k) : null),
    setItemAsync: async (k: string, v: string) => { store.set(k, v); },
    deleteItemAsync: async (k: string) => { store.delete(k); },
  };
});
jest.mock('@react-native-async-storage/async-storage', () => {
  const store = new Map<string, string>();
  return {
    getItem: async (k: string) => (store.has(k) ? store.get(k) : null),
    setItem: async (k: string, v: string) => { store.set(k, v); },
    removeItem: async (k: string) => { store.delete(k); },
  };
});

import SecureStore from 'expo-secure-store';
import {
  deriveVerifier, matchesVerifier, rememberSession, readIdentity, offlineUnlock, clearLock,
  decideEntryPath, forgetVerifier, touchLastOpened, readLastOpenedAt, PBKDF2_ITERATIONS,
} from '../../services/sessionLock';
import { DAY_MS, MAX_ATTEMPTS_BEFORE_LOCK } from '../../utils/session-lock';

const secure = (SecureStore as unknown as { __store: Map<string, string> }).__store;
const PASSWORD = 'Tunde!Shop99';
const identity = {
  fullName: 'Tunde Adeyemi',
  phone: '08067221234',
  countryCode: '234',
  businessName: 'Adeyemi Foods',
};

beforeEach(async () => {
  secure.clear();
  await clearLock();
  secure.clear();
});

describe('the stored verifier', () => {
  it('derives a salted PBKDF2 hash that verifies the right password and rejects every other one', () => {
    const verifier = deriveVerifier(PASSWORD);
    expect(verifier.alg).toBe('pbkdf2-sha256');
    expect(verifier.iterations).toBe(PBKDF2_ITERATIONS);
    // The repo's hand-written jest typings have no `toMatch`, so the patterns are asserted directly.
    expect(/^[0-9a-f]{32}$/.test(verifier.salt)).toBe(true);
    expect(/^[0-9a-f]{64}$/.test(verifier.hash)).toBe(true);

    expect(matchesVerifier(PASSWORD, verifier)).toBe(true);
    expect(matchesVerifier('tunde!shop99', verifier)).toBe(false);
    expect(matchesVerifier(`${PASSWORD} `, verifier)).toBe(false);
    expect(matchesVerifier('', verifier)).toBe(false);
  });

  // Matches Node's own crypto implementation of the same primitive, so a wrong answer from the pure-JS
  // library cannot pass this suite unnoticed.
  it('produces the same digest as an independent PBKDF2 implementation', () => {
    const nodeCrypto = require('crypto');
    const verifier = deriveVerifier('password', '73616c74', 4096);
    const expected = nodeCrypto.pbkdf2Sync('password', Buffer.from('73616c74', 'hex'), 4096, 32, 'sha256').toString('hex');
    expect(verifier.hash).toBe(expected);
  });

  it('salted: two records of the same password do not share a hash', () => {
    const a = deriveVerifier(PASSWORD);
    const b = deriveVerifier(PASSWORD);
    expect(a.salt).not.toBe(b.salt);
    expect(a.hash).not.toBe(b.hash);
    // And each still verifies its own record, which is what makes the difference meaningful.
    expect(matchesVerifier(PASSWORD, a)).toBe(true);
    expect(matchesVerifier(PASSWORD, b)).toBe(true);
  });

  /** THE requirement. A regression here is invisible in the app and catastrophic on a seized handset. */
  it('never stores the password, in any casing or encoding', async () => {
    await rememberSession({ ...identity, password: PASSWORD });
    const dumped = Array.from(secure.values()).join('\n');
    expect(dumped.includes(PASSWORD)).toBe(false);
    expect(dumped.toLowerCase().includes(PASSWORD.toLowerCase())).toBe(false);
    expect(dumped.includes(Buffer.from(PASSWORD, 'utf8').toString('base64'))).toBe(false);
    // And there *is* a digest on the device, so the assertions above are not passing because nothing
    // was stored at all.
    expect(/[0-9a-f]{64}/.test(dumped)).toBe(true);
  });
});

describe('recognising the trader', () => {
  it('remembers the name, business and number after an online login', async () => {
    await rememberSession({ ...identity, password: PASSWORD });
    const stored = await readIdentity();
    expect(stored?.fullName).toBe('Tunde Adeyemi');
    expect(stored?.businessName).toBe('Adeyemi Foods');
    expect(stored?.phone).toBe('08067221234');
    expect(stored?.verifier).not.toBe(null);
  });

  it('unlocks offline with the right password', async () => {
    await rememberSession({ ...identity, password: PASSWORD });
    expect(await offlineUnlock(PASSWORD, 1)).toEqual({ outcome: 'unlocked' });
  });

  it('refuses to unlock offline when the device has no verifier — online login, no bypass', async () => {
    // A signed-in session on a device where writing the verifier failed must degrade to asking the
    // server, not to accepting anything.
    await rememberSession({ ...identity, password: PASSWORD });
    const stored = JSON.parse(secure.get('tradefair_lock_identity')!);
    stored.verifier = null;
    secure.set('tradefair_lock_identity', JSON.stringify(stored));
    expect(await offlineUnlock(PASSWORD, 1)).toEqual({ outcome: 'needs-online' });
    expect(await offlineUnlock('anything', 1)).toEqual({ outcome: 'needs-online' });
  });

  it('treats a corrupt verifier as absent rather than trying to use it', async () => {
    await rememberSession({ ...identity, password: PASSWORD });
    const stored = JSON.parse(secure.get('tradefair_lock_identity')!);
    stored.verifier.hash = 'deadbeef';
    secure.set('tradefair_lock_identity', JSON.stringify(stored));
    expect(await offlineUnlock(PASSWORD, 1)).toEqual({ outcome: 'needs-online' });
  });
});

describe('wrong passwords', () => {
  // A fixed "now" for the whole block: the lockout deadline is absolute, so tests that mix real
  // `Date.now()` with injected timestamps would drift into (or out of) the lockout and prove nothing.
  const T0 = 1_800_000_000_000;
  const MIN = 60_000;

  /** Burn the free guesses: four wrong tries, none of which may lock the pad. */
  const failFourTimes = async () => {
    for (let i = 1; i < MAX_ATTEMPTS_BEFORE_LOCK; i += 1) {
      const result = await offlineUnlock('not-the-password', T0 + i * MIN);
      expect(result.outcome).toBe('wrong');
      expect((result as { triesLeft: number }).triesLeft).toBe(MAX_ATTEMPTS_BEFORE_LOCK - i);
      expect((result as { lockedForMs: number }).lockedForMs).toBe(0);
    }
  };
  /** The fifth wrong try, which is the one that locks. */
  const fifthFailure = (at = T0 + MAX_ATTEMPTS_BEFORE_LOCK * MIN) =>
    offlineUnlock('not-the-password', at);

  it('lets four wrong tries through, then locks for fifteen minutes on the fifth', async () => {
    await rememberSession({ ...identity, password: PASSWORD });
    await failFourTimes();
    expect(await fifthFailure()).toEqual({ outcome: 'wrong', triesLeft: 0, lockedForMs: 15 * MIN });
  });

  it('rejects even the correct password while the pad is locked', async () => {
    await rememberSession({ ...identity, password: PASSWORD });
    await failFourTimes();
    await fifthFailure();
    const blocked = await offlineUnlock(PASSWORD, T0 + MAX_ATTEMPTS_BEFORE_LOCK * MIN + 14 * MIN);
    expect(blocked.outcome).toBe('locked');
    expect((blocked as { waitMs: number }).waitMs).toBeGreaterThan(0);
  });

  it('accepts the password again once the lockout has passed', async () => {
    await rememberSession({ ...identity, password: PASSWORD });
    await failFourTimes();
    await fifthFailure();
    const after = T0 + MAX_ATTEMPTS_BEFORE_LOCK * MIN + 16 * MIN;
    expect((await offlineUnlock(PASSWORD, after)).outcome).toBe('unlocked');
  });

  it('doubles the wait on the next failure after the pad reopens', async () => {
    await rememberSession({ ...identity, password: PASSWORD });
    await failFourTimes();
    await fifthFailure();
    const reopened = T0 + MAX_ATTEMPTS_BEFORE_LOCK * MIN + 16 * MIN;
    expect(await offlineUnlock('not-the-password', reopened)).toEqual({
      outcome: 'wrong', triesLeft: 0, lockedForMs: 30 * MIN,
    });
    // And the next one is an hour, i.e. the ladder really is climbing from five failures rather than
    // restarting, which is the bug this test exists to catch.
    expect(await offlineUnlock('not-the-password', reopened + 31 * MIN)).toEqual({
      outcome: 'wrong', triesLeft: 0, lockedForMs: 60 * MIN,
    });
  });

  it('clears the failure counter when a fresh online login succeeds', async () => {
    await rememberSession({ ...identity, password: PASSWORD });
    for (let i = 0; i < 3; i += 1) await offlineUnlock('x', T0 + i * MIN);
    await rememberSession({ ...identity, password: PASSWORD });
    const result = await offlineUnlock('wrong-once', T0 + 10 * MIN);
    expect(result.outcome).toBe('wrong');
    expect((result as { triesLeft: number }).triesLeft).toBe(MAX_ATTEMPTS_BEFORE_LOCK - 1);
    // A counter that was not cleared would have left two tries, then locked on the next.
    expect((await offlineUnlock('wrong-twice', T0 + 11 * MIN) as { triesLeft: number }).triesLeft).toBe(3);
  });
});

describe('twenty days of silence', () => {
  it('offers the quick unlock while the trader is recent', async () => {
    await rememberSession({ ...identity, password: PASSWORD });
    const now = Date.now();
    await touchLastOpened(now - 3 * DAY_MS);
    expect(await decideEntryPath(now)).toBe('quick-unlock');
  });

  it('expires once the window is past', async () => {
    await rememberSession({ ...identity, password: PASSWORD });
    const now = Date.now();
    await touchLastOpened(now - 21 * DAY_MS);
    expect(await decideEntryPath(now)).toBe('expired');
  });

  it('expires when the last-open time is missing or unreadable', async () => {
    await rememberSession({ ...identity, password: PASSWORD });
    expect(await decideEntryPath(Date.now())).toBe('expired');
    await touchLastOpened(Number.NaN);
    expect(await readLastOpenedAt()).toBe(null);
  });

  it('wipes the identity and the verifier on clear, so the next launch is a full login', async () => {
    await rememberSession({ ...identity, password: PASSWORD });
    await touchLastOpened(Date.now());
    expect(await readIdentity()).not.toBe(null);

    await clearLock();

    expect(await readIdentity()).toBe(null);
    expect(await readLastOpenedAt()).toBe(null);
    expect(secure.size).toBe(0);
    expect(await decideEntryPath(Date.now())).toBe('first-run');
  });
});

describe('a password changed elsewhere', () => {
  it('keeps the identity but drops the verifier after an online login is rejected', async () => {
    await rememberSession({ ...identity, password: PASSWORD });
    await forgetVerifier();
    const stored = await readIdentity();
    expect(stored?.fullName).toBe('Tunde Adeyemi');
    expect(stored?.verifier).toBe(null);
    // Without a verifier the offline path has nothing to check against.
    expect((await offlineUnlock(PASSWORD, 1)).outcome).toBe('needs-online');
  });

  it('is a no-op when there is nothing to forget', async () => {
    await forgetVerifier();
    expect(await readIdentity()).toBe(null);
  });
});

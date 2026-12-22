/**
 * The lock-screen rules — entry path, lockout timing, phone masking, verifier sanity.
 *
 * This suite is the user's security spec written as assertions:
 *   - a recognised trader who opened the app recently sees a password field, not a phone field;
 *   - twenty days of silence returns them to full login/signup;
 *   - wrong passwords get progressively more expensive;
 *   - nothing about the phone number is exposed in full on a lock screen.
 *
 * Every case that could go either way is tested in both directions, because the dangerous bug in this
 * file is a rule that is *too generous* and still looks like it works.
 */
import {
  RETURN_WINDOW_DAYS, MAX_ATTEMPTS_BEFORE_LOCK, DAY_MS,
  daysSince, entryPath, lockDurationMs, attemptState, waitMinutes,
  maskPhone, firstNameOf, initialsOf, verifierUsable, shouldDiscardSession,
  verifierAfterOnlineLogin,
} from '../../utils/session-lock';

const NOW = 1_800_000_000_000;
const IDENTITY = { fullName: 'Tunde Adeyemi', phone: '08067221234', countryCode: '234' };

describe('entry path', () => {
  it('asks for the full login when the device knows nobody', () => {
    expect(entryPath({ identity: null, lastOpenedAtMs: NOW - DAY_MS, nowMs: NOW })).toBe('first-run');
    expect(entryPath({ identity: { fullName: '   ' }, lastOpenedAtMs: NOW - DAY_MS, nowMs: NOW })).toBe('first-run');
  });

  it('recognises a trader who opened the app recently', () => {
    expect(entryPath({ identity: IDENTITY, lastOpenedAtMs: NOW - 3 * 60_000, nowMs: NOW })).toBe('quick-unlock');
    expect(entryPath({ identity: IDENTITY, lastOpenedAtMs: NOW - 19 * DAY_MS, nowMs: NOW })).toBe('quick-unlock');
  });

  it('lands exactly on the twentieth day and expires on the twenty-first', () => {
    expect(entryPath({ identity: IDENTITY, lastOpenedAtMs: NOW - 20 * DAY_MS, nowMs: NOW })).toBe('quick-unlock');
    expect(entryPath({ identity: IDENTITY, lastOpenedAtMs: NOW - (20 * DAY_MS + 60_000), nowMs: NOW })).toBe('expired');
  });

  it('expires after a month of silence', () => {
    expect(entryPath({ identity: IDENTITY, lastOpenedAtMs: NOW - 31 * DAY_MS, nowMs: NOW })).toBe('expired');
    expect(entryPath({ identity: IDENTITY, lastOpenedAtMs: NOW - 365 * DAY_MS, nowMs: NOW })).toBe('expired');
  });

  // An unreadable timestamp must not become "recent". The failure mode is a lock screen that quietly
  // treats unknown as fresh.
  it('expires rather than guesses when the timestamp is missing, corrupt or from the future', () => {
    expect(entryPath({ identity: IDENTITY, lastOpenedAtMs: null, nowMs: NOW })).toBe('expired');
    expect(entryPath({ identity: IDENTITY, lastOpenedAtMs: NaN, nowMs: NOW })).toBe('expired');
    expect(entryPath({ identity: IDENTITY, lastOpenedAtMs: NOW + 60 * DAY_MS, nowMs: NOW })).toBe('expired');
  });

  it('reports the window as twenty days, in the number the spec uses', () => {
    expect(RETURN_WINDOW_DAYS).toBe(20);
    expect(daysSince(NOW - 2 * DAY_MS, NOW)).toBeCloseTo(2, 6);
    expect(daysSince(null, NOW)).toBe(null);
  });

  it('only asks to discard a session on the expired path', () => {
    expect(shouldDiscardSession('expired')).toBe(true);
    expect(shouldDiscardSession('quick-unlock')).toBe(false);
    expect(shouldDiscardSession('first-run')).toBe(false);
  });
});

describe('lockout', () => {
  it('stays free until the fifth consecutive wrong password', () => {
    for (let i = 1; i < MAX_ATTEMPTS_BEFORE_LOCK; i += 1) {
      expect(lockDurationMs(i)).toBe(0);
    }
    expect(MAX_ATTEMPTS_BEFORE_LOCK).toBe(5);
  });

  it('locks for fifteen minutes, then doubles', () => {
    expect(lockDurationMs(5)).toBe(15 * 60_000);
    expect(lockDurationMs(6)).toBe(30 * 60_000);
    expect(lockDurationMs(7)).toBe(60 * 60_000);
    expect(lockDurationMs(8)).toBe(2 * 60 * 60_000);
  });

  it('keeps doubling through the afternoon and then holds at a day', () => {
    // 15m, 30m, 1h, 2h, 4h, 8h, 16h — the cap is reached on the twelfth failure, not earlier, because
    // doubling from fifteen minutes needs seven steps to get near a day.
    expect(lockDurationMs(9)).toBe(4 * 60 * 60_000);
    expect(lockDurationMs(10)).toBe(8 * 60 * 60_000);
    expect(lockDurationMs(11)).toBe(16 * 60 * 60_000);
    expect(lockDurationMs(12)).toBe(24 * 60 * 60_000);
    expect(lockDurationMs(30)).toBe(24 * 60 * 60_000);
    // 2**995 is Infinity in JS: a huge counter must still produce a wait, not NaN.
    expect(lockDurationMs(1000)).toBe(24 * 60 * 60_000);
  });

  it('tells the trader how many tries remain, and says none while locked', () => {
    expect(attemptState({ failures: 0, lockedUntilMs: null, nowMs: NOW })).toEqual({
      locked: false, waitMs: 0, triesLeft: 5,
    });
    expect(attemptState({ failures: 3, lockedUntilMs: null, nowMs: NOW }).triesLeft).toBe(2);
    expect(attemptState({ failures: 5, lockedUntilMs: NOW + 60_000, nowMs: NOW })).toEqual({
      locked: true, waitMs: 60_000, triesLeft: 0,
    });
  });

  it('reopens the pad the moment the lockout expires', () => {
    const expired = attemptState({ failures: 5, lockedUntilMs: NOW - 1, nowMs: NOW });
    expect(expired.locked).toBe(false);
    expect(expired.waitMs).toBe(0);
  });

  it('survives a corrupt counter instead of locking the owner out', () => {
    expect(attemptState({ failures: NaN, lockedUntilMs: null, nowMs: NOW }).triesLeft).toBe(5);
    expect(attemptState({ failures: -4, lockedUntilMs: null, nowMs: NOW }).triesLeft).toBe(5);
    expect(attemptState({ failures: 2, lockedUntilMs: NaN, nowMs: NOW }).locked).toBe(false);
  });

  it('rounds a wait up to a minute and never shows "0 minutes"', () => {
    expect(waitMinutes(0)).toBe(0);
    expect(waitMinutes(1000)).toBe(1);
    expect(waitMinutes(15 * 60_000)).toBe(15);
  });
});

describe('what the lock screen says', () => {
  it('masks all but the last four digits', () => {
    expect(maskPhone('08067221234')).toBe('+234 •••• 1234');
    expect(maskPhone('08012345678')).toBe('+234 •••• 5678');
    expect(maskPhone('+2348067221234')).toBe('+234 •••• 1234');
  });

  it('never prints a whole number, however odd the stored value is', () => {
    for (const raw of ['080 6722 1234', '08067221234 ', '+234 806 722 1234']) {
      expect(maskPhone(raw)).not.toContain('8067221234');
      expect(maskPhone(raw).includes('1234')).toBe(true);
    }
  });

  it('degrades quietly on a short or missing number instead of showing junk', () => {
    expect(maskPhone('')).toBe('');
    expect(maskPhone(null)).toBe('');
    expect(maskPhone(undefined)).toBe('');
    expect(maskPhone('12')).toBe('');
    expect(maskPhone('1234')).toBe('•••• 1234');
  });

  it('greets with the given name and an initial for the avatar', () => {
    expect(firstNameOf('Tunde Adeyemi')).toBe('Tunde');
    expect(firstNameOf('  Amina   Bello ')).toBe('Amina');
    expect(firstNameOf('')).toBe('there');
    expect(initialsOf('tunde adeyemi')).toBe('T');
    expect(initialsOf('')).toBe('?');
  });
});

describe('the stored verifier', () => {
  const good = {
    alg: 'pbkdf2-sha256' as const,
    salt: '8f3a1c0d5e6b7a9c0b1d2e3f4a5b6c7d',
    hash: 'a'.repeat(64),
    iterations: 100_000,
  };

  it('accepts a well-formed record', () => {
    expect(verifierUsable(good)).toBe(true);
  });

  it('rejects a missing, malformed or cheap record, which forces an online login', () => {
    expect(verifierUsable(null)).toBe(false);
    expect(verifierUsable(undefined)).toBe(false);
    expect(verifierUsable({})).toBe(false);
    expect(verifierUsable({ ...good, alg: 'md5' })).toBe(false);
    expect(verifierUsable({ ...good, salt: 'not-hex' })).toBe(false);
    expect(verifierUsable({ ...good, hash: 'short' })).toBe(false);
    expect(verifierUsable({ ...good, iterations: 10 })).toBe(false);
    expect(verifierUsable({ ...good, iterations: NaN })).toBe(false);
  });

  it('replaces the verifier after an accepted online login and drops it after a rejected one', () => {
    // The rejected case is the important one: the password changed on another device, so the copy here
    // is a key to a door that no longer exists.
    expect(verifierAfterOnlineLogin(true)).toBe('replace');
    expect(verifierAfterOnlineLogin(false)).toBe('clear');
  });
});

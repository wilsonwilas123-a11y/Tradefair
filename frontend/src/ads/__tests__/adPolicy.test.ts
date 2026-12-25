import { adPrivacyMode, resolveServerIsUnder18 } from '../adConfig';

/**
 * Store-ban guardrails, not preferences: Google Play Families policy and
 * AdMob forbid personalised ads for under-18s and for unknown-age users.
 * The resolver must fail closed in every ambiguous case.
 */
describe('adPrivacyMode', () => {
  it('gives a registered teen non-personalised treatment', () => {
    expect(adPrivacyMode(true)).toBe('teen_safe');
  });

  it('gives a server-confirmed adult standard treatment', () => {
    expect(adPrivacyMode(false)).toBe('standard');
  });

  it('treats unknown age as teen-safe', () => {
    expect(adPrivacyMode(undefined)).toBe('teen_safe');
    expect(adPrivacyMode(null)).toBe('teen_safe');
  });
});

describe('resolveServerIsUnder18', () => {
  it('fails closed for guests and missing fields', () => {
    expect(resolveServerIsUnder18(null)).toBe(true);
    expect(resolveServerIsUnder18(undefined)).toBe(true);
    expect(resolveServerIsUnder18({})).toBe(true);
  });

  it('passes through the server-derived flag only', () => {
    expect(resolveServerIsUnder18({ is_under_18: true })).toBe(true);
    expect(resolveServerIsUnder18({ is_under_18: false })).toBe(false);
  });

  it('composes: teen and guest are teen-safe, confirmed adult is standard', () => {
    expect(adPrivacyMode(resolveServerIsUnder18({ is_under_18: true }))).toBe('teen_safe');
    expect(adPrivacyMode(resolveServerIsUnder18(null))).toBe('teen_safe');
    expect(adPrivacyMode(resolveServerIsUnder18({ is_under_18: false }))).toBe('standard');
  });
});

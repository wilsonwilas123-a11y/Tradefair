import {
  captureMotionClaim,
  computeMotionClaim,
  isMotionSensitive,
  motionBucket,
  type MotionSample,
} from '../motion';

// A phone lying still: gravity on Y, micro-jitter on every axis. This is the
// resting-on-a-counter case — it must claim cleanly as bucket 0, never as absent.
const still: MotionSample[] = [
  { x: 0.09, y: 9.78, z: 0.19 },
  { x: 0.11, y: 9.81, z: 0.22 },
  { x: 0.1, y: 9.8, z: 0.2 },
  { x: 0.1, y: 9.79, z: 0.21 },
];

const shaken: MotionSample[] = [
  { x: -8, y: 1, z: 0 },
  { x: 8, y: -1, z: 0 },
  { x: -7, y: 2, z: 0 },
  { x: 9, y: -2, z: 0 },
];

describe('computeMotionClaim', () => {
  it('claims a still phone as bucket 0', () => {
    expect(motionBucket(still)).toBe(0);
    const claim = computeMotionClaim(still);
    expect(claim).toMatch(/^v1\.[0-9a-f]{16}\.4\.0$/);
  });

  it('buckets vigorous motion as 3', () => {
    expect(motionBucket(shaken)).toBe(3);
    expect(computeMotionClaim(shaken)).toMatch(/\.4\.3$/);
  });

  it('is deterministic for identical samples and sensitive to changes', () => {
    const a = computeMotionClaim(still);
    const b = computeMotionClaim(still.map((s) => ({ ...s })));
    expect(a).toBe(b);
    const tweaked = still.map((s, i) => (i === 0 ? { ...s, x: s.x + 1 } : s));
    expect(computeMotionClaim(tweaked)).not.toBe(a);
  });

  it('refuses to claim fewer than three samples', () => {
    expect(computeMotionClaim([])).toBe(null);
    expect(computeMotionClaim(still.slice(0, 2))).toBe(null);
  });
});

describe('isMotionSensitive', () => {
  it('matches checkout, orders and payout changes — writes only', () => {
    expect(isMotionSensitive('POST', '/businesses/b1/sales')).toBe(true);
    expect(isMotionSensitive('post', '/api/v1/marketplace/orders')).toBe(true);
    expect(isMotionSensitive('PUT', '/businesses/b1/payout-account')).toBe(true);
    expect(isMotionSensitive('PATCH', '/businesses/b1/payout-account')).toBe(true);

    expect(isMotionSensitive('GET', '/businesses/b1/sales')).toBe(false);
    expect(isMotionSensitive('GET', '/businesses/b1/payout-account')).toBe(false);
    expect(isMotionSensitive('POST', '/businesses/b1/expenses')).toBe(false);
    expect(isMotionSensitive('POST', '/businesses/b1/stock/receive')).toBe(false);
    expect(isMotionSensitive('POST', '/businesses/b1/sales/s1/payments')).toBe(false);
  });
});

describe('captureMotionClaim', () => {
  it('claims whatever the sampler gathered', async () => {
    const claim = await captureMotionClaim({ sampler: async () => still });
    expect(claim).toMatch(/^v1\.[0-9a-f]{16}\.4\.0$/);
  });

  it('returns null when the sampler fails or gathers too little', async () => {
    await expect(
      captureMotionClaim({
        sampler: async () => {
          throw new Error('no sensor');
        },
      }),
    ).resolves.toBe(null);
    await expect(captureMotionClaim({ sampler: async () => [] })).resolves.toBe(null);
  });

  it('times out instead of hanging on a silent sensor', async () => {
    const claim = await captureMotionClaim({
      sampler: () => new Promise<MotionSample[]>(() => undefined),
      timeoutMs: 40,
    });
    expect(claim).toBe(null);
  });
});

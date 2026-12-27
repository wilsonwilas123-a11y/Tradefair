import {
  captureMotionClaim,
  computeMotionClaim,
  isMotionSensitive,
  motionBucket,
  spectralBucket,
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

// --- Motion v2: spectral bucket + gyroscope claim ---------------------------

function sineSamples(freqHz: number, count = 36, rateHz = 60, amp = 1.5): MotionSample[] {
  return Array.from({ length: count }, (_, i) => ({
    x: 0,
    y: 9.8 + amp * Math.sin((2 * Math.PI * freqHz * i) / rateHz),
    z: 0,
  }));
}

function gaitSamples(count = 36, rateHz = 60): MotionSample[] {
  // ~2Hz steps with wobbling phase/amplitude: periodic, but human-jittered.
  return Array.from({ length: count }, (_, i) => {
    const t = i / rateHz;
    const phase = 2 * Math.PI * 2 * t + 0.9 * Math.sin(2 * Math.PI * 0.9 * t);
    const amp = 1.2 + 0.35 * Math.sin(2 * Math.PI * 1.7 * t);
    return { x: 0.2 * Math.sin(phase * 0.5), y: 9.8 + amp * Math.sin(phase), z: 0 };
  });
}

function noiseSamples(count = 36): MotionSample[] {
  let seed = 42;
  const next = () => {
    seed = (seed * 1103515245 + 12345) % 2147483648;
    return seed / 2147483648 - 0.5;
  };
  return Array.from({ length: count }, () => ({
    x: next() * 3,
    y: 9.8 + next() * 3,
    z: next() * 3,
  }));
}

describe('spectralBucket', () => {
  it('flags a pure synthetic sine as strongly periodic (2)', () => {
    expect(spectralBucket(sineSamples(10))).toBe(2);
    expect(spectralBucket(sineSamples(2))).toBe(2);
  });

  it('rates jittered gait-like motion as periodic-human (1)', () => {
    expect(spectralBucket(gaitSamples())).toBe(1);
  });

  it('rates still and chaotic motion as irregular (0)', () => {
    expect(spectralBucket(still)).toBe(0);
    expect(spectralBucket(noiseSamples())).toBe(0);
    expect(spectralBucket(sineSamples(10).slice(0, 5))).toBe(0);
  });
});

describe('computeMotionClaim v2', () => {
  it('emits v2 with accel, gyro and spectral buckets when gyro is present', () => {
    const gyro = sineSamples(10).map((s) => ({ x: s.y - 9.8, y: 0, z: 0 }));
    const claim = computeMotionClaim(sineSamples(10), gyro);
    expect(typeof claim).toBe('string');
    expect(/^v2\.[0-9a-f]{16}\.36\.[0-3]\.[0-3]\.2$/.test(claim as string)).toBe(true);
  });

  it('falls back to v1 when no gyroscope samples arrive', () => {
    const claim = computeMotionClaim(sineSamples(10), []);
    expect(/^v1\.[0-9a-f]{16}\.36\.[0-3]$/.test(claim as string)).toBe(true);
    const noGyroArg = computeMotionClaim(sineSamples(10));
    expect(noGyroArg).toBe(claim);
  });

  it('captureMotionClaim runs both samplers and emits v2', async () => {
    const claim = await captureMotionClaim({
      sampler: async () => sineSamples(10),
      gyroSampler: async () => sineSamples(10),
    });
    expect(/^v2\./.test(claim as string)).toBe(true);
  });
});

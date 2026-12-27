/**
 * Motion claim: a short ambient-sensor burst folded into the request signature.
 *
 * Before signing a *sensitive* write (checkout, marketplace order, payout
 * change) the interceptor captures ~600ms of accelerometer + gyroscope
 * samples, reduces them to a claim — `v2.<digest16>.<n>.<accel>.<gyro>.
 * <spectral>` (v1 when no gyroscope answers) — and includes
 * that claim as the final canonical line (see utils/signing.ts). The claim
 * therefore cannot be stripped or altered in transit without failing
 * verification, while a request signed without one verifies exactly as it
 * did before this existed.
 *
 * Honest scope, mirroring the server (app/core/request_signing.py): the
 * server cannot verify where motion bytes came from — a client that can
 * sign can fabricate them. The claim is tamper-evidence for a *claim*, plus
 * an accumulation signal: clients that never capture accrue a weak risk
 * weight per sensitive op until they step up. A phone at rest still
 * captures a (still) sample and passes clean; capture failure is never a
 * refusal — signing proceeds without a claim. Only derived features leave
 * the device; raw traces never do.
 *
 * Capture is best-effort and time-boxed: no sensor, no native module (Jest,
 * Expo Go without the library), or a denied iOS motion permission all mean
 * "no claim", silently. This module never prompts for a permission.
 */
import { sha256 } from '@noble/hashes/sha2.js';
import { bytesToHex, utf8ToBytes } from '@noble/hashes/utils.js';

export interface MotionSample {
  x: number;
  y: number;
  z: number;
}

/** Injectable capture, for tests. Resolves with whatever was collected. */
export type MotionSampler = (durationMs: number) => Promise<MotionSample[]>;

/**
 * Motion intensity bucket from per-axis spread (max − min, m/s²):
 * 0 still, 1 low, 2 moderate, 3 vigorous. Descriptive telemetry — the
 * server does not gate on it; presence of a well-formed claim is the signal.
 */
export interface BucketThresholds {
  still: number;
  low: number;
  moderate: number;
}

/** Accelerometer spread thresholds (m/s²). */
export const ACCEL_THRESHOLDS: BucketThresholds = { still: 0.05, low: 0.4, moderate: 2.0 };
/** Gyroscope spread thresholds (rad/s). */
export const GYRO_THRESHOLDS: BucketThresholds = { still: 0.02, low: 0.15, moderate: 0.6 };

export function motionBucket(
  samples: MotionSample[],
  thresholds: BucketThresholds = ACCEL_THRESHOLDS,
): 0 | 1 | 2 | 3 {
  if (!samples.length) return 0;
  let spread = 0;
  for (const axis of ['x', 'y', 'z'] as const) {
    let lo = Infinity;
    let hi = -Infinity;
    for (const s of samples) {
      const v = s[axis];
      if (v < lo) lo = v;
      if (v > hi) hi = v;
    }
    spread = Math.max(spread, hi - lo);
  }
  if (spread < thresholds.still) return 0;
  if (spread < thresholds.low) return 1;
  if (spread < thresholds.moderate) return 2;
  return 3;
}

/**
 * On-device spectral bucket from the accelerometer magnitude series
 * (raw samples never leave the device — only this 0/1/2 crosses):
 *
 * * 0 — still/flat, or irregular (human-held, resting, chaotic shake)
 * * 1 — periodic but human-plausible regularity (gait, handling)
 * * 2 — near-machine-perfect periodicity (synthetic waveforms, emulator
 *       sensor injection, mounted/engine vibration)
 *
 * Regularity is measured from zero-crossing intervals of the
 * mean-removed magnitude (coefficient of variation): a pure sine crosses
 * like clockwork (CV ≈ 0), human motion jitters. Bucket 2 records only a
 * weak server-side risk signal — genuine car mounts land there too.
 */
export function spectralBucket(samples: MotionSample[]): 0 | 1 | 2 {
  if (!samples || samples.length < 8) return 0;
  const mags = samples.map((s) => Math.hypot(s.x, s.y, s.z));
  const mean = mags.reduce((a, b) => a + b, 0) / mags.length;
  const variance = mags.reduce((a, b) => a + (b - mean) * (b - mean), 0) / mags.length;
  if (Math.sqrt(variance) < 0.05) return 0;
  const crossings: number[] = [];
  let prevSign = 0;
  for (let i = 0; i < mags.length; i += 1) {
    const d = mags[i] - mean;
    const sign = d > 0 ? 1 : d < 0 ? -1 : 0;
    if (sign !== 0) {
      if (prevSign !== 0 && sign !== prevSign) crossings.push(i);
      prevSign = sign;
    }
  }
  // A 600ms burst holds ~1.2 gait cycles (~2-3 crossings at 2Hz), so two
  // intervals is the minimum evidence; bucket 2 additionally demands
  // near-perfect regularity, which chance intervals rarely produce.
  if (crossings.length < 3) return 0;
  const intervals: number[] = [];
  for (let i = 1; i < crossings.length; i += 1) intervals.push(crossings[i] - crossings[i - 1]);
  const meanInterval = intervals.reduce((a, b) => a + b, 0) / intervals.length;
  if (meanInterval <= 0) return 0;
  const intervalVariance =
    intervals.reduce((a, b) => a + (b - meanInterval) * (b - meanInterval), 0) / intervals.length;
  const regularity = 1 - Math.min(Math.sqrt(intervalVariance) / meanInterval, 1);
  if (regularity >= 0.92) return 2;
  if (regularity >= 0.6) return 1;
  return 0;
}

function quantize(v: number): string {
  return String(Math.round(v * 100) / 100);
}

/**
 * Reduce samples to the wire claim, or null when there is too little to
 * claim anything with (< 3 samples). Quantized before hashing so harmless
 * float noise between capture and hashing cannot change the digest — the
 * digest is computed here, at signing time, over exactly what we sampled.
 */
export function computeMotionClaim(
  samples: MotionSample[],
  gyroSamples?: MotionSample[],
): string | null {
  if (!samples || samples.length < 3) return null;
  const encode = (list: MotionSample[]) =>
    list.map((s) => `${quantize(s.x)},${quantize(s.y)},${quantize(s.z)}`).join(';');
  const accelPart = encode(samples);
  if (gyroSamples && gyroSamples.length >= 3) {
    const joined = `${accelPart}|${encode(gyroSamples)}`;
    const digest = bytesToHex(sha256(utf8ToBytes(joined))).slice(0, 16);
    return (
      `v2.${digest}.${samples.length}.${motionBucket(samples)}.` +
      `${motionBucket(gyroSamples, GYRO_THRESHOLDS)}.${spectralBucket(samples)}`
    );
  }
  const digest = bytesToHex(sha256(utf8ToBytes(accelPart))).slice(0, 16);
  return `v1.${digest}.${samples.length}.${motionBucket(samples)}`;
}

/**
 * The writes worth a motion claim, mirroring the server's sensitive-write
 * patterns (request_signing._SENSITIVE_WRITE_PATTERNS). Reads never capture:
 * no latency, no battery, no signal accrual on browsing.
 */
const SENSITIVE_PATTERNS: { methods: string[]; re: RegExp }[] = [
  { methods: ['POST'], re: /\/sales$/ },
  { methods: ['POST'], re: /\/marketplace\/orders$/ },
  { methods: ['PUT', 'PATCH'], re: /\/payout-account$/ },
];

export function isMotionSensitive(method: string, url: string): boolean {
  const m = (method || '').toUpperCase();
  const path = (url || '').split('?')[0];
  return SENSITIVE_PATTERNS.some((p) => p.methods.includes(m) && p.re.test(path));
}

interface SensorLike {
  setUpdateInterval?: (ms: number) => void;
  addListener: (cb: (e: MotionSample) => void) => { remove: () => void };
}

async function captureFromSensor(sensor: SensorLike | undefined, durationMs: number): Promise<MotionSample[]> {
  if (!sensor || typeof sensor.addListener !== 'function') return [];
  // 16ms (~60Hz): the spectral bucket needs the resolution; the burst is
  // 600ms, so battery cost is negligible either way.
  sensor.setUpdateInterval?.(16);
  return await new Promise<MotionSample[]>((resolve) => {
    const samples: MotionSample[] = [];
    let subscription: { remove: () => void } | null = null;
    try {
      subscription = sensor.addListener((e) => {
        samples.push({ x: e.x, y: e.y, z: e.z });
      });
    } catch {
      resolve([]);
      return;
    }
    setTimeout(() => {
      try {
        subscription?.remove();
      } catch {
        // Already unsubscribed; nothing to clean up.
      }
      resolve(samples);
    }, durationMs);
  });
}

function loadSensor(name: 'Accelerometer' | 'Gyroscope'): SensorLike | undefined {
  try {
    // Dynamic require: the native module exists only in a built app; in Jest
    // or an unbuilt shell it is absent, and capture must degrade to no claim
    // rather than break the request path.
    const mod = require('expo-sensors') as Record<string, SensorLike | undefined>;
    return mod?.[name];
  } catch {
    return undefined;
  }
}

async function defaultSampler(durationMs: number): Promise<MotionSample[]> {
  return captureFromSensor(loadSensor('Accelerometer'), durationMs);
}

async function defaultGyroSampler(durationMs: number): Promise<MotionSample[]> {
  return captureFromSensor(loadSensor('Gyroscope'), durationMs);
}

/**
 * Capture a burst and reduce it to a claim. Never throws and never waits
 * past `timeoutMs`: signing must not hang on a sensor that never answers.
 */
export async function captureMotionClaim(
  opts: {
    sampler?: MotionSampler;
    gyroSampler?: MotionSampler;
    durationMs?: number;
    timeoutMs?: number;
  } = {},
): Promise<string | null> {
  const sampler = opts.sampler ?? defaultSampler;
  const gyroSampler = opts.gyroSampler ?? defaultGyroSampler;
  const durationMs = opts.durationMs ?? 600;
  const timeoutMs = opts.timeoutMs ?? 900;
  const bounded = (p: Promise<MotionSample[]>): Promise<MotionSample[]> =>
    Promise.race([
      p,
      new Promise<MotionSample[]>((resolve) => setTimeout(() => resolve([]), timeoutMs)),
    ]);
  try {
    const [samples, gyroSamples] = await Promise.all([
      bounded(sampler(durationMs)),
      bounded(gyroSampler(durationMs)),
    ]);
    return computeMotionClaim(samples, gyroSamples);
  } catch {
    return null;
  }
}

/**
 * Motion claim: a short ambient-sensor burst folded into the request signature.
 *
 * Before signing a *sensitive* write (checkout, marketplace order, payout
 * change) the interceptor captures ~600ms of accelerometer samples, reduces
 * them to a claim — `v1.<digest16>.<sample_count>.<bucket>` — and includes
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
export function motionBucket(samples: MotionSample[]): 0 | 1 | 2 | 3 {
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
  if (spread < 0.05) return 0;
  if (spread < 0.4) return 1;
  if (spread < 2.0) return 2;
  return 3;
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
export function computeMotionClaim(samples: MotionSample[]): string | null {
  if (!samples || samples.length < 3) return null;
  const joined = samples
    .map((s) => `${quantize(s.x)},${quantize(s.y)},${quantize(s.z)}`)
    .join(';');
  const digest = bytesToHex(sha256(utf8ToBytes(joined))).slice(0, 16);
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

async function defaultSampler(durationMs: number): Promise<MotionSample[]> {
  try {
    // Dynamic require: the native module exists only in a built app; in Jest
    // or an unbuilt shell it is absent, and capture must degrade to no claim
    // rather than break the request path.
    const mod = require('expo-sensors') as {
      Accelerometer?: {
        setUpdateInterval?: (ms: number) => void;
        addListener: (cb: (e: MotionSample) => void) => { remove: () => void };
      };
    };
    const accelerometer = mod?.Accelerometer;
    if (!accelerometer || typeof accelerometer.addListener !== 'function') return [];
    accelerometer.setUpdateInterval?.(60);
    return await new Promise<MotionSample[]>((resolve) => {
      const samples: MotionSample[] = [];
      let subscription: { remove: () => void } | null = null;
      try {
        subscription = accelerometer.addListener((e) => {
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
  } catch {
    return [];
  }
}

/**
 * Capture a burst and reduce it to a claim. Never throws and never waits
 * past `timeoutMs`: signing must not hang on a sensor that never answers.
 */
export async function captureMotionClaim(
  opts: { sampler?: MotionSampler; durationMs?: number; timeoutMs?: number } = {},
): Promise<string | null> {
  const sampler = opts.sampler ?? defaultSampler;
  const durationMs = opts.durationMs ?? 600;
  const timeoutMs = opts.timeoutMs ?? 900;
  try {
    const samples = await Promise.race([
      sampler(durationMs),
      new Promise<MotionSample[]>((resolve) => setTimeout(() => resolve([]), timeoutMs)),
    ]);
    return computeMotionClaim(samples);
  } catch {
    return null;
  }
}

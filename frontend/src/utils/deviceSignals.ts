/**
 * Runtime device-compromise signals for sensitive actions.
 *
 * Honesty rules (docs/ATTESTATION_AND_SIGNING.md): these JavaScript heuristics
 * raise the cost of the cheapest attacks (emulators, hooked APIs, obvious
 * tampering) and feed the server's refusal reasons; they are not proof of
 * root/jailbreak, and they never block a user on their own. Only the native
 * platform proofs (Play Integrity / App Attest), verified server-side, mint
 * grants.
 *
 * Platform checks are best-effort: behind Expo Go (which lacks the native
 * modules) or when a check throws, signals are reported as unknown rather
 * than guessed. Every check is defensive — a missing global can never crash
 * a screen.
 */

import { Platform } from 'react-native';
import Constants from 'expo-constants';

export interface DeviceSignals {
  /** True only when an emulator environment is positively detected. */
  isEmulator: boolean;
  /** Signals we could not determine (feature absent / native module missing). */
  unknown: boolean;
  /** Platform name as the JS runtime reports it. */
  platform: string;
  /** Individual strong detections (each counts once toward the claim). */
  emulatorDetected: boolean;
  hookedDetected: boolean;
  debuggerDetected: boolean;
  /** How many strong signals fired: 0 on a stock device. */
  strongSignalCount: number;
}

/** Pure count, exported for tests: one per strong detection. */
export function countStrongSignals(signals: {
  emulatorDetected: boolean;
  hookedDetected: boolean;
  debuggerDetected: boolean;
}): number {
  return (
    (signals.emulatorDetected ? 1 : 0) +
    (signals.hookedDetected ? 1 : 0) +
    (signals.debuggerDetected ? 1 : 0)
  );
}

/**
 * The wire device claim: `v1.<strong-count>` (capped at 9), folded into
 * the request signature on sensitive writes after the motion claim.
 * The server refuses a sensitive write at >= 2 strong signals with the
 * same generic surface as every other refusal — the detection is never
 * announced to the device (no fake UI, no crash, D3). A single signal
 * only accrues weak risk weight. Never throws: any internal failure
 * claims v1.0 rather than malformed bytes.
 */
export function computeDeviceClaim(signals?: DeviceSignals): string {
  try {
    const s = signals ?? collectDeviceSignals();
    return `v1.${Math.min(s.strongSignalCount, 9)}`;
  } catch {
    return 'v1.0';
  }
}

const EMULATOR_MODEL_HINTS = [
  'emulator',
  'sdk_gphone',
  'sdk_phone',
  'google_sdk',
  'android sdk',
  'generic',
  'vbox',
  'qemu',
  'ranchu',
  'goldfish',
];

function modelText(): string {
  const c = Constants as unknown as {
    deviceName?: string;
    platform?: { android?: { deviceName?: string } };
  };
  const parts = [
    c.deviceName ?? '',
    c.platform?.android?.deviceName ?? '',
    (globalThis as Record<string, unknown>).__DEV__ === true ? '' : '',
  ];
  return parts.join(' ').toLowerCase();
}

function detectEmulatorModel(): boolean | null {
  const text = modelText();
  if (!text.trim()) return null;
  return EMULATOR_MODEL_HINTS.some((hint) => text.includes(hint));
}

function detectHookedApis(): boolean | null {
  const g = globalThis as Record<string, unknown>;
  // Frida/Xposed too often leave obvious traces on the global object.
  const suspicious = [
    'frida',
    '__frida',
    'Frida',
    '_frida',
    'XposedBridge',
    '__xposed',
    'substrate',
    'cydia',
    'hookFunction',
  ];
  for (const name of suspicious) {
    if (name in g && g[name] !== undefined) return true;
  }
  // A tampered Function.toString is the classic inline-hook fingerprint:
  // native functions stringify as `function name() { [native code] }`.
  try {
    const sample = (g as { setTimeout?: unknown }).setTimeout;
    if (typeof sample === 'function') {
      const text = Function.prototype.toString.call(sample);
      if (!text.includes('[native code]')) return true;
    }
  } catch {
    return null;
  }
  return false;
}

function detectDebugger(): boolean {
  const g = globalThis as Record<string, unknown>;
  return g.__debuggerAttached === true;
}

export function collectDeviceSignals(): DeviceSignals {
  const platform = Platform?.OS ?? 'unknown';
  let emulator: boolean | null = null;
  let unknown = false;
  try {
    emulator = detectEmulatorModel();
  } catch {
    emulator = null;
  }
  if (emulator === null) {
    // Expo.Device exposes isDevice on native builds; absent in Expo Go.
    const device = (Constants as unknown as { device?: { isDevice?: boolean } }).device;
    if (typeof device?.isDevice === 'boolean') {
      emulator = !device.isDevice;
    } else {
      unknown = true;
    }
  }
  let hooked: boolean | null = false;
  try {
    hooked = detectHookedApis();
  } catch {
    hooked = null;
  }
  if (hooked === null) unknown = true;
  const debugged = (() => {
    try {
      return detectDebugger();
    } catch {
      return false;
    }
  })();
  const emulatorDetected = emulator === true;
  const hookedDetected = hooked === true;
  const strong = { emulatorDetected, hookedDetected, debuggerDetected: debugged };
  return {
    isEmulator: emulatorDetected || hookedDetected || debugged,
    unknown,
    platform,
    ...strong,
    strongSignalCount: countStrongSignals(strong),
  };
}

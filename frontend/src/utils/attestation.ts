/**
 * Device attestation orchestrator (Play Integrity / App Attest).
 *
 * Flow for a sensitive action while the server has enforcement on:
 *   payment.checkout → Android: integrity token bound to the action hash →
 *   POST /auth/attestation/play-integrity → grant (10 min) for that action.
 *   iOS: server nonce → generate/assert credential → POST .../attest|assert →
 *   grant. The grant lives server-side; the client just proceeds.
 *
 * Every failure path resolves `false` (no grant) rather than throwing: the
 * server decides, per endpoint, whether a missing grant matters. Until
 * ATTESTATION_REQUIRED is flipped on (store keys live), unsupported devices
 * must never see an error — see docs/ATTESTATION_AND_SIGNING.md.
 */

import { Platform } from 'react-native';
import { sha256 } from '@noble/hashes/sha2.js';
import { bytesToHex, utf8ToBytes } from '@noble/hashes/utils.js';
import { apiService } from '../services/api';
import { collectDeviceSignals } from './deviceSignals';

// Action names mirror backend app/core/attestation.py constants.
export const ATTESTATION_ACTIONS = {
  paymentCheckout: 'payment.checkout',
  payoutAccount: 'payout.account',
} as const;

interface NativeAttestationModule {
  integrityToken?: (requestHash: string) => Promise<string>;
  generateAttestation?: (nonceBase64: string) => Promise<{ attestationObject: string; keyId: string }>;
  assertAttestation?: (keyId: string, clientDataHashBase64: string) => Promise<string>;
}

function loadNativeAttestation(): NativeAttestationModule | null {
  try {
    // A native module (added via a dev-client build) registers itself under
    // this name; absent everywhere else, including Expo Go.
    const candidate = (globalThis as Record<string, unknown>).TradefairAttestation;
    if (candidate && typeof candidate === 'object') {
      return candidate as NativeAttestationModule;
    }
    return null;
  } catch {
    return null;
  }
}

/** Must match backend app/core/attestation.py attestation_request_hash():
 *  base64url(SHA-256("tf-attest-grant:v1:" + action)) without padding.
 *  The client asks Play for a token carrying exactly this requestHash, which
 *  binds the proof to this one action. */
export function attestationRequestHash(action: string): string {
  const digest = sha256(utf8ToBytes(`tf-attest-grant:v1:${action}`));
  return base64UrlEncode(digest);
}

/** clientData = "tf-attest-grant:v1:<action>:<nonce-bytes>", SHA-256 hashed,
 *  base64 for the native assertion call (App Attest signs authenticatorData ||
 *  clientDataHash; the server recomputes the same hash). */
export function grantClientDataHashBase64(action: string, nonceBase64: string): string {
  const nonceBytes = base64DecodeBytes(nonceBase64);
  const prefix = utf8ToBytes(`tf-attest-grant:v1:${action}:`);
  const data = new Uint8Array(prefix.length + nonceBytes.length);
  data.set(prefix, 0);
  data.set(nonceBytes, prefix.length);
  return base64EncodeBytes(sha256(data));
}

export function base64DecodeBytes(value: string): Uint8Array {
  const normalized = value.replace(/-/g, '+').replace(/_/g, '/');
  const padded = normalized + '='.repeat((4 - (normalized.length % 4)) % 4);
  const buf = (globalThis as { Buffer?: typeof Buffer }).Buffer;
  if (buf) return new Uint8Array(buf.from(padded, 'base64'));
  return Uint8Array.from(atob(padded), (c) => c.charCodeAt(0));
}

export function base64EncodeBytes(bytes: Uint8Array): string {
  const buf = (globalThis as { Buffer?: typeof Buffer }).Buffer;
  if (buf) return buf.from(bytes).toString('base64');
  let binary = '';
  for (const b of bytes) binary += String.fromCharCode(b);
  return btoa(binary);
}

function base64UrlEncode(bytes: Uint8Array): string {
  return base64EncodeBytes(bytes).replace(/\+/g, '-').replace(/\//g, '_').replace(/[=]+$/, '');
}

/** Stable per-install device id for Android (Play proofs carry no hardware
 *  key, so the id is just an accounting label the server stores alongside
 *  the verdict). */
export async function stableDeviceId(): Promise<string> {
  const SecureStore = (await import('expo-secure-store')).default;
  const existing = await SecureStore.getItemAsync('tradefair_device_id');
  if (existing) return existing;
  const randomPart = `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 10)}`;
  const deviceId = `tf-${randomPart}`;
  await SecureStore.setItemAsync('tradefair_device_id', deviceId).catch(() => undefined);
  return deviceId;
}

export async function attestForAction(action: string): Promise<boolean> {
  const signals = collectDeviceSignals();
  if (signals.isEmulator) return false; // server would refuse anyway; save the round-trips
  const status = await apiService.getAttestationStatus().catch(() => null);
  if (!status) return false;
  // Nothing to do when enforcement is off and no provider is configured;
  // when a provider IS configured we still mint the grant so the flip is
  // seamless (and the behaviour is exercised in the wild first).
  if (!status.required && !status.play_integrity_configured && !status.app_attest_configured) {
    return false;
  }
  const native = loadNativeAttestation();
  if (!native) return false;

  try {
    if (Platform?.OS === 'android' && typeof native.integrityToken === 'function') {
      const token = await native.integrityToken(attestationRequestHash(action));
      if (!token) return false;
      return apiService.submitPlayIntegrityProof(action, token, await stableDeviceId(), signals.isEmulator);
    }
    if (Platform?.OS === 'ios') {
      const nonce = await apiService.requestAppAttestChallenge(action);
      if (!nonce) return false;
      if (typeof native.generateAttestation === 'function') {
        const { attestationObject, keyId } = await native.generateAttestation(nonce);
        const result = await apiService.submitAppAttestAttestation({
          action,
          attestationObject,
          nonce,
          emulator: signals.isEmulator,
        });
        if (result.ok) {
          const SecureStore = (await import('expo-secure-store')).default;
          await SecureStore.setItemAsync('tradefair_app_attest_key_id', keyId).catch(() => undefined);
          return true;
        }
        return false;
      }
      if (typeof native.assertAttestation === 'function') {
        const SecureStore = (await import('expo-secure-store')).default;
        const keyId = await SecureStore.getItemAsync('tradefair_app_attest_key_id');
        if (!keyId) return false;
        const assertion = await native.assertAttestation(keyId, grantClientDataHashBase64(action, nonce));
        return apiService.submitAppAttestAssertion({ action, keyId, assertionObject: assertion, nonce, emulator: signals.isEmulator });
      }
    }
  } catch {
    return false;
  }
  return false;
}

// bytesToHex is re-exported for tests that pin the hash plumbing.
export { bytesToHex };

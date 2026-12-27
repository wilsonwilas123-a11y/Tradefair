// attestation.ts reaches the API service (and therefore the native store
// modules); fake them in memory like the other service tests do.
jest.mock('expo-secure-store', () => {
  const store = new Map<string, string>();
  return {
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
jest.mock('expo-constants', () => ({
  __esModule: true,
  default: { deviceName: 'Test Phone' },
}));

import {
  ATTESTATION_ACTIONS,
  attestationRequestHash,
  grantClientDataHashBase64,
} from '../attestation';
import { collectDeviceSignals } from '../deviceSignals';

// The request hash must byte-match the server's
// app.core.attestation.attestation_request_hash (base64url of
// SHA-256("tf-attest-grant:v1:" + action)); this vector was produced by the
// backend implementation, so a drift on either side fails here.
describe('attestation request hash', () => {
  it('matches the backend vector for payment.checkout', () => {
    expect(attestationRequestHash(ATTESTATION_ACTIONS.paymentCheckout))
      .toBe('kf93ynV2IR75RZ8EhGArFKtuRpAUNAEvzNneOWlJxyY');
  });

  it('is action-scoped (a checkout proof cannot satisfy payout)', () => {
    expect(attestationRequestHash('payment.checkout'))
      .not.toBe(attestationRequestHash('payout.account'));
  });

  it('client data hash binds action and nonce', () => {
    const nonce = Buffer.from('nonce-bytes-0123456789abcdef').toString('base64');
    const hash = grantClientDataHashBase64('payment.checkout', nonce);
    expect(hash.length).toBe(44); // base64 of a 32-byte SHA-256
    expect(grantClientDataHashBase64('payout.account', nonce)).not.toBe(hash);
  });
});

describe('collectDeviceSignals', () => {
  it('never throws and reports a shape the server can consume', () => {
    const signals = collectDeviceSignals();
    expect(typeof signals.isEmulator).toBe('boolean');
    expect(typeof signals.unknown).toBe('boolean');
    expect(typeof signals.platform).toBe('string');
  });
});

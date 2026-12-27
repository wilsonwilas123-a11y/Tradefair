import { readFileSync } from 'fs';
import { join } from 'path';
import {
  bodyHashHex,
  canonicalQueryFromPairs,
  computeSignature,
  computeSignatureV2,
  createNonce,
  estimateServerOffsetMs,
  queryPairsFromParams,
  queryPairsFromRaw,
  signRequest,
  verifySignature,
  verifySignatureV2,
} from '../signing';
import { hmac } from '@noble/hashes/hmac.js';
import { sha256 } from '@noble/hashes/sha2.js';
import { bytesToHex, hexToBytes, utf8ToBytes } from '@noble/hashes/utils.js';

// Vector computed independently (Python hmac/hashlib) from the documented
// canonical form, so a drift on either platform fails here:
//   key    = hex("tradefair-test-signing-key")
//   body   = {"granted":true}
//   canonical = POST\n/api/v1/auth/me/tracking-consent\n1700000000\ntest-nonce-1\nSHA256(body)
const KEY_HEX = '7472616465666169722d746573742d7369676e696e672d6b6579';
const PARTS = {
  method: 'POST',
  path: '/api/v1/auth/me/tracking-consent',
  timestamp: 1700000000,
  nonce: 'test-nonce-1',
  body: '{"granted":true}',
};

describe('request signing', () => {
  it('matches the pinned cross-language vector', () => {
    expect(bodyHashHex(PARTS.body)).toBe('ee0a25b0b963035ccb27ef17dc175c3ad66edb6bd03d3d7bf85ed6ee5d9b5223');
    expect(computeSignature(KEY_HEX, PARTS)).toBe('00085df78e6f7aa67ea3037b19fca02321e9a67d7342a5314638cef553f5c3b6');
  });

  it('verifies its own signatures and rejects tampering', () => {
    const signature = computeSignature(KEY_HEX, PARTS);
    expect(verifySignature(KEY_HEX, PARTS, signature)).toBe(true);
    expect(verifySignature(KEY_HEX, { ...PARTS, body: '{"granted":false}' }, signature)).toBe(false);
    expect(verifySignature(KEY_HEX, { ...PARTS, path: '/api/v1/auth/me' }, signature)).toBe(false);
    expect(verifySignature(KEY_HEX, PARTS, '00'.repeat(32))).toBe(false);
  });

  it('signRequest returns fresh, verifiable headers', () => {
    const a = signRequest(KEY_HEX, 'get', '/api/v1/auth/me', '');
    const b = signRequest(KEY_HEX, 'GET', '/api/v1/auth/me', '');
    expect(a.nonce).not.toBe(b.nonce);
    expect(a.signature).not.toBe(b.signature);
    expect(verifySignature(KEY_HEX, { method: 'GET', path: '/api/v1/auth/me', timestamp: a.timestamp, nonce: a.nonce, body: '' }, a.signature)).toBe(true);
  });

  it('nonces never repeat within a session', () => {
    const seen = new Set(Array.from({ length: 500 }, () => createNonce()));
    expect(seen.size).toBe(500);
  });

  it('folds a motion claim in as the final canonical line, and only then', () => {
    const motion = 'v1.0123456789abcdef.12.1';
    const withMotion = computeSignature(KEY_HEX, { ...PARTS, motion });
    expect(withMotion).not.toBe(computeSignature(KEY_HEX, PARTS));
    expect(verifySignature(KEY_HEX, { ...PARTS, motion }, withMotion)).toBe(true);
    // Stripped or altered claim: verification fails (the binding's whole point).
    expect(verifySignature(KEY_HEX, PARTS, withMotion)).toBe(false);
    expect(verifySignature(KEY_HEX, { ...PARTS, motion: 'v1.fedcba9876543210.12.1' }, withMotion)).toBe(false);
    // Independent pin of the extended canonical form.
    const canonical = [
      PARTS.method, PARTS.path, String(PARTS.timestamp), PARTS.nonce, bodyHashHex(PARTS.body), motion,
    ].join('\n');
    expect(withMotion).toBe(bytesToHex(hmac(sha256, hexToBytes(KEY_HEX), utf8ToBytes(canonical))));
  });

  it('folds a device claim after motion, and only then', () => {
    const motion = 'v2.0123456789abcdef.37.1.0.0';
    const device = 'v1.2';
    const withBoth = computeSignature(KEY_HEX, { ...PARTS, motion, device });
    expect(verifySignature(KEY_HEX, { ...PARTS, motion, device }, withBoth)).toBe(true);
    // Claim order matters: device before motion is a different canonical.
    expect(verifySignature(KEY_HEX, { ...PARTS, motion: device, device: motion }, withBoth)).toBe(false);
    // Absent device claim = byte-identical legacy signature.
    const legacy = computeSignature(KEY_HEX, { ...PARTS, motion });
    expect(legacy).not.toBe(withBoth);
    expect(
      verifySignature(KEY_HEX, { ...PARTS, motion, device: '' }, legacy),
    ).toBe(true);
  });

  it('signRequest carries a motion claim into the signature', () => {
    const motion = 'v1.0123456789abcdef.12.1';
    const signed = signRequest(KEY_HEX, 'POST', '/api/v1/businesses/b1/sales', '{}', { motion });
    expect(signed.motion).toBe(motion);
    expect(verifySignature(KEY_HEX, {
      method: 'POST', path: '/api/v1/businesses/b1/sales', timestamp: signed.timestamp, nonce: signed.nonce, body: '{}', motion,
    }, signed.signature)).toBe(true);
    const plain = signRequest(KEY_HEX, 'POST', '/api/v1/businesses/b1/sales', '{}');
    expect(plain.motion).toBe(undefined);
  });
});

// The checker is server-side: nothing in the signing or HTTP layer may write
// to the device log (signatures, headers or echoed bodies must never land
// in a logcat/console a debug build or a bug report could carry away).
describe('checker stays off the device', () => {
  it('signing and API layers contain no console logging', () => {
    const signing = readFileSync(join(__dirname, '..', 'signing.ts'), 'utf8');
    const api = readFileSync(join(__dirname, '..', '..', 'services', 'api.ts'), 'utf8');
    expect(signing).not.toContain('console.');
    expect(api).not.toContain('console.');
  });
});

// Canonical v2 (query inside the signature) must byte-match the server's
// app.core.request_signing.canonical_query: decode -> sort by (name, value)
// -> strict re-encode. Vectors below are the server's own unit-test vectors.
describe('canonical v2 query', () => {
  it('sorts by (name, value) and re-encodes strictly', () => {
    expect(canonicalQueryFromPairs(queryPairsFromRaw('b=2&a=hello+world&a=1')))
      .toBe('a=1&a=hello%20world&b=2');
    expect(canonicalQueryFromPairs(queryPairsFromRaw('x=%2F&x='))).toBe('x=&x=%2F');
    expect(canonicalQueryFromPairs([])).toBe('');
  });

  it('params become pairs, arrays repeat the key, nullish values drop', () => {
    expect(queryPairsFromParams({ b: 2, a: undefined, tag: ['x', 'y'], c: null }))
      .toEqual([['b', '2'], ['tag', 'x'], ['tag', 'y']]);
    expect(canonicalQueryFromPairs(queryPairsFromParams({ q: "it's (fine)*!" })))
      .toBe('q=it%27s%20%28fine%29%2A%21');
  });

  it('v2 signatures verify and differ when the query changes', () => {
    const parts = { method: 'GET', path: '/api/v1/auth/me', query: 'a=1&b=2', timestamp: 1700000000, nonce: 'n-1', body: '' };
    const sig = computeSignatureV2(KEY_HEX, parts);
    expect(verifySignatureV2(KEY_HEX, parts, sig)).toBe(true);
    expect(verifySignatureV2(KEY_HEX, { ...parts, query: 'a=1&b=3' }, sig)).toBe(false);
    expect(sig).not.toBe(computeSignature(KEY_HEX, { method: 'GET', path: '/api/v1/auth/me', timestamp: 1700000000, nonce: 'n-1', body: '' }));
  });

  it('signRequest v2 applies the learned clock offset', () => {
    const signed = signRequest(KEY_HEX, 'GET', '/x', '', {
      query: 'a=1', canonicalVersion: 2, offsetMs: 120_000, nowMs: 1_700_000_000_000,
    });
    expect(signed.canonicalVersion).toBe(2);
    expect(signed.timestamp).toBe(String(1700000000 + 120));
    expect(verifySignatureV2(KEY_HEX, {
      method: 'GET', path: '/x', query: 'a=1',
      timestamp: signed.timestamp, nonce: signed.nonce, body: '',
    }, signed.signature)).toBe(true);
  });
});

describe('server clock offset estimation', () => {
  it('reads unix-seconds X-TF-Server-Time headers', () => {
    expect(estimateServerOffsetMs('1700000120', 1_700_000_000_000)).toBe(120_000);
  });

  it('falls back to HTTP Date strings', () => {
    const date = new Date(1_700_000_120_000).toUTCString();
    expect(estimateServerOffsetMs(date, 1_700_000_000_000)).toBe(120_000);
  });

  it('returns null for unusable values', () => {
    expect(estimateServerOffsetMs(null)).toBeNull();
    expect(estimateServerOffsetMs('')).toBeNull();
    expect(estimateServerOffsetMs('not-a-date')).toBeNull();
  });
});

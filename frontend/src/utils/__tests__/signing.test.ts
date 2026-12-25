import { readFileSync } from 'fs';
import { join } from 'path';
import { bodyHashHex, computeSignature, createNonce, signRequest, verifySignature } from '../signing';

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

/**
 * Request signing: the lock on every app -> server message.
 *
 * The server derives a per-user signing key from its master secret and hands
 * it to this device once, inside the login/register/refresh response
 * (`signing_key`). It is stored only in SecureStore. Every signed request
 * then carries:
 *
 *   X-TF-Timestamp  unix seconds
 *   X-TF-Nonce      unique per request (replay protection)
 *   X-TF-Signature  hex HMAC-SHA256 over the canonical string
 *
 *   METHOD \n PATH \n TIMESTAMP \n NONCE \n SHA256(body)
 *
 * PATH is the URL path only (no query). Multipart uploads sign the literal
 * marker `multipart` in place of the body hash, mirroring the server.
 * The canonical form is pinned by a cross-language test vector in
 * __tests__/signing.test.ts — change it only together with
 * backend/app/core/request_signing.py.
 */
import { hmac } from '@noble/hashes/hmac.js';
import { sha256 } from '@noble/hashes/sha2.js';
import { bytesToHex, hexToBytes, utf8ToBytes } from '@noble/hashes/utils.js';

export const MULTIPART_BODY_MARKER = 'multipart';

export interface SignedHeaders {
  timestamp: string;
  nonce: string;
  signature: string;
}

export function bodyHashHex(body: string): string {
  return bytesToHex(sha256(utf8ToBytes(body)));
}

/** Unique-enough nonce: wall clock + a per-session counter + random hex.
 *  The server only needs it to never repeat for this user inside the
 *  five-minute validity window, which the counter alone guarantees. */
let nonceCounter = 0;
export function createNonce(): string {
  nonceCounter += 1;
  const web = (globalThis as { crypto?: { getRandomValues?: (b: Uint8Array) => unknown } }).crypto;
  let randomPart: string;
  if (web && typeof web.getRandomValues === 'function') {
    const bytes = new Uint8Array(8);
    web.getRandomValues(bytes);
    randomPart = bytesToHex(bytes);
  } else {
    randomPart = Math.floor(Math.random() * 0xffffffff).toString(16).padStart(8, '0');
  }
  return `${Date.now().toString(36)}-${nonceCounter.toString(36)}-${randomPart}`;
}

export function computeSignature(
  signingKeyHex: string,
  parts: { method: string; path: string; timestamp: number | string; nonce: string; body: string },
): string {
  const canonical = [
    parts.method.toUpperCase(),
    parts.path,
    String(parts.timestamp),
    parts.nonce,
    bodyHashHex(parts.body),
  ].join('\n');
  return bytesToHex(hmac(sha256, hexToBytes(signingKeyHex), utf8ToBytes(canonical)));
}

export function signRequest(
  signingKeyHex: string,
  method: string,
  path: string,
  body: string,
): SignedHeaders {
  const timestamp = Math.floor(Date.now() / 1000);
  const nonce = createNonce();
  return {
    timestamp: String(timestamp),
    nonce,
    signature: computeSignature(signingKeyHex, { method, path, timestamp, nonce, body }),
  };
}

/** Constant-time-ish comparison for tests/callers that verify a signature. */
export function verifySignature(
  signingKeyHex: string,
  parts: { method: string; path: string; timestamp: number | string; nonce: string; body: string },
  signature: string,
): boolean {
  const expected = computeSignature(signingKeyHex, parts);
  const provided = signature.trim().toLowerCase();
  if (expected.length !== provided.length) return false;
  let diff = 0;
  for (let i = 0; i < expected.length; i += 1) {
    /* eslint-disable-next-line no-bitwise -- constant-time compare accumulation */
    diff |= expected.charCodeAt(i) ^ provided.charCodeAt(i);
  }
  return diff === 0;
}

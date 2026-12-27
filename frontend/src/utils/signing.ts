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
 *
 * Motion claim: when a request carries one (utils/motion.ts), the claim
 * string is appended as a final canonical line in both versions and sent
 * as X-TF-Motion. Absent, the canonical form is byte-identical to before.
 */
import { hmac } from '@noble/hashes/hmac.js';
import { sha256 } from '@noble/hashes/sha2.js';
import { bytesToHex, hexToBytes, utf8ToBytes } from '@noble/hashes/utils.js';

export const MULTIPART_BODY_MARKER = 'multipart';

export interface SignedHeaders {
  timestamp: string;
  nonce: string;
  signature: string;
  /** Canonical form used (1 = path-only legacy, 2 = query included). */
  canonicalVersion?: 1 | 2;
  /** The motion claim folded into the signature, when one was captured. */
  motion?: string;
  /** The device claim folded in after motion, when asserted. */
  device?: string;
}

export interface SignRequestOptions {
  /** Canonical v2 only: the already-canonicalised query string. */
  query?: string;
  canonicalVersion?: 1 | 2;
  /** Milliseconds added to the device clock before signing (server-time sync). */
  offsetMs?: number;
  /** Motion claim (utils/motion.ts) to fold in after the body hash. */
  motion?: string;
  /** Device claim (utils/deviceSignals.ts), folded in after motion. */
  device?: string;
  /** Injectable clock, for tests. */
  nowMs?: number;
}

function strictEncode(value: string): string {
  // encodeURIComponent leaves ! ' ( ) * unescaped; the server's quote(safe='')
  // escapes them. Match the server exactly or signatures diverge on such input.
  return encodeURIComponent(value).replace(
    /[!'()*]/g,
    (c) => `%${c.charCodeAt(0).toString(16).toUpperCase()}`,
  );
}

/** Canonical v2 query: decode → sort by (name, value) → strict re-encode.
 *  Duplicates and blank values survive; order and '+'/'%20' spellings collapse. */
export function canonicalQueryFromPairs(pairs: Iterable<readonly [string, string]>): string {
  const sorted = [...pairs].sort((a, b) =>
    a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : a[1] < b[1] ? -1 : a[1] > b[1] ? 1 : 0,
  );
  return sorted.map(([k, v]) => `${strictEncode(k)}=${strictEncode(v)}`).join('&');
}

export function queryPairsFromRaw(raw: string): [string, string][] {
  if (!raw) return [];
  const pairs: [string, string][] = [];
  new URLSearchParams(raw).forEach((value, key) => {
    pairs.push([key, value]);
  });
  return pairs;
}

export function queryPairsFromParams(params: Record<string, unknown> | null | undefined): [string, string][] {
  if (!params) return [];
  const pairs: [string, string][] = [];
  for (const [key, value] of Object.entries(params)) {
    if (value === null || value === undefined) continue;
    if (Array.isArray(value)) {
      for (const item of value) pairs.push([key, String(item)]);
    } else {
      pairs.push([key, String(value)]);
    }
  }
  return pairs;
}

/** Estimate this device's clock offset from a server-time header value
 *  (unix seconds from X-TF-Server-Time, or an HTTP Date). Null when unusable. */
export function estimateServerOffsetMs(serverTime: string | null | undefined, nowMs: number = Date.now()): number | null {
  if (!serverTime) return null;
  const trimmed = String(serverTime).trim();
  const asUnixMs = /^\d+$/.test(trimmed) ? Number(trimmed) * 1000 : NaN;
  const serverMs = Number.isFinite(asUnixMs) ? asUnixMs : Date.parse(trimmed);
  return Number.isFinite(serverMs) ? serverMs - nowMs : null;
}

export function computeSignatureV2(
  signingKeyHex: string,
  parts: { method: string; path: string; query: string; timestamp: number | string; nonce: string; body: string; motion?: string; device?: string },
): string {
  const lines = [
    parts.method.toUpperCase(),
    parts.path,
    parts.query ?? '',
    String(parts.timestamp),
    parts.nonce,
    bodyHashHex(parts.body),
  ];
  if (parts.motion) lines.push(parts.motion);
  if (parts.device) lines.push(parts.device);
  const canonical = lines.join('\n');
  return bytesToHex(hmac(sha256, hexToBytes(signingKeyHex), utf8ToBytes(canonical)));
}

export function verifySignatureV2(
  signingKeyHex: string,
  parts: { method: string; path: string; query: string; timestamp: number | string; nonce: string; body: string; motion?: string; device?: string },
  signature: string,
): boolean {
  return computeSignatureV2(signingKeyHex, parts) === signature.trim().toLowerCase();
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
  parts: { method: string; path: string; timestamp: number | string; nonce: string; body: string; motion?: string; device?: string },
): string {
  const lines = [
    parts.method.toUpperCase(),
    parts.path,
    String(parts.timestamp),
    parts.nonce,
    bodyHashHex(parts.body),
  ];
  if (parts.motion) lines.push(parts.motion);
  if (parts.device) lines.push(parts.device);
  const canonical = lines.join('\n');
  return bytesToHex(hmac(sha256, hexToBytes(signingKeyHex), utf8ToBytes(canonical)));
}

export function signRequest(
  signingKeyHex: string,
  method: string,
  path: string,
  body: string,
  options: SignRequestOptions = {},
): SignedHeaders {
  const nowMs = options.nowMs ?? Date.now();
  const timestamp = Math.floor((nowMs + (options.offsetMs ?? 0)) / 1000);
  const nonce = createNonce();
  const canonicalVersion = options.canonicalVersion ?? 1;
  const signature =
    canonicalVersion === 2
      ? computeSignatureV2(signingKeyHex, {
          method,
          path,
          query: options.query ?? '',
          timestamp,
          nonce,
          body,
          motion: options.motion,
          device: options.device,
        })
      : computeSignature(signingKeyHex, { method, path, timestamp, nonce, body, motion: options.motion, device: options.device });
  return {
    timestamp: String(timestamp),
    nonce,
    signature,
    canonicalVersion,
    ...(options.motion ? { motion: options.motion } : {}),
    ...(options.device ? { device: options.device } : {}),
  };
}

/** Constant-time-ish comparison for tests/callers that verify a signature. */
export function verifySignature(
  signingKeyHex: string,
  parts: { method: string; path: string; timestamp: number | string; nonce: string; body: string; motion?: string; device?: string },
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

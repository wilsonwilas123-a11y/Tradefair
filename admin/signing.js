// Request signing for the admin web: canonical v2, byte-compatible with
// frontend/src/utils/signing.ts and backend/app/core/request_signing.py.
//
//   METHOD \n PATH \n CANONICAL_QUERY \n TIMESTAMP \n NONCE \n SHA256(body)
//
// signature = hex HMAC-SHA256(signing key, canonical). The key arrives once in the login
// response (`signing_key`). The page has no bundler, so this uses crypto.subtle (async).
// Requests that carry Authorization must be signed; the server refuses unsigned ones.

const signingEncoder = new TextEncoder();

function signingHexToBytes(hex) {
  const bytes = new Uint8Array(hex.length / 2);
  for (let i = 0; i < bytes.length; i += 1) bytes[i] = parseInt(hex.substr(i * 2, 2), 16);
  return bytes;
}

function signingBytesToHex(buffer) {
  return Array.from(new Uint8Array(buffer), (b) => b.toString(16).padStart(2, '0')).join('');
}

async function signingHmacHex(keyHex, message) {
  const key = await crypto.subtle.importKey(
    'raw', signingHexToBytes(keyHex), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign'],
  );
  return signingBytesToHex(await crypto.subtle.sign('HMAC', key, signingEncoder.encode(message)));
}

async function signingSha256Hex(text) {
  return signingBytesToHex(await crypto.subtle.digest('SHA-256', signingEncoder.encode(text)));
}

function signingStrictEncode(value) {
  return encodeURIComponent(value).replace(
    /[!'()*]/g, (c) => `%${c.charCodeAt(0).toString(16).toUpperCase()}`,
  );
}

function signingCanonicalQuery(rawQuery) {
  const pairs = [];
  new URLSearchParams(rawQuery || '').forEach((value, key) => pairs.push([key, value]));
  pairs.sort((a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : a[1] < b[1] ? -1 : a[1] > b[1] ? 1 : 0));
  return pairs.map(([k, v]) => `${signingStrictEncode(k)}=${signingStrictEncode(v)}`).join('&');
}

function signingNonce() {
  const random = new Uint8Array(8);
  crypto.getRandomValues(random);
  return `${Date.now().toString(36)}-${signingBytesToHex(random)}`;
}

// Returns the X-TF-* headers for one request, or {} when there is no key yet (bootstrap calls).
async function signedHeaders(keyHex, method, url, body, offsetMs) {
  if (!keyHex) return {};
  const timestamp = Math.floor((Date.now() + (offsetMs || 0)) / 1000);
  const nonce = signingNonce();
  const canonical = [
    method.toUpperCase(),
    url.pathname,
    signingCanonicalQuery(url.search.replace(/^\?/, '')),
    String(timestamp),
    nonce,
    await signingSha256Hex(body || ''),
  ].join('\n');
  return {
    'X-TF-Timestamp': String(timestamp),
    'X-TF-Nonce': nonce,
    'X-TF-Signature': await signingHmacHex(keyHex, canonical),
    'X-TF-Canonical': 'v2',
  };
}

"""Proof-of-work before a maze is issued (hashcash style).

The server issues a random seed and a difficulty in bits. The client finds a nonce
where sha256(seed + nonce) starts with that many zero bits. The seed is single-use
and expires; a second use of the same seed is a replay. Difficulty rises with the
caller's recent request count (per fingerprint and per IP), so bulk sampling
costs more work per challenge.
"""

from __future__ import annotations

import hashlib
import secrets

from app.core.config import get_settings
from app.core.kv import KV


def leading_zero_bits(digest: bytes) -> int:
    bits = 0
    for byte in digest:
        if byte == 0:
            bits += 8
            continue
        bits += 8 - byte.bit_length()
        break
    return bits


def meets_difficulty(seed: str, nonce: str, bits: int) -> bool:
    return leading_zero_bits(hashlib.sha256((seed + nonce).encode()).digest()) >= bits


def difficulty_for(fingerprint_requests: int, bonus_bits: int = 0) -> int:
    """PoW bits for one caller.

    ``fingerprint_requests`` is the request count for THIS device fingerprint in the
    last minute. The climb is keyed on it alone: a shared IP never raises the bits
    for its other users. ``bonus_bits`` carries the per-fingerprint suspicion bonus
    and the IP-level escalation (both bounded by the callers). The ceiling applies to
    the total, so no combination can exceed CHALLENGE_POW_CAP_BITS.
    """
    s = get_settings()
    extra = max(0, fingerprint_requests) // max(1, s.CHALLENGE_POW_STEP)
    return min(s.CHALLENGE_POW_CAP_BITS, s.CHALLENGE_POW_BASE_BITS + extra + max(0, bonus_bits))


async def issue(kv: KV, bits: int, ttl: int) -> str:
    seed = secrets.token_hex(16)
    await kv.put(f"pow:issued:{seed}", str(bits), ttl)
    return seed


async def redeem(kv: KV, seed: str, nonce: str, ttl: int) -> str:
    """'ok' | 'invalid' (wrong nonce or unknown/expired seed) | 'replay' (already used)."""
    if not seed or not nonce or len(nonce) > 64:
        return "invalid"
    raw_bits = await kv.get(f"pow:issued:{seed}")
    if raw_bits is None:
        return "invalid"
    if not meets_difficulty(seed, nonce, int(raw_bits)):
        return "invalid"  # a wrong nonce does not spend the seed
    if not await kv.mark(f"pow:used:{seed}", ttl):
        return "replay"
    return "ok"

/**
 * Proof-of-work solver (utils/proofOfWork.ts). The reference check here
 * is written independently of the implementation (bit-string counting)
 * so a bug in leadingZeroBits can't rubber-stamp itself.
 */
import { sha256 } from '@noble/hashes/sha2.js';
import { utf8ToBytes } from '@noble/hashes/utils.js';

import {
  buildPowHeader,
  leadingZeroBits,
  solvePowChallenge,
  type PowChallenge,
} from '../proofOfWork';

function referenceLeadingZeroBits(digest: Uint8Array): number {
  const bits = Array.from(digest)
    .map((b) => b.toString(2).padStart(8, '0'))
    .join('');
  const firstOne = bits.indexOf('1');
  return firstOne === -1 ? bits.length : firstOne;
}

function referenceFirstCounter(nonce: string, difficulty: number): number {
  for (let counter = 0; ; counter += 1) {
    const digest = sha256(utf8ToBytes(`${nonce}:${counter}`));
    if (referenceLeadingZeroBits(digest) >= difficulty) return counter;
  }
}

const challenge = (overrides: Partial<PowChallenge> = {}): PowChallenge => ({
  nonce: 'a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4',
  difficulty: 8,
  expires_at: Math.floor(Date.now() / 1000) + 120,
  mac: 'deadbeef',
  ...overrides,
});

describe('leadingZeroBits', () => {
  it('counts leading zero bits including whole zero bytes', () => {
    expect(leadingZeroBits(new Uint8Array([0xff, 0x00]))).toBe(0);
    expect(leadingZeroBits(new Uint8Array([0x0f, 0xff]))).toBe(4);
    expect(leadingZeroBits(new Uint8Array([0x00, 0x10]))).toBe(11);
    expect(leadingZeroBits(new Uint8Array([0x00, 0x00, 0x80]))).toBe(16);
    expect(leadingZeroBits(new Uint8Array([0x01]))).toBe(7);
  });
});

describe('solvePowChallenge', () => {
  it('finds the first counter meeting the difficulty', async () => {
    const c = challenge({ difficulty: 10 });
    const counter = await solvePowChallenge(c);
    expect(counter).toBe(String(referenceFirstCounter(c.nonce, c.difficulty)));
  });

  it('solution verifies against an independent bit count', async () => {
    const c = challenge({ difficulty: 12 });
    const counter = await solvePowChallenge(c);
    const digest = sha256(utf8ToBytes(`${c.nonce}:${counter}`));
    expect(referenceLeadingZeroBits(digest)).toBeGreaterThanOrEqual(12);
  });

  it('refuses an expired challenge without grinding', async () => {
    const c = challenge({ expires_at: Math.floor(Date.now() / 1000) - 5 });
    expect(await solvePowChallenge(c)).toBeNull();
  });

  it('refuses absurd difficulties', async () => {
    expect(await solvePowChallenge(challenge({ difficulty: 0 }))).toBeNull();
    expect(await solvePowChallenge(challenge({ difficulty: 41 }))).toBeNull();
  });

  it('gives up at the budget with a tagged timeout the caller can act on', async () => {
    const c = challenge({ difficulty: 30 });
    let caught: { code?: string; budgetMs?: number } | undefined;
    try {
      await solvePowChallenge(c, 0);
    } catch (error) {
      caught = error as { code?: string; budgetMs?: number };
    }
    expect(caught?.code).toBe('pow_timeout');
    expect(caught?.budgetMs).toBe(0);
  });
});

describe('buildPowHeader', () => {
  it('joins nonce:counter:difficulty:expires_at:mac', () => {
    const c = challenge();
    expect(buildPowHeader(c, '42')).toBe(
      `${c.nonce}:42:${c.difficulty}:${c.expires_at}:${c.mac}`,
    );
  });
});

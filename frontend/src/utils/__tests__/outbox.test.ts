/**
 * The rules that decide whether a trader's sale survives a bad network.
 *
 * These are not cosmetic. `409` from the money routes can mean "already recorded" (delete the queue
 * entry, it succeeded), "receipt collision, try again" (keep it), or "not enough stock" (a person
 * must act). Confuse the first with the second and the app books the sale twice; confuse the third
 * with the second and the books silently drift from the shelf.
 */
import {
  BACKOFF_MS,
  MAX_PENDING_OPS,
  type OutboxOp,
  cacheIsUsable,
  canAcceptNewOp,
  clampOccurredAt,
  classifyAttempt,
  countUnsynced,
  dueOps,
  existingRecordId,
  isTooOldToTrust,
  nextDelayMs,
  stalenessLabel,
} from '../outbox';
import { looksLikeOurReference, newReference } from '../reference';

const NOW = Date.parse('2026-12-22T10:00:00.000Z');

function op(overrides: Partial<OutboxOp> = {}): OutboxOp {
  return {
    id: 'sale-1',
    kind: 'sale',
    businessId: 'biz-1',
    clientReference: 'app-sale-x',
    body: { lines: [] },
    label: 'Rice 50kg x4',
    createdAt: NOW,
    occurredAt: new Date(NOW).toISOString(),
    attempts: 0,
    nextAttemptAt: 0,
    state: 'pending',
    ...overrides,
  };
}

describe('classifyAttempt', () => {
  it('calls a delivered write synced', () => {
    expect(classifyAttempt({ success: true })).toBe('synced');
  });

  it('treats a request that never got an answer as retryable, not as a failure', () => {
    // No `status` is how api.ts reports a transport failure — the queue keeps it.
    expect(classifyAttempt({ success: false, error: 'Network error. Please check your connection.' })).toBe('retry-later');
  });

  it('reads a 409 that names the existing row as already synced', () => {
    expect(classifyAttempt({ success: false, status: 409, detail: { message: 'This expense was already recorded.', expense_id: 'e1' } }))
      .toBe('already-synced');
    expect(classifyAttempt({ success: false, status: 409, detail: { sale_id: 's1' } })).toBe('already-synced');
    expect(classifyAttempt({ success: false, status: 409, detail: { bill_id: 'b1' } })).toBe('already-synced');
    expect(classifyAttempt({ success: false, status: 409, detail: { order_id: 'o1' } })).toBe('already-synced');
    // Stage 6b kinds name their rows the same way.
    expect(classifyAttempt({ success: false, status: 409, detail: { product_id: 'p1' } })).toBe('already-synced');
    expect(classifyAttempt({ success: false, status: 409, detail: { customer_id: 'c1' } })).toBe('already-synced');
    expect(classifyAttempt({ success: false, status: 409, detail: { supplier_id: 's1' } })).toBe('already-synced');
    expect(classifyAttempt({ success: false, status: 409, detail: { movement_id: 'm1' } })).toBe('already-synced');
    // A receive writes one movement per line under one reference: the list names them all.
    expect(classifyAttempt({ success: false, status: 409, detail: { movement_ids: ['m1', 'm2'] } })).toBe('already-synced');
  });

  it('holds a genuine SKU/phone clash instead of adopting it as our replay', () => {
    // A different row of ours (same SKU under a new reference) is not a success: dropping the
    // entry would lose the trader's write and tell them nothing. Both the current wording and
    // an older build's "...already exists" must land here, never in already-synced.
    expect(classifyAttempt({ success: false, status: 409, error: 'A product with this SKU exists.' })).toBe('held');
    expect(classifyAttempt({ success: false, status: 409, error: 'A product with this SKU already exists.' })).toBe('held');
    expect(classifyAttempt({ success: false, status: 409, error: 'A customer with this phone number already exists.' })).toBe('held');
    expect(classifyAttempt({ success: false, status: 409, error: 'A supplier with this phone number exists.' })).toBe('held');
  });

  it('falls back to the wording when a build returns no structured detail', () => {
    expect(classifyAttempt({ success: false, status: 409, error: 'This sale was already recorded.' })).toBe('already-synced');
    expect(classifyAttempt({ success: false, status: 409, error: 'Duplicate basket' })).toBe('already-synced');
  });

  it('does NOT confuse a receipt-number collision with our own duplicate', () => {
    // The server says the trader's first copy is NOT in the database; dropping it would lose a sale.
    expect(classifyAttempt({ success: false, status: 409, error: 'Two invoices were numbered at the same moment. Retry this sale.' }))
      .toBe('retry-later');
  });

  it('holds a sale the shelf cannot cover, because retrying changes nothing', () => {
    expect(classifyAttempt({ success: false, status: 409, error: 'Not enough stock for Rice 50kg: 0.0 bag on hand, 4.0 requested.' }))
      .toBe('held');
  });

  it('keeps the entry across auth and server-side trouble', () => {
    expect(classifyAttempt({ success: false, status: 401 })).toBe('retry-later');
    expect(classifyAttempt({ success: false, status: 500 })).toBe('retry-later');
    expect(classifyAttempt({ success: false, status: 503 })).toBe('retry-later');
  });

  it('holds what a person has to fix', () => {
    expect(classifyAttempt({ success: false, status: 422, error: 'quantity must be positive' })).toBe('held');
    expect(classifyAttempt({ success: false, status: 403, error: 'Your plan limit is reached' })).toBe('held');
    // 403 is also "not your business", so without a limit-looking message it stays retryable.
    expect(classifyAttempt({ success: false, status: 403, error: 'Not your business' })).toBe('retry-later');
  });
});

describe('existingRecordId', () => {
  it('finds the id whichever key the route chose', () => {
    expect(existingRecordId({ message: 'x', sale_id: 'abc' })).toBe('abc');
    expect(existingRecordId({ expense_id: 'def' })).toBe('def');
    expect(existingRecordId({ product_id: 'p1' })).toBe('p1');
    expect(existingRecordId({ movement_id: 'm1' })).toBe('m1');
    // Receives name every movement they wrote; the first id is the adoption handle.
    expect(existingRecordId({ movement_ids: ['m1', 'm2'] })).toBe('m1');
    expect(existingRecordId({ movement_ids: [] })).toBe(null);
  });

  it('ignores junk', () => {
    expect(existingRecordId(null)).toBe(null);
    expect(existingRecordId('a string')).toBe(null);
    expect(existingRecordId({ sale_id: 42 })).toBe(null);
    expect(existingRecordId({ sale_id: '' })).toBe(null);
  });
});

describe('backoff', () => {
  it('grows and then caps at a day', () => {
    expect(nextDelayMs(0)).toBe(BACKOFF_MS[0]);
    expect(nextDelayMs(1)).toBe(BACKOFF_MS[1]);
    expect(nextDelayMs(99)).toBe(BACKOFF_MS[BACKOFF_MS.length - 1]);
  });

  it('keeps jitter inside +-20% so devices do not sync in lockstep', () => {
    const base = BACKOFF_MS[3];
    expect(nextDelayMs(3, 0)).toBeGreaterThanOrEqual(Math.round(base * 0.8));
    expect(nextDelayMs(3, 1)).toBeLessThan(base * 1.25);
  });
});

describe('dueOps', () => {
  it('returns oldest first and skips what is not due or is held', () => {
    const ops = [
      op({ id: 'c', createdAt: NOW + 200 }),
      op({ id: 'a', createdAt: NOW - 200 }),
      op({ id: 'b', createdAt: NOW, nextAttemptAt: NOW + 60_000 }),
      op({ id: 'd', createdAt: NOW - 900, state: 'held' }),
    ];
    expect(dueOps(ops, NOW).map((o) => o.id)).toEqual(['a', 'c']);
  });

  it('does not let one business overtake another, and can scope to one', () => {
    const ops = [op({ id: 'x', businessId: 'biz-2', createdAt: NOW }), op({ id: 'y', businessId: 'biz-1', createdAt: NOW - 10 })];
    expect(dueOps(ops, NOW, 'biz-2').map((o) => o.id)).toEqual(['x']);
    expect(dueOps(ops, NOW).map((o) => o.id)).toEqual(['y', 'x']);
  });

  it('never mutates the caller list', () => {
    const ops = [op({ id: 'p', createdAt: 5 }), op({ id: 'q', createdAt: 1 })];
    dueOps(ops, NOW);
    expect(ops.map((o) => o.id)).toEqual(['p', 'q']);
  });
});

describe('countUnsynced', () => {
  it('separates waiting from needing attention', () => {
    const counts = countUnsynced([op(), op({ id: 'h', state: 'held' }), op({ id: 'old', createdAt: NOW - 120_000 })]);
    expect(counts.pending).toBe(2);
    expect(counts.held).toBe(1);
    expect(counts.oldestAt).toBe(NOW - 120_000);
  });

  it('has no oldest entry when nothing is waiting', () => {
    expect(countUnsynced([]).oldestAt).toBe(null);
  });
});

describe('capacity', () => {
  it('accepts a new write up to the cap and refuses beyond it', () => {
    const atLimit: OutboxOp[] = [];
    for (let i = 0; i < MAX_PENDING_OPS; i += 1) atLimit.push(op({ id: `o${i}` }));
    expect(canAcceptNewOp(atLimit.slice(0, MAX_PENDING_OPS - 1))).toBe(true);
    expect(canAcceptNewOp(atLimit)).toBe(false);
  });

  it('refuses rather than forgetting: a full queue still counts pending and held together', () => {
    const mixed: OutboxOp[] = [op(), op({ id: 'h', state: 'held' })];
    expect(countUnsynced(mixed).pending + countUnsynced(mixed).held).toBe(2);
    expect(canAcceptNewOp(mixed)).toBe(true);
  });
});

describe('clampOccurredAt', () => {
  it('keeps a sane device timestamp', () => {
    expect(clampOccurredAt(new Date(NOW - 60_000).toISOString(), NOW)).toBe(new Date(NOW - 60_000).toISOString());
  });

  it('refuses a clock running ahead', () => {
    expect(Date.parse(clampOccurredAt(new Date(NOW + 3_600_000).toISOString(), NOW))).toBeLessThanOrEqual(NOW + 10 * 60_000);
  });

  it('refuses a clock from last year', () => {
    const clamped = Date.parse(clampOccurredAt(new Date(NOW - 400 * 86_400_000).toISOString(), NOW));
    expect(clamped).toBeGreaterThanOrEqual(NOW - 30 * 86_400_000);
  });

  it('substitutes now for garbage', () => {
    expect(clampOccurredAt('not a date', NOW)).toBe(new Date(NOW).toISOString());
    expect(clampOccurredAt(undefined, NOW)).toBe(new Date(NOW).toISOString());
  });

  it('flags a queue entry too old to trust', () => {
    expect(isTooOldToTrust(NOW - 31 * 86_400_000, NOW)).toBe(true);
    expect(isTooOldToTrust(NOW - 86_400_000, NOW)).toBe(false);
  });
});

describe('staleness wording', () => {
  it('words the age instead of hiding it', () => {
    expect(stalenessLabel(NOW - 10_000, NOW)).toBe('just now');
    expect(stalenessLabel(NOW - 5 * 60_000, NOW)).toBe('5 min ago');
    expect(stalenessLabel(NOW - 120 * 60_000, NOW)).toBe('2 hours ago');
    expect(stalenessLabel(NOW - 3 * 86_400_000, NOW)).toBe('3 days ago');
    expect(stalenessLabel(null, NOW)).toBe(null);
  });

  it('tells a caller when a cached read has gone stale to be useful', () => {
    expect(cacheIsUsable(NOW - 60_000, NOW, 3_600_000)).toBe(true);
    expect(cacheIsUsable(NOW - 7_200_000, NOW, 3_600_000)).toBe(false);
    expect(cacheIsUsable(null, NOW, 3_600_000)).toBe(false);
  });
});

describe('newReference', () => {
  it('is the shape the server dedupes on and fits the 60-char column', () => {
    const ref = newReference('sale', NOW);
    expect(ref.length <= 60).toBe(true);
    expect(looksLikeOurReference(ref)).toBe(true);
    expect(ref.startsWith('app-sale-')).toBe(true);
  });

  it('differs per call so two baskets are never the same invoice', () => {
    const first = newReference('sale');
    const second = newReference('sale');
    expect(first === second).toBe(false);
  });
});

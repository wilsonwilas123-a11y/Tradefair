/**
 * The outbox manager, end to end, against a fake device store and fake senders.
 *
 * `utils/__tests__/outbox.test.ts` covers the decision table. This covers the parts that can only
 * break in the wiring: does a queued sale actually survive the queue and reach the server once, is a
 * 409-with-an-id treated as done rather than retried forever, does a failed attempt keep the entry,
 * and does a device that refuses writes tell the truth instead of claiming a save.
 */
import { setKeyValueStore } from '../storage';
import { type OutboxOp, countUnsynced } from '../../utils/outbox';
import {
  enqueue,
  isLikelyOffline,
  forget,
  listOps,
  queuedOpFor,
  recentlySynced,
  registerSender,
  replay,
  resetOutbox,
  resolveHeld,
  noteTransportFailure,
  noteNetworkSuccess,
  supersede,
} from '../outbox';
import type { AttemptResult, Sender } from '../outbox';

class FakeStore {
  data = new Map<string, string>();
  failNext = false;

  async listKeys(): Promise<string[]> {
    return [...this.data.keys()];
  }

  async getItem(key: string): Promise<string | null> {
    if (this.failNext) throw new Error('disk full');
    return this.data.has(key) ? (this.data.get(key) as string) : null;
  }

  async setItem(key: string, value: string): Promise<void> {
    if (this.failNext) throw new Error('disk full');
    this.data.set(key, value);
  }

  async removeItem(key: string): Promise<void> {
    this.data.delete(key);
  }
}

const store = new FakeStore();

function base(overrides: Partial<OutboxOp> = {}) {
  return {
    kind: 'sale' as const,
    businessId: 'biz-1',
    clientReference: `ref-${Math.random().toString(36).slice(2, 8)}`,
    body: { lines: [{ product_id: 'p1', quantity: 2, unit_price_minor: 5000 }] },
    label: 'Rice 50kg x2',
    ...overrides,
  };
}

function responding(result: AttemptResult): Sender {
  return () => Promise.resolve(result);
}

beforeEach(async () => {
  store.data = new Map<string, string>();
  store.failNext = false;
  setKeyValueStore(store);
  // The service mirrors the queue in memory so a replay does not re-read storage per entry; a test
  // must drop that mirror or it inherits the previous test's queue. That mirror is also precisely
  // what sign-out has to clear, which is why resetOutbox() is public API rather than a test hook.
  await resetOutbox();
});

describe('outbox queueing', () => {
  it('stores an unsynced write on the device, one key per entry plus an index', async () => {
    const res = await enqueue(base({ clientReference: 'ref-a' }));
    expect(res.ok).toBe(true);
    const ops = await listOps();
    expect(ops.length).toBe(1);
    expect(ops[0].state).toBe('pending');
    expect(store.data.has('tf:outbox:index')).toBe(true);
  });

  it('refuses to hold the same basket twice', async () => {
    await enqueue(base({ clientReference: 'ref-dup' }));
    const again = await enqueue(base({ clientReference: 'ref-dup' }));
    expect(again.ok).toBe(false);
    expect((await listOps()).length).toBe(1);
  });

  it('says so when the device will not store it, rather than pretending the sale is safe', async () => {
    store.failNext = true;
    const res = await enqueue(base());
    expect(res.ok).toBe(false);
    expect(res.reason).toBe('Could not save on this device. Try again.');
  });
});

describe('outbox replay', () => {
  it('sends a queued sale once and then forgets it', async () => {
    let calls = 0;
    registerSender('sale', () => {
      calls += 1;
      return Promise.resolve({ success: true, data: { id: 's1' } } as AttemptResult);
    });
    await enqueue(base({ clientReference: 'ref-send' }));
    const report = await replay();
    expect(report.synced).toBe(1);
    expect(calls).toBe(1);
    expect((await listOps()).length).toBe(0);
    const trail = await recentlySynced();
    expect(trail.length).toBe(1);
    expect(trail[0].label).toBe('Rice 50kg x2');
  });

  it('treats a 409 carrying the existing id as synced, so a retried upload cannot loop', async () => {
    let calls = 0;
    registerSender('sale', () => {
      calls += 1;
      return Promise.resolve({
        success: false,
        status: 409,
        error: 'This sale was already recorded.',
        detail: { message: 'This sale was already recorded.', sale_id: 'server-id' },
      } as AttemptResult);
    });
    await enqueue(base({ clientReference: 'ref-409' }));
    const report = await replay();
    expect(report.synced).toBe(1);
    expect((await listOps()).length).toBe(0);

    // Nothing left, so a later flush must not post it a second time.
    const second = await replay();
    expect(second.attempted).toBe(0);
    expect(calls).toBe(1);
  });

  it('keeps the entry when there is no answer, and backs off before trying again', async () => {
    registerSender('sale', responding({ success: false, error: 'Network error.' }));
    await enqueue(base({ clientReference: 'ref-offline' }));
    const first = await replay();
    expect(first.retried).toBe(1);
    const ops = await listOps();
    expect(ops.length).toBe(1);
    expect(ops[0].attempts).toBe(1);
    expect(ops[0].nextAttemptAt > Date.now()).toBe(true);

    // Immediately after, it is not due: a dead network must not be hammered.
    const second = await replay();
    expect(second.attempted).toBe(0);
  });

  it('holds a sale the shelf cannot cover, then re-queues it when a person resolves it', async () => {
    registerSender('sale', responding({
      success: false, status: 409, error: 'Not enough stock for Rice 50kg: 0.0 bag on hand, 2.0 requested.',
    }));
    await enqueue(base({ clientReference: 'ref-stock' }));
    const report = await replay();
    expect(report.held).toBe(1);
    const held = await listOps();
    expect(held[0].state).toBe('held');
    expect(countUnsynced(held).held).toBe(1);
    expect(held[0].lastError).toContain('Not enough stock');

    await resolveHeld(held[0].id);
    expect((await listOps())[0].state).toBe('pending');
  });

  it('sends sales in the order they happened, not the order they were queued', async () => {
    // FIFO is a rule, not cosmetics: replaying a goods-received entry before the sale that emptied
    // the shelf decides which one gets the 409, and arrival order is the truth the trader lived.
    const order: string[] = [];
    registerSender('sale', (op) => {
      order.push(op.clientReference);
      return Promise.resolve({ success: true } as AttemptResult);
    });
    const T = Date.now();
    await enqueue(base({ clientReference: 'third' }), T + 3000);
    await enqueue(base({ clientReference: 'first' }), T + 1000);
    await enqueue(base({ clientReference: 'second' }), T + 2000);
    const report = await replay(undefined, T + 4000);
    expect(report.attempted).toBe(3);
    expect(order).toEqual(['first', 'second', 'third']);
  });

  it('stops touching the queue the moment the device refuses to write', async () => {
    registerSender('sale', responding({ success: false, error: 'Network error.' }));
    await enqueue(base({ clientReference: 'ref-ro' }));
    store.failNext = true;
    const report = await replay();
    expect(report.storageFailed).toBe(true);
  });

  it('supersedes a queue entry when the same basket later records successfully', async () => {
    // The reachable version: sale refused for stock while online, trader fixes it at the counter,
    // signal is still dead, so it sits in the queue. A later live success for the same reference
    // must take the queue entry away, or the strip keeps nagging about a sale already in the books.
    registerSender('sale', responding({ success: false, status: 409, error: 'Not enough stock for Rice.' }));
    await enqueue(base({ clientReference: 'ref-fix' }));
    await replay();
    expect((await listOps())[0].state).toBe('held');

    expect(await supersede('ref-fix')).toBe(true);
    expect((await listOps()).length).toBe(0);
    // Nothing to supersede a second time.
    expect(await supersede('ref-fix')).toBe(false);
    expect(await queuedOpFor('ref-fix')).toBe(undefined);
  });

  it('suppresses live attempts only briefly after a dead network, and a response ends it', async () => {
    // The bug this pins: only error responses used to clear the offline hint, so a single blip made
    // every later sale skip the network and queue instead - "saved on this device" with three bars.
    expect(isLikelyOffline()).toBe(false);
    noteTransportFailure();
    expect(isLikelyOffline()).toBe(true);
    expect(isLikelyOffline(0)).toBe(false); // the window is what bounds it, not a permanent latch

    noteNetworkSuccess();
    expect(isLikelyOffline()).toBe(false);
  });

  it('keeps a damaged entry visible instead of deleting it on the next write', async () => {
    // The scenario is a phone that dies mid-write in a shop with no signal - precisely when the
    // queue matters. A corrupt entry used to be skipped by load(), and the next persist() rewrote
    // the index without it, orphaning a sale the trader believed was saved.
    registerSender('sale', responding({ success: true }));
    await enqueue(base({ clientReference: 'ref-good' }));
    await enqueue(base({ clientReference: 'ref-bad' }));
    const ops = await listOps();
    const bad = ops.find((o) => o.clientReference === 'ref-bad') as OutboxOp;
    // A write interrupted mid-value: the head of the JSON survives, the body does not.
    const intact = store.data.get(`tf:outbox:op:${bad.id}`) as string;
    store.data.set(`tf:outbox:op:${bad.id}`, intact.slice(0, Math.floor(intact.length / 2)));

    await resetOutbox(); // force a re-read from the device
    const after = await listOps();
    expect(after.length).toBe(2);
    const kept = after.find((o) => o.id === bad.id) as OutboxOp;
    expect(kept.state).toBe('held');
    // Salvaged from the surviving head of the JSON, so the entry still belongs to the shop that made
    // it and shows up on that shop's strip rather than being an unattributable row.
    expect(kept.businessId).toBe('biz-1');
    expect((await listOps('biz-1')).some((o) => o.id === bad.id)).toBe(true);

    // A later successful write must not drop it from the index.
    registerSender('sale', responding({ success: true }));
    await enqueue(base({ clientReference: 'ref-later' }));
    const stored = JSON.parse(store.data.get('tf:outbox:index') as string) as string[];
    expect(stored).toContain(bad.id);
    // And it must never be sent: there is no body to send.
    const report = await replay();
    expect(report.held).toBeGreaterThanOrEqual(0);
    expect((await listOps()).some((o) => o.id === bad.id)).toBe(true);
  });

  it('recovers the whole queue when only the index is unreadable', async () => {
    // Reading a broken index as "empty" and carrying on is the worst version of this bug: the next
    // persist writes an empty index and every unsynced sale on the device becomes unreachable.
    await enqueue(base({ clientReference: 'ref-1' }));
    await enqueue(base({ clientReference: 'ref-2' }));
    const before = await listOps();
    expect(before.length).toBe(2);

    store.data.set('tf:outbox:index', 'not json at all');
    await resetOutbox();
    const recovered = await listOps();
    expect(recovered.length).toBe(2);
    expect(recovered.map((o) => o.clientReference).sort()).toEqual(['ref-1', 'ref-2']);
  });

  it('discards one business only when a person asks for it, leaving the other intact', async () => {
    registerSender('sale', responding({ success: true }));
    await enqueue(base({ businessId: 'biz-a', clientReference: 'ref-a1' }));
    await enqueue(base({ businessId: 'biz-a', clientReference: 'ref-a2' }));
    await enqueue(base({ businessId: 'biz-b', clientReference: 'ref-b1' }));

    await resetOutbox('biz-a');
    const left = await listOps();
    expect(left.length).toBe(1);
    expect(left[0].clientReference).toBe('ref-b1');
    // Deletion means deletion on the device too, or the two sales come back on the next launch.
    const stored = JSON.parse(store.data.get('tf:outbox:index') as string) as string[];
    expect(stored.length).toBe(1);
  });

  it('shows one business without hiding the other from storage', async () => {
    await enqueue(base({ businessId: 'biz-a', clientReference: 'ref-a1' }));
    await enqueue(base({ businessId: 'biz-b', clientReference: 'ref-b1' }));
    expect((await listOps('biz-a')).length).toBe(1);
    // Two traders sharing a handset: neither sees the other's unsynced sales, and a sign-out that
    // drops the mirror must not destroy them -- they are somebody's book of money.
    await resetOutbox();
    expect((await listOps()).length).toBe(2);
  });

  it('replays only the business that asked', async () => {
    const seen: string[] = [];
    registerSender('sale', (op) => {
      seen.push(op.businessId);
      return Promise.resolve({ success: true } as AttemptResult);
    });
    await enqueue(base({ businessId: 'biz-a', clientReference: 'ref-a1' }));
    await enqueue(base({ businessId: 'biz-b', clientReference: 'ref-b1' }));
    const report = await replay('biz-a');
    expect(report.attempted).toBe(1);
    expect(seen).toEqual(['biz-a']);
  });

  it('can drop a held entry a trader decides to abandon', async () => {
    registerSender('sale', responding({ success: false, status: 422, error: 'quantity must be positive' }));
    await enqueue(base({ clientReference: 'ref-bad' }));
    await replay();
    const [bad] = await listOps();
    expect(bad.state).toBe('held');
    await forget(bad.id);
    expect((await listOps()).length).toBe(0);
  });
});

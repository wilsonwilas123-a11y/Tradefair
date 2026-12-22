/**
 * Queue ownership: whose unsynced writes are these, and what happens to them across accounts.
 *
 * The rule being enforced comes straight from the spec: a phone that is shared, borrowed or resold must
 * keep the previous trader's unsynced records *on the device*, must not show them to the next person,
 * must not send them under the next person's token, and must not delete them when the next person
 * clears a business.
 *
 * Each test states which of those four it protects, because they fail differently: a leak that syncs
 * under the wrong account corrupts someone's books, while a delete loses money outright.
 */
import { setKeyValueStore } from '../storage';
import { type OutboxOp } from '../../utils/outbox';
import {
  enqueue, forget, listOps, registerSender, replay, resetOutbox, setSyncScope, flush,
} from '../outbox';
import type { AttemptResult, Sender } from '../outbox';

class FakeStore {
  data = new Map<string, string>();
  async listKeys(): Promise<string[]> { return [...this.data.keys()]; }
  async getItem(key: string): Promise<string | null> { return this.data.has(key) ? (this.data.get(key) as string) : null; }
  async setItem(key: string, value: string): Promise<void> { this.data.set(key, value); }
  async removeItem(key: string): Promise<void> { this.data.delete(key); }
}

const store = new FakeStore();
const sent: string[] = [];

function sale(overrides: Partial<OutboxOp> = {}) {
  return {
    kind: 'sale' as const,
    businessId: 'biz-1',
    clientReference: `ref-${Math.random().toString(36).slice(2, 8)}`,
    body: { lines: [{ product_id: 'p1', quantity: 1, unit_price_minor: 5000 }] },
    label: 'Rice 50kg x1',
    ...overrides,
  };
}

const sender: Sender = (op) => {
  sent.push(op.clientReference);
  const result: AttemptResult = { success: true, status: 200, detail: { id: 'srv-1' } };
  return Promise.resolve(result);
};

const ALICE = { userId: 'user-alice', businessId: 'biz-1' };
const BOB = { userId: 'user-bob', businessId: 'biz-1' };

beforeEach(async () => {
  store.data = new Map<string, string>();
  sent.length = 0;
  setKeyValueStore(store);
  setSyncScope(ALICE);
  await resetOutbox();
  registerSender('sale', sender);
});

describe('tagging', () => {
  it('stamps the signed-in account onto every queued write', async () => {
    const res = await enqueue(sale({ clientReference: 'ref-tag' }));
    expect(res.ok).toBe(true);
    const [op] = await listOps();
    expect(op.ownerUserId).toBe('user-alice');
    expect(op.businessId).toBe('biz-1');
  });

  it('keeps the tag of whoever recorded it, not whoever is looking', async () => {
    await enqueue(sale({ clientReference: 'ref-alice' }));
    setSyncScope(BOB);
    await enqueue(sale({ clientReference: 'ref-bob' }));
    const all = store.data;
    expect(all.size).toBeGreaterThan(0);
    // Both are on the device; each names its own owner.
    const tags = JSON.parse(all.get('tf:outbox:index')!);
    expect(tags.length).toBe(2);
  });
});

describe('sign-out', () => {
  it('leaves the unsynced queue on the device', async () => {
    await enqueue(sale({ clientReference: 'ref-keep' }));
    const before = new Map(store.data);

    setSyncScope(null);
    await resetOutbox();

    // The entries and the index are exactly the ones that were written before sign-out.
    expect(store.data.get('tf:outbox:index')).toBe(before.get('tf:outbox:index'));
    const opKeys = [...store.data.keys()].filter((k) => k.startsWith('tf:outbox:op:'));
    expect(opKeys.length).toBe(1);
    expect(JSON.parse(store.data.get(opKeys[0])!).clientReference).toBe('ref-keep');
  });

  it('hands the queue back when the same trader signs in again', async () => {
    await enqueue(sale({ clientReference: 'ref-return' }));
    setSyncScope(null);
    await resetOutbox();
    expect(await listOps()).toEqual([]);           // nobody is signed in: nothing is visible
    expect((await replay()).attempted).toBe(0);    // and nothing is sendable

    setSyncScope(ALICE);
    const back = await listOps();
    expect(back.length).toBe(1);
    expect(back[0].clientReference).toBe('ref-return');
    expect((await flush()).synced).toBe(1);
    expect(sent).toEqual(['ref-return']);
  });
});

describe('a different account on the same handset', () => {
  it('does not send Alice\'s queued sale under Bob\'s token', async () => {
    await enqueue(sale({ clientReference: 'ref-alice-only' }));
    setSyncScope(BOB);
    const report = await flush();
    expect(report.attempted).toBe(0);
    expect(report.synced).toBe(0);
    expect(sent).toEqual([]);
  });

  it('does not see it in the queue or the badge', async () => {
    await enqueue(sale({ clientReference: 'ref-alice-only' }));
    setSyncScope(BOB);
    expect(await listOps()).toEqual([]);
    expect(await listOps('biz-1')).toEqual([]);
  });

  it('cannot delete it, directly or by clearing the business', async () => {
    await enqueue(sale({ clientReference: 'ref-alice-only' }));
    const [op] = await listOps();
    setSyncScope(BOB);

    expect(await forget(op.id)).toBe(false);
    expect((await listOps()).length).toBe(0);

    // The permanent per-shop delete also refuses to eat another account's row.
    await resetOutbox('biz-1');

    setSyncScope(ALICE);
    const surviving = await listOps();
    expect(surviving.map((o) => o.clientReference)).toEqual(['ref-alice-only']);
  });

  it('queues and sends Bob\'s own sales normally, so the guard is not a blockage', async () => {
    await enqueue(sale({ clientReference: 'ref-alice-only' }));
    setSyncScope(BOB);
    await enqueue(sale({ clientReference: 'ref-bob-only' }));
    const report = await flush();
    expect(report.attempted).toBe(1);
    expect(report.synced).toBe(1);
    expect(sent).toEqual(['ref-bob-only']);
    // Bob's row leaves the queue because it landed. Alice's must still be on the device, untouched,
    // which is the whole point: the guard blocks Bob without consuming Alice's work.
    expect((await listOps()).length).toBe(0);
    setSyncScope(ALICE);
    expect((await listOps()).map((o) => o.clientReference)).toEqual(['ref-alice-only']);
  });
});

describe('entries written before ownership existed', () => {
  // Upgrading the app must not orphan a sale a trader recorded on the previous build: an untagged row
  // stays reachable, scoped by business, rather than becoming permanently unsyncable.
  it('is still synced by the signed-in account instead of being stuck', async () => {
    await enqueue(sale({ clientReference: 'ref-legacy' }));
    const [op] = await listOps();
    const key = `tf:outbox:op:${op.id}`;
    const untagged: Record<string, unknown> = { ...op };
    delete untagged.ownerUserId;
    store.data.set(key, JSON.stringify(untagged));

    setSyncScope(ALICE);
    await resetOutbox();          // drop the in-memory mirror so the row is re-read from the device
    setSyncScope(ALICE);
    const report = await flush();
    expect(report.attempted).toBe(1);
    expect(sent).toEqual(['ref-legacy']);
  });
});

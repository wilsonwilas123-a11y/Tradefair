/**
 * The pull half of offline sync (Stage 6): `pullChanges` against the change feed.
 *
 * The properties worth pinning are the cursor rules, because each failure mode is
 * silent in a different direction: advancing the cursor past unapplied pages
 * loses changes forever; refusing to store it re-delivers (harmless); serving a
 * cache the feed just invalidated is how a shop double-sells. Everything is
 * asserted through the public seams — the fetcher's arguments and the cache's
 * contents — never against storage key names.
 */
import { setKeyValueStore } from '../storage';
import { get, put } from '../cache';
import {
  cachesForChanges,
  pullChanges,
  type SyncAuditEvent,
  type SyncChangesFetcher,
  type SyncChangesPage,
  type SyncStockMovement,
} from '../syncFeed';

class FakeStore {
  data = new Map<string, string>();
  async getItem(key: string): Promise<string | null> {
    return this.data.has(key) ? (this.data.get(key) as string) : null;
  }
  async setItem(key: string, value: string): Promise<void> {
    this.data.set(key, value);
  }
  async removeItem(key: string): Promise<void> {
    this.data.delete(key);
  }
  async listKeys(): Promise<string[]> {
    return [...this.data.keys()];
  }
}

const ev = (entity_type: string, id = `e-${entity_type}`): SyncAuditEvent => ({
  id,
  entity_type,
  entity_id: id,
  action: 'created',
  created_at: '2026-12-24T10:00:00Z',
});

const mv = (id = 'm-1'): SyncStockMovement => ({
  id,
  product_id: 'p-1',
  branch_id: 'branch-1',
  kind: 'sale_out',
  quantity: -1,
  occurred_at: '2026-12-24T10:00:00Z',
  created_at: '2026-12-24T10:00:00Z',
});

const page = (partial: Partial<SyncChangesPage> = {}): SyncChangesPage => ({
  audit_events: [],
  stock_movements: [],
  next_cursor: 'c-next',
  has_more: false,
  ...partial,
});

const offline = { success: false, error: 'Network error. Please check your connection.' };

/** A fetcher that plays `script` in order and records the cursors it was handed. */
function scripted(script: Array<{ success: boolean; data?: SyncChangesPage; status?: number; error?: string }>) {
  const calls: Array<string | undefined> = [];
  const fetcher: SyncChangesFetcher = async (_biz, cursor) => {
    calls.push(cursor);
    const next = script[calls.length - 1];
    if (!next) throw new Error(`unexpected fetch #${calls.length} (cursor=${cursor})`);
    return next;
  };
  return { fetcher, calls };
}

const pull = (fetcher: SyncChangesFetcher, extra: object = {}) =>
  pullChanges('biz-1', { scope: 'user:u1', fetcher, ...extra });

beforeEach(() => {
  setKeyValueStore(new FakeStore());
});

describe('cachesForChanges', () => {
  it('maps each entity type to the caches it can make stale', () => {
    expect(cachesForChanges([ev('sale')], [])).toEqual(['products', 'dashboard', 'debts']);
    expect(cachesForChanges([ev('sale_payment')], [])).toEqual(['products', 'dashboard', 'debts']);
    expect(cachesForChanges([ev('expense')], [])).toEqual(['dashboard']);
    expect(cachesForChanges([ev('supplier_bill')], [])).toEqual(['dashboard', 'debts']);
    expect(cachesForChanges([ev('product')], [])).toEqual(['products', 'dashboard']);
    expect(cachesForChanges([ev('stock')], [])).toEqual(['products', 'dashboard']);
    expect(cachesForChanges([ev('customer')], [])).toEqual(['dashboard', 'debts']);
    expect(cachesForChanges([ev('something-new')], [])).toEqual(['dashboard']);
    expect(cachesForChanges([], [mv()])).toEqual(['products', 'dashboard']);
    // A quiet feed invalidates nothing — the dashboard default is for unknown
    // *changes*, not for no change at all.
    expect(cachesForChanges([], [])).toEqual([]);
  });
});

describe('pullChanges', () => {
  it('drains pages, invalidates what moved, and stores the final cursor', async () => {
    await put('products', 'biz-1', [{ id: 'p-1', on_hand: 99 }]);
    await put('dashboard', 'biz-1:2026-12-24', { revenue_minor: 1 });
    await put('debts', 'biz-1', { receivables_total_minor: 1 });
    await put('products', 'biz-2', [{ id: 'p-9', on_hand: 3 }]);
    await put('dashboard', 'biz-2:2026-12-24', { revenue_minor: 2 });

    const { fetcher, calls } = scripted([
      { success: true, data: page({ audit_events: [ev('sale')], next_cursor: 'c1', has_more: true }) },
      { success: true, data: page({ stock_movements: [mv()], next_cursor: 'c2' }) },
    ]);

    const res = await pull(fetcher);
    expect(res.status).toBe('ok');
    expect(res.pages).toBe(2);
    expect(res.auditEvents).toBe(1);
    expect(res.stockMovements).toBe(1);
    expect(res.cursorStored).toBe(true);
    expect(res.invalidated).toEqual(['products', 'dashboard', 'debts']);
    expect(calls).toEqual([undefined, 'c1']);

    // This business's ledger caches are gone; the other business's are untouched.
    expect((await get('products', 'biz-1', [])).fromCache).toBe(false);
    expect((await get('debts', 'biz-1', null)).fromCache).toBe(false);
    expect((await get('dashboard', 'biz-1:2026-12-24', null)).fromCache).toBe(false);
    expect((await get('products', 'biz-2', [])).value).toEqual([{ id: 'p-9', on_hand: 3 }]);
    expect((await get('dashboard', 'biz-2:2026-12-24', null)).fromCache).toBe(true);

    // The stored cursor is what the next pull resumes from.
    const again = scripted([{ success: true, data: page({ next_cursor: 'c3' }) }]);
    await pull(again.fetcher);
    expect(again.calls).toEqual(['c2']);
  });

  it('a transport failure defers and touches neither cache nor cursor', async () => {
    await put('products', 'biz-1', [{ id: 'p-1' }]);
    const { fetcher, calls } = scripted([offline]);

    const res = await pull(fetcher);
    expect(res.status).toBe('deferred');
    expect(res.pages).toBe(0);
    expect(res.invalidated).toEqual([]);
    expect(res.cursorStored).toBe(false);
    expect(calls).toEqual([undefined]);
    expect((await get('products', 'biz-1', [])).fromCache).toBe(true);
  });

  it('a failure mid-pull applies what arrived but does not advance the cursor', async () => {
    // Seed a stored cursor via one clean empty pull.
    const seed = scripted([{ success: true, data: page({ next_cursor: 'c0' }) }]);
    await pull(seed.fetcher);

    await put('products', 'biz-1', [{ id: 'p-1', on_hand: 5 }]);
    const flaky = scripted([
      { success: true, data: page({ audit_events: [ev('stock')], next_cursor: 'c1', has_more: true }) },
      offline,
    ]);
    const res = await pull(flaky.fetcher);
    expect(res.status).toBe('deferred');
    expect(res.pages).toBe(1);
    expect(res.cursorStored).toBe(false);
    expect(res.invalidated).toContain('products'); // page 1 arrived, so its drop stands
    expect((await get('products', 'biz-1', [])).fromCache).toBe(false);

    // …but the stored cursor is still c0: page 1 will be re-delivered and re-applied.
    const probe = scripted([{ success: true, data: page({ next_cursor: 'c9' }) }]);
    await pull(probe.fetcher);
    expect(probe.calls).toEqual(['c0']);
  });

  it('a 422 cursor is discarded and the pull restarts from scratch, once', async () => {
    const seed = scripted([{ success: true, data: page({ next_cursor: 'stale-cursor' }) }]);
    await pull(seed.fetcher);

    const { fetcher, calls } = scripted([
      { success: false, status: 422, error: 'Invalid sync cursor' },
      { success: true, data: page({ audit_events: [ev('sale')], next_cursor: 'c9' }) },
    ]);
    const res = await pull(fetcher);
    expect(res.status).toBe('ok');
    expect(res.restarted).toBe(true);
    expect(res.cursorStored).toBe(true);
    expect(calls).toEqual(['stale-cursor', undefined]);
  });

  it('a 403 refusal clears the cursor and invalidates nothing', async () => {
    const seed = scripted([{ success: true, data: page({ next_cursor: 'c0' }) }]);
    await pull(seed.fetcher);
    await put('products', 'biz-1', [{ id: 'p-1' }]);

    const denied = scripted([{ success: false, status: 403, error: 'Missing required permission' }]);
    const res = await pull(denied.fetcher);
    expect(res.status).toBe('refused');
    expect(res.cursorStored).toBe(false);
    expect(res.invalidated).toEqual([]);
    expect((await get('products', 'biz-1', [])).fromCache).toBe(true); // readThrough owns the refusal UX

    const probe = scripted([{ success: true, data: page({ next_cursor: 'c9' }) }]);
    await pull(probe.fetcher);
    expect(probe.calls).toEqual([undefined]); // cursor was cleared, not resumed
  });

  it('stops at maxPages as partial and stores the reached cursor', async () => {
    const calls: Array<string | undefined> = [];
    const fetcher: SyncChangesFetcher = async (_biz, cursor) => {
      calls.push(cursor);
      return {
        success: true,
        data: page({ audit_events: [ev('sale', `e-${calls.length}`)], next_cursor: `c${calls.length}`, has_more: true }),
      };
    };

    const res = await pull(fetcher, { maxPages: 2 });
    expect(res.status).toBe('partial');
    expect(res.pages).toBe(2);
    expect(res.cursorStored).toBe(true);
    expect(calls.length).toBe(2);

    const probe = scripted([{ success: true, data: page({ next_cursor: 'c99' }) }]);
    await pull(probe.fetcher);
    expect(probe.calls).toEqual(['c2']);
  });

  it('scopes the cursor per account: another scope does not resume this one', async () => {
    const first = scripted([{ success: true, data: page({ next_cursor: 'c1' }) }]);
    await pull(first.fetcher);

    const other = scripted([{ success: true, data: page({ next_cursor: 'cx' }) }]);
    await pullChanges('biz-1', { scope: 'user:u2', fetcher: other.fetcher });
    expect(other.calls).toEqual([undefined]);
  });
});

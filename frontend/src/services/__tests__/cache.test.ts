/**
 * The read-through cache. The property worth testing is the one that is easy to get wrong and
 * expensive to get wrong in a shop: a cached value may stand in for a network that gave up, but
 * never for a server that answered "no".
 */
import { setKeyValueStore } from '../storage';
import { clearBusiness, get, put, readThrough } from '../cache';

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
}

const ok = <T>(data: T) => ({ success: true as const, data });
const offline = { success: false, error: 'Network error. Please check your connection.' };
const forbidden = { success: false, status: 403, error: 'Not your business' };

beforeEach(() => {
  setKeyValueStore(new FakeStore());
});

describe('readThrough', () => {
  it('serves the live answer and stores it', async () => {
    const res = await readThrough('products', 'biz-1', [] as string[], () => Promise.resolve(ok(['rice'])));
    expect(res.value).toEqual(['rice']);
    expect(res.live).toBe(true);
    expect(res.fromCache).toBe(false);
  });

  it('serves the cache when the network gave up, and says how old it is', async () => {
    await put('products', 'biz-1', ['rice']);
    const res = await readThrough('products', 'biz-1', [] as string[], () => Promise.resolve(offline));
    expect(res.value).toEqual(['rice']);
    expect(res.fromCache).toBe(true);
    expect(res.live).toBe(false);
    expect(res.refused).toBe(false);
    expect(res.staleness).toBe('just now');
  });

  it('does NOT serve a cached catalogue over a 403', async () => {
    // The trader whose access was revoked this morning must not keep selling from yesterday's list,
    // and a 404 for a deleted business must not look like a working one.
    await put('products', 'biz-1', ['rice']);
    const res = await readThrough('products', 'biz-1', [] as string[], () => Promise.resolve(forbidden));
    expect(res.value).toEqual([]);
    expect(res.fromCache).toBe(false);
    expect(res.refused).toBe(true);
  });

  it('does not overwrite a good cache with an empty fallback', async () => {
    await put('dashboard', 'biz-1', { revenue_minor: 500 });
    await readThrough('dashboard', 'biz-1', null as { revenue_minor: number } | null, () => Promise.resolve(offline));
    const again = await readThrough('dashboard', 'biz-1', null as { revenue_minor: number } | null, () => Promise.resolve(offline));
    expect(again.value).toEqual({ revenue_minor: 500 });
  });

  it('reports nothing rather than something invented when there is no cache', async () => {
    const res = await readThrough('debts', 'biz-1', null as { total: number } | null, () => Promise.resolve(offline));
    expect(res.value).toBe(null);
    expect(res.fromCache).toBe(false);
    expect(res.staleness).toBe(null);
  });
});

describe('cache keys', () => {
  it('scopes by business so two traders on one handset do not share a catalogue', async () => {
    await put('products', 'biz-a', ['a-rice']);
    const mine = await get('products', 'biz-b', [] as string[]);
    expect(mine.value).toEqual([]);
  });

  it('clears one business and leaves the other readable', async () => {
    await put('products', 'biz-a', ['a-rice']);
    await put('products', 'biz-b', ['b-rice']);
    await clearBusiness('biz-a');
    expect((await get('products', 'biz-a', [] as string[])).value).toEqual([]);
    expect((await get('products', 'biz-b', [] as string[])).value).toEqual(['b-rice']);
  });
});

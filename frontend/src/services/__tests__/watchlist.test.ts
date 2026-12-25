import { setKeyValueStore } from '../storage';
import {
  isSaved,
  loadWatchlist,
  parseSavedListings,
  priceDrop,
  removeSaved,
  toggleSaved,
  type SavedListing,
} from '../watchlist';

class FakeStore {
  data = new Map<string, string>();
  async getItem(key: string) {
    return this.data.has(key) ? (this.data.get(key) as string) : null;
  }
  async setItem(key: string, value: string) {
    this.data.set(key, value);
  }
  async removeItem(key: string) {
    this.data.delete(key);
  }
}

const entry = (id: string, price: number | null = 48500000): SavedListing => ({
  listing_id: id,
  name: `Item ${id}`,
  seller_name: 'Lekki Roasters',
  saved_price_minor: price,
  saved_at: '2026-12-01T00:00:00.000Z',
});

beforeEach(() => {
  setKeyValueStore(new FakeStore());
});

describe('watchlist plug (Stitch #26)', () => {
  it('round-trips a saved listing through storage', async () => {
    await toggleSaved(entry('a'));
    const loaded = await loadWatchlist();
    expect((loaded).length).toBe(1);
    expect(loaded[0].listing_id).toBe('a');
    expect(isSaved(loaded, 'a')).toBe(true);
  });

  it('toggling a saved listing removes it', async () => {
    await toggleSaved(entry('a'));
    const after = await toggleSaved(entry('a'));
    expect(after).toEqual([]);
    expect(await loadWatchlist()).toEqual([]);
  });

  it('removes by id and leaves others intact', async () => {
    await toggleSaved(entry('a'));
    await toggleSaved(entry('b'));
    const after = await removeSaved('a');
    expect(after.map((i) => i.listing_id)).toEqual(['b']);
  });

  it('parses defensively: junk in storage becomes an empty list', () => {
    expect(parseSavedListings(null)).toEqual([]);
    expect(parseSavedListings({ nope: true })).toEqual([]);
    expect(parseSavedListings([{ nope: 1 }, null, entry('x')]).length).toBe(1);
  });

  it('only claims a drop when the live price is below the saved snapshot', () => {
    expect(priceDrop(entry('a', 10000), 9000)).toEqual({ dropped: true, pct: 10, savingMinor: 1000 });
    expect(priceDrop(entry('a', 10000), 10000).dropped).toBe(false);
    expect(priceDrop(entry('a', 10000), 12000).dropped).toBe(false);
    expect(priceDrop(entry('a', null), 9000).dropped).toBe(false);
    expect(priceDrop(entry('a', 10000), null).dropped).toBe(false);
    expect(priceDrop(entry('a', 10000), undefined).dropped).toBe(false);
  });
});

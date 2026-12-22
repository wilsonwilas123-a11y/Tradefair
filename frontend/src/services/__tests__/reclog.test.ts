/**
 * The device's own event log: bounded, honest about unreadable rows, and never the reason a sale fails.
 *
 * The important property here is not the ranking (that is `recommendations.test.ts`) but storage behaviour
 * under the conditions a cheap handset actually produces: a full disk, a value written by a previous
 * version, and a log that has grown past its cap.
 */
jest.mock('@react-native-async-storage/async-storage', () => {
  const store = new Map<string, string>();
  return {
    __esModule: true,
    default: {
      getItem: async (k: string) => (store.has(k) ? store.get(k) : null),
      setItem: async (k: string, v: string) => { store.set(k, v); },
      removeItem: async (k: string) => { store.delete(k); },
      __store: store,
    },
  };
});

import AsyncStorage from '@react-native-async-storage/async-storage';
import {
  logRecEvent, readRecEvents, oldestEventDaysAgo, clearRecLog, rememberThresholds,
  cachedThresholds, MAX_LOGGED_EVENTS,
} from '../../services/reclog';
import { OFFLINE_DEFAULT_THRESHOLDS } from '../../utils/recommendations';

const DAY = 86_400_000;
const NOW = 1_800_000_000_000;
const store = (AsyncStorage as unknown as { __store: Map<string, string> }).__store;

beforeEach(async () => {
  store.clear();
  await clearRecLog();
});

describe('appending', () => {
  it('keeps what it is given', async () => {
    expect(await logRecEvent({ kind: 'sale', productId: 'p1', at: NOW, quantity: 3 })).toBe(true);
    const events = await readRecEvents();
    expect(events.length).toBe(1);
    expect(events[0]).toEqual({ kind: 'sale', productId: 'p1', at: NOW, quantity: 3 });
  });

  it('refuses an event it cannot understand instead of storing junk', async () => {
    expect(await logRecEvent({ kind: 'hover' as never, productId: 'p1', at: NOW })).toBe(false);
    expect(await logRecEvent({ kind: 'view', productId: '', at: NOW })).toBe(false);
    expect(await logRecEvent({ kind: 'view', productId: 'p1', at: Number.NaN })).toBe(false);
    expect(await readRecEvents()).toEqual([]);
  });

  it('bounds itself, keeping the newest events', async () => {
    for (let i = 0; i < MAX_LOGGED_EVENTS + 40; i += 1) {
      await logRecEvent({ kind: 'view', productId: `p${i}`, at: NOW + i });
    }
    const events = await readRecEvents();
    expect(events.length).toBe(MAX_LOGGED_EVENTS);
    expect(events[events.length - 1].productId).toBe(`p${MAX_LOGGED_EVENTS + 39}`);
    expect(events[0].productId).toBe('p40');
  });

  it('drops a corrupt stored array instead of throwing at first render', async () => {
    store.set('tf:rec:events', 'not json at all');
    await clearRecLog();
    store.set('tf:rec:events', 'not json at all');
    // A torn write must not brick the workspace screen; the log just starts over.
    expect((await readRecEvents()).length).toBe(0);
  });

  it('ignores malformed rows inside an otherwise readable array', async () => {
    store.set('tf:rec:events', JSON.stringify([
      { kind: 'sale', productId: 'good', at: NOW },
      { kind: 'sale', productId: 'no-time' },
      { kind: 'wat', productId: 'bad-kind', at: NOW },
      'junk',
      null,
    ]));
    await clearRecLog();
    store.set('tf:rec:events', JSON.stringify([
      { kind: 'sale', productId: 'good', at: NOW },
      { kind: 'sale', productId: 'no-time' },
      { kind: 'wat', productId: 'bad-kind', at: NOW },
      'junk',
      null,
    ]));
    const events = await readRecEvents();
    expect(events.map((e) => e.productId)).toEqual(['good']);
  });
});

describe('reading a window', () => {
  it('filters to the requested days, which is what stops a year reading as a week', async () => {
    await logRecEvent({ kind: 'sale', productId: 'fresh', at: NOW });
    await logRecEvent({ kind: 'sale', productId: 'stale', at: NOW - 40 * DAY });
    const week = await readRecEvents({ withinDays: 7 }, NOW);
    expect(week.map((e) => e.productId)).toEqual(['fresh']);
    const all = await readRecEvents({}, NOW);
    expect(all.length).toBe(2);
  });

  it('reports the oldest age, and says there is nothing to measure', async () => {
    expect(await oldestEventDaysAgo(NOW)).toBe(null);
    await logRecEvent({ kind: 'view', productId: 'a', at: NOW - 20 * DAY });
    await logRecEvent({ kind: 'view', productId: 'b', at: NOW - 2 * DAY });
    expect(await oldestEventDaysAgo(NOW)).toBeCloseTo(20, 6);
  });
});

describe('thresholds', () => {
  it('caches what the backend sent and serves it back offline', async () => {
    await rememberThresholds({
      quicksell_half_life_days: 5,
      restock_min_history_days: 21,
      feed_half_life_days: 9,
      fallback_window_days: 30,
      weights: { view: 1, save: 2, order: 3, sale: 4 },
    });
    const cached = await cachedThresholds();
    expect(cached.quicksellHalfLifeDays).toBe(5);
    expect(cached.weights.order).toBe(3);
  });

  it('falls back to the shipped defaults on a junk payload rather than storing zeros', async () => {
    await rememberThresholds({ quicksell_half_life_days: 0, weights: { view: -3 } });
    const cached = await cachedThresholds();
    expect(cached).toEqual(OFFLINE_DEFAULT_THRESHOLDS);
  });

  it('returns defaults before anything has ever been fetched', async () => {
    expect(await cachedThresholds()).toEqual(OFFLINE_DEFAULT_THRESHOLDS);
  });
});

describe('clearing', () => {
  it('is explicit, and does not happen as a side effect of reading', async () => {
    await logRecEvent({ kind: 'sale', productId: 'p1', at: NOW });
    await readRecEvents();
    expect((await readRecEvents()).length).toBe(1);
    await clearRecLog();
    expect(await readRecEvents()).toEqual([]);
  });
});

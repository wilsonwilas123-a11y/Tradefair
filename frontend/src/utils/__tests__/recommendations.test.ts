/**
 * The offline recommendation maths.
 *
 * These are the rules a trader acts on with no signal — "push this today", "you are running out" — so the
 * tests are the ones that matter if the backend and the handset ever disagree. The decay curve's boundary
 * values, the fourteen-day restock floor from both sides, and the ordering that makes an order beat a view.
 */
import {
  decay, daysBetween, quickSell, feedScore, applyProximity, proximityBand,
  restockReady, belowReorderFrom, thresholdsFrom, resolveQuickSell, resolveRestock, recencyLine,
  OFFLINE_DEFAULT_THRESHOLDS, type RecEvent,
} from '../recommendations';

const DAY = 86_400_000;
const NOW = 1_800_000_000_000;

describe('decay', () => {
  it('halves every half-life, exactly as the spec states it', () => {
    expect(decay(0, 7)).toBe(1);
    expect(decay(7, 7)).toBeCloseTo(0.5, 12);
    expect(decay(14, 7)).toBeCloseTo(0.25, 12);
    expect(decay(21, 7)).toBeCloseTo(0.125, 12);
  });

  it('never becomes a bonus for a device clock that is running fast', () => {
    expect(decay(-3, 7)).toBe(1);
    expect(daysBetween(NOW + 5 * DAY, NOW)).toBeLessThan(0);
  });

  it('returns nothing rather than dividing by a broken half-life', () => {
    expect(decay(3, 0)).toBe(0);
    expect(decay(3, -7)).toBe(0);
    expect(decay(Number.NaN, 7)).toBe(0);
  });
});

describe('quick sell', () => {
  const sale = (productId: string, daysAgo: number, kind: RecEvent['kind'] = 'sale'): RecEvent =>
    ({ kind, productId, at: NOW - daysAgo * DAY });

  it('ranks what the shop actually sold above what it merely showed', () => {
    const ranked = quickSell([sale('rice', 0), sale('rice', 0.5), sale('beans', 0, 'view')],
      OFFLINE_DEFAULT_THRESHOLDS, NOW);
    expect(ranked.map((r) => r.productId)).toEqual(['rice', 'beans']);
    expect(ranked[0].events).toBe(2);
  });

  it('prefers the recent thing over the bigger-but-old thing', () => {
    const ranked = quickSell([sale('old', 20), sale('new', 1)], OFFLINE_DEFAULT_THRESHOLDS, NOW);
    expect(ranked[0].productId).toBe('new');
  });

  it('is empty rather than confident when there is no history', () => {
    expect(quickSell([], OFFLINE_DEFAULT_THRESHOLDS, NOW)).toEqual([]);
  });

  it('drops events for an unknown kind instead of scoring them at zero and listing them', () => {
    const ranked = quickSell(
      [{ kind: 'hover' as never, productId: 'ghost', at: NOW }],
      OFFLINE_DEFAULT_THRESHOLDS, NOW,
    );
    expect(ranked).toEqual([]);
  });

  it('breaks equal scores the same way twice', () => {
    const a = quickSell([sale('zzz', 0), sale('aaa', 0)], OFFLINE_DEFAULT_THRESHOLDS, NOW);
    const b = quickSell([sale('aaa', 0), sale('zzz', 0)], OFFLINE_DEFAULT_THRESHOLDS, NOW);
    expect(a.map((r) => r.productId)).toEqual(b.map((r) => r.productId));
    expect(a.map((r) => r.productId)).toEqual(['aaa', 'zzz']);
  });

  it('honours the limit', () => {
    const many = Array.from({ length: 20 }, (_, i) => sale(`p${i}`, 0));
    expect(quickSell(many, OFFLINE_DEFAULT_THRESHOLDS, NOW, 3).length).toBe(3);
  });

  it('reports the age of the freshest event, which is what the card says out loud', () => {
    const ranked = quickSell([sale('rice', 9), sale('rice', 0.25)], OFFLINE_DEFAULT_THRESHOLDS, NOW);
    expect(ranked[0].lastDaysAgo).toBeCloseTo(0.25, 2);
  });
});

describe('restock floor', () => {
  it('refuses before fourteen days and allows at exactly fourteen', () => {
    const short = restockReady(13.9);
    expect(short.ready).toBe(false);
    expect(short.reason).toContain('day');
    expect(restockReady(14).ready).toBe(true);
    expect(restockReady(40).ready).toBe(true);
  });

  it('refuses when there is no history at all, rather than treating an unknown age as old', () => {
    expect(restockReady(Number.NaN).ready).toBe(false);
    expect(restockReady(-5).ready).toBe(false);
    expect(restockReady(0).ready).toBe(false);
  });

  it('says how much longer is needed', () => {
    // The repo's hand-written jest typings have no `toMatch`, so the patterns are applied directly.
    expect(/10 more days/.test(restockReady(4).reason)).toBe(true);
    expect(/1 more day\b/.test(restockReady(13).reason)).toBe(true);
  });

  const rows = [
    { product_id: 'rice', name: 'Rice 50kg', unit: 'bag', on_hand: 2, reorder_level: 20 },
    { product_id: 'beans', name: 'Beans', unit: 'pc', on_hand: 1, reorder_level: 5 },
    { product_id: 'junk', on_hand: 'oops' },
    null,
  ];

  it('returns nothing when the history floor is not met, even though stock is low', () => {
    expect(belowReorderFrom(rows, 3, OFFLINE_DEFAULT_THRESHOLDS)).toEqual([]);
  });

  it('emptiest first, and unreadable rows skipped instead of guessed at', () => {
    const out = belowReorderFrom(rows, 30, OFFLINE_DEFAULT_THRESHOLDS);
    expect(out.map((r) => r.productId)).toEqual(['beans', 'rice']);
    expect(out[0].reason).toContain('days');
  });
});

describe('feed weighting', () => {
  it('orders by weight then age, so an older order still beats a fresh view', () => {
    const scores = feedScore(
      [
        { kind: 'order', productId: 'a', at: NOW - 14 * DAY },
        { kind: 'view', productId: 'b', at: NOW },
      ],
      OFFLINE_DEFAULT_THRESHOLDS,
      NOW,
    );
    // 12 x 0.5, because the feed half-life is 14 days: an order a fortnight old is worth exactly half a
    // fresh one, and still twelve times a view that happened this second.
    expect(scores.get('a')).toBeCloseTo(6, 6);
    expect(scores.get('b')).toBeCloseTo(1, 6);
  });

  it('sums repeated engagement for the same product', () => {
    const scores = feedScore(
      [
        { kind: 'save', productId: 'a', at: NOW },
        { kind: 'save', productId: 'a', at: NOW - DAY },
      ],
      OFFLINE_DEFAULT_THRESHOLDS,
      NOW,
    );
    expect(scores.get('a')).toBeGreaterThan(4);
  });
});

describe('proximity', () => {
  it('ranks same LGA above same state above anywhere else', () => {
    const buyer = { state: 'Lagos', city: 'Ikeja' };
    expect(proximityBand(buyer, { state: 'Lagos', city: 'Ikeja' }))
      .toBeGreaterThan(proximityBand(buyer, { state: 'Lagos', city: 'Yaba' }));
    expect(proximityBand(buyer, { state: 'Lagos', city: 'Yaba' }))
      .toBeGreaterThan(proximityBand(buyer, { state: 'Kano', city: 'Kano' }));
  });

  it('is neutral for a buyer whose location was never captured', () => {
    expect(proximityBand(null, { state: 'Lagos' })).toBe(1);
    expect(proximityBand({ state: null }, { state: 'Lagos' })).toBe(1);
  });

  it('cannot outvote a real difference in engagement', () => {
    const scores = new Map([['near', 1], ['far', 40]]);
    const scaled = applyProximity(scores, new Map([['near', 1.3], ['far', 0.7]]));
    expect(Math.max(...[...scaled.values()])).toBeCloseTo(28, 6);
    expect(scaled.get('far') ?? 0).toBeGreaterThan(scaled.get('near') ?? 0);
  });
});

describe('thresholds from the server', () => {
  it('falls back field by field when the payload is missing or junk', () => {
    expect(thresholdsFrom(null)).toEqual(OFFLINE_DEFAULT_THRESHOLDS);
    expect(thresholdsFrom({ quicksell_half_life_days: -4 })).toEqual(OFFLINE_DEFAULT_THRESHOLDS);
    expect(thresholdsFrom({ quicksell_half_life_days: 3 }).quicksellHalfLifeDays).toBe(3);
  });

  it('accepts a full payload and keeps every weight the backend sent', () => {
    const cfg = thresholdsFrom({
      quicksell_half_life_days: 10,
      restock_min_history_days: 21,
      feed_half_life_days: 5,
      fallback_window_days: 45,
      weights: { view: 2, save: 3, order: 9, sale: 8 },
    });
    expect(cfg.restockMinHistoryDays).toBe(21);
    expect(cfg.weights).toEqual({ view: 2, save: 3, order: 9, sale: 8 });
  });

  it('carries the same defaults as the backend ships, or the two halves disagree offline', () => {
    expect(OFFLINE_DEFAULT_THRESHOLDS.quicksellHalfLifeDays).toBe(7);
    expect(OFFLINE_DEFAULT_THRESHOLDS.restockMinHistoryDays).toBe(14);
    expect(OFFLINE_DEFAULT_THRESHOLDS.weights.order)
      .toBeGreaterThan(OFFLINE_DEFAULT_THRESHOLDS.weights.sale);
    expect(OFFLINE_DEFAULT_THRESHOLDS.weights.sale)
      .toBeGreaterThan(OFFLINE_DEFAULT_THRESHOLDS.weights.save);
    expect(OFFLINE_DEFAULT_THRESHOLDS.weights.save)
      .toBeGreaterThan(OFFLINE_DEFAULT_THRESHOLDS.weights.view);
  });
});

describe('server vs device', () => {
  const local = [{ productId: 'rice', score: 12, events: 2, lastDaysAgo: 0.1 }];

  it('prefers the server even when it returned nothing but a reason', () => {
    // A server "not enough activity yet" beats a device guess: the handset cannot see the sales recorded
    // on the other phone at the counter, so its list would be confidently incomplete.
    const card = resolveQuickSell({ source: 'fallback', reason: 'Not enough activity on this shop yet.', items: [] }, local);
    expect(card.source).toBe('server');
    expect(card.items).toEqual([]);
    expect(card.reason).toContain('Not enough activity');
  });

  it('falls back to the device log when there was no answer at all', () => {
    const card = resolveQuickSell(null, local, { rice: 'Rice 50kg' });
    expect(card.source).toBe('device');
    expect(card.items[0].name).toBe('Rice 50kg');
    expect(card.reason).toContain('this phone');
  });

  it('says so plainly when neither side has anything', () => {
    const card = resolveQuickSell(null, []);
    expect(card.source).toBe('none');
    expect(card.items).toEqual([]);
  });

  it('labels server restock rows with the ledger numbers, not the model language', () => {
    const card = resolveRestock({
      reason: 'From 90 days of this shop\'s sales.',
      items: [{ product_id: 'rice', name: 'Rice 50kg', on_hand: 2, reorder_level: 20, reason: 'at or under' }],
    }, []);
    expect(card.items[0].detail).toBe('2 left, reorder at 20');
  });

  it('never invents a restock row offline when the history floor is unmet', () => {
    const rows = [{ product_id: 'rice', name: 'Rice', unit: 'bag', on_hand: 1, reorder_level: 20 }];
    const local = belowReorderFrom(rows, 3, OFFLINE_DEFAULT_THRESHOLDS);
    const card = resolveRestock(null, local);
    expect(card.source).toBe('none');
    expect(card.items).toEqual([]);
  });
});

describe('recency words', () => {
  it('rounds to the precision a trader acts on', () => {
    expect(recencyLine(0)).toBe('just now');
    expect(recencyLine(0.5)).toBe('12h ago');
    expect(recencyLine(1 / 24)).toBe('1h ago');
    // Under an hour, the count of minutes is more useful than "0h ago".
    expect(recencyLine(1 / 48)).toBe('minutes ago');
    expect(recencyLine(3)).toBe('3d ago');
    expect(recencyLine(30)).toBe('4w ago');
    expect(recencyLine(Number.NaN)).toBe('just now');
  });
});

/**
 * The recommendation maths, on the handset, with no network.
 *
 * These are the same rules the backend applies (`backend/app/modules/recommendations/scoring.py`), for one
 * reason: the seller's "what should I push today" list has to be there before signal is. A trader in a dead
 * zone who sold six bags of rice an hour ago knows exactly what to restock, and an app that shows them an
 * empty card because it could not reach a server is worse than no card at all.
 *
 * Deliberate asymmetry, stated so nobody "fixes" it: the *backend* is authoritative. The numbers here come
 * from `GET /recommendations/config` when it can be reached, and the defaults below are only what the app
 * uses before it has ever fetched them. If the two diverge because an operator retuned a threshold, the
 * offline list is briefly stale and the next online load corrects it — which is the right way round.
 *
 * Pure, and taking `now` as an argument, so every rule here can be asserted the way the backend's are.
 */

export type RecKind = 'view' | 'save' | 'order' | 'sale';

export interface RecEvent {
  kind: RecKind;
  productId: string;
  /** Epoch ms. From the device clock, which is why `clampOccurredAt` exists in the outbox. */
  at: number;
  quantity?: number;
}

export interface RecThresholds {
  quicksellHalfLifeDays: number;
  restockMinHistoryDays: number;
  weights: Record<RecKind, number>;
  feedHalfLifeDays: number;
  fallbackWindowDays: number;
}

/**
 * Mirrors the shipped backend defaults (`REC_QUICKSELL_HALF_LIFE_DAYS` etc.). Not a second source of
 * truth to be tuned: change the backend and the app follows on its next online load. Kept because a
 * first launch in a dead zone still needs a number to score against.
 */
export const OFFLINE_DEFAULT_THRESHOLDS: RecThresholds = {
  quicksellHalfLifeDays: 7,
  restockMinHistoryDays: 14,
  weights: { view: 1, save: 4, order: 12, sale: 10 },
  feedHalfLifeDays: 14,
  fallbackWindowDays: 30,
};

const DAY_MS = 86_400_000;

export function daysBetween(at: number, now: number): number {
  if (!Number.isFinite(at) || !Number.isFinite(now)) return 0;
  return (now - at) / DAY_MS;
}

/** `0.5 ** (days / halfLife)`. Half as suggestive every half-life. */
export function decay(daysAgo: number, halfLifeDays: number): number {
  if (!Number.isFinite(daysAgo) || halfLifeDays <= 0) return 0;
  if (daysAgo <= 0) return 1;
  return 0.5 ** (daysAgo / halfLifeDays);
}

export interface ScoredProduct {
  productId: string;
  score: number;
  events: number;
  /** Days since the most recent event, so a screen can say "sold 2 hours ago". */
  lastDaysAgo: number;
}

/**
 * Rank a shop's own recent activity.
 *
 * Only the shop's events belong here: being told "rice, because you sold rice" is a claim the trader can
 * check. Products with no positive contribution are dropped rather than listed at zero, because a card
 * reading "nothing, score 0" is noise that looks like data.
 */
export function quickSell(
  events: RecEvent[],
  thresholds: RecThresholds = OFFLINE_DEFAULT_THRESHOLDS,
  now = Date.now(),
  limit = 8,
): ScoredProduct[] {
  const halfLife = thresholds.quicksellHalfLifeDays;
  const totals = new Map<string, { score: number; events: number; lastDaysAgo: number }>();
  for (const event of events) {
    if (!event.productId || !thresholds.weights[event.kind]) continue;
    const daysAgo = daysBetween(event.at, now);
    const contribution = thresholds.weights[event.kind] * decay(daysAgo, halfLife);
    if (contribution <= 0) continue;
    const current = totals.get(event.productId);
    totals.set(event.productId, {
      score: (current?.score ?? 0) + contribution,
      events: (current?.events ?? 0) + 1,
      lastDaysAgo: current ? Math.min(current.lastDaysAgo, daysAgo) : daysAgo,
    });
  }
  return [...totals.entries()]
    // Equal scores fall back to the product id, so the list does not reshuffle between renders for a
    // reason nobody can see.
    .sort((a, b) => b[1].score - a[1].score || (a[0] < b[0] ? -1 : 1))
    .slice(0, Math.max(limit, 0))
    .map(([productId, v]) => ({
      productId,
      score: Math.round(v.score * 10000) / 10000,
      events: v.events,
      lastDaysAgo: Math.round(v.lastDaysAgo * 100) / 100,
    }));
}

/**
 * Can a restock warning be trusted yet?
 *
 * Fourteen days of sales history is the floor, and this is the offline half of enforcing it: the device's
 * own log can be shorter than the truth (a sale recorded on another handset is not here), so the client may
 * *refuse* to warn early but must never warn where the server would not. `oldestEventDaysAgo` is therefore
 * the only input the floor is measured against, and a list that starts today says "not yet" every time.
 */
export function restockReady(
  oldestEventDaysAgo: number,
  thresholds: RecThresholds = OFFLINE_DEFAULT_THRESHOLDS,
): { ready: boolean; reason: string } {
  const floor = thresholds.restockMinHistoryDays;
  if (!Number.isFinite(oldestEventDaysAgo) || oldestEventDaysAgo < floor) {
    const shortfall = Number.isFinite(oldestEventDaysAgo) ? Math.ceil(floor - oldestEventDaysAgo) : floor;
    return {
      ready: false,
      reason: `Needs about ${shortfall} more day${shortfall === 1 ? '' : 's'} of sales history before a restock warning would be trustworthy.`,
    };
  }
  return { ready: true, reason: `From ${Math.floor(oldestEventDaysAgo)} days of this shop's sales.` };
}

/**
 * Products under their reorder level, from the cached dashboard the app already keeps.
 *
 * The shape comes straight from `GET /dashboard` (and the same `_below_reorder_level` the backend's restock
 * scorer calls), so an offline warning and an online one are the same computation over the same numbers.
 * Sorted by on-hand ascending: the emptiest thing first is what a trader acts on.
 */
export function belowReorderFrom(
  rows: unknown[],
  oldestSaleDaysAgo: number,
  thresholds: RecThresholds = OFFLINE_DEFAULT_THRESHOLDS,
): { productId: string; name: string; unit: string; onHand: number; reorderLevel: number; reason: string }[] {
  // The floor is checked here rather than left to the caller, because this is the path that runs with no
  // server to catch the mistake. Passing the age in as an argument (instead of a boolean) is what stops a
  // screen from asserting "history is long enough" because it forgot to look.
  const gate = restockReady(oldestSaleDaysAgo, thresholds);
  if (!gate.ready) return [];
  const out = [];
  for (const raw of rows ?? []) {
    if (!raw || typeof raw !== 'object') continue;
    const row = raw as Record<string, unknown>;
    const productId = typeof row.product_id === 'string' ? row.product_id : null;
    const onHand = typeof row.on_hand === 'number' ? row.on_hand : Number(row.on_hand);
    const level = typeof row.reorder_level === 'number' ? row.reorder_level : Number(row.reorder_level);
    if (!productId || !Number.isFinite(onHand) || !Number.isFinite(level)) continue;
    out.push({
      productId,
      name: typeof row.name === 'string' ? row.name : 'Item',
      unit: typeof row.unit === 'string' ? row.unit : '',
      onHand,
      reorderLevel: level,
      reason: gate.reason,
    });
  }
  return out.sort((a, b) => a.onHand - b.onHand);
}

/** Weighted, faded, then nudged by how near the seller is. Same order of operations as the backend. */
export function feedScore(
  events: RecEvent[],
  thresholds: RecThresholds = OFFLINE_DEFAULT_THRESHOLDS,
  now = Date.now(),
): Map<string, number> {
  const out = new Map<string, number>();
  for (const event of events) {
    const weight = thresholds.weights[event.kind] ?? 0;
    if (weight <= 0) continue;
    const value = weight * decay(daysBetween(event.at, now), thresholds.feedHalfLifeDays);
    out.set(event.productId, (out.get(event.productId) ?? 0) + value);
  }
  return out;
}

export function applyProximity(scores: Map<string, number>, bands: Map<string, number>): Map<string, number> {
  return new Map([...scores].map(([id, score]) => [id, score * (bands.get(id) ?? 1)]));
}

/**
 * How near a shop is, from the only place data the app has: state and LGA.
 *
 * A buyer with no known location is neutral (1.0), not distant. Treating "we never asked" as "far away"
 * would empty the feed for every new account, which is the more damaging mistake of the two.
 */
export function proximityBand(
  buyer: { state?: string | null; city?: string | null } | null,
  seller: { state?: string | null; city?: string | null },
): number {
  if (!buyer || !buyer.state) return 1;
  const bState = String(buyer.state).toLowerCase();
  const sState = String(seller.state ?? '').toLowerCase();
  if (bState !== sState) return 0.7;
  const bCity = String(buyer.city ?? '').toLowerCase();
  const sCity = String(seller.city ?? '').toLowerCase();
  if (bCity && sCity && bCity === sCity) return 1.3;
  return 1.1;
}

/** Thresholds as the API sends them, normalised. Unknown keys are ignored rather than trusted. */
export function thresholdsFrom(raw: unknown): RecThresholds {
  const fallback = OFFLINE_DEFAULT_THRESHOLDS;
  if (!raw || typeof raw !== 'object') return fallback;
  const r = raw as Record<string, unknown>;
  const num = (value: unknown, or: number): number =>
    typeof value === 'number' && Number.isFinite(value) && value > 0 ? value : or;
  const weightsRaw = (r.weights ?? {}) as Record<string, unknown>;
  const weight = (kind: RecKind, or: number): number => num(weightsRaw[kind], or);
  return {
    quicksellHalfLifeDays: num(r.quicksell_half_life_days, fallback.quicksellHalfLifeDays),
    restockMinHistoryDays: num(r.restock_min_history_days, fallback.restockMinHistoryDays),
    feedHalfLifeDays: num(r.feed_half_life_days, fallback.feedHalfLifeDays),
    fallbackWindowDays: num(r.fallback_window_days, fallback.fallbackWindowDays),
    weights: {
      view: weight('view', fallback.weights.view),
      save: weight('save', fallback.weights.save),
      order: weight('order', fallback.weights.order),
      sale: weight('sale', fallback.weights.sale),
    },
  };
}

/**
 * What a screen shows, and which half of the app decided it.
 *
 * `source` is not decoration. A list the server produced reflects every device and the full history; a
 * list the handset built itself reflects only what was tapped on *this* phone. Saying which one is
 * happening is the difference between a useful estimate and a confident wrong answer, and it is the same
 * rule the offline dashboard already follows with its "2 hours ago" label.
 */
export interface SuggestionItem {
  productId: string;
  name: string | null;
  /** Short human line under the name: "sold 2h ago", "2 left, reorder at 20". */
  detail: string;
}

export interface SuggestionCard {
  source: 'server' | 'device' | 'none';
  reason: string;
  items: SuggestionItem[];
}

/**
 * Prefer the server's list; fall back to the device's own log.
 *
 * A server answer that came back *empty with a reason* is still an answer, and is preferred over a
 * device guess: "not enough activity yet" from the authoritative side beats a local list built from one
 * phone's taps, because the local view cannot see the sales recorded at the counter on another handset.
 */
export function resolveQuickSell(
  server: { source: string; reason: string; items: { product_id: string; name: string | null; last_days_ago: number }[] } | null,
  local: ScoredProduct[],
  labels: Record<string, string> = {},
): SuggestionCard {
  if (server) {
    return {
      source: 'server',
      reason: server.reason,
      items: server.items.map((item) => ({
        productId: item.product_id,
        name: item.name ?? labels[item.product_id] ?? null,
        detail: recencyLine(item.last_days_ago),
      })),
    };
  }
  if (!local.length) return { source: 'none', reason: 'No activity recorded on this device yet.', items: [] };
  return {
    source: 'device',
    reason: 'From what you recorded on this phone. Other devices are not included.',
    items: local.map((item) => ({
      productId: item.productId,
      name: labels[item.productId] ?? null,
      detail: `${item.events}${item.events === 1 ? ' event' : ' events'} · ${recencyLine(item.lastDaysAgo)}`,
    })),
  };
}

/** Restock has one extra rule: the fourteen-day floor applies to the device path too, and is enforced
 * inside `belowReorderFrom`, so a caller passing `null` for the server answer cannot skip it. */
export function resolveRestock(
  server: { reason: string; items: { product_id: string; name: string | null; on_hand: number | null; reorder_level: number | null; reason: string }[] } | null,
  local: { productId: string; name: string; unit: string; onHand: number; reorderLevel: number; reason: string }[],
): SuggestionCard {
  if (server) {
    return {
      source: 'server',
      reason: server.reason,
      items: server.items.map((item) => ({
        productId: item.product_id,
        name: item.name,
        detail: item.on_hand === null || item.reorder_level === null
          ? item.reason
          : `${item.on_hand}${item.reorder_level ? ` left, reorder at ${item.reorder_level}` : ''}`,
      })),
    };
  }
  if (!local.length) {
    return { source: 'none', reason: 'Nothing is under its reorder level on this device.', items: [] };
  }
  return {
    source: 'device',
    reason: 'From the stock numbers saved on this phone.',
    items: local.map((row) => ({
      productId: row.productId,
      name: row.name,
      detail: `${row.onHand} ${row.unit} left, reorder at ${row.reorderLevel}`,
    })),
  };
}

/** "just now" / "2h ago" / "3d ago". The precision a trader acts on, not a timestamp. */
export function recencyLine(daysAgo: number): string {
  if (!Number.isFinite(daysAgo) || daysAgo <= 0) return 'just now';
  if (daysAgo < 1 / 24) return 'minutes ago';
  if (daysAgo < 1) return `${Math.round(daysAgo * 24)}h ago`;
  if (daysAgo < 14) return `${Math.round(daysAgo)}d ago`;
  return `${Math.round(daysAgo / 7)}w ago`;
}

/**
 * The reasoning behind the market-intelligence screen, kept out of the component so it can be tested
 * the way `utils/delivery.ts` and `utils/calculator.ts` are.
 *
 * This module decides what the trader is told about the *quality* of a number, which is the part that
 * is easy to get wrong and hard to notice: a median over one report is rendered identically to a
 * median over forty, and a price from three months ago looks current unless something says otherwise.
 * The backend supplies `reports`, `confidence` and its `assumptions`; turning those into honest
 * sentences is this file's job.
 */
import type { MarketIntelResult, MarketIntelRow } from '../services/api';
import { parseNaira } from './format';

const DAY_MS = 86_400_000;

/**
 * Parse a naira amount typed by hand into minor units.
 *
 * `parseNaira` returns 0 for anything unparsable, which is fine for a sale line where an empty field
 * is simply skipped, and wrong for a price report: 0 would be sent as a real price and would drag a
 * market's median down. So this returns null instead, and the caller must refuse to submit it.
 */
export function nairaInputToMinor(input: string): number | null {
  if (!input || !input.trim()) return null;
  const value = parseNaira(input);
  if (!Number.isFinite(value) || value <= 0) return null;
  const minor = Math.round(value * 100);
  return minor > 0 ? minor : null;
}

/** How many days old a report is, from an ISO timestamp; null when the timestamp is unusable. */
export function reportAgeDays(iso: string, now: number = Date.now()): number | null {
  const at = Date.parse(iso);
  if (!Number.isFinite(at)) return null;
  return Math.max(0, Math.floor((now - at) / DAY_MS));
}

export function ageLabel(days: number | null): string {
  if (days === null) return 'date unknown';
  if (days === 0) return 'today';
  if (days === 1) return 'yesterday';
  return `${days} days ago`;
}

/**
 * What a confidence label rests on, in words the trader can act on.
 *
 * "low" alone is not a reason to distrust a price; "one report, from yesterday" is. Singular and
 * plural matter here because a seeded or brand-new market usually has exactly one.
 */
export function evidenceLabel(row: Pick<MarketIntelRow, 'reports' | 'confidence'>, age: number | null): string {
  const count = `${row.reports} report${row.reports === 1 ? '' : 's'}`;
  return `${count}, ${ageLabel(age)}`;
}

/**
 * The reason a ranked list came back empty, stated differently depending on which kind of nothing it
 * is. "No results" would be a dead end in both cases, and only one of them is fixable by the trader.
 */
export function emptyReason(
  result: { markets: unknown[] } | null,
  context: { product: string; marketsListed: number | null; maxAgeDays: number },
): string {
  if (result && result.markets.length > 0) return '';
  if (context.marketsListed === 0) {
    return 'No markets are listed for this area yet. Prices start appearing once markets are added by the TradeFair team or by traders who report them.';
  }
  if (context.marketsListed === null) {
    return `No reported price for ${context.product} in the last ${context.maxAgeDays} days.`;
  }
  return `No trader has reported ${context.product} in the last ${context.maxAgeDays} days, so there is nothing to rank. Be the first: report a price from a market you visited.`;
}

/**
 * The endpoint's assumptions as one sentence.
 *
 * Shown on every result: the ranking includes a 1.3 road factor and counts the return leg, so a far
 * cheap market can legitimately lose to a near expensive one. Without this line the list reads like a
 * quotation rather than an estimate built from somebody else's price and a straight-line distance.
 */
export function assumptionsLine(result: MarketIntelResult): string {
  const a = result.assumptions;
  const bits = [
    `prices from the last ${a.max_age_days} days`,
    `road factor ×${a.road_factor}`,
    a.round_trip ? 'return journey counted' : 'one-way counted',
  ];
  if (result.transport_included) bits.push('fuel at the rate you entered');
  return `Estimated from ${bits.join(', ')}. Not a quotation — confirm before you travel.`;
}

/** The spread the trader is being offered, or null when there is nothing to compare. */
export function spreadPct(rows: Pick<MarketIntelRow, 'landed_cost_minor'>[]): number | null {
  if (rows.length < 2) return null;
  const costs = rows.map((r) => r.landed_cost_minor).filter((c) => c > 0);
  if (costs.length < 2) return null;
  const low = Math.min(...costs);
  const high = Math.max(...costs);
  if (low === high) return 0;
  return Math.round(((high - low) / high) * 100);
}

/**
 * Whether to warn that a market's ranking rests on data the backend has already accepted as in-date.
 * `max_age_days` defaults to 30 and a food price in Nigeria moves fast, so the middle of the window is
 * where a trader should start hearing "this may be stale".
 */
export function isAging(age: number | null, maxAgeDays: number): boolean {
  if (age === null) return true;
  return age > Math.max(3, Math.floor(maxAgeDays / 2));
}

/** Sort helper for the market picker on the report form: alphabetical, and stable across renders. */
export function byName<T extends { name: string }>(rows: T[]): T[] {
  return [...rows].sort((a, b) => a.name.localeCompare(b.name, 'en', { sensitivity: 'base' }));
}

/**
 * The areas worth offering as a filter, alphabetically, from the markets the backend actually listed.
 * Derived rather than taken from the app's static `allStates` list, because a filter that offers a
 * state with no markets is how a trader concludes the feature is broken.
 */
export function areaOptions(markets: { state: string }[] | null): string[] {
  if (!markets) return [];
  return [...new Set(markets.map((m) => m.state).filter(Boolean))].sort((a, b) => a.localeCompare(b, 'en'));
}

/**
 * Split a market's returned reports into the ones that are exactly this product and the ones that only
 * mention it.
 *
 * The two market-intelligence endpoints do not filter the same way, which is invisible unless someone
 * says so: the ranking matches `product_key` **exactly**, while `GET /markets/{id}/prices` uses
 * `like_pattern`, i.e. `%rice 50kg%`. So asking for "Rice 50kg" also returns "Rice 50kg Local". Showing
 * that second price in the same list, under a heading that says "Rice 50kg", invites a trader to read
 * the price of a different bag. Exact rows are listed; the rest are counted and named.
 */
export function partitionReports<T extends { product: string }>(rows: T[], product: string): {
  exact: T[];
  other: T[];
} {
  const wanted = product.trim().toLowerCase();
  const exact: T[] = [];
  const other: T[] = [];
  for (const r of rows) {
    (r.product.trim().toLowerCase() === wanted ? exact : other).push(r);
  }
  return { exact, other };
}

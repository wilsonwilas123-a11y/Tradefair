/**
 * The device's own recommendation event log.
 *
 * Why this exists separately from the outbox: the outbox is a queue — items leave it once the server has
 * them — while the quick-sell list needs a *history* that survives being synced. A trader who sold ten bags
 * this morning wants them ranked for the rest of the week, not until the upload finishes. Reusing the outbox
 * would mean a "sale" stops influencing the list the moment it reaches the server, which is exactly backwards.
 *
 * Bounded, because it lives in AsyncStorage next to everything else on a cheap handset: the newest N events
 * are kept and older ones are dropped. Dropping old events only affects the tail of a decay-weighted list,
 * which is the part the curve had nearly zeroed anyway.
 *
 * What this is NOT: a cache of business data. Only product ids, a kind, a timestamp and a quantity. No
 * prices, no customer names, no receipt numbers — a log that leaves a shop can be deleted without anyone
 * losing a record of money, and that is the property that makes it safe to keep at all.
 */
import { readJson, removeKeys, writeJson } from './storage';
import type { RecEvent, RecKind, RecThresholds } from '../utils/recommendations';
import { OFFLINE_DEFAULT_THRESHOLDS } from '../utils/recommendations';

const EVENTS_KEY = 'tf:rec:events';
const THRESHOLDS_KEY = 'tf:rec:thresholds';

/** ~300 events is a few days of one shop's taps; the decay curve ignores anything older than that anyway. */
export const MAX_LOGGED_EVENTS = 300;

const KINDS: RecKind[] = ['view', 'save', 'order', 'sale'];

let memory: RecEvent[] | null = null;

async function load(): Promise<RecEvent[]> {
  if (memory) return memory;
  const { value: stored, failed } = await readJson<unknown>(EVENTS_KEY, []);
  // A *failed* read is not an empty log. Returning the empty fallback here would let one flaky read
  // rewrite storage as empty on the next append and quietly erase the shop's history, so the mirror stays
  // null and the caller simply scores what it cannot see as nothing.
  if (failed) return [];
  memory = Array.isArray(stored) ? stored.filter(isRecEvent) : [];
  return memory;
}

function isRecEvent(value: unknown): value is RecEvent {
  if (!value || typeof value !== 'object') return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.productId === 'string' &&
    // An event with no product cannot be attributed to anything: it would be counted, ranked as nothing
    // and never deletable. Refusing it at the door is cheaper than filtering it at every read.
    v.productId.trim().length > 0 &&
    typeof v.at === 'number' &&
    Number.isFinite(v.at) &&
    KINDS.includes(v.kind as RecKind)
  );
}

/**
 * Append one event. Returns false when the device refused the write — a log that silently loses entries
 * would make the offline list look authoritative while being incomplete, which is the failure this whole
 * module was built to avoid.
 */
export async function logRecEvent(event: RecEvent): Promise<boolean> {
  if (!isRecEvent(event)) return false;
  const events = await load();
  const next = [...events, event].slice(-MAX_LOGGED_EVENTS);
  const ok = await writeJson(EVENTS_KEY, next);
  if (ok) memory = next;
  return ok;
}

/** Events on the device, newest last. `withinDays` is the scorer's window, applied here so a screen
 * cannot accidentally rank a year of history as if it were a week. */
export async function readRecEvents(options?: { withinDays?: number }, now = Date.now()): Promise<RecEvent[]> {
  const events = await load();
  const window = options?.withinDays;
  if (!window || window <= 0) return events;
  const cutoff = now - window * 86_400_000;
  return events.filter((e) => e.at >= cutoff);
}

/** Oldest event's age in days, or `null` when there is nothing to measure. The restock floor reads this. */
export async function oldestEventDaysAgo(now = Date.now()): Promise<number | null> {
  const events = await load();
  if (!events.length) return null;
  const oldest = Math.min(...events.map((e) => e.at));
  return (now - oldest) / 86_400_000;
}

/**
 * Forget the log: drop the key *and* the mirror, so the next read goes back to the device.
 *
 * Used when a shop is deleted, never by a logout path — the log is a hint list, not a credential, and
 * keeping it costs nothing. Nulling the mirror rather than assigning `[]` matters for tests too: an
 * in-memory empty array would hide whatever is actually stored, so a corrupt-entry test would pass
 * without ever reading the corrupt entry.
 */
export async function clearRecLog(): Promise<void> {
  memory = null;
  await removeKeys([EVENTS_KEY]);
}

/** The thresholds the backend last supplied, so the offline scorer uses the operator's numbers. */
export async function rememberThresholds(raw: unknown): Promise<RecThresholds> {
  const parsed = (raw && typeof raw === 'object' ? raw : {}) as Record<string, unknown>;
  const next: RecThresholds = {
    quicksellHalfLifeDays: numberOr(parsed.quicksell_half_life_days, OFFLINE_DEFAULT_THRESHOLDS.quicksellHalfLifeDays),
    restockMinHistoryDays: numberOr(parsed.restock_min_history_days, OFFLINE_DEFAULT_THRESHOLDS.restockMinHistoryDays),
    feedHalfLifeDays: numberOr(parsed.feed_half_life_days, OFFLINE_DEFAULT_THRESHOLDS.feedHalfLifeDays),
    fallbackWindowDays: numberOr(parsed.fallback_window_days, OFFLINE_DEFAULT_THRESHOLDS.fallbackWindowDays),
    weights: {
      view: numberOr((parsed.weights as Record<string, unknown> | undefined)?.view, OFFLINE_DEFAULT_THRESHOLDS.weights.view),
      save: numberOr((parsed.weights as Record<string, unknown> | undefined)?.save, OFFLINE_DEFAULT_THRESHOLDS.weights.save),
      order: numberOr((parsed.weights as Record<string, unknown> | undefined)?.order, OFFLINE_DEFAULT_THRESHOLDS.weights.order),
      sale: numberOr((parsed.weights as Record<string, unknown> | undefined)?.sale, OFFLINE_DEFAULT_THRESHOLDS.weights.sale),
    },
  };
  await writeJson(THRESHOLDS_KEY, next);
  return next;
}

export async function cachedThresholds(): Promise<RecThresholds> {
  const { value: stored } = await readJson<RecThresholds | null>(THRESHOLDS_KEY, null);
  return stored && stored.weights ? stored : OFFLINE_DEFAULT_THRESHOLDS;
}

function numberOr(value: unknown, or: number): number {
  return typeof value === 'number' && Number.isFinite(value) && value > 0 ? value : or;
}

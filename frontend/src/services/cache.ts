/**
 * Read-through cache for the data a trader needs when there is no network.
 *
 * The rule that makes this safe: a cached value is only handed back when the network gave up, and
 * every caller gets `staleAt` with it so the screen can say how old the numbers are. A cached stock
 * level presented as current is how a shop double-sells a bag of rice, so `staleAt` is part of the
 * return type rather than something a caller may remember to show.
 *
 * The other half of that rule: a refusal is not a failure. When the server answers 403 or 404 the
 * cache is dropped rather than shown — see `readThrough`.
 *
 * Nothing here is secret: the keys are catalogue and summary data for the signed-in business. Tokens
 * stay in SecureStore, which is why this module imports AsyncStorage and nothing imports it.
 */
import { currentStore, readJson, removeKeys, writeJson } from './storage';
import { stalenessLabel } from '../utils/outbox';

export interface Cached<T> {
  value: T;
  fetchedAt: number;
}

export interface ReadResult<T> {
  value: T | null;
  /** Set when this came from the device rather than the server. */
  staleAt: number | null;
  fromCache: boolean;
  /** Words for the UI: "2 hours ago". Null when the value is live. */
  staleness: string | null;
}

const key = (name: string, scope: string) => `tf:cache:${name}:${scope}`;

export async function put<T>(name: string, scope: string, value: T): Promise<void> {
  await writeJson(key(name, scope), { value, fetchedAt: Date.now() } satisfies Cached<T>);
}

export async function get<T>(name: string, scope: string, fallback: T): Promise<ReadResult<T>> {
  const { value } = await readJson<Cached<T> | null>(key(name, scope), null);
  if (!value || typeof value !== 'object' || !('value' in value)) {
    return { value: fallback, staleAt: null, fromCache: false, staleness: null };
  }
  const staleAt = value.fetchedAt;
  return { value: value.value, staleAt, fromCache: true, staleness: stalenessLabel(staleAt, Date.now()) };
}

/**
 * Either the live answer, or the last one we have, or nothing. Never a silent lie.
 *
 * `refused` distinguishes "the server said no" from "the server never answered", because the caller
 * has to behave differently: one is a fact about the trader's access, the other is a fact about the
 * network. Returning the same shape for both is how a screen ends up showing yesterday's stock to
 * someone whose access was revoked this morning.
 */
export async function readThrough<T, R extends { success: boolean; data?: T; status?: number }>(
  name: string,
  scope: string,
  fallback: T,
  fetcher: () => Promise<R>,
): Promise<ReadResult<T> & { live: boolean; refused: boolean }> {
  const res = await fetcher();
  if (res.success && res.data !== undefined) {
    await put(name, scope, res.data);
    return { value: res.data, staleAt: null, fromCache: false, staleness: null, live: true, refused: false };
  }
  if (res.status !== undefined) {
    // A response arrived and said no. That is an answer, not a missing network: hand back nothing,
    // and never serve the cached copy over it.
    return { value: fallback, staleAt: null, fromCache: false, staleness: null, live: false, refused: true };
  }
  const cached = await get<T>(name, scope, fallback);
  return { ...cached, live: false, refused: false };
}

/**
 * Drop one entry. The sync feed uses this when the server says the cached copy
 * is no longer the truth: the next read must go to the network (or honestly
 * report nothing cached offline) rather than serve numbers we know moved.
 */
export async function invalidate(name: string, scope: string): Promise<void> {
  await writeJson(key(name, scope), null);
}

/**
 * Drop every entry whose scope starts with `scopePrefix` — for day-scoped
 * keys like `dashboard:<business>:<day>`, where the caller knows the business
 * but not which days are cached. Needs a store that can list keys (AsyncStorage
 * can, via the seam's adapter); without one this is a no-op rather than a guess
 * at key names, and the stale entry simply ages out through `readThrough`.
 * Returns how many entries were dropped.
 */
export async function invalidateScopePrefix(name: string, scopePrefix: string): Promise<number> {
  const store = currentStore();
  if (!store.listKeys) return 0;
  const prefix = key(name, scopePrefix);
  let keys: string[];
  try {
    keys = (await store.listKeys()).filter((k) => k.startsWith(prefix));
  } catch {
    return 0; // a store that cannot list cannot invalidate; never throw into a refresh path
  }
  await removeKeys(keys);
  return keys.length;
}

export async function clearBusiness(scope: string): Promise<void> {
  // Only used on sign-out. Entries are keyed by business, so this drops that business's data.
  for (const name of ['products', 'dashboard', 'debts', 'orders', 'deliveries', 'consents']) {
    await writeJson(key(name, scope), null);
  }
}

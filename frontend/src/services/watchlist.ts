/**
 * Saved items / price watchlist (Stitch #26) — the on-device plug.
 *
 * There is no watchlist endpoint on the backend yet, so saved listings live on
 * this device through the shared storage seam (`services/storage.ts`). Each
 * entry snapshots the price at save time; the Saved screen then re-reads the
 * live listing and compares, which is what makes a "price drop" claim honest.
 *
 * Plug swap path (documented in docs/FRONTEND_BACKEND_PLUGS.md): when the
 * backend grows `GET/POST/DELETE /me/watchlist`, replace the bodies of
 * `loadWatchlist` / `toggleSaved` / `removeSaved` with `apiService` calls
 * returning this same `SavedListing[]` shape. Screens must not change.
 */
import { readJson, writeJson } from './storage';

export interface SavedListing {
  listing_id: string;
  name: string;
  seller_name: string | null;
  /** Price in kobo when the buyer saved it; null when the listing had no price. */
  saved_price_minor: number | null;
  saved_at: string;
}

const STORAGE_KEY = 'tradefair_watchlist_v1';

/** Defensive parse: storage is user-device state, so anything unexpected is dropped, never thrown. */
export function parseSavedListings(value: unknown): SavedListing[] {
  if (!Array.isArray(value)) return [];
  const out: SavedListing[] = [];
  for (const raw of value) {
    if (!raw || typeof raw !== 'object') continue;
    const r = raw as Record<string, unknown>;
    if (typeof r.listing_id !== 'string' || !r.listing_id) continue;
    out.push({
      listing_id: r.listing_id,
      name: typeof r.name === 'string' && r.name ? r.name : 'Saved item',
      seller_name: typeof r.seller_name === 'string' ? r.seller_name : null,
      saved_price_minor:
        typeof r.saved_price_minor === 'number' && Number.isFinite(r.saved_price_minor)
          ? r.saved_price_minor
          : null,
      saved_at: typeof r.saved_at === 'string' ? r.saved_at : '',
    });
  }
  return out;
}

export async function loadWatchlist(): Promise<SavedListing[]> {
  const { value } = await readJson<unknown>(STORAGE_KEY, []);
  return parseSavedListings(value);
}

export function isSaved(list: SavedListing[], listingId: string): boolean {
  return list.some((item) => item.listing_id === listingId);
}

async function persist(list: SavedListing[]): Promise<SavedListing[]> {
  await writeJson(STORAGE_KEY, list);
  return list;
}

/** Saves if absent, removes if present. Returns the new list so callers need no second read. */
export async function toggleSaved(entry: SavedListing): Promise<SavedListing[]> {
  const current = await loadWatchlist();
  if (isSaved(current, entry.listing_id)) {
    return persist(current.filter((item) => item.listing_id !== entry.listing_id));
  }
  return persist([entry, ...current]);
}

export async function removeSaved(listingId: string): Promise<SavedListing[]> {
  const current = await loadWatchlist();
  return persist(current.filter((item) => item.listing_id !== listingId));
}

/**
 * The only "price drop" this app is allowed to claim: live price, compared with
 * the price snapshot from save time, both from real data. `pct` is rounded to a
 * whole percent for display; `savingMinor` stays exact.
 */
export function priceDrop(
  saved: SavedListing,
  livePriceMinor: number | null | undefined,
): { dropped: boolean; pct: number; savingMinor: number } {
  if (
    saved.saved_price_minor == null ||
    livePriceMinor == null ||
    saved.saved_price_minor <= 0 ||
    livePriceMinor >= saved.saved_price_minor
  ) {
    return { dropped: false, pct: 0, savingMinor: 0 };
  }
  const savingMinor = saved.saved_price_minor - livePriceMinor;
  return {
    dropped: true,
    pct: Math.round((savingMinor / saved.saved_price_minor) * 100),
    savingMinor,
  };
}

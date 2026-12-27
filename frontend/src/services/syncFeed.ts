/**
 * The pull half of offline sync (Stage 6): consume `GET /businesses/{id}/sync/changes`.
 *
 * The write half is the outbox (queued sales/orders replay against
 * `client_reference`-idempotent routes). This half answers the mirror question on
 * reconnect or pull-to-refresh: what did the server learn while this device was
 * away — another device's sales, a manager's stock receive, a void — so cached
 * reads can be dropped before they are presented as current. It never fetches
 * the replacement data itself: invalidating the cache makes the next
 * `readThrough` go to the network, which is the only place fresh numbers may
 * come from (see docs/OFFLINE_SYNC.md for the protocol this implements).
 *
 * Cursor discipline, the part that must not be improvised:
 *  - The stored cursor advances only after a page's invalidations were applied.
 *    A transport failure mid-pull leaves the stored cursor where it was, so the
 *    partly-pulled pages are re-delivered next time and re-invalidated — dropping
 *    a cache entry twice is harmless, skipping a change is not.
 *  - A 422 means the stored cursor is unusable (corrupt, or minted under
 *    different rules). Restart once from no cursor; never try to repair one.
 *  - A 403/404 means access itself changed. The cursor is cleared and nothing is
 *    invalidated from later pages: the caller behaves as `readThrough`'s refusal
 *    path already does — yesterday's numbers stop being shown.
 *
 * The cursor is scoped per business + account scope + branch pin, like the
 * outbox entries: a cursor minted for an unpinned owner must not resume a
 * stall-pinned clerk's movements stream (the server filters that stream by pin).
 */
import { invalidate, invalidateScopePrefix } from './cache';
import { readJson, writeJson } from './storage';

export interface SyncAuditEvent {
  id: string;
  entity_type: string;
  entity_id: string;
  action: string;
  reason?: string | null;
  actor_id?: string | null;
  actor_label?: string | null;
  detail?: Record<string, unknown> | null;
  created_at: string;
}

export interface SyncStockMovement {
  id: string;
  product_id: string;
  branch_id: string;
  kind: string;
  quantity: number;
  reference_type?: string | null;
  reference_id?: string | null;
  occurred_at: string;
  created_at: string;
}

export interface SyncChangesPage {
  audit_events: SyncAuditEvent[];
  stock_movements: SyncStockMovement[];
  next_cursor: string;
  has_more: boolean;
}

/** Structural twin of the api service's response shape — keeps this module importable without the api singleton. */
export interface SyncFetchResult {
  success: boolean;
  data?: SyncChangesPage;
  status?: number;
}

export type SyncChangesFetcher = (
  businessId: string,
  cursor: string | undefined,
  limit: number,
) => Promise<SyncFetchResult>;

export type SyncPullStatus = 'ok' | 'partial' | 'deferred' | 'refused';

export interface SyncPullResult {
  status: SyncPullStatus;
  /** Pages successfully fetched this pull. */
  pages: number;
  auditEvents: number;
  stockMovements: number;
  /** Cache names dropped because the feed said they moved. */
  invalidated: string[];
  /** True when a stored cursor proved unusable (422) and the pull restarted from scratch. */
  restarted: boolean;
  /** Whether this pull's progress was persisted as the stored cursor. False on deferred/refused. */
  cursorStored: boolean;
}

export interface PullChangesOptions {
  /** Account discriminator for the cursor key (the signed-in user's id scope). */
  scope: string;
  /** The caller's branch pin, when known. Part of the cursor key — see header. */
  branchPin?: string | null;
  fetcher: SyncChangesFetcher;
  /** Rows per stream per page. Default 100 (server max 500). */
  limit?: number;
  /** Hard stop on pages per pull, so a busy ledger cannot pin the UI. Default 50. */
  maxPages?: number;
}

const cursorKey = (businessId: string, scope: string, branchPin?: string | null) =>
  `tf:syncfeed:cursor:${businessId}:${scope}:${branchPin ?? 'all'}`;

export async function clearSyncCursor(
  businessId: string,
  scope: string,
  branchPin?: string | null,
): Promise<void> {
  await writeJson(cursorKey(businessId, scope, branchPin), null);
}

/**
 * Which Tier-B caches a set of changes makes stale. Deliberately narrow:
 * dropping the debts cache because stock moved would leave the doorway
 * question ("who owes what?") unanswerable offline for no reason, while
 * keeping a products cache after a sale is exactly how a shop double-sells.
 * Unknown entity types still drop the dashboard — a safe single loss.
 */
export function cachesForChanges(
  events: SyncAuditEvent[],
  movements: SyncStockMovement[],
): string[] {
  // Nothing arrived, nothing is stale: the dashboard default below is for
  // *unknown changes*, not for a quiet feed — otherwise every no-op pull
  // would throw away a perfectly good cached dashboard.
  if (events.length === 0 && movements.length === 0) return [];
  const names = new Set<string>(['dashboard']);
  for (const event of events) {
    switch (event.entity_type) {
      case 'sale':
      case 'sale_payment':
        names.add('products');
        names.add('debts');
        break;
      case 'supplier_bill':
      case 'bill_payment':
        names.add('debts');
        break;
      case 'customer':
        names.add('debts');
        break;
      case 'product':
      case 'stock':
        names.add('products');
        break;
      case 'expense':
      case 'supplier':
      default:
        break; // dashboard only
    }
  }
  if (movements.length > 0) names.add('products');
  return ['products', 'dashboard', 'debts'].filter((n) => names.has(n));
}

async function applyInvalidations(businessId: string, names: string[]): Promise<string[]> {
  const applied: string[] = [];
  for (const name of names) {
    try {
      if (name === 'dashboard') {
        // Dashboard keys are scoped `<business>:<day>`; the day is the caller's, not ours to guess.
        await invalidateScopePrefix('dashboard', `${businessId}:`);
      } else {
        await invalidate(name, businessId);
      }
      applied.push(name);
    } catch {
      // One failed drop must not block the others or the cursor: the entry that
      // survives is stale-but-labelled, which readThrough already handles.
    }
  }
  return applied;
}

/**
 * Pull until the feed is drained (or capped), drop the caches the changes
 * affect, and persist the cursor. Never throws: every failure mode maps to a
 * `status` the caller can simply ignore — a failed pull must leave the device
 * exactly as it was, with its (labelled) caches intact.
 */
export async function pullChanges(businessId: string, opts: PullChangesOptions): Promise<SyncPullResult> {
  const limit = opts.limit ?? 100;
  const maxPages = opts.maxPages ?? 50;
  const key = cursorKey(businessId, opts.scope, opts.branchPin);

  const stored = await readJson<string | null>(key, null);
  let cursor: string | undefined = stored.value ?? undefined;

  const events: SyncAuditEvent[] = [];
  const movements: SyncStockMovement[] = [];
  let pages = 0;
  let restarted = false;
  let status: SyncPullStatus = 'ok';

  // Attempts = successful pages + at most one 422 restart. The loop only exits
  // via has_more false, the page cap, or a failure status.
  for (let attempt = 0; attempt < maxPages + 1; attempt += 1) {
    let res: SyncFetchResult;
    try {
      res = await opts.fetcher(businessId, cursor, limit);
    } catch {
      status = 'deferred'; // a throwing fetcher is a transport failure by another name
      break;
    }
    if (!res.success || !res.data) {
      if (res.status === 422 && cursor && !restarted) {
        restarted = true;
        cursor = undefined;
        await writeJson(key, null);
        continue;
      }
      if (res.status === 403 || res.status === 404) {
        status = 'refused';
      } else {
        status = 'deferred'; // 401 (refresh-and-retry later) or no answer at all: keep the cursor
      }
      break;
    }
    pages += 1;
    events.push(...res.data.audit_events);
    movements.push(...res.data.stock_movements);
    cursor = res.data.next_cursor;
    if (!res.data.has_more) {
      status = 'ok';
      break;
    }
    if (pages >= maxPages) {
      status = 'partial';
      break;
    }
  }

  const invalidated = await applyInvalidations(businessId, cachesForChanges(events, movements));

  let cursorStored = false;
  if (status === 'ok' || status === 'partial') {
    // Only page boundaries whose invalidations were just applied may be passed.
    cursorStored = await writeJson(key, cursor ?? null);
  } else if (status === 'refused') {
    await writeJson(key, null);
  }
  // deferred: stored cursor untouched — partly pulled pages will be re-delivered.

  return {
    status,
    pages,
    auditEvents: events.length,
    stockMovements: movements.length,
    invalidated,
    restarted,
    cursorStored,
  };
}

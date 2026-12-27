/**
 * The offline outbox's decision logic, with no React Native imports so it can be tested like
 * `utils/delivery.ts` rather than mocked like a screen.
 *
 * Why these particular rules: the server already treats `(business_id, client_reference)` as the
 * offline-retry guard on sales, expenses, bills and orders, and answers a retried upload with
 * `409` plus the id of the row that exists. So "409" is NOT one thing — it can mean *already
 * recorded* (drop it, it succeeded), *collision on a receipt number* (keep it, retry), or
 * *stock would go negative* (a person has to decide). Getting these three apart is the whole
 * difference between a queue that protects a trader's books and one that quietly eats a sale.
 *
 * See `docs/OFFLINE_SCOPE.md`.
 */

export type OpKind = 'sale' | 'expense' | 'bill' | 'order'
  | 'product' | 'customer' | 'supplier' | 'stock_receive' | 'stock_adjust';

/** `held` means the server refused for a reason retrying cannot fix; a person must look at it. */
export type OpState = 'pending' | 'held';

export type Decision =
  | 'synced'          // this call created the row
  | 'already-synced'  // a previous attempt landed; the server told us so
  | 'retry-later'     // transient (no network, 401, receipt-number collision)
  | 'held';           // needs a human (insufficient stock, validation, entitlement)

export interface OutboxOp {
  id: string;
  kind: OpKind;
  businessId: string;
  /**
   * Which account recorded this, stamped at enqueue time and never changed afterwards.
   *
   * The reason it exists: a shop phone is often a shared or secondhand handset, and the queue has to
   * survive sign-out (those entries are a trader's record of sales they already made) *without* being
   * handed to whoever signs in next. The business id alone cannot do that — a buyer's order carries
   * `buyer:<id>`, which is an account tag, not a shop, and a shop can have more than one operator.
   * Absent on entries written before this field existed, where `businessId` remains the scope.
   */
  ownerUserId?: string;
  /** Sent to the server verbatim. Its uniqueness is what makes a retry safe. */
  clientReference: string;
  body: Record<string, unknown>;
  /** Human summary for the badge, e.g. "Rice 50kg x4 · ₦200,000". */
  label: string;
  createdAt: number;
  /** ISO timestamp the server will record, clamped at enqueue time. */
  occurredAt: string;
  attempts: number;
  nextAttemptAt: number;
  state: OpState;
  lastError?: string;
}

/** Seconds to wait before attempt N (0-indexed by attempts already made). Capped, then retried daily. */
export const BACKOFF_MS = [0, 30_000, 120_000, 600_000, 3_600_000, 86_400_000] as const;

/** Beyond this many unsynced writes, stop accepting new ones rather than pretend. */
export const MAX_PENDING_OPS = 200;

/** A sale is only worth recording offline for this long; older than this, tell the trader. */
export const MAX_OFFLINE_AGE_MS = 30 * 24 * 60 * 60 * 1000;

/** A device clock ahead of the server by more than this is a device problem, not a data one. */
export const CLOCK_SLACK_MS = 10 * 60 * 1000;

/**
 * What to do after one replay attempt.
 * `detail` is the server's structured `detail` object, when it sent one.
 */
export function classifyAttempt(args: {
  success: boolean;
  status?: number;
  error?: string;
  detail?: unknown;
}): Decision {
  const { success, status, error, detail } = args;
  if (success) return 'synced';

  // No status at all means the request never got an answer: transport failure or timeout.
  if (status === undefined) return 'retry-later';

  const message = String(error ?? '').toLowerCase();
  const recordId = existingRecordId(detail);

  if (status === 409) {
    // A clash with a DIFFERENT row of ours (same SKU or phone under a new
    // reference) is not a replay. The server now words those without
    // "already"; this guard keeps an old build's wording from dropping the
    // entry as if it had synced. It must run before the recordId adoption,
    // because the clash messages contain "already".
    if (/sku|phone number/.test(message)) return 'held';
    // The reference already produced a row: our sale exists. Adopt the id and consider it synced.
    if (recordId) return 'already-synced';
    if (/already|duplicate/.test(message)) return 'already-synced';
    // "Two invoices were numbered at the same moment. Retry this sale." — not a duplicate of ours.
    if (/retry/.test(message)) return 'retry-later';
    // Stock is the one refusal a person has to resolve: reduce the quantity or record the delivery.
    if (/not enough stock|stock/.test(message)) return 'held';
    return 'retry-later';
  }

  if (status === 401 || status === 403) {
    // 401: the session needs refreshing, the op is still valid. 403 on a limit is worth a look,
    // but the money route reuses 403 for "not your business", so never drop the entry on it.
    return status === 401 ? 'retry-later' : /limit|plan|upgrade|permission/.test(message) ? 'held' : 'retry-later';
  }

  if (status === 422 || status === 400) return 'held';   // retrying the same body will fail the same way
  if (status >= 500) return 'retry-later';               // their problem, not ours
  return 'held';
}

/** The id of the row the server says already exists, whichever key it chose to name it with. */
export function existingRecordId(detail: unknown): string | null {
  if (!detail || typeof detail !== 'object') return null;
  const d = detail as Record<string, unknown>;
  const movementIds = d.movement_ids;
  if (Array.isArray(movementIds) && movementIds.length > 0 && typeof movementIds[0] === 'string' && movementIds[0]) {
    return movementIds[0] as string;
  }
  for (const key of ['sale_id', 'expense_id', 'bill_id', 'order_id', 'product_id', 'customer_id', 'supplier_id', 'movement_id', 'id']) {
    const value = d[key];
    if (typeof value === 'string' && value) return value;
  }
  return null;
}

/**
 * Exponential with a ceiling. `jitter` is a 0..1 draw (default 0.5, i.e. the nominal schedule) that
 * spreads the wait +-20%, so two devices that lost signal at the same moment do not come back
 * hammering the same endpoint in lockstep.
 */
export function nextDelayMs(attempts: number, jitter = 0.5): number {
  const base = BACKOFF_MS[Math.min(attempts, BACKOFF_MS.length - 1)];
  const share = Math.max(0, Math.min(1, jitter));
  return Math.round(base * (0.8 + 0.4 * share));
}

export function isDue(op: OutboxOp, now: number): boolean {
  return op.state === 'pending' && op.nextAttemptAt <= now;
}

/**
 * Due ops, oldest first, one business never overtaking another's queue. FIFO is a rule, not a
 * nicety: replaying "goods received" before the sale that emptied the shelf decides which of the
 * two gets the 409, and arrival order is the only version of the truth the trader actually lived.
 */
/** The account currently signed in, as the queue sees it. `null` means nobody is. */
export interface SyncScope {
  userId: string | null;
  /** Present for a shop screen; buyer entries do not need it. */
  businessId?: string | null;
}

/**
 * May this entry be *sent or deleted* by the signed-in account?
 *
 * An entry that names an owner belongs to that owner and nobody else — a different account on the same
 * handset can neither sync it nor throw it away, so a second trader signing in cannot lose the first
 * one's bookwork or post it under themselves.
 *
 * An entry with no `ownerUserId` predates that field, so its only scope is `businessId`. Those are
 * allowed through when the account has no user id to compare (the queue tests, and any pre-upgrade
 * row), and matched on business otherwise. The asymmetry is deliberate: refuse a *mis*match, never
 * refuse an absent tag, because a queued sale that can never sync is a lost sale.
 */
export function ownedBy(op: OutboxOp, scope: SyncScope | null | undefined): boolean {
  // A tagged entry is sendable only when we know who is signed in *and* it is them. An untagged entry
  // predates tagging and stays scoped by business, so upgrading the app cannot orphan a queued sale.
  if (!scope || scope.userId === null) return !op.ownerUserId;
  if (!op.ownerUserId) return true;
  return op.ownerUserId === scope.userId;
}

/** Read scoping by business, which is what a shop screen shows. */
export function dueOps(ops: OutboxOp[], now: number, businessId?: string): OutboxOp[] {
  return ops
    .filter((o) => (businessId ? o.businessId === businessId : true) && isDue(o, now))
    .slice()
    .sort((a, b) => a.createdAt - b.createdAt || (a.id < b.id ? -1 : 1));
}

export function countUnsynced(ops: OutboxOp[]): { pending: number; held: number; oldestAt: number | null } {
  const pending = ops.filter((o) => o.state === 'pending');
  const held = ops.filter((o) => o.state === 'held');
  return {
    pending: pending.length,
    held: held.length,
    oldestAt: pending.length ? Math.min(...pending.map((o) => o.createdAt)) : null,
  };
}

/** Reject a new write when the queue is full, instead of silently discarding one that matters. */
export function canAcceptNewOp(ops: OutboxOp[]): boolean {
  return countUnsynced(ops).pending + countUnsynced(ops).held < MAX_PENDING_OPS;
}

/** A back-dated sale must not come from a clock that is wrong. */
export function clampOccurredAt(candidate: string | undefined, now: number, floor?: number): string {
  const parsed = candidate ? Date.parse(candidate) : NaN;
  const value = Number.isFinite(parsed) ? parsed : now;
  const lower = Math.max(floor ?? now - MAX_OFFLINE_AGE_MS, now - MAX_OFFLINE_AGE_MS);
  const upper = now + CLOCK_SLACK_MS;
  return new Date(Math.max(lower, Math.min(upper, value))).toISOString();
}

export function isTooOldToTrust(createdAt: number, now: number): boolean {
  return now - createdAt > MAX_OFFLINE_AGE_MS;
}

/**
 * How stale a cached read is, in the words a trader gets. Saying "2 hours ago" is the whole
 * honesty of an offline app: an unlabeled cached number is a lie waiting to happen.
 */
export function stalenessLabel(fetchedAt: number | null | undefined, now: number): string | null {
  if (!fetchedAt) return null;
  const minutes = Math.max(0, Math.round((now - fetchedAt) / 60000));
  if (minutes < 1) return 'just now';
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours} hour${hours === 1 ? '' : 's'} ago`;
  const days = Math.round(hours / 24);
  return `${days} day${days === 1 ? '' : 's'} ago`;
}

/** Should a cached read be used? Beyond this, prefer showing nothing over showing the wrong thing. */
export function cacheIsUsable(fetchedAt: number | null | undefined, now: number, maxAgeMs: number): boolean {
  return typeof fetchedAt === 'number' && now - fetchedAt <= maxAgeMs;
}

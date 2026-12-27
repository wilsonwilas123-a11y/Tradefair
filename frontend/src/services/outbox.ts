/**
 * The outbox: unsynced writes, kept on the device, replayed in the order they happened.
 *
 * Nothing here decides what a server answer means — that is `utils/outbox.ts`, which is pure and
 * tested. This file only moves records between AsyncStorage and the network, and makes sure a
 * replay cannot run twice at once or lose an entry to a half-finished write.
 *
 * `docs/OFFLINE_SCOPE.md` records why only sales, expenses, bills and orders may be queued: those
 * are the routes where `(business_id, client_reference)` is unique at the database level, so a
 * retry answers 409-with-the-existing-id instead of booking the money twice. The other writes the
 * app makes (stock receive/adjust, products, customers, suppliers) carry no such constraint, so a
 * blind retry would double-book stock — they stay online-only until the backend adds a reference.
 *
 * Of those four, this build registers senders for `sale` and `order` only: no screen in this app
 * posts an expense or a bill. `OpKind` allows them so the queue does not have to change when they arrive.
 */
import { currentStore, readJson, removeKeys, writeJson } from './storage';
import {
  type Decision,
  type OpKind,
  type OpState,
  type OutboxOp,
  canAcceptNewOp,
  classifyAttempt,
  dueOps,
  nextDelayMs,
  ownedBy,
  type SyncScope,
} from '../utils/outbox';

export interface AttemptResult {
  success: boolean;
  status?: number;
  error?: string;
  /** The server's structured `detail`, which is where the already-recorded id lives. */
  detail?: unknown;
}

export type Sender = (op: OutboxOp) => Promise<AttemptResult>;

export interface EnqueueInput {
  kind: OpKind;
  businessId: string;
  /**
   * Who is signed in. Stamped onto the entry so a later account on this handset cannot send or delete
   * it. Omit it only from tests: in the app, `setSyncScope` supplies it, which keeps six call sites from
   * having to remember to pass the current user.
   */
  ownerUserId?: string;
  clientReference: string;
  body: Record<string, unknown>;
  label: string;
  occurredAt?: string;
}

export interface ReplayReport {
  attempted: number;
  synced: number;
  held: number;
  retried: number;
  storageFailed: boolean;
}

/** How long a transport failure suppresses the next live attempt. Long enough to skip a dead-zone
 * burst of taps, short enough that signal coming back is felt on the next sale. */
export const OFFLINE_HINT_MS = 20_000;

const INDEX_KEY = 'tf:outbox:index';
const opKey = (id: string) => `tf:outbox:op:${id}`;

const senders = new Map<OpKind, Sender>();
const listeners = new Set<() => void>();

let memory: OutboxOp[] | null = null;
let loading: Promise<OutboxOp[]> | null = null;
let running = false;
let lastSyncAt: number | null = null;
let transportFailing = false;
/** When the last request got no answer. The hint is time-bounded so it cannot outlive the outage. */
let transportFailedAt = 0;

export function registerSender(kind: OpKind, sender: Sender): void {
  senders.set(kind, sender);
}

export function hasSender(kind: OpKind): boolean {
  return senders.has(kind);
}

/**
 * True for a short window after a request got no answer at all.
 *
 * Time-bounded on purpose. Without a window, one blip during a dead-zone walk would keep
 * `recordOfflineFirst` skipping the network until some other request happened to succeed - and on a
 * screen with no other traffic that means sales get queued behind "saved on this device" while the
 * trader is standing in a spot with three bars. After the window the next Save tries the network
 * again; if it still gets no answer, the flag resets and the queueing behaviour returns.
 */
export function isLikelyOffline(windowMs = OFFLINE_HINT_MS): boolean {
  return transportFailing && Date.now() - transportFailedAt < windowMs;
}

export function lastSyncTimestamp(): number | null {
  return lastSyncAt;
}

export function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

function notify(): void {
  for (const listener of Array.from(listeners)) listener();
}

/** An entry whose JSON could not be read. Kept so it stays visible, never sent, never deleted. */
function placeholder(id: string, raw: string | null): OutboxOp {
  // The id is `<kind>-<time>-<rand>`, created by enqueue below, so the kind can be recovered even
  // when the body cannot. The body cannot be guessed, so this stays held until a person sees it.
  const kind = (['sale', 'order', 'expense', 'bill', 'product', 'customer', 'supplier', 'stock_receive', 'stock_adjust'] as OpKind[]).find((k) => id.startsWith(`${k}-`));
  // A truncated write loses the tail, not the head: `enqueue` stringifies in field order, so id,
  // kind, businessId and clientReference are all ahead of the (much larger) body. Reading them out
  // of the damaged text is what lets the strip still show this entry to the shop that made it,
  // instead of an unattributable row no scoped read would ever surface.
  const field = (name: string) => {
    const m = raw ? new RegExp(`"${name}":"([^"]*)"`).exec(raw) : null;
    return m ? m[1] : null;
  };
  return {
    id,
    kind: kind ?? 'sale',
    businessId: field('businessId') ?? '',
    clientReference: field('clientReference') ?? id,
    body: { unrecoverable: raw?.slice(0, 400) ?? null },
    label: field('label') ?? 'An entry on this device could not be read',
    createdAt: 0,
    occurredAt: new Date(0).toISOString(),
    attempts: 0,
    nextAttemptAt: Infinity,
    state: 'held',
    lastError: 'This record is damaged on the device. It has not been sent, and it was not deleted.',
  };
}

async function load(): Promise<OutboxOp[]> {
  if (memory) return memory;
  if (loading) return loading;
  loading = (async () => {
    const { value: ids, failed } = await readJson<string[]>(INDEX_KEY, []);
    let working = ids;
    if (failed) {
      // The index is the map to every entry. Reading it as "[]" and carrying on would let the next
      // write persist an empty queue and orphan every sale on the device, so recover from the keys
      // themselves instead: the entries are still there, only the list of them is unreadable.
      working = await recoverIdsFromKeys();
    }
    const ops: OutboxOp[] = [];
    for (const id of working) {
      const { value, failed: entryFailed } = await readJson<OutboxOp | null>(opKey(id), null);
      if (value && typeof value === 'object' && value.id && value.kind) ops.push(value);
      else if (entryFailed) {
        const { raw } = await readRaw(opKey(id));
        ops.push(placeholder(id, raw));
      }
      // A missing (null, not corrupt) entry is genuinely gone: dropping its id is the repair.
    }
    memory = ops;
    loading = null;
    return ops;
  })();
  return loading;
}

/** Read a key without parsing it, so a corrupt entry can be kept rather than discarded. */
async function readRaw(key: string): Promise<{ raw: string | null }> {
  try {
    return { raw: await currentStore().getItem(key) };
  } catch {
    return { raw: null };
  }
}

async function recoverIdsFromKeys(): Promise<string[]> {
  const listKeys = currentStore().listKeys;
  if (!listKeys) return [];
  try {
    const keys = await listKeys.call(currentStore());
    return keys
      .filter((k: string) => k.startsWith('tf:outbox:op:'))
      .map((k: string) => k.slice('tf:outbox:op:'.length));
  } catch {
    return [];
  }
}

async function persist(ops: OutboxOp[]): Promise<boolean> {
  memory = ops;
  const ok = await writeJson(INDEX_KEY, ops.map((o) => o.id));
  if (!ok) return false;
  for (const op of ops) {
    if (!(await writeJson(opKey(op.id), op))) return false;
  }
  return true;
}

/**
 * The account the queue currently belongs to.
 *
 * Set on login and on session restore, cleared on logout and on the twenty-day expiry. It exists so
 * ownership is enforced in the one place that can enforce it — a write cannot be made without it, and a
 * send cannot happen under the wrong one — rather than in each of the six screens that queue a record.
 */
let scope: SyncScope | null = null;

export function setSyncScope(next: { userId: string | null; businessId?: string | null } | null): void {
  scope = next;
}

export function currentSyncScope(): SyncScope | null {
  return scope;
}

/**
 * Add an unsynced write. Returns false when the queue is full or the device refused to store it —
 * in both cases the caller MUST tell the trader the sale is not saved. Silently accepting a write
 * that was never stored is the failure mode this whole module exists to avoid.
 */
export async function enqueue(input: EnqueueInput, now = Date.now()): Promise<{ ok: boolean; op?: OutboxOp; reason?: string }> {
  const ops = await load();
  if (!canAcceptNewOp(ops)) {
    return { ok: false, reason: 'Unsynced sales are full. Connect to the internet to sync them.' };
  }
  if (ops.some((o) => o.clientReference === input.clientReference)) {
    return { ok: false, reason: 'This sale is already waiting to be sent.' };
  }
  const op: OutboxOp = {
    id: `${input.kind}-${now.toString(36)}-${Math.random().toString(36).slice(2, 8)}`,
    kind: input.kind,
    businessId: input.businessId,
    ownerUserId: input.ownerUserId ?? scope?.userId ?? undefined,
    clientReference: input.clientReference,
    body: input.body,
    label: input.label,
    createdAt: now,
    occurredAt: input.occurredAt ?? new Date(now).toISOString(),
    attempts: 0,
    nextAttemptAt: now,
    state: 'pending',
  };
  const next = [...ops, op];
  if (!(await persist(next))) return { ok: false, reason: 'Could not save on this device. Try again.' };
  notify();
  return { ok: true, op };
}

/**
 * The one way to ask for a sync. Order matters: bump first, otherwise a cold app replays against
 * backoff timings from the previous session and the trader waits on a button they just pressed.
 */
export async function flush(businessId?: string): Promise<ReplayReport> {
  await bumpAll();
  return replay(businessId);
}

/**
 * Scoped: a phone used by two traders must not show, count or send the other one's queue. The
 * entries themselves stay on the device, because the trader who recorded them will sign in again.
 */
/** The entry already holding this reference, if any. Lets a duplicate refusal be reported as "queued". */
export async function queuedOpFor(clientReference: string, businessId?: string): Promise<OutboxOp | undefined> {
  const ops = await listOps(businessId);
  return ops.find((o) => o.clientReference === clientReference);
}

export async function listOps(businessId?: string): Promise<OutboxOp[]> {
  const ops = await load();
  // Filtered by account as well as shop, so the "3 unsynced" badge a trader sees is their own backlog
  // and not the previous tenant of the handset. `dueOps` re-applies the business scope for callers that
  // pass one, which is why the id filter is not repeated here.
  return ownedByScope(ops).filter((o) => (businessId ? o.businessId === businessId : true));
}

/** Entries this account may see, send and delete. */
export function ownedByScope(ops: OutboxOp[]): OutboxOp[] {
  return ops.filter((o) => ownedBy(o, scope));
}

/**
 * Make everything pending due now, ignoring backoff — used when connectivity is suspected to be
 * back (app foregrounded, pull-to-refresh, the Sync button). Awaited, because on a cold start the
 * queue has not been read off the device yet: marking a copy we do not have is how a "Sync now"
 * press would silently do nothing.
 */
export async function bumpAll(): Promise<void> {
  const ops = await load();
  memory = ops.map((o) => (o.state === 'pending' ? { ...o, nextAttemptAt: 0 } : o));
  notify();
}

/**
 * Drop the queue entry that carries this reference, if one exists, and report whether it did.
 *
 * Needed because the queue and a live attempt can both hold the same `client_reference`: a held
 * entry (the server refused it for stock) that the trader then fixes at the counter and re-records
 * successfully is no longer a pending record, and leaving it in the strip means telling a trader
 * "1 unsynced — needs you" about a sale that is already in their books. The unique constraint makes
 * the replay harmless either way; the lie is the problem, not the money.
 */
export async function supersede(clientReference: string, businessId?: string): Promise<boolean> {
  const op = await queuedOpFor(clientReference, businessId);
  if (!op) return false;
  await forget(op.id);
  return true;
}

export async function forget(id: string): Promise<boolean> {
  const ops = await load();
  const target = ops.find((o) => o.id === id);
  if (target && !ownedBy(target, scope)) return false;
  const next = ops.filter((o) => o.id !== id);
  await persist(next);
  await removeKeys([opKey(id)]);
  notify();
  return true;
}

export async function resolveHeld(id: string): Promise<void> {
  const ops = await load();
  const target = ops.find((o) => o.id === id);
  if (target && !ownedBy(target, scope)) return;
  const next = ops.map((o) =>
    o.id === id ? { ...o, state: 'pending' as OpState, attempts: 0, nextAttemptAt: Date.now(), lastError: undefined } : o,
  );
  await persist(next);
  notify();
}

function transition(op: OutboxOp, decision: Decision, error: string | undefined, now: number): OutboxOp {
  if (decision === 'held') return { ...op, state: 'held', lastError: error };
  const attempts = op.attempts + 1;
  return { ...op, attempts, lastError: error, nextAttemptAt: now + nextDelayMs(attempts, Math.random()) };
}

export interface SyncedEntry {
  id: string;
  kind: OpKind;
  label: string;
  businessId: string;
  at: number;
}

const SYNCED_KEY = 'tf:outbox:synced';
const KEEP_SYNCED = 20;

async function readSynced(): Promise<SyncedEntry[]> {
  return (await readJson<SyncedEntry[]>(SYNCED_KEY, [])).value;
}

/**
 * A short trail of what just uploaded, so the trader sees "Synced · Rice 50kg x4" instead of a row
 * vanishing. Kept in its own key and trimmed oldest-first: it is display sugar and must never be
 * able to shrink the queue that holds real money.
 */
async function noteSynced(op: OutboxOp): Promise<void> {
  const trail = await readSynced();
  const next = [...trail, { id: op.id, kind: op.kind, label: op.label, businessId: op.businessId, at: Date.now() }];
  await writeJson(SYNCED_KEY, next.slice(-KEEP_SYNCED));
}

export async function recentlySynced(businessId?: string): Promise<SyncedEntry[]> {
  const trail = await readSynced();
  return businessId ? trail.filter((e) => e.businessId === businessId) : trail;
}

/**
 * Send everything that is due. One run at a time: two overlapping replays would post the same sale
 * twice and let whichever answered last decide the outcome.
 *
 * Entries are looked up again from the live list before each attempt, so an op removed mid-run (the
 * trader deleted it, or a previous attempt synced it) can never be sent twice.
 */
export async function replay(businessId?: string, now = Date.now()): Promise<ReplayReport> {
  const report: ReplayReport = { attempted: 0, synced: 0, held: 0, retried: 0, storageFailed: false };
  if (running) return report;
  running = true;
  try {
    let ops = await load();
    // Ownership before due-ness: another account's entry is not this token's to send, however overdue
    // it is. Skipping it silently (rather than holding it) is correct because the *other* trader will
    // sign in again and it will then be theirs to retry — marking it held would tell them a person has
    // to fix something that is already fine.
    const mine = ops.filter((o) => ownedBy(o, scope));
    const planned = dueOps(mine, now, businessId).map((o) => o.id);

    for (const id of planned) {
      const current = ops.find((o) => o.id === id);
      if (!current || current.state !== 'pending') continue;

      const sender = senders.get(current.kind);
      if (!sender) {
        // No sender registered means this build cannot send that kind. Hold it visibly rather than
        // pretending it will sort itself out.
        ops = ops.map((o) => (o.id === id ? { ...o, state: 'held', lastError: 'This device cannot send that yet.' } : o));
        report.held += 1;
        if (!(await persist(ops))) { report.storageFailed = true; break; }
        notify();
        continue;
      }

      report.attempted += 1;
      let result: AttemptResult;
      try {
        result = await sender(current);
      } catch {
        result = { success: false };
      }
      const decision = classifyAttempt(result);
      // "No response at all" is the only honest offline signal; a 500 means the network works.
      transportFailing = !result.success && result.status === undefined;

      if (decision === 'synced' || decision === 'already-synced') {
        if (result.success) { lastSyncAt = Date.now(); }
        else lastSyncAt = lastSyncAt ?? Date.now();
        ops = ops.filter((o) => o.id !== id);
        report.synced += 1;
        if (!(await persist(ops))) { report.storageFailed = true; break; }
        await noteSynced(current);
        notify();
        continue;
      }

      const updated = transition(current, decision, result.error, Date.now());
      ops = ops.map((o) => (o.id === id ? updated : o));
      if (decision === 'held') report.held += 1;
      else report.retried += 1;
      if (!(await persist(ops))) { report.storageFailed = true; break; }
      notify();
    }
    return report;
  } finally {
    running = false;
    notify();
  }
}

/**
 * Forget this session's view of the queue.
 *
 * Called on sign-out. It deliberately does NOT delete stored entries: an unsynced sale is the
 * trader's book of money, and someone who signs out by accident must get it back when they sign in
 * again. What must not survive sign-out is the *live mirror* — otherwise the next account on this
 * handset sees, and could send, the previous account's sales under a token that does not own them.
 *
 * Passing a `businessId` is a different, deliberate act: discard that business's queue for good.
 */
export async function resetOutbox(businessId?: string): Promise<void> {
  loading = null;
  transportFailing = false;
  lastSyncAt = null;
  if (!businessId) {
    memory = null;
    notify();
    return;
  }
  const all = await load();
  // A business id is not a person: two accounts can have queued work against the same shop. Deleting
  // the shop's queue must still leave anyone else's entries alone.
  const dropped = all.filter((o) => o.businessId === businessId && ownedBy(o, scope));
  const kept = all.filter((o) => !dropped.includes(o));
  await persist(kept);
  await removeKeys(dropped.map((o) => opKey(o.id)));
  const trail = await readSynced();
  await writeJson(SYNCED_KEY, trail.filter((e) => e.businessId !== businessId));
  notify();
}

/** Called after ANY request that got a response, good or bad: the server answered, so the network works. */
export function noteNetworkSuccess(): void {
  transportFailing = false;
  transportFailedAt = 0;
  lastSyncAt = Date.now();
}

export function noteTransportFailure(): void {
  transportFailing = true;
  transportFailedAt = Date.now();
}

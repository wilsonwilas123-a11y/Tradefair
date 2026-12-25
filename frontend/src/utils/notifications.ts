/**
 * Derived notifications (Stitch #25) — pure builders, no I/O.
 *
 * The backend has no notifications/push endpoint yet, so the Notifications
 * screen assembles its list on-device from data the app already fetches:
 * order history events, low-stock products, and saved-price drops. Everything
 * here is structural (small local interfaces) so the derivation can be unit
 * tested without the API service, and so swapping in a real
 * `GET /me/notifications` plug later only changes where the array comes from.
 *
 * Honesty rule: a notice may only restate a fact present in its inputs. No
 * rider ETAs, PINs, escrow releases or chat previews — those would require
 * fields the backend does not send.
 */
import { priceDrop, type SavedListing } from '../services/watchlist';

export type NoticeKind = 'order' | 'stock' | 'price';

export interface Notice {
  /** Stable across launches for the same underlying event; used for on-device read state. */
  id: string;
  kind: NoticeKind;
  title: string;
  body: string;
  /** ISO timestamp the notice refers to. */
  at: string;
  orderId?: string;
  listingId?: string;
}

export interface NoticeOrder {
  id: string;
  order_number: string;
  status: string;
  created_at: string;
  history: { status: string; by: string; note: string | null; at: string }[];
  seller?: { name: string };
  buyer?: { name: string };
}

export interface NoticeProduct {
  id: string;
  name: string;
  unit?: string | null;
  on_hand?: number | null;
  reorder_level?: number | null;
  track_stock?: boolean | null;
}

const ORDER_PHRASES: Record<string, { buyer: string; seller: string }> = {
  requested: { buyer: 'Sent — waiting for the seller to review it', seller: 'New order request to review' },
  approved: { buyer: 'Approved by the seller', seller: 'You approved this order' },
  rejected: { buyer: 'Declined by the seller', seller: 'You declined this order' },
  cancelled: { buyer: 'This order was cancelled', seller: 'This order was cancelled' },
  shipped: { buyer: 'Marked as shipped by the seller', seller: 'You marked this order as shipped' },
  completed: { buyer: 'Completed', seller: 'Completed and recorded' },
};

export function orderNotices(orders: NoticeOrder[], side: 'buyer' | 'seller'): Notice[] {
  const notices: Notice[] = [];
  for (const order of orders) {
    const other = (side === 'buyer' ? order.seller?.name : order.buyer?.name) ?? '';
    const events = order.history.length
      ? order.history
      : [{ status: order.status, by: '', note: null, at: order.created_at }];
    for (const event of events) {
      const phrase = ORDER_PHRASES[event.status];
      if (!phrase) continue;
      notices.push({
        id: `order:${order.id}:${event.at}:${event.status}`,
        kind: 'order',
        title: `Order ${order.order_number}`,
        body: [other ? `${other} · ` : '', phrase[side], event.note ? ` — ${event.note}` : ''].join(''),
        at: event.at,
        orderId: order.id,
      });
    }
  }
  return notices;
}

export function stockNotices(products: NoticeProduct[]): Notice[] {
  const notices: Notice[] = [];
  for (const product of products) {
    if (!product.track_stock || product.reorder_level == null) continue;
    const onHand = product.on_hand ?? 0;
    if (onHand > product.reorder_level) continue;
    notices.push({
      id: `stock:${product.id}:${product.reorder_level}`,
      kind: 'stock',
      title: `Low stock · ${product.name}`,
      body: `${onHand} ${product.unit ?? ''}`.trim() + ` left (reorder at ${product.reorder_level})`,
      // No event time exists on a product row; the epoch keeps it last among dated notices
      // rather than pretending it happened at a moment we do not know.
      at: '1970-01-01T00:00:00.000Z',
    });
  }
  return notices;
}

export function priceNotices(
  saved: SavedListing[],
  livePriceByListingId: Record<string, number | null | undefined>,
): Notice[] {
  const notices: Notice[] = [];
  for (const item of saved) {
    const live = livePriceByListingId[item.listing_id];
    const drop = priceDrop(item, live);
    if (!drop.dropped || live == null) continue;
    notices.push({
      id: `price:${item.listing_id}:${live}`,
      kind: 'price',
      title: `Price drop · ${item.name}`,
      body: `Now ${drop.pct}% lower than when you saved it`,
      at: item.saved_at || '1970-01-01T00:00:00.000Z',
      listingId: item.listing_id,
    });
  }
  return notices;
}

/** Newest first. Undated stock notices (epoch) sink to the bottom on purpose. */
export function sortNewestFirst(notices: Notice[]): Notice[] {
  return [...notices].sort((a, b) => Date.parse(b.at) - Date.parse(a.at));
}

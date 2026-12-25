import {
  orderNotices,
  priceNotices,
  sortNewestFirst,
  stockNotices,
  type NoticeOrder,
} from '../notifications';
import type { SavedListing } from '../../services/watchlist';

const order: NoticeOrder = {
  id: 'o1',
  order_number: 'TF-8492',
  status: 'shipped',
  created_at: '2026-12-20T09:00:00.000Z',
  seller: { name: 'Lekki Roasters' },
  buyer: { name: 'Chidi Nwosu' },
  history: [
    { status: 'requested', by: 'buyer', note: null, at: '2026-12-20T09:00:00.000Z' },
    { status: 'approved', by: 'seller', note: 'Ready by 2pm', at: '2026-12-20T10:00:00.000Z' },
    { status: 'shipped', by: 'seller', note: null, at: '2026-12-21T08:00:00.000Z' },
  ],
};

describe('derived notifications (Stitch #25)', () => {
  it('turns each real order history event into a notice for the buyer', () => {
    const notices = orderNotices([order], 'buyer');
    expect((notices).length).toBe(3);
    const shipped = notices.find((n) => n.body.includes('shipped'));
    expect(shipped?.title).toBe('Order TF-8492');
    expect(shipped?.body).toContain('Lekki Roasters');
    expect(shipped?.orderId).toBe('o1');
    const approved = notices.find((n) => n.body.includes('Approved'));
    expect(approved?.body).toContain('Ready by 2pm');
  });

  it('words the same events from the seller side', () => {
    const notices = orderNotices([order], 'seller');
    expect(notices.some((n) => n.body.includes('New order request'))).toBe(true);
    expect(notices.some((n) => n.body.includes('Chidi Nwosu'))).toBe(true);
  });

  it('falls back to the order status when history is empty', () => {
    const notices = orderNotices([{ ...order, history: [] }], 'buyer');
    expect((notices).length).toBe(1);
    expect(notices[0].at).toBe(order.created_at);
  });

  it('only flags tracked products at or below their reorder level', () => {
    const notices = stockNotices([
      { id: 'p1', name: 'Espresso Burr #04', unit: 'units', on_hand: 2, reorder_level: 5, track_stock: true },
      { id: 'p2', name: 'Healthy', unit: 'units', on_hand: 50, reorder_level: 5, track_stock: true },
      { id: 'p3', name: 'Untracked', unit: 'units', on_hand: 0, reorder_level: 5, track_stock: false },
      { id: 'p4', name: 'No threshold', unit: 'units', on_hand: 0, reorder_level: null, track_stock: true },
    ]);
    expect(notices.map((n) => n.id)).toEqual(['stock:p1:5']);
    expect(notices[0].body).toContain('2 units left');
  });

  it('raises a price notice only on a real drop versus the saved snapshot', () => {
    const saved: SavedListing[] = [
      { listing_id: 'l1', name: 'Burr Grinder', seller_name: 'Lekki Roasters', saved_price_minor: 48500000, saved_at: '2026-12-01T00:00:00.000Z' },
      { listing_id: 'l2', name: 'Tote', seller_name: null, saved_price_minor: 6800000, saved_at: '2026-12-01T00:00:00.000Z' },
    ];
    const notices = priceNotices(saved, { l1: 44000000, l2: 6800000 });
    expect((notices).length).toBe(1);
    expect(notices[0].listingId).toBe('l1');
    expect(notices[0].body).toContain('9% lower');
  });

  it('sorts newest first', () => {
    const notices = sortNewestFirst([
      { id: 'a', kind: 'order', title: 'A', body: '', at: '2026-12-20T09:00:00.000Z' },
      { id: 'b', kind: 'order', title: 'B', body: '', at: '2026-12-21T09:00:00.000Z' },
    ]);
    expect(notices.map((n) => n.id)).toEqual(['b', 'a']);
  });
});

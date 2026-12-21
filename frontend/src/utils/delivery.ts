/**
 * Delivery maths and labels.
 *
 * `deliveryFeeMinor` must mirror the server exactly. `partners/service.apply_callback` charges
 * `partner.fee_flat_minor + order.total_minor * partner.fee_bps // 10_000` at integer precision
 * when a job reaches `delivered`, so the preview uses floor division on integers too — any other
 * rounding would show the seller a number the invoice does not match.
 */

export interface DeliveryFeeInput {
  feeFlatMinor: number;
  feeBps: number;
  orderTotalMinor: number;
}

export function deliveryFeeMinor({ feeFlatMinor, feeBps, orderTotalMinor }: DeliveryFeeInput): number {
  return feeFlatMinor + Math.floor((orderTotalMinor * feeBps) / 10000);
}

/** Naira string for a minor-unit amount, e.g. 575000 -> "₦5,750". */
export function formatMinor(minor: number): string {
  return `₦${(minor / 100).toLocaleString('en-NG', { maximumFractionDigits: 0 })}`;
}

export type DeliveryStatus = 'requested' | 'accepted' | 'picked_up' | 'delivered' | 'failed' | 'cancelled';

const LABELS: Record<DeliveryStatus, string> = {
  requested: 'Requested',
  accepted: 'Rider assigned',
  picked_up: 'Collected',
  delivered: 'Delivered',
  failed: 'Failed',
  cancelled: 'Cancelled',
};

/** Unknown statuses come from a partner callback, so they degrade to readable text, not a crash. */
export function deliveryStatusLabel(status: string): string {
  return LABELS[status as DeliveryStatus] ?? status.replace(/_/g, ' ');
}

/** A job in one of these states blocks a second booking for the same order (server: 409). */
export function isInFlight(status: string): boolean {
  return status === 'requested' || status === 'accepted' || status === 'picked_up';
}

/** Only an approved or shipped order can be sent out (server: 409 otherwise). */
export function canBookDelivery(orderStatus: string | undefined): boolean {
  return orderStatus === 'approved' || orderStatus === 'shipped';
}

/** An address short enough to be a typo is not a pickup point. The server asks for 5. */
export function addressLooksValid(address: string): boolean {
  const trimmed = address.trim();
  return trimmed.length >= 5 && trimmed.length <= 255;
}

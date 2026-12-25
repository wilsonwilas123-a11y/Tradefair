/**
 * One cached read of the caller's entitlements, shared by the consent gate,
 * the pricing panel, ad gating and the chat notice.
 *
 * The server decides access on every request; this cache is only a display
 * shortcut so a screenful of components does not each fetch `/billing/entitlements`.
 * Invalidate it whenever consent or a purchase changes state (the consent gate
 * and the billing panel both do), and after returning from a payment.
 */
import { apiService } from '../services/api';
import type { EntitlementView } from '../services/api';

let cached: Promise<EntitlementView | null> | null = null;

export function loadEntitlements(force = false): Promise<EntitlementView | null> {
  if (force || !cached) {
    cached = apiService
      .getEntitlements()
      .then((res) => (res.success && res.data ? res.data : null))
      .catch(() => null);
  }
  return cached;
}

export function invalidateEntitlements(): void {
  cached = null;
}

export async function hasFeature(feature: string): Promise<boolean> {
  const view = await loadEntitlements();
  return !!view?.features.includes(feature);
}

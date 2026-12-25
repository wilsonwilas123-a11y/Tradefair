/**
 * Shared handling for billing checkout responses across panels.
 *
 * Hosted rails (Paystack/Stripe) return a URL to open. Form-post rails
 * (Interswitch WebPay) return fields to POST — there is no URL to open, so
 * the caller renders `formPostHtml` in a WebView and the form submits
 * itself. The local dev provider (and unconfigured servers) resolve to
 * "unavailable" so panels can say so honestly instead of opening nothing.
 */

export function formPostHtml(action: string, fields: Record<string, string>): string {
  const esc = (v: string) =>
    v.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;');
  const inputs = Object.entries(fields)
    .map(([k, v]) => `<input type="hidden" name="${esc(k)}" value="${esc(String(v))}">`)
    .join('');
  return `<!DOCTYPE html><html><body><form method="post" action="${esc(action)}">${inputs}</form>
<script>document.forms[0].submit();</script><p>Opening secure payment…</p></body></html>`;
}

export type CheckoutAction =
  | { kind: 'url'; url: string }
  | { kind: 'form'; url: string; fields: Record<string, string> }
  | { kind: 'unavailable' };

export function resolveCheckoutAction(provider: string | undefined, checkout: any): CheckoutAction {
  const url: string | undefined = checkout?.authorization_url ?? checkout?.checkout_url;
  if (provider === 'local_dev' || !url) return { kind: 'unavailable' };
  const fields = checkout?.form_fields as Record<string, string> | undefined;
  if (fields && typeof fields === 'object') return { kind: 'form', url, fields };
  return { kind: 'url', url };
}

/** Rail display labels shared by the billing and seller-ads panels. */
export const PROVIDER_LABELS: Record<string, string> = {
  paystack: 'Paystack',
  stripe: 'Stripe',
  interswitch: 'Interswitch (Verve)',
  local_dev: 'Test checkout',
};

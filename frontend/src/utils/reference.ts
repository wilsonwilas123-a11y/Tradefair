/**
 * One place that mints the idempotency key the server dedupes on.
 *
 * `client_reference` is what turns a retried upload into a 409-with-the-existing-id instead of a
 * second invoice, so two things matter: it must be unique per attempt-batch, and it must be **kept**
 * across retries of the same basket. A screen that regenerates it on every tap defeats the whole
 * mechanism. `RecordSaleScreen` and `ListingDetailScreen` each had their own copy; this is the one.
 */

const ALPHABET = 'abcdefghijklmnopqrstuvwxyz0123456789';

export function newReference(
  prefix: 'sale' | 'order' | 'expense' | 'bill' | 'product' | 'customer' | 'supplier' | 'stock' = 'sale',
  now = Date.now(),
): string {
  let random = '';
  for (let i = 0; i < 10; i += 1) random += ALPHABET[Math.floor(Math.random() * ALPHABET.length)];
  // Column max is 60 characters; this is ~30, leaving room for a future prefix.
  return `app-${prefix}-${now.toString(36)}-${random}`;
}

/** `app-sale-...` style keys are ours; anything else came from a paste or an older build. */
export function looksLikeOurReference(value: string): boolean {
  return /^app-[a-z]+-[0-9a-z]+-[a-z0-9]{10}$/.test(value);
}

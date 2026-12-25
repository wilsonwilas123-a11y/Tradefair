/** AdMob IDs. Debug builds ALWAYS use Google's test ad unit, never your real one. */

// REPLACE before release: your real "Native advanced" ad unit IDs from AdMob.
// While these are empty, release builds show no ad at all.
export const PRODUCTION_NATIVE_UNIT_ID = {
  android: '', // e.g. 'ca-app-pub-XXXXXXXXXXXXXXXX/YYYYYYYYYY'
  ios: '',
};

/** The ad goes after this many feed items (or after the last one if there are fewer). */
export const AD_AFTER_ITEMS = 4;

/**
 * Ad privacy mode for this viewer. Google Play Families policy and AdMob
 * rules are blunt about this: **no personalised ads for under-18s, and
 * unknown age counts as under-age**. A teen (13–17) or unknown-age viewer
 * must only ever receive non-personalised ads with teen content
 * treatment — getting this wrong is a store-ban risk, not a style choice.
 * The resolver therefore fails closed: anything that is not an explicit
 * server-confirmed adult (`serverIsUnder18 === false`) is teen-safe.
 */
export type AdPrivacyMode = 'teen_safe' | 'standard';

export function adPrivacyMode(
  serverIsUnder18: boolean | null | undefined,
): AdPrivacyMode {
  return serverIsUnder18 === false ? 'standard' : 'teen_safe';
}

/**
 * The one place "is this viewer an adult for ads?" is decided from a user
 * record. Missing user, missing field, or anything unexpected ⇒ under-18
 * treatment. The server computes `is_under_18` from the verified date of
 * birth; the client never derives it from client-held values.
 */
export function resolveServerIsUnder18(
  user: { is_under_18?: boolean } | null | undefined,
): boolean {
  return user?.is_under_18 ?? true;
}

/** AdMob IDs. Debug builds ALWAYS use Google's test ad unit, never your real one. */

// REPLACE before release: your real "Native advanced" ad unit IDs from AdMob.
// While these are empty, release builds show no ad at all.
export const PRODUCTION_NATIVE_UNIT_ID = {
  android: '', // e.g. 'ca-app-pub-XXXXXXXXXXXXXXXX/YYYYYYYYYY'
  ios: '',
};

/** The ad goes after this many feed items (or after the last one if there are fewer). */
export const AD_AFTER_ITEMS = 4;

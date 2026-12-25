/**
 * Google Maps Platform key for the embedded maps (LocationPicker / ShopMap).
 *
 * `EXPO_PUBLIC_GOOGLE_MAPS_API_KEY` wins when set. Otherwise we fall back to
 * Google's published **demo key** — the one in their official js-api-samples
 * — so the picker works with zero setup and no billing account.
 *
 * Demo-key caveat, honestly: Google restricts that key to its sample
 * contexts, so inside the app's WebView it may refuse to load. When it does,
 * LocationPicker degrades to manual address entry and ShopMap renders
 * nothing — never a fake map.
 *
 * Before production launch: create your own Google Cloud project, enable
 * only Maps JavaScript API + Places API (New) + Geocoding API, restrict the
 * key (app bundle ID / package name for mobile, HTTP referrers for web),
 * set daily quota caps per API, and set EXPO_PUBLIC_GOOGLE_MAPS_API_KEY to
 * the Standard key. Backend twin: GOOGLE_MAPS_API_KEY (same project).
 */
export const GOOGLE_MAPS_DEMO_KEY = 'AIzaSyA6myHzS10YXdcazAFalmXvDkrYCp5cLc8';

export const GOOGLE_MAPS_API_KEY =
  process.env.EXPO_PUBLIC_GOOGLE_MAPS_API_KEY ?? GOOGLE_MAPS_DEMO_KEY;

/**
 * Autocomplete fires this long after typing stops — never per keystroke.
 * Every Places prediction costs a Maps Platform call, and the free
 * allowance is finite; 300ms keeps suggestions feeling instant while
 * collapsing a burst of typing into one request. A session token (created
 * in the picker page) additionally groups the keystrokes + selection into
 * one billed session.
 */
export const MAPS_AUTOCOMPLETE_DEBOUNCE_MS = 300;

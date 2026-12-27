/**
 * Google Maps Platform key for the embedded maps (LocationPicker / ShopMap).
 *
 * `EXPO_PUBLIC_GOOGLE_MAPS_API_KEY` is the ONLY source. There is
 * deliberately no hardcoded fallback key in the repo: a published Google
 * demo key used to live here and was removed on 2026-12-24 so secret
 * scanning stays clean and no unowned key ships in the bundle (the
 * historical value is allowlisted in /.gitleaks.toml; restrict or kill
 * that key in Google Cloud Console independently). With no key set, the
 * picker degrades to manual address entry and ShopMap renders nothing —
 * never a fake map.
 *
 * Production setup: create your own Google Cloud project, enable only
 * Maps JavaScript API + Places API (New) + Geocoding API, restrict the key
 * (app bundle ID / package name for mobile, HTTP referrers for web), set
 * daily quota caps per API, and set EXPO_PUBLIC_GOOGLE_MAPS_API_KEY.
 * Backend twin: GOOGLE_MAPS_API_KEY (same project, server-side only).
 */
export const GOOGLE_MAPS_API_KEY = process.env.EXPO_PUBLIC_GOOGLE_MAPS_API_KEY ?? '';

/**
 * Autocomplete fires this long after typing stops — never per keystroke.
 * Every Places prediction costs a Maps Platform call, and the free
 * allowance is finite; 300ms keeps suggestions feeling instant while
 * collapsing a burst of typing into one request. A session token (created
 * in the picker page) additionally groups the keystrokes + selection into
 * one billed session.
 */
export const MAPS_AUTOCOMPLETE_DEBOUNCE_MS = 300;

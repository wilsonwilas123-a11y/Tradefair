/**
 * HTML pages for the two embedded Google Maps surfaces, plus the pure
 * helpers around them. Kept free of React/native imports so the builders
 * and message parsing are unit-testable without a WebView.
 *
 * Protocol (page -> React Native, via postMessage JSON):
 *   { type: 'tf-ready' }
 *   { type: 'tf-location', lat, lng, formattedAddress }
 *   { type: 'tf-error', message }
 *   { type: 'tf-locate-error', message }
 *
 * React Native -> page: `window.tfLocate()` (device geolocation) — called
 * only after the native side has asked for the location permission, so
 * the WebView prompt never surprises the user.
 *
 * Cost discipline is baked into the picker page:
 * - Autocomplete predictions fire only after `debounceMs` of no typing.
 * - One AutocompleteSessionToken groups typing + selection into a single
 *   billed Places session; it rotates after each resolved selection.
 * - A saved location is posted once with its coordinates; nothing ever
 *   re-geocodes it again (the backend stores it verbatim).
 */
import { MAPS_AUTOCOMPLETE_DEBOUNCE_MS } from './config';

/** A place resolved by the picker: coordinates + Google's formatted address. */
export interface SavedLocation {
  lat: number;
  lng: number;
  formatted_address: string;
}

/** One pin on a display map. `label` is shown when the pin is tapped. */
export interface MapPin {
  lat: number;
  lng: number;
  label?: string;
}

export type PickerMessage =
  | { kind: 'ready' }
  | { kind: 'location'; location: SavedLocation }
  | { kind: 'error'; message: string }
  | { kind: 'locate_error'; message: string };

const SCRIPT_URL = 'https://maps.googleapis.com/maps/api/js';

export function escapeHtml(value: string): string {
  return value
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function isValidCoords(lat: unknown, lng: unknown): boolean {
  return (
    typeof lat === 'number' && Number.isFinite(lat) && lat >= -90 && lat <= 90 &&
    typeof lng === 'number' && Number.isFinite(lng) && lng >= -180 && lng <= 180
  );
}

/** Parse one WebView postMessage payload. Anything malformed is null — the
 * picker ignores garbage rather than saving a wrong pin. */
export function parsePickerMessage(raw: unknown): PickerMessage | null {
  let data: unknown = raw;
  if (typeof raw === 'string') {
    try {
      data = JSON.parse(raw);
    } catch {
      return null;
    }
  }
  if (!data || typeof data !== 'object') return null;
  const msg = data as Record<string, unknown>;
  if (msg.type === 'tf-ready') return { kind: 'ready' };
  if (msg.type === 'tf-error') {
    return { kind: 'error', message: typeof msg.message === 'string' && msg.message ? msg.message : 'Map failed to load.' };
  }
  if (msg.type === 'tf-locate-error') {
    return { kind: 'locate_error', message: typeof msg.message === 'string' && msg.message ? msg.message : 'Could not find your location.' };
  }
  if (msg.type === 'tf-location') {
    const address = typeof msg.formattedAddress === 'string' ? msg.formattedAddress.trim() : '';
    if (!isValidCoords(msg.lat, msg.lng) || !address) return null;
    return {
      kind: 'location',
      location: { lat: msg.lat as number, lng: msg.lng as number, formatted_address: address },
    };
  }
  return null;
}

const PAGE_CSS = `
  html,body{margin:0;padding:0;height:100%;font-family:-apple-system,Roboto,Arial,sans-serif;}
  #map{position:absolute;inset:0;}
`;

function loaderScript(apiKey: string): string {
  return `<script async src="${SCRIPT_URL}?key=${encodeURIComponent(apiKey)}&libraries=places&callback=__tfInit"></script>`;
}

/**
 * The signup/address picker page: typed address with debounced Places
 * suggestions, a map with a draggable pin, and coordinates resolved through
 * Places details (selection) / Geocoding (pin drag). Posts the resolved
 * {lat, lng, formattedAddress} to React Native.
 */
export function buildLocationPickerHtml(opts: {
  apiKey: string;
  initial?: SavedLocation | null;
  debounceMs?: number;
}): string {
  const debounceMs = opts.debounceMs ?? MAPS_AUTOCOMPLETE_DEBOUNCE_MS;
  const initial = opts.initial ?? null;
  const centerLat = initial?.lat ?? 6.5244; // Lagos — the map's backdrop until a pin is chosen.
  const centerLng = initial?.lng ?? 3.3792;
  const initialAddress = initial ? escapeHtml(initial.formatted_address) : '';
  const hasInitial = initial && isValidCoords(initial.lat, initial.lng) ? 'true' : 'false';

  return `<!DOCTYPE html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1">
<style>
${PAGE_CSS}
#q{position:absolute;top:10px;left:10px;right:10px;z-index:2;box-sizing:border-box;
   padding:11px 12px;font-size:15px;border:1px solid #c9c9c9;border-radius:10px;background:#fff;}
#suggestions{position:absolute;top:56px;left:10px;right:10px;z-index:3;margin:0;padding:0;
   list-style:none;background:#fff;border:1px solid #ddd;border-radius:10px;overflow:hidden;
   box-shadow:0 4px 14px rgba(0,0,0,.18);display:none;}
#suggestions li{padding:11px 12px;font-size:14px;border-bottom:1px solid #eee;cursor:pointer;}
#suggestions li:last-child{border-bottom:none;}
#hint{position:absolute;left:10px;right:10px;bottom:10px;z-index:2;background:rgba(255,255,255,.92);
   border-radius:8px;padding:7px 10px;font-size:12px;color:#444;text-align:center;}
</style></head><body>
<input id="q" type="text" placeholder="Type your address" autocomplete="off" value="${initialAddress}">
<ul id="suggestions"></ul>
<div id="map"></div>
<div id="hint">Pick a suggestion, or drag the pin to fine-tune</div>
<script>
var DEBOUNCE_MS = ${debounceMs};
var HAS_INITIAL = ${hasInitial};
var INITIAL = { lat: ${centerLat}, lng: ${centerLng} };
function post(msg){
  if (window.ReactNativeWebView) window.ReactNativeWebView.postMessage(JSON.stringify(msg));
}
window.__tfInit = function(){
  var map = new google.maps.Map(document.getElementById('map'), {
    center: INITIAL, zoom: HAS_INITIAL ? 16 : 11
  });
  var marker = new google.maps.Marker({
    position: INITIAL, map: map, draggable: true,
    icon: HAS_INITIAL ? undefined : { path: google.maps.SymbolPath.CIRCLE, scale: 5, fillColor: '#888', fillOpacity: .55, strokeWeight: 1, strokeColor: '#555' }
  });
  var geocoder = new google.maps.Geocoder();
  var placesService = new google.maps.places.PlacesService(map);
  var autocompleteService = new google.maps.places.AutocompleteService();
  var sessionToken = new google.maps.places.AutocompleteSessionToken();
  var input = document.getElementById('q');
  var list = document.getElementById('suggestions');
  var debounceTimer = null;

  function clearSuggestions(){ list.innerHTML = ''; list.style.display = 'none'; }

  function resolve(lat, lng, useGeocoder){
    if (useGeocoder) {
      geocoder.geocode({ location: { lat: lat, lng: lng } }, function(results, status){
        var addr = (status === 'OK' && results && results[0]) ? results[0].formatted_address : '';
        post({ type: 'tf-location', lat: lat, lng: lng, formattedAddress: addr });
      });
    }
  }

  function fetchPredictions(){
    var value = input.value.trim();
    if (!value) { clearSuggestions(); return; }
    autocompleteService.getPlacePredictions(
      { input: value, sessionToken: sessionToken },
      function(predictions, status){
        if (status !== 'OK' || !predictions || !predictions.length) { clearSuggestions(); return; }
        list.innerHTML = '';
        predictions.slice(0, 5).forEach(function(p){
          var li = document.createElement('li');
          li.textContent = p.description;
          li.addEventListener('click', function(){ selectPlace(p.place_id); });
          list.appendChild(li);
        });
        list.style.display = 'block';
      });
  }

  function selectPlace(placeId){
    placesService.getDetails(
      { placeId: placeId, sessionToken: sessionToken, fields: ['geometry', 'formatted_address'] },
      function(place, status){
        clearSuggestions();
        // Rotate the session: this selection closes the billed session, the
        // next search starts a fresh one.
        sessionToken = new google.maps.places.AutocompleteSessionToken();
        if (status !== 'OK' || !place || !place.geometry || !place.geometry.location) {
          post({ type: 'tf-error', message: 'Could not resolve that address.' });
          return;
        }
        var loc = place.geometry.location;
        var lat = loc.lat(), lng = loc.lng();
        var addr = place.formatted_address || '';
        marker.setPosition(loc);
        marker.setIcon(undefined);
        map.setCenter(loc); map.setZoom(16);
        input.value = addr;
        post({ type: 'tf-location', lat: lat, lng: lng, formattedAddress: addr });
      });
  }

  input.addEventListener('input', function(){
    clearTimeout(debounceTimer);
    debounceTimer = setTimeout(fetchPredictions, DEBOUNCE_MS);
  });

  marker.addListener('dragend', function(){
    var pos = marker.getPosition();
    if (!pos) return;
    marker.setIcon(undefined);
    resolve(pos.lat(), pos.lng(), true);
  });

  // Device location, invoked by React Native only after the user granted
  // the location permission (Android) — the prompt the user sees is the
  // one they just agreed to. Reverse-geocodes here so the saved pin
  // arrives through the same tf-location path as a searched/dragged pin;
  // falls back to the raw coordinates as the address text rather than
  // dropping a located pin on a geocoder hiccup.
  window.tfLocate = function(){
    if (!navigator.geolocation) {
      post({ type: 'tf-locate-error', message: 'Location is not available on this device.' });
      return;
    }
    navigator.geolocation.getCurrentPosition(function(position){
      var lat = position.coords.latitude, lng = position.coords.longitude;
      var loc = { lat: lat, lng: lng };
      marker.setPosition(loc);
      marker.setIcon(undefined);
      map.setCenter(loc); map.setZoom(16);
      input.value = '';
      geocoder.geocode({ location: loc }, function(results, status){
        var addr = (status === 'OK' && results && results[0]) ? results[0].formatted_address : '';
        if (!addr) addr = lat.toFixed(6) + ', ' + lng.toFixed(6);
        input.value = addr;
        post({ type: 'tf-location', lat: lat, lng: lng, formattedAddress: addr });
      });
    }, function(){
      post({ type: 'tf-locate-error', message: 'Could not find your location. Check location services, or drop the pin manually.' });
    }, { enableHighAccuracy: true, timeout: 10000, maximumAge: 60000 });
  };

  post({ type: 'tf-ready' });
};
</script>
${loaderScript(opts.apiKey)}
</body></html>`;
}

/**
 * Display-only map: one pin per {lat, lng, label}, framed to fit all of
 * them. Used for the seller's shop location, shipment pickup/drop-off pins,
 * and (later) multi-shop maps.
 */
export function buildShopMapHtml(opts: { apiKey: string; pins: MapPin[] }): string {
  const pins = opts.pins.filter((p) => isValidCoords(p.lat, p.lng));
  const pinsJson = JSON.stringify(pins.map((p) => ({
    lat: p.lat,
    lng: p.lng,
    label: typeof p.label === 'string' ? p.label : '',
  })));

  return `<!DOCTYPE html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1">
<style>${PAGE_CSS}</style></head><body>
<div id="map"></div>
<script>
var PINS = ${pinsJson};
function post(msg){
  if (window.ReactNativeWebView) window.ReactNativeWebView.postMessage(JSON.stringify(msg));
}
window.__tfInit = function(){
  var map = new google.maps.Map(document.getElementById('map'), {
    center: { lat: 6.5244, lng: 3.3792 }, zoom: 11
  });
  if (!PINS.length) { post({ type: 'tf-ready' }); return; }
  var bounds = new google.maps.LatLngBounds();
  var info = new google.maps.InfoWindow();
  PINS.forEach(function(pin){
    var pos = { lat: pin.lat, lng: pin.lng };
    var marker = new google.maps.Marker({ position: pos, map: map, title: pin.label || '' });
    bounds.extend(pos);
    if (pin.label) {
      marker.addListener('click', function(){
        var div = document.createElement('div');
        div.textContent = pin.label;
        div.style.maxWidth = '220px';
        info.setContent(div);
        info.open(map, marker);
      });
    }
  });
  if (PINS.length === 1) { map.setCenter(PINS[0]); map.setZoom(15); }
  else { map.fitBounds(bounds, 28); }
  post({ type: 'tf-ready' });
};
</script>
${loaderScript(opts.apiKey)}
</body></html>`;
}

/**
 * Maps helpers: the pure HTML builders and the WebView message parser.
 * The live Google behaviour is not (and cannot be) unit-tested here — what
 * is pinned is our contract with the page: debounce before any Places call,
 * session-token rotation, draggable-pin resolution, and strict parsing so a
 * malformed message can never become a saved wrong pin.
 */
import {
  GOOGLE_MAPS_API_KEY, GOOGLE_MAPS_DEMO_KEY, MAPS_AUTOCOMPLETE_DEBOUNCE_MS,
} from '../config';
import { buildLocationPickerHtml, buildShopMapHtml, escapeHtml, parsePickerMessage } from '../html';

describe('config', () => {
  it('defaults to the Google demo key when no env key is set', () => {
    expect(GOOGLE_MAPS_API_KEY).toBeTruthy();
    expect(GOOGLE_MAPS_DEMO_KEY.startsWith('AIza')).toBe(true);
    expect(GOOGLE_MAPS_DEMO_KEY.length).toBeGreaterThan(20);
  });

  it('debounces autocomplete well past a single keystroke burst', () => {
    expect(MAPS_AUTOCOMPLETE_DEBOUNCE_MS).toBeGreaterThanOrEqual(300);
  });
});

describe('escapeHtml', () => {
  it('escapes markup-significant characters', () => {
    expect(escapeHtml('<script a="b">\'&')).toBe('&lt;script a=&quot;b&quot;&gt;&#39;&amp;');
  });
});

describe('buildLocationPickerHtml', () => {
  const html = buildLocationPickerHtml({ apiKey: 'test-key' });

  it('loads the Maps JS API with the places library', () => {
    expect(html).toContain('https://maps.googleapis.com/maps/api/js?key=test-key&libraries=places');
  });

  it('debounces predictions instead of firing per keystroke', () => {
    expect(html).toContain(`var DEBOUNCE_MS = ${MAPS_AUTOCOMPLETE_DEBOUNCE_MS};`);
    expect(html).toContain('setTimeout(fetchPredictions, DEBOUNCE_MS)');
    expect(html).toContain('clearTimeout(debounceTimer)');
  });

  it('uses a session token and rotates it after a selection', () => {
    expect(html).toContain('AutocompleteSessionToken');
    expect(html).toContain('sessionToken = new google.maps.places.AutocompleteSessionToken()');
  });

  it('resolves selections to coordinates and posts them to React Native', () => {
    expect(html).toContain("type: 'tf-location'");
    expect(html).toContain('place_id');
    expect(html).toContain('formatted_address');
  });

  it('fine-tunes via a draggable pin with reverse geocoding', () => {
    expect(html).toContain('draggable: true');
    expect(html).toContain("addListener('dragend'");
    expect(html).toContain('geocoder.geocode');
  });

  it('seeds an existing pin and escapes its address into the input', () => {
    const seeded = buildLocationPickerHtml({
      apiKey: 'k',
      initial: { lat: 6.465, lng: 3.394, formatted_address: '9 "Wuse" Way <Abuja>' },
    });
    expect(seeded).toContain('lat: 6.465');
    expect(seeded).toContain('value="9 &quot;Wuse&quot; Way &lt;Abuja&gt;"');
    expect(seeded).toContain('HAS_INITIAL = true');
  });
});

describe('buildShopMapHtml', () => {
  it('embeds pins as JSON and frames the map to fit them', () => {
    const html = buildShopMapHtml({
      apiKey: 'k',
      pins: [
        { lat: 6.465, lng: 3.394, label: 'Pickup · 9 Wuse Way' },
        { lat: 6.428, lng: 3.421, label: 'Drop-off · 2 Garki Road' },
      ],
    });
    expect(html).toContain('"lat":6.465');
    expect(html).toContain('Pickup · 9 Wuse Way');
    expect(html).toContain('fitBounds');
  });

  it('drops out-of-range pins instead of breaking the map', () => {
    const html = buildShopMapHtml({ apiKey: 'k', pins: [{ lat: 999, lng: 0, label: 'Nowhere' }] });
    expect(html).not.toContain('Nowhere');
    expect(html).toContain('PINS = []');
  });
});

describe('device location in the picker page', () => {
  it('exposes tfLocate via the page geolocation + geocoder', () => {
    const html = buildLocationPickerHtml({ apiKey: 'k' });
    expect(html).toContain('window.tfLocate');
    expect(html).toContain('navigator.geolocation.getCurrentPosition');
    expect(html).toContain('tf-locate-error');
  });
});

describe('parsePickerMessage', () => {
  it('parses a resolved location', () => {
    const raw = JSON.stringify({ type: 'tf-location', lat: 6.465, lng: 3.394, formattedAddress: '9 Wuse Way' });
    expect(parsePickerMessage(raw)).toEqual({
      kind: 'location',
      location: { lat: 6.465, lng: 3.394, formatted_address: '9 Wuse Way' },
    });
  });

  it('recognises ready and error messages', () => {
    expect(parsePickerMessage('{"type":"tf-ready"}')).toEqual({ kind: 'ready' });
    expect(parsePickerMessage('{"type":"tf-error","message":"nope"}')).toEqual({ kind: 'error', message: 'nope' });
  });

  it('parses locate errors without treating them as map failures', () => {
    expect(parsePickerMessage('{"type":"tf-locate-error","message":"no fix"}')).toEqual({
      kind: 'locate_error',
      message: 'no fix',
    });
    // A locate error must never be confused with a fatal map error: the
    // picker stays alive and only the locate attempt failed.
    expect(parsePickerMessage('{"type":"tf-locate-error"}')).toEqual({
      kind: 'locate_error',
      message: 'Could not find your location.',
    });
  });

  it('rejects garbage and impossible coordinates', () => {
    expect(parsePickerMessage('not json')).toBeNull();
    expect(parsePickerMessage('{"type":"tf-location","lat":999,"lng":3,"formattedAddress":"x"}')).toBeNull();
    expect(parsePickerMessage('{"type":"tf-location","lat":6,"lng":3,"formattedAddress":"  "}')).toBeNull();
    expect(parsePickerMessage('{"type":"tf-location","lat":"6","lng":3,"formattedAddress":"x"}')).toBeNull();
    expect(parsePickerMessage('{"type":"something-else"}')).toBeNull();
    expect(parsePickerMessage(null)).toBeNull();
  });
});

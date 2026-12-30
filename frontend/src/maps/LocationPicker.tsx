/**
 * Address capture with a Google Map pin.
 *
 * The user types an address, picks a Places suggestion (debounced, one
 * billed session), and can drag the pin to fine-tune. Every resolved pin is
 * handed to the parent as {lat, lng, formatted_address} — the parent saves
 * it (buyer: default delivery address; seller: shop pin) and it is reused
 * verbatim at shipment time, never re-geocoded.
 *
 * Honest degradation: if the Maps script cannot load (no network, or the
 * demo key's referrer restriction refuses this WebView), the picker swaps
 * to manual address text instead of showing a dead map. Coordinates then
 * stay unset until the user pins on a device where Maps loads — the manual
 * text is still saved by the parent exactly like the old free-text field.
 */
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { StyleSheet, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { MaterialIcons } from '@expo/vector-icons';
import { WebView } from 'react-native-webview';
import { typography, useTradeFairColors } from '@theme';
import { requestLocationPermission, showLocationDeniedAlert } from '@utils/permissions';
import { GOOGLE_MAPS_API_KEY } from './config';
import { buildLocationPickerHtml, parsePickerMessage, type SavedLocation } from './html';

interface Props {
  value: SavedLocation | null;
  onChange: (location: SavedLocation | null) => void;
  label?: string;
  /** Fallback text address (parent-owned, e.g. the legacy device preference). */
  manualAddress?: string;
  onManualAddress?: (text: string) => void;
  height?: number;
}

/** How long to wait for the Maps script before admitting defeat to manual entry. */
const READY_TIMEOUT_MS = 8000;

export const LocationPicker: React.FC<Props> = ({
  value, onChange, label, manualAddress, onManualAddress, height = 300,
}) => {
  const c = useTradeFairColors();
  // With no Maps key there is nothing to load: go straight to manual entry instead of showing an
  // empty bordered box for the whole timeout.
  const [mapsFailed, setMapsFailed] = useState(!GOOGLE_MAPS_API_KEY);
  const [ready, setReady] = useState(false);
  const [manualText, setManualText] = useState(manualAddress ?? '');
  const [locating, setLocating] = useState(false);
  const [locateError, setLocateError] = useState<string | null>(null);
  const initialRef = useRef<SavedLocation | null>(value);
  const webViewRef = useRef<WebView>(null);

  useEffect(() => {
    if (ready || mapsFailed) return;
    const timer = setTimeout(() => setMapsFailed(true), READY_TIMEOUT_MS);
    return () => clearTimeout(timer);
  }, [ready, mapsFailed]);

  const html = useMemo(
    () => buildLocationPickerHtml({ apiKey: GOOGLE_MAPS_API_KEY, initial: initialRef.current }),
    [],
  );

  const handleManual = (text: string) => {
    setManualText(text);
    onManualAddress?.(text);
  };

  // Permission first, device fix second: the OS dialog is the user's
  // consent moment, and the page only asks its WebView geolocation after
  // the native side has it. Denial leaves the manual pin fully usable.
  const handleUseMyLocation = async () => {
    setLocateError(null);
    const outcome = await requestLocationPermission();
    if (outcome === 'denied' || outcome === 'blocked') {
      showLocationDeniedAlert(outcome);
      return;
    }
    setLocating(true);
    webViewRef.current?.injectJavaScript('window.tfLocate && window.tfLocate(); true;');
  };

  return (
    <View style={styles.wrap}>
      {!!label && (
        <Text style={[typography.labelLg, { color: c.onSurface }]}>{label}</Text>
      )}
      {!mapsFailed ? (
        <>
          <View style={[styles.mapBox, { borderColor: c.divider, height }]}>
            <WebView
              ref={webViewRef}
              source={{ html }}
              javaScriptEnabled
              originWhitelist={['*']}
              scrollEnabled={false}
              onMessage={(event) => {
                const msg = parsePickerMessage(event.nativeEvent.data);
                if (!msg) return;
                if (msg.kind === 'ready') setReady(true);
                else if (msg.kind === 'location') {
                  setLocating(false);
                  setLocateError(null);
                  onChange(msg.location);
                } else if (msg.kind === 'locate_error') {
                  setLocating(false);
                  setLocateError(msg.message);
                } else if (msg.kind === 'error') setMapsFailed(true);
              }}
              onError={() => setMapsFailed(true)}
              accessibilityLabel="Map location picker"
            />
          </View>
          <TouchableOpacity
            onPress={() => { handleUseMyLocation().catch(() => undefined); }}
            disabled={locating}
            accessibilityRole="button"
            accessibilityLabel="Use my current location"
            style={styles.locateRow}
          >
            <MaterialIcons name="my-location" size={18} color={c.primary} />
            <Text style={[typography.bodySm, { color: c.primary }]}>
              {locating ? 'Finding you…' : 'Use my current location'}
            </Text>
          </TouchableOpacity>
          {locateError ? (
            <Text style={[typography.bodySm, { color: c.error }]} accessibilityLiveRegion="polite">
              {locateError}
            </Text>
          ) : null}
          {value ? (
            <View style={styles.chosenRow}>
              <MaterialIcons name="location-on" size={18} color={c.primary} />
              <Text style={[typography.bodySm, styles.chosenText, { color: c.onSurface }]} numberOfLines={2}>
                {value.formatted_address}
              </Text>
              <TouchableOpacity
                onPress={() => onChange(null)}
                accessibilityRole="button"
                accessibilityLabel="Clear chosen location"
                hitSlop={8}
              >
                <MaterialIcons name="close" size={18} color={c.onSurfaceVariant} />
              </TouchableOpacity>
            </View>
          ) : (
            <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>
              Search your address, then fine-tune the pin if it landed on the wrong building.
            </Text>
          )}
        </>
      ) : (
        <View style={styles.wrap}>
          <TextInput
            value={manualText}
            onChangeText={handleManual}
            placeholder="Type the address"
            placeholderTextColor={c.outline}
            style={[styles.input, { color: c.onSurface, backgroundColor: c.field, borderColor: c.divider }]}
            accessibilityLabel="Address (map unavailable)"
          />
          <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>
            The map could not load here, so type the address instead. You can drop an exact pin
            later from a device with maps available.
          </Text>
        </View>
      )}
    </View>
  );
};

const styles = StyleSheet.create({
  wrap: { gap: 8 },
  mapBox: { borderWidth: 1, borderRadius: 12, overflow: 'hidden' },
  chosenRow: { flexDirection: 'row', alignItems: 'center', gap: 6 },
  locateRow: { flexDirection: 'row', alignItems: 'center', gap: 6, paddingVertical: 2 },
  chosenText: { flex: 1 },
  input: { borderWidth: 1, borderRadius: 10, padding: 12, fontSize: 15 },
});

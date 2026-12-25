/**
 * Read-only map pins: a seller's shop, a shipment's pickup/drop-off, …
 *
 * Renders nothing without at least one valid pin, and degrades to the pin
 * labels as plain text if the Maps script cannot load — a missing map is
 * honest, a fake one would not be. Coordinates come from records saved at
 * signup/booking time; this component never geocodes anything.
 */
import React, { useEffect, useMemo, useState } from 'react';
import { StyleSheet, Text, View } from 'react-native';
import { WebView } from 'react-native-webview';
import { typography, useTradeFairColors } from '@theme';
import { GOOGLE_MAPS_API_KEY } from './config';
import { buildShopMapHtml, parsePickerMessage, type MapPin } from './html';

interface Props {
  pins: MapPin[];
  height?: number;
}

const READY_TIMEOUT_MS = 8000;

function validPins(pins: MapPin[]): MapPin[] {
  return pins.filter(
    (p) => Number.isFinite(p.lat) && p.lat >= -90 && p.lat <= 90 &&
      Number.isFinite(p.lng) && p.lng >= -180 && p.lng <= 180,
  );
}

export const ShopMap: React.FC<Props> = ({ pins, height = 200 }) => {
  const c = useTradeFairColors();
  const clean = useMemo(() => validPins(pins), [pins]);
  const [failed, setFailed] = useState(false);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    if (ready || failed || clean.length === 0) return;
    const timer = setTimeout(() => setFailed(true), READY_TIMEOUT_MS);
    return () => clearTimeout(timer);
  }, [ready, failed, clean.length]);

  const html = useMemo(
    () => buildShopMapHtml({ apiKey: GOOGLE_MAPS_API_KEY, pins: clean }),
    [clean],
  );

  if (clean.length === 0) return null;

  if (failed) {
    const labels = clean.map((p) => p.label).filter(Boolean) as string[];
    if (!labels.length) return null;
    return (
      <View style={[styles.fallback, { borderColor: c.divider, backgroundColor: c.field }]}>
        {labels.map((label) => (
          <Text key={label} style={[typography.bodySm, { color: c.onSurfaceVariant }]}>📍 {label}</Text>
        ))}
      </View>
    );
  }

  return (
    <View style={[styles.box, { borderColor: c.divider, height }]}>
      <WebView
        source={{ html }}
        javaScriptEnabled
        originWhitelist={['*']}
        scrollEnabled={false}
        onMessage={(event) => {
          const msg = parsePickerMessage(event.nativeEvent.data);
          if (!msg) return;
          if (msg.kind === 'ready') setReady(true);
          else if (msg.kind === 'error') setFailed(true);
        }}
        onError={() => setFailed(true)}
        accessibilityLabel="Map"
      />
    </View>
  );
};

/** Same component under the name order-confirmation/admin screens use. */
export const AddressMap = ShopMap;

const styles = StyleSheet.create({
  box: { borderWidth: 1, borderRadius: 12, overflow: 'hidden' },
  fallback: { borderWidth: 1, borderRadius: 12, padding: 10, gap: 4 },
});

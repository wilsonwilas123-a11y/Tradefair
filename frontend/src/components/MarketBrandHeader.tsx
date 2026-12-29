import React from 'react';
import { StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { MaterialIcons } from '@expo/vector-icons';
import { typography, useTradeFairColors } from '@theme';

/**
 * The flagship TradeFair top bar shared by the marketplace and discovery
 * screens (Stitch "Flagship Mobile App Top Bar"): emerald brand mark, the
 * TradeFair title with a location pill, an optional back button, and a
 * right-hand slot for controls (dual-mode pill, links, etc.).
 */
interface Props {
  onBack?: () => void;
  location?: string;
  onLocationPress?: () => void;
  rightExtra?: React.ReactNode;
  children?: React.ReactNode;
}

export function MarketBrandHeader({ onBack, location, onLocationPress, rightExtra, children }: Props) {
  const c = useTradeFairColors();
  return (
    <View style={[s.header, { borderColor: c.outlineVariant, backgroundColor: c.surface }]}>
      <View style={s.left}>
        {onBack ? (
          <TouchableOpacity onPress={onBack} accessibilityLabel="Go back" style={[s.roundBtn, { borderColor: c.outlineVariant, backgroundColor: c.surface }]}>
            <MaterialIcons name="arrow-back" size={22} color={c.onSurface} />
          </TouchableOpacity>
        ) : (
          <View style={[s.brandMark, { backgroundColor: c.primary }]}>
            <MaterialIcons name="storefront" size={18} color={c.onPrimary} />
          </View>
        )}
        <View style={s.flex}>
          <Text style={[typography.titleMd, { color: c.onSurface }]} numberOfLines={1}>TradeFair</Text>
          <TouchableOpacity onPress={onLocationPress} disabled={!onLocationPress} accessibilityRole="button" style={s.locationPill}>
            <MaterialIcons name="location-on" size={13} color={c.primary} />
            <Text style={[typography.labelSm, { color: c.primary }]} numberOfLines={1}>{location || 'Near you'}</Text>
            <MaterialIcons name="expand-more" size={13} color={c.primary} />
          </TouchableOpacity>
        </View>
      </View>
      <View style={s.right}>{rightExtra ?? children}</View>
    </View>
  );
}

const s = StyleSheet.create({
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 10, paddingHorizontal: 16, paddingVertical: 8, minHeight: 60, borderBottomWidth: StyleSheet.hairlineWidth },
  left: { flexDirection: 'row', alignItems: 'center', gap: 10, minWidth: 0, flex: 1 },
  flex: { flex: 1, minWidth: 0 },
  brandMark: { width: 32, height: 32, borderRadius: 8, alignItems: 'center', justifyContent: 'center', flexShrink: 0 },
  roundBtn: { width: 36, height: 36, borderRadius: 18, borderWidth: 1, alignItems: 'center', justifyContent: 'center', flexShrink: 0 },
  locationPill: { flexDirection: 'row', alignItems: 'center', gap: 2, marginTop: 2 },
  right: { flexDirection: 'row', alignItems: 'center', gap: 10, flexShrink: 0 },
});

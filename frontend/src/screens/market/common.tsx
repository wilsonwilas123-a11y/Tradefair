import React, { useMemo } from 'react';
import { StyleSheet, Text, TouchableOpacity, View, type ViewStyle } from 'react-native';
import { MaterialIcons } from '@expo/vector-icons';
import { lightColors, typography, useTradeFairColors, type TradeFairColors } from '@theme';

function makeStyles(colors: TradeFairColors) {
  return StyleSheet.create({
    safe: { flex: 1, backgroundColor: colors.background },
    header: { flexDirection: 'row', alignItems: 'center', paddingHorizontal: 16, paddingVertical: 8, minHeight: 60, gap: 12, borderBottomWidth: StyleSheet.hairlineWidth, borderColor: colors.divider, backgroundColor: colors.surface },
    back: { width: 42, height: 42, borderRadius: 21, borderWidth: 1, borderColor: colors.divider, backgroundColor: colors.surfaceContainerLow, alignItems: 'center', justifyContent: 'center' },
    title: { flex: 1, ...typography.titleLg, color: colors.onSurface },
    right: { minWidth: 40, alignItems: 'flex-end', justifyContent: 'center' } as ViewStyle,
    link: { color: colors.primary, fontWeight: '600' },
    body: { padding: 16, gap: 14, width: '100%', maxWidth: 760, alignSelf: 'center' },
    row: { flexDirection: 'row', alignItems: 'center', gap: 8 },
    wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
    flex: { flex: 1 },
    center: { flex: 1, alignItems: 'center', justifyContent: 'center', gap: 12, padding: 24 },
    input: { minHeight: 50, borderWidth: 1, borderColor: colors.outlineVariant, borderRadius: 10, paddingHorizontal: 14, paddingVertical: 11, fontSize: 16, color: colors.onSurface, backgroundColor: colors.surface },
    h1: { ...typography.headlineMd, color: colors.onSurface },
    h2: { ...typography.titleLg, color: colors.onSurface, marginTop: 8 },
    text: { fontSize: 14, color: colors.onSurface },
    muted: { fontSize: 13, color: colors.onSurfaceVariant },
    error: { color: colors.error, fontSize: 13 },
    empty: { textAlign: 'center', color: colors.onSurfaceVariant, marginTop: 40 },
    card: { borderWidth: 1, borderColor: colors.outlineVariant, borderRadius: 16, padding: 14, gap: 6, backgroundColor: colors.surface },
    price: { ...typography.titleMd, color: colors.primary },
    chip: { minHeight: 38, justifyContent: 'center', borderWidth: 1, borderColor: colors.outlineVariant, borderRadius: 20, paddingHorizontal: 14, paddingVertical: 7, backgroundColor: colors.surface },
    chipOn: { backgroundColor: colors.primary, borderColor: colors.primary },
    chipText: { color: colors.onSurface, fontSize: 13 },
    chipOnText: { color: colors.onPrimary, fontSize: 13, fontWeight: '700' },
    button: { minHeight: 50, backgroundColor: colors.primary, borderRadius: 10, paddingHorizontal: 16, paddingVertical: 13, alignItems: 'center', justifyContent: 'center' },
    buttonPlain: { backgroundColor: 'transparent', borderWidth: 1, borderColor: colors.primary },
    buttonDanger: { backgroundColor: 'transparent', borderWidth: 1, borderColor: colors.error },
    buttonText: { color: colors.onPrimary, fontWeight: '700', fontSize: 15 },
    buttonPlainText: { color: colors.primary },
    buttonDangerText: { color: colors.error },
    dim: { opacity: 0.5 },
    photo: { width: '100%', height: 220, borderRadius: 14, backgroundColor: colors.surfaceContainerHigh },
    photoRow: { flexDirection: 'row', flexWrap: 'wrap', gap: 10, marginTop: 8 },
    photoThumb: { width: 84, height: 84 },
    photoThumbImage: { width: 84, height: 84, borderRadius: 10, backgroundColor: colors.surfaceContainerHigh },
    photoThumbRemove: { position: 'absolute', top: -8, right: -8, width: 24, height: 24, borderRadius: 12, backgroundColor: colors.error, alignItems: 'center', justifyContent: 'center' },
  });
}

export const Header: React.FC<{ title: string; onBack?: () => void; right?: React.ReactNode }> = ({
  title,
  onBack,
  right,
}) => {
  const colors = useTradeFairColors();
  const styles = useMemo(() => makeStyles(colors), [colors]);
  return (
    <View style={styles.header}>
      {onBack ? (
        <TouchableOpacity onPress={onBack} accessibilityRole="button" accessibilityLabel="Go back" style={styles.back}>
          <MaterialIcons name="arrow-back" size={22} color={colors.onSurface} />
        </TouchableOpacity>
      ) : (
        <View style={{ width: 42 }} />
      )}
      <Text style={styles.title} numberOfLines={1}>
        {title}
      </Text>
      <View style={styles.right}>{right}</View>
    </View>
  );
};

export const Chip: React.FC<{ label: string; on: boolean; onPress: () => void }> = ({ label, on, onPress }) => {
  const colors = useTradeFairColors();
  const styles = useMemo(() => makeStyles(colors), [colors]);
  return (
    <TouchableOpacity style={[styles.chip, on && styles.chipOn]} onPress={onPress} accessibilityRole="button">
      <Text style={on ? styles.chipOnText : styles.chipText}>{label}</Text>
    </TouchableOpacity>
  );
};

export const Button: React.FC<{
  label: string;
  onPress: () => void;
  disabled?: boolean;
  tone?: 'primary' | 'plain' | 'danger';
}> = ({ label, onPress, disabled, tone = 'primary' }) => {
  const colors = useTradeFairColors();
  const styles = useMemo(() => makeStyles(colors), [colors]);
  return (
    <TouchableOpacity
      style={[styles.button, tone === 'plain' && styles.buttonPlain, tone === 'danger' && styles.buttonDanger, disabled && styles.dim]}
      onPress={onPress}
      disabled={disabled}
      accessibilityRole="button"
    >
      <Text style={[styles.buttonText, tone === 'plain' && styles.buttonPlainText, tone === 'danger' && styles.buttonDangerText]}>
        {label}
      </Text>
    </TouchableOpacity>
  );
};

export const STATUS_LABEL: Record<string, string> = {
  requested: 'Waiting for seller',
  approved: 'Approved',
  rejected: 'Declined',
  cancelled: 'Cancelled',
  shipped: 'On the way',
  completed: 'Completed',
};

/**
 * Legacy shared stylesheet for the market screens that still spread these
 * styles. Built from the light palette (the white default), so it renders the
 * default theme correctly; screens should migrate to `useTradeFairColors()`
 * with a local `makeStyles(colors)` as they are touched — see the ratchet in
 * `theme/__tests__/static-colors.test.ts`.
 */
export const styles = makeStyles(lightColors);

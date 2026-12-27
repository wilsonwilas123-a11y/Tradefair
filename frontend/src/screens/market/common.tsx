import React, { useMemo } from 'react';
import { StyleSheet, Text, TouchableOpacity, View, type ViewStyle } from 'react-native';
import { MaterialIcons } from '@expo/vector-icons';
import { lightColors, typography, useTradeFairColors, type TradeFairColors } from '@theme';

function makeStyles(colors: TradeFairColors) {
  return StyleSheet.create({
    safe: { flex: 1, backgroundColor: colors.background },
    header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: 12, minHeight: 58, gap: 8, backgroundColor: colors.surface },
    title: { flex: 1, textAlign: 'center', ...typography.titleLg, color: colors.onSurface },
    right: { minWidth: 44, alignItems: 'flex-end' } as ViewStyle,
    iconButton: { width: 44, height: 44, borderRadius: 12, alignItems: 'center', justifyContent: 'center' },
    link: { ...typography.labelMd, color: colors.primary, paddingHorizontal: 6, paddingVertical: 12 },
    body: { padding: 16, gap: 12 },
    row: { flexDirection: 'row', alignItems: 'center', gap: 8 },
    wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
    flex: { flex: 1 },
    center: { flex: 1, alignItems: 'center', justifyContent: 'center', gap: 12, padding: 24 },
    input: { ...typography.bodyLg, borderWidth: 1, borderColor: colors.outlineVariant, backgroundColor: colors.field, borderRadius: 12, paddingHorizontal: 14, minHeight: 48, color: colors.onSurface },
    h1: { ...typography.titleLg, color: colors.onSurface },
    h2: { ...typography.titleMd, color: colors.onSurface, marginTop: 8 },
    text: { ...typography.bodyMd, color: colors.onSurface },
    muted: { ...typography.bodySm, color: colors.onSurfaceVariant },
    error: { ...typography.bodySm, color: colors.error },
    empty: { ...typography.bodyMd, textAlign: 'center', color: colors.onSurfaceVariant, marginTop: 40 },
    card: { borderWidth: 1, borderColor: colors.outlineVariant, backgroundColor: colors.surface, borderRadius: 14, padding: 12, gap: 4 },
    price: { ...typography.titleMd, color: colors.primary, fontVariant: ['tabular-nums'] },
    chip: { borderWidth: 1, borderColor: colors.outlineVariant, backgroundColor: colors.surface, borderRadius: 999, paddingHorizontal: 14, minHeight: 36, justifyContent: 'center' },
    chipOn: { backgroundColor: colors.primary, borderColor: colors.primary },
    chipText: { ...typography.labelMd, color: colors.onSurface },
    chipOnText: { ...typography.labelMd, color: colors.onPrimary },
    button: { backgroundColor: colors.primary, borderRadius: 12, minHeight: 48, paddingHorizontal: 16, alignItems: 'center', justifyContent: 'center' },
    buttonPlain: { backgroundColor: 'transparent', borderWidth: 1, borderColor: colors.primary },
    buttonDanger: { backgroundColor: 'transparent', borderWidth: 1, borderColor: colors.error },
    buttonText: { ...typography.labelLg, color: colors.onPrimary },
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

/** Theme-aware market stylesheet. Prefer this over the legacy static `styles` export. */
export function useMarketStyles() {
  const colors = useTradeFairColors();
  return useMemo(() => makeStyles(colors), [colors]);
}

export const Header: React.FC<{ title: string; onBack?: () => void; right?: React.ReactNode }> = ({
  title,
  onBack,
  right,
}) => {
  const colors = useTradeFairColors();
  const styles = useMemo(() => makeStyles(colors), [colors]);
  return (
    <View style={[styles.header, { borderBottomWidth: StyleSheet.hairlineWidth, borderBottomColor: colors.outlineVariant }]}>
      {onBack ? (
        <TouchableOpacity
          onPress={onBack}
          accessibilityRole="button"
          accessibilityLabel="Go back"
          hitSlop={{ top: 6, bottom: 6, left: 6, right: 6 }}
          style={styles.iconButton}
        >
          <MaterialIcons name="arrow-back" size={22} color={colors.onSurface} />
        </TouchableOpacity>
      ) : (
        <View style={styles.iconButton} />
      )}
      <Text style={styles.title} numberOfLines={1} accessibilityRole="header">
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
    <TouchableOpacity
      style={[styles.chip, on && styles.chipOn]}
      onPress={onPress}
      accessibilityRole="button"
      accessibilityState={{ selected: on }}
      hitSlop={{ top: 6, bottom: 6 }}
    >
      <Text style={on ? styles.chipOnText : styles.chipText} maxFontSizeMultiplier={1.2}>{label}</Text>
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
      accessibilityState={{ disabled: !!disabled }}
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

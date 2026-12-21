import React from 'react';
import { StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { colors } from '@theme';

export const Header: React.FC<{ title: string; onBack?: () => void; right?: React.ReactNode }> = ({
  title,
  onBack,
  right,
}) => (
  <View style={styles.header}>
    {onBack ? (
      <TouchableOpacity onPress={onBack} accessibilityRole="button">
        <Text style={styles.link}>Back</Text>
      </TouchableOpacity>
    ) : (
      <View style={{ width: 40 }} />
    )}
    <Text style={styles.title} numberOfLines={1}>
      {title}
    </Text>
    <View style={styles.right}>{right}</View>
  </View>
);

export const Chip: React.FC<{ label: string; on: boolean; onPress: () => void }> = ({ label, on, onPress }) => (
  <TouchableOpacity style={[styles.chip, on && styles.chipOn]} onPress={onPress} accessibilityRole="button">
    <Text style={on ? styles.chipOnText : styles.chipText}>{label}</Text>
  </TouchableOpacity>
);

export const Button: React.FC<{
  label: string;
  onPress: () => void;
  disabled?: boolean;
  tone?: 'primary' | 'plain' | 'danger';
}> = ({ label, onPress, disabled, tone = 'primary' }) => (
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

export const STATUS_LABEL: Record<string, string> = {
  requested: 'Waiting for seller',
  approved: 'Approved',
  rejected: 'Declined',
  cancelled: 'Cancelled',
  shipped: 'On the way',
  completed: 'Completed',
};

export const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: '#FFFFFF' },
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', padding: 16, gap: 8 },
  title: { flex: 1, textAlign: 'center', fontSize: 18, fontWeight: '700', color: colors.onSurface },
  right: { minWidth: 40, alignItems: 'flex-end' },
  link: { color: colors.primary, fontWeight: '600' },
  body: { padding: 16, gap: 12 },
  row: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  flex: { flex: 1 },
  center: { flex: 1, alignItems: 'center', justifyContent: 'center', gap: 12, padding: 24 },
  input: { borderWidth: 1, borderColor: colors.outlineVariant, borderRadius: 12, padding: 12, fontSize: 16, color: colors.onSurface },
  h1: { fontSize: 20, fontWeight: '700', color: colors.onSurface },
  h2: { fontSize: 15, fontWeight: '700', color: colors.onSurface, marginTop: 8 },
  text: { fontSize: 14, color: colors.onSurface },
  muted: { fontSize: 13, color: colors.onSurfaceVariant },
  error: { color: '#B91C1C', fontSize: 13 },
  empty: { textAlign: 'center', color: colors.onSurfaceVariant, marginTop: 40 },
  card: { borderWidth: 1, borderColor: colors.outlineVariant, borderRadius: 14, padding: 12, gap: 4 },
  price: { fontSize: 16, fontWeight: '700', color: colors.primary },
  chip: { borderWidth: 1, borderColor: colors.outlineVariant, borderRadius: 18, paddingHorizontal: 12, paddingVertical: 7 },
  chipOn: { backgroundColor: colors.primary, borderColor: colors.primary },
  chipText: { color: colors.onSurface, fontSize: 13 },
  chipOnText: { color: colors.onPrimary, fontSize: 13, fontWeight: '700' },
  button: { backgroundColor: colors.primary, borderRadius: 12, padding: 14, alignItems: 'center' },
  buttonPlain: { backgroundColor: 'transparent', borderWidth: 1, borderColor: colors.primary },
  buttonDanger: { backgroundColor: 'transparent', borderWidth: 1, borderColor: '#B91C1C' },
  buttonText: { color: colors.onPrimary, fontWeight: '700', fontSize: 15 },
  buttonPlainText: { color: colors.primary },
  buttonDangerText: { color: '#B91C1C' },
  dim: { opacity: 0.5 },
  photo: { width: '100%', height: 220, borderRadius: 14, backgroundColor: '#F1F3F4' },
});

import React from 'react';
import { StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { MaterialIcons } from '@expo/vector-icons';
import type { ComponentProps } from 'react';
import { typography, useTradeFairColors } from '@theme';

type IconName = ComponentProps<typeof MaterialIcons>['name'];

/**
 * The shared "Solid Emerald Business Command Header" shell used by every
 * business-hub screen (dashboard, inventory, sales) — mirrors the Stitch
 * business hub design. Renders the business identity row, a hero metric, and
 * an optional edge-to-edge mini-ledger, all on the emerald primary surface.
 */
interface Props {
  businessName: string;
  branchLabel?: string;
  heroLabel: string;
  heroValue: string;
  ledger?: { label: string; value: string }[];
  onBack?: () => void;
  /** Primary action chip (e.g. "Record sale" / "Add SKU"). */
  actionLabel?: string;
  actionIcon?: IconName;
  onAction?: () => void;
  onNotifications?: () => void;
  rightExtra?: React.ReactNode;
  badge?: string;
}

export function BusinessHubHeader({
  businessName, branchLabel, heroLabel, heroValue, ledger,
  onBack, actionLabel, actionIcon = 'add', onAction,
  onNotifications, rightExtra, badge,
}: Props) {
  const c = useTradeFairColors();
  return (
    <View style={[s.header, { backgroundColor: c.primary }]}>
      <View style={s.row}>
        <View style={s.flex}>
          {onBack ? (
            <TouchableOpacity onPress={onBack} accessibilityLabel="Go back" style={s.backBtn}>
              <MaterialIcons name="arrow-back" size={22} color={c.onPrimary} />
            </TouchableOpacity>
          ) : null}
          <Text style={[typography.titleMd, { color: c.onPrimary }]} numberOfLines={1}>{businessName}</Text>
          {branchLabel ? (
            <Text style={[typography.labelSm, { color: c.onPrimary, opacity: 0.85 }]}>{branchLabel}</Text>
          ) : null}
        </View>
        <View style={s.actions}>
          {actionLabel && onAction ? (
            <TouchableOpacity onPress={onAction} accessibilityRole="button"
              style={[s.recordSale, { backgroundColor: c.surface }]}>
              <MaterialIcons name={actionIcon} size={18} color={c.primary} />
              <Text style={[typography.labelMd, { color: c.primary }]}>{actionLabel}</Text>
            </TouchableOpacity>
          ) : null}
          {onNotifications ? (
            <TouchableOpacity onPress={onNotifications} accessibilityRole="button" accessibilityLabel="Notifications"
              style={[s.iconBtn, { backgroundColor: c.primaryContainer, borderColor: c.primaryContainer }]}>
              <MaterialIcons name="notifications" size={22} color={c.onPrimaryContainer} />
            </TouchableOpacity>
          ) : null}
          {rightExtra}
        </View>
      </View>
      <View style={s.heroRow}>
        <View style={s.flex}>
          <Text style={[typography.labelSm, { color: c.onPrimary, opacity: 0.85 }]}>{heroLabel}</Text>
          <Text style={[typography.displayLgMobile, s.numbers, { color: c.onPrimary }]}>{heroValue}</Text>
        </View>
        {badge ? (
          <View style={[s.badge, { backgroundColor: c.secondaryContainer }]}>
            <Text style={[typography.labelSm, s.numbers, { color: c.onSecondaryContainer }]}>{badge}</Text>
          </View>
        ) : null}
      </View>
      {ledger && ledger.length > 0 ? (
        <View style={[s.ledger, { backgroundColor: c.primaryContainer }]}>
          {ledger.map((col, i) => (
            <View key={col.label}
              style={[s.ledgerCell, i < ledger.length - 1 && { borderRightWidth: 1, borderColor: c.onPrimaryContainer }]}>
              <Text style={[typography.labelSm, { color: c.onPrimaryContainer }]}>{col.label}</Text>
              <Text style={[typography.titleLg, s.numbers, { color: c.onPrimaryContainer }]}>{col.value}</Text>
            </View>
          ))}
        </View>
      ) : null}
    </View>
  );
}

const s = StyleSheet.create({
  header: { paddingHorizontal: 16, paddingTop: 14, paddingBottom: 16, gap: 14 },
  flex: { flex: 1, minWidth: 0 },
  row: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 8 },
  actions: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  backBtn: { marginRight: 8, padding: 2 },
  recordSale: { flexDirection: 'row', alignItems: 'center', gap: 4, paddingHorizontal: 12, paddingVertical: 8, borderRadius: 8 },
  iconBtn: { width: 36, height: 36, borderRadius: 8, borderWidth: 1, alignItems: 'center', justifyContent: 'center' },
  heroRow: { flexDirection: 'row', alignItems: 'flex-end', justifyContent: 'space-between', gap: 8 },
  badge: { borderRadius: 8, paddingHorizontal: 10, paddingVertical: 4 },
  ledger: { flexDirection: 'row', paddingVertical: 10 },
  ledgerCell: { flex: 1, paddingHorizontal: 8, alignItems: 'center', gap: 2 },
  numbers: { fontVariant: ['tabular-nums'] },
});

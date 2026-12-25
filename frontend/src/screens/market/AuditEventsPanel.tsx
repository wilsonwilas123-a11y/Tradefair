/**
 * Audit trail panel — who did what, inside Team Access (not a screen).
 *
 * Reads `GET /businesses/{id}/audit-events` (financials:read on the server;
 * a denial is shown as-is rather than hidden). Read-only by design: the
 * trail records stock, sales, expense and team events with actor labels
 * snapshotted at the time, so it stays truthful after renames.
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { ActivityIndicator, StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { MaterialIcons } from '@expo/vector-icons';
import { typography, useTradeFairColors } from '@theme';
import { apiService } from '../../services/api';
import type { AuditEventOut } from '../../services/api';

function humanize(value: string): string {
  return value.replace(/_/g, ' ').replace(/\b\w/g, (m) => m.toUpperCase());
}

function makeStyles(c: ReturnType<typeof useTradeFairColors>) {
  return StyleSheet.create({
    card: { backgroundColor: c.subtle, borderWidth: 1, borderColor: c.divider, borderRadius: 14, padding: 14, gap: 8 },
    head: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
    row: { flexDirection: 'row', gap: 10, paddingTop: 8, borderTopWidth: 1, borderTopColor: c.divider },
    flex: { flex: 1 },
    muted: { color: c.onSurfaceVariant },
    error: { color: c.error },
    center: { alignItems: 'center', paddingVertical: 14 },
  });
}

export const AuditEventsPanel: React.FC<{ businessId: string }> = ({ businessId }) => {
  const c = useTradeFairColors();
  const s = useMemo(() => makeStyles(c), [c]);
  const [rows, setRows] = useState<AuditEventOut[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    const res = await apiService.listAuditEvents(businessId);
    setLoading(false);
    if (res.success && res.data) {
      setRows(res.data);
      setError(null);
    } else {
      setRows((prev) => prev ?? []);
      setError(res.error ?? 'Could not load the audit trail.');
    }
  }, [businessId]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <View style={[s.card, { marginHorizontal: 16, marginTop: 16 }]}>
      <View style={s.head}>
        <Text style={[typography.titleMd, { color: c.onSurface }]}>Activity audit trail</Text>
        <TouchableOpacity onPress={() => void load()} accessibilityRole="button" accessibilityLabel="Refresh audit trail" hitSlop={8}>
          <MaterialIcons name="refresh" size={20} color={loading ? c.outline : c.primary} />
        </TouchableOpacity>
      </View>
      {rows === null ? (
        <View style={s.center}><ActivityIndicator color={c.primary} /></View>
      ) : error ? (
        <Text style={[typography.bodySm, s.error]}>{error}</Text>
      ) : rows.length === 0 ? (
        <Text style={[typography.bodySm, s.muted]}>No activity recorded yet. Sales, stock moves, voids and team changes will appear here.</Text>
      ) : (
        rows.map((ev) => (
          <View key={ev.id} style={s.row}>
            <MaterialIcons name="receipt-long" size={18} color={c.onSurfaceVariant} style={{ marginTop: 2 }} />
            <View style={s.flex}>
              <Text style={[typography.labelMd, { color: c.onSurface }]}>
                {humanize(ev.action)} <Text style={s.muted}>· {humanize(ev.entity_type)}</Text>
              </Text>
              <Text style={[typography.bodySm, s.muted]}>
                {ev.actor_label ?? 'System'} · {new Date(ev.created_at).toLocaleString()}
              </Text>
              {!!ev.reason && <Text style={[typography.bodySm, { color: c.onSurface }]}>“{ev.reason}”</Text>}
            </View>
          </View>
        ))
      )}
    </View>
  );
};

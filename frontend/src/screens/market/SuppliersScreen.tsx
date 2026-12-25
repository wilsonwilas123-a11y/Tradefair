/**
 * Suppliers & Wholesale Quotes (Stitch #28, white variant) — the directory half.
 *
 * Real data only: the supplier directory (`GET /suppliers`), what is owed per
 * supplier (`GET /debts` payables + `GET /reports/payables-aging`), and the
 * per-supplier payable breakdown (`GET /suppliers/{id}/payable`) fetched when
 * a row is opened. The Stitch mockup's quote/RFQ flow ("Accept Quote",
 * "Request RFQ", dispatch averages) has no backend — those actions are
 * omitted, and the MD plug plan records the endpoint that would unlock them.
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { ActivityIndicator, RefreshControl, ScrollView, StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { MaterialIcons } from '@expo/vector-icons';
import type { NavigationProp } from '@react-navigation/native';
import { typography, useTradeFairColors } from '@theme';
import { formatNaira } from '@utils/format';
import { apiService } from '../../services/api';
import type { PayablesAging, Supplier, SupplierPayable } from '../../services/api';

function makeStyles(c: ReturnType<typeof useTradeFairColors>) {
  return StyleSheet.create({
    safe: { flex: 1, backgroundColor: c.background },
    header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 10, padding: 16, minHeight: 58, borderBottomWidth: StyleSheet.hairlineWidth, borderColor: c.divider },
    body: { padding: 16, gap: 12, width: '100%', maxWidth: 680, alignSelf: 'center' },
    summary: { backgroundColor: c.primaryContainer, borderRadius: 12, padding: 16, flexDirection: 'row', alignItems: 'center', gap: 10 },
    card: { backgroundColor: c.subtle, borderWidth: 1, borderColor: c.divider, borderRadius: 14, padding: 14, gap: 4 },
    detail: { borderTopWidth: StyleSheet.hairlineWidth, borderColor: c.divider, paddingTop: 10, marginTop: 6, gap: 3 },
    muted: { color: c.onSurfaceVariant },
    error: { color: c.error },
    center: { alignItems: 'center', gap: 10, padding: 24 },
  });
}

interface Props { navigation: NavigationProp<any>; businessId: string }

export const SuppliersScreen: React.FC<Props> = ({ navigation, businessId }) => {
  const c = useTradeFairColors();
  const s = useMemo(() => makeStyles(c), [c]);
  const [suppliers, setSuppliers] = useState<Supplier[] | null>(null);
  const [owing, setOwing] = useState<Record<string, number>>({});
  const [aging, setAging] = useState<PayablesAging | null>(null);
  const [error, setError] = useState('');
  const [refreshing, setRefreshing] = useState(false);
  const [openId, setOpenId] = useState<string | null>(null);
  const [details, setDetails] = useState<Record<string, SupplierPayable>>({});

  const load = useCallback(async () => {
    setError('');
    const [list, debts, agingRes] = await Promise.all([
      apiService.listSuppliers(businessId),
      apiService.getDebts(businessId),
      apiService.payablesAging(businessId),
    ]);
    if (list.success && list.data) setSuppliers(list.data);
    else setError(list.error ?? 'Could not load suppliers.');
    if (debts.success && debts.data) {
      setOwing(Object.fromEntries(debts.data.payables.map((p) => [p.supplier_id, p.outstanding_minor])));
    }
    if (agingRes.success && agingRes.data) setAging(agingRes.data);
  }, [businessId]);

  useEffect(() => {
    load();
  }, [load]);

  const refresh = async () => {
    setRefreshing(true);
    await load();
    setRefreshing(false);
  };

  const toggle = async (supplier: Supplier) => {
    if (openId === supplier.id) {
      setOpenId(null);
      return;
    }
    setOpenId(supplier.id);
    if (!details[supplier.id]) {
      const res = await apiService.supplierPayable(businessId, supplier.id);
      if (res.success && res.data) setDetails((prev) => ({ ...prev, [supplier.id]: res.data as SupplierPayable }));
    }
  };

  const overdueMinor = aging
    ? aging.buckets_minor['31_60'] + aging.buckets_minor['61_90'] + aging.buckets_minor['over_90']
    : null;

  return (
    <SafeAreaView style={s.safe}>
      <View style={s.header}>
        <TouchableOpacity onPress={() => navigation.goBack()} accessibilityLabel="Go back">
          <MaterialIcons name="arrow-back" size={24} color={c.onSurface} />
        </TouchableOpacity>
        <Text style={[typography.titleLg, { flex: 1, textAlign: 'center', color: c.onSurface }]}>Suppliers</Text>
        <View style={{ width: 24 }} />
      </View>
      <ScrollView
        contentContainerStyle={s.body}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={refresh} tintColor={c.primary} />}
      >
        <View style={s.summary}>
          <MaterialIcons name="inventory" size={28} color={c.onPrimaryContainer} />
          <View style={{ flex: 1 }}>
            <Text style={[typography.labelMd, { color: c.onPrimaryContainer }]}>Total payable to suppliers</Text>
            <Text style={[typography.headlineMd, { color: c.onPrimaryContainer, fontVariant: ['tabular-nums'] }]}>
              {aging ? formatNaira(aging.total_minor / 100) : '—'}
            </Text>
            <Text style={[typography.bodySm, { color: c.onPrimaryContainer }]}>
              {suppliers?.length ?? '—'} suppliers
              {overdueMinor !== null ? ` · ${formatNaira(overdueMinor / 100)} overdue (31+ days)` : ''}
            </Text>
          </View>
        </View>

        {!!error ? <Text style={s.error}>{error}</Text> : null}
        {suppliers === null ? (
          <View style={s.center}><ActivityIndicator color={c.primary} /></View>
        ) : suppliers.length === 0 ? (
          <View style={s.center}>
            <MaterialIcons name="inventory" size={36} color={c.onSurfaceVariant} />
            <Text style={[typography.bodyMd, s.muted]}>No suppliers recorded yet.</Text>
          </View>
        ) : (
          suppliers.map((supplier) => {
            const owed = owing[supplier.id] ?? 0;
            const detail = details[supplier.id];
            const open = openId === supplier.id;
            return (
              <TouchableOpacity key={supplier.id} style={s.card} accessibilityRole="button" accessibilityState={{ expanded: open }} onPress={() => toggle(supplier)}>
                <View style={{ flexDirection: 'row', alignItems: 'center', gap: 10 }}>
                  <View style={{ flex: 1, gap: 2 }}>
                    <Text style={[typography.titleMd, { color: c.onSurface }]}>{supplier.name}</Text>
                    <Text style={[typography.bodySm, s.muted]}>
                      {[supplier.category, supplier.contact_name, supplier.phone].filter(Boolean).join(' · ') || 'No contact details'}
                    </Text>
                  </View>
                  <Text style={[typography.labelLg, { color: owed > 0 ? c.error : c.onSurface, fontVariant: ['tabular-nums'] }]}>
                    {owed > 0 ? formatNaira(owed / 100) : 'Nothing owing'}
                  </Text>
                  <MaterialIcons name={open ? 'expand-less' : 'expand-more'} size={22} color={c.onSurfaceVariant} />
                </View>
                {open ? (
                  detail ? (
                    <View style={s.detail}>
                      <Text style={s.muted}>{detail.bills} bill{detail.bills === 1 ? '' : 's'} · billed {formatNaira(detail.billed_minor / 100)}</Text>
                      <Text style={s.muted}>Paid {formatNaira(detail.paid_minor / 100)} · outstanding {formatNaira(detail.outstanding_minor / 100)}</Text>
                    </View>
                  ) : (
                    <View style={[s.detail, { alignItems: 'flex-start' }]}>
                      <ActivityIndicator color={c.primary} />
                    </View>
                  )
                ) : null}
              </TouchableOpacity>
            );
          })
        )}

        {aging && aging.bills.length ? (
          <View style={s.card}>
            <Text style={[typography.titleMd, { color: c.onSurface }]}>Oldest supplier bills</Text>
            {aging.bills.slice(0, 5).map((bill) => (
              <View key={bill.bill_number} style={{ flexDirection: 'row', justifyContent: 'space-between', gap: 8 }}>
                <Text style={{ flex: 1, color: c.onSurface }}>
                  {bill.bill_number} · {bill.supplier ?? 'Supplier'}
                </Text>
                <Text style={{ color: bill.days_overdue > 0 ? c.error : c.onSurface, fontVariant: ['tabular-nums'] }}>
                  {formatNaira(bill.outstanding_minor / 100)}{bill.days_overdue > 0 ? ` · ${bill.days_overdue}d overdue` : ''}
                </Text>
              </View>
            ))}
          </View>
        ) : null}

        <Text style={[typography.bodySm, s.muted]}>
          Quotes and purchase requests are not on the backend yet — this page shows your supplier
          directory and what you owe them.
        </Text>
      </ScrollView>
    </SafeAreaView>
  );
};

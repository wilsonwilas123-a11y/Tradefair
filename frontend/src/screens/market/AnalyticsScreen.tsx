/**
 * Branch & Storefront Analytics (Stitch #29, white variant).
 *
 * Every number comes from `GET /businesses/{id}/reports/sales` — combined
 * revenue/sales/profit, the daily series, the branch split and top products
 * are the same endpoint grouped three ways, over a Lagos-date range the
 * trader picks (7/30/90 days). Storefront views and conversion from the
 * Stitch mockup are omitted: the backend does not measure views, and a
 * fabricated funnel on an analytics page would be worse than none.
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { ActivityIndicator, RefreshControl, ScrollView, StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { MaterialIcons } from '@expo/vector-icons';
import type { NavigationProp } from '@react-navigation/native';
import { typography, useTradeFairColors } from '@theme';
import { formatNaira } from '@utils/format';
import { apiService } from '../../services/api';
import type { SalesReportRow } from '../../services/api';

const RANGES = [7, 30, 90] as const;
type RangeDays = (typeof RANGES)[number];

const lagosDay = (daysAgo: number) => {
  const d = new Date(Date.now() - daysAgo * 86400000);
  return d.toLocaleDateString('en-CA', { timeZone: 'Africa/Lagos' });
};

function makeStyles(c: ReturnType<typeof useTradeFairColors>) {
  return StyleSheet.create({
    safe: { flex: 1, backgroundColor: c.background },
    header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 10, padding: 16, minHeight: 58, borderBottomWidth: StyleSheet.hairlineWidth, borderColor: c.divider },
    body: { padding: 16, gap: 14, width: '100%', maxWidth: 680, alignSelf: 'center' },
    chips: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
    chip: { borderWidth: 1, borderRadius: 18, paddingHorizontal: 12, paddingVertical: 7 },
    card: { backgroundColor: c.subtle, borderWidth: 1, borderColor: c.divider, borderRadius: 14, padding: 14, gap: 8 },
    stats: { flexDirection: 'row', gap: 10 },
    stat: { flex: 1, backgroundColor: c.primaryContainer, borderRadius: 12, padding: 14, gap: 2 },
    bars: { flexDirection: 'row', alignItems: 'flex-end', gap: 4, height: 110, paddingTop: 8 },
    barCol: { flex: 1, alignItems: 'center', justifyContent: 'flex-end', gap: 4 },
    bar: { width: '70%', borderRadius: 4 },
    muted: { color: c.onSurfaceVariant },
    splitRow: { gap: 3, paddingVertical: 6 },
    shareTrack: { height: 8, borderRadius: 4 },
    error: { color: c.error },
    center: { alignItems: 'center', gap: 10, padding: 24 },
  });
}

interface Props { navigation: NavigationProp<any>; businessId: string }

export const AnalyticsScreen: React.FC<Props> = ({ navigation, businessId }) => {
  const c = useTradeFairColors();
  const s = useMemo(() => makeStyles(c), [c]);
  const [range, setRange] = useState<RangeDays>(30);
  const [daily, setDaily] = useState<SalesReportRow[] | null>(null);
  const [branches, setBranches] = useState<SalesReportRow[] | null>(null);
  const [products, setProducts] = useState<SalesReportRow[] | null>(null);
  const [error, setError] = useState('');
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(async () => {
    setError('');
    const from = lagosDay(range - 1);
    const [dayRes, branchRes, productRes] = await Promise.all([
      apiService.salesReport(businessId, { group_by: 'day', date_from: from }),
      apiService.salesReport(businessId, { group_by: 'branch', date_from: from }),
      apiService.salesReport(businessId, { group_by: 'product', date_from: from }),
    ]);
    if (dayRes.success && dayRes.data) setDaily(dayRes.data);
    else setError(dayRes.error ?? 'Could not load analytics.');
    if (branchRes.success && branchRes.data) setBranches(branchRes.data);
    if (productRes.success && productRes.data) setProducts(productRes.data);
  }, [businessId, range]);

  useEffect(() => {
    load();
  }, [load]);

  const refresh = async () => {
    setRefreshing(true);
    await load();
    setRefreshing(false);
  };

  const totalRevenue = (daily ?? []).reduce((n, r) => n + r.revenue_minor, 0);
  const totalSales = (daily ?? []).reduce((n, r) => n + r.sales, 0);
  const totalProfit = (daily ?? []).reduce((n, r) => n + r.gross_profit_minor, 0);
  const maxDay = Math.max(1, ...(daily ?? []).map((r) => r.revenue_minor));
  const chartDays = (daily ?? []).slice(-14);
  const branchTotal = (branches ?? []).reduce((n, r) => n + r.revenue_minor, 0);

  return (
    <SafeAreaView style={s.safe}>
      <View style={s.header}>
        <TouchableOpacity onPress={() => navigation.goBack()} accessibilityLabel="Go back">
          <MaterialIcons name="arrow-back" size={24} color={c.onSurface} />
        </TouchableOpacity>
        <Text style={[typography.titleLg, { flex: 1, textAlign: 'center', color: c.onSurface }]}>Branch Analytics</Text>
        <View style={{ width: 24 }} />
      </View>
      <ScrollView
        contentContainerStyle={s.body}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={refresh} tintColor={c.primary} />}
      >
        <View style={s.chips}>
          {RANGES.map((days) => (
            <TouchableOpacity
              key={days}
              onPress={() => setRange(days)}
              accessibilityRole="button"
              accessibilityState={{ selected: range === days }}
              style={[s.chip, { borderColor: range === days ? c.primary : c.divider, backgroundColor: range === days ? c.primaryContainer : c.surface }]}
            >
              <Text style={[typography.labelMd, { color: range === days ? c.onPrimaryContainer : c.onSurface }]}>{days} days</Text>
            </TouchableOpacity>
          ))}
        </View>

        {!!error ? <Text style={s.error}>{error}</Text> : null}
        {daily === null ? (
          <View style={s.center}><ActivityIndicator color={c.primary} /></View>
        ) : (
          <>
            <View style={s.stats}>
              <View style={s.stat}>
                <Text style={[typography.labelMd, { color: c.onPrimaryContainer }]}>Revenue</Text>
                <Text style={[typography.headlineMd, { color: c.onPrimaryContainer, fontVariant: ['tabular-nums'] }]}>
                  {formatNaira(totalRevenue / 100)}
                </Text>
              </View>
              <View style={[s.stat, { backgroundColor: c.subtle, borderWidth: 1, borderColor: c.divider }]}>
                <Text style={[typography.labelMd, { color: c.onSurfaceVariant }]}>Sales · Gross profit</Text>
                <Text style={[typography.titleMd, { color: c.onSurface, fontVariant: ['tabular-nums'] }]}>
                  {totalSales} · {formatNaira(totalProfit / 100)}
                </Text>
              </View>
            </View>

            <View style={s.card}>
              <Text style={[typography.titleMd, { color: c.onSurface }]}>Daily sales</Text>
              {chartDays.length ? (
                <View style={s.bars}>
                  {chartDays.map((row) => (
                    <View key={String(row.day)} style={s.barCol}>
                      <View
                        style={[s.bar, { height: Math.max(6, Math.round((row.revenue_minor / maxDay) * 84)), backgroundColor: c.primary }]}
                      />
                      <Text style={[typography.labelSm, s.muted]}>{String(row.day).slice(5)}</Text>
                    </View>
                  ))}
                </View>
              ) : (
                <Text style={[typography.bodySm, s.muted]}>No sales recorded in this period yet.</Text>
              )}
            </View>

            <View style={s.card}>
              <Text style={[typography.titleMd, { color: c.onSurface }]}>Branch split</Text>
              {branches?.length ? branches.map((row) => {
                const share = branchTotal > 0 ? Math.round((row.revenue_minor / branchTotal) * 100) : 0;
                return (
                  <View key={String(row.branch)} style={s.splitRow}>
                    <View style={{ flexDirection: 'row', justifyContent: 'space-between', gap: 8 }}>
                      <Text style={[typography.bodyLg, { color: c.onSurface }]}>{String(row.branch)}</Text>
                      <Text style={[typography.labelLg, { color: c.onSurface, fontVariant: ['tabular-nums'] }]}>
                        {formatNaira(row.revenue_minor / 100)} · {share}%
                      </Text>
                    </View>
                    <Text style={[typography.bodySm, s.muted]}>{row.sales} sales</Text>
                    <View style={[s.shareTrack, { backgroundColor: c.surfaceContainer }]}>
                      <View style={{ width: `${share}%`, height: 8, borderRadius: 4, backgroundColor: c.primary }} />
                    </View>
                  </View>
                );
              }) : (
                <Text style={[typography.bodySm, s.muted]}>No branch sales in this period.</Text>
              )}
            </View>

            <View style={s.card}>
              <Text style={[typography.titleMd, { color: c.onSurface }]}>Top products by revenue</Text>
              {products?.length ? products.slice(0, 5).map((row, i) => (
                <View key={i} style={{ flexDirection: 'row', justifyContent: 'space-between', gap: 8 }}>
                  <Text style={{ flex: 1, color: c.onSurface }}>{String(row.product)}</Text>
                  <Text style={{ color: c.onSurface, fontVariant: ['tabular-nums'] }}>{formatNaira(row.revenue_minor / 100)}</Text>
                </View>
              )) : (
                <Text style={[typography.bodySm, s.muted]}>No product sales in this period.</Text>
              )}
            </View>

            <Text style={[typography.bodySm, s.muted]}>
              Storefront views are not measured by the backend yet, so this page shows sales only.
            </Text>
          </>
        )}
      </ScrollView>
    </SafeAreaView>
  );
};

/**
 * Sales analytics panel (Stitch #29) — a component, not a screen.
 *
 * Lives inside the workspace Home screen. Every figure comes from
 * `GET /businesses/{id}/reports/sales` grouped by day/branch/product over a
 * 7/30/90-day Lagos range. Storefront views are not shown: the backend does
 * not measure them. The range chips also drive the "Share CSV" export (the
 * day grouping of the same report, sent as a file via the share sheet).
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { ActivityIndicator, StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { typography, useTradeFairColors } from '@theme';
import { formatNaira } from '@utils/format';
import { apiService } from '../../services/api';
import { shareCsvFile } from '../../utils/shareCsv';
import type { SalesReportRow } from '../../services/api';

const RANGES = [7, 30, 90] as const;
type RangeDays = (typeof RANGES)[number];

const lagosDay = (daysAgo: number) =>
  new Date(Date.now() - daysAgo * 86400000).toLocaleDateString('en-CA', { timeZone: 'Africa/Lagos' });

function makeStyles(c: ReturnType<typeof useTradeFairColors>) {
  return StyleSheet.create({
    card: { backgroundColor: c.subtle, borderWidth: 1, borderColor: c.divider, borderRadius: 14, padding: 14, gap: 8 },
    chips: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
    chip: { borderWidth: 1, borderRadius: 18, paddingHorizontal: 12, paddingVertical: 7 },
    stats: { flexDirection: 'row', gap: 10 },
    stat: { flex: 1, backgroundColor: c.primaryContainer, borderRadius: 12, padding: 14, gap: 2 },
    bars: { flexDirection: 'row', alignItems: 'flex-end', gap: 4, height: 110, paddingTop: 8 },
    barCol: { flex: 1, alignItems: 'center', justifyContent: 'flex-end', gap: 4 },
    bar: { width: '70%', borderRadius: 4 },
    muted: { color: c.onSurfaceVariant },
    splitRow: { gap: 3, paddingVertical: 6 },
    shareTrack: { height: 8, borderRadius: 4 },
    error: { color: c.error },
    center: { alignItems: 'center', paddingVertical: 16 },
    shareBtn: { borderWidth: 1, borderColor: c.primary, borderRadius: 18, paddingHorizontal: 12, paddingVertical: 7 },
  });
}

export const SalesAnalyticsPanel: React.FC<{ businessId: string; refreshKey?: number }> = ({ businessId, refreshKey }) => {
  const c = useTradeFairColors();
  const s = useMemo(() => makeStyles(c), [c]);
  const [range, setRange] = useState<RangeDays>(30);
  const [daily, setDaily] = useState<SalesReportRow[] | null>(null);
  const [branches, setBranches] = useState<SalesReportRow[] | null>(null);
  const [products, setProducts] = useState<SalesReportRow[] | null>(null);
  const [error, setError] = useState('');
  const [sharingCsv, setSharingCsv] = useState(false);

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
  }, [load, refreshKey]);

  const shareSalesCsv = async () => {
    setSharingCsv(true);
    setError('');
    const res = await apiService.salesReportCsv(businessId, { group_by: 'day', date_from: lagosDay(range - 1) });
    if (!res.success || typeof res.data !== 'string') {
      setSharingCsv(false);
      setError(res.error ?? 'Could not prepare the CSV.');
      return;
    }
    try {
      const shared = await shareCsvFile(`sales-by-day-${range}d.csv`, res.data);
      if (!shared) setError('Sharing is not available on this device.');
    } catch {
      setError('Could not share the CSV.');
    }
    setSharingCsv(false);
  };

  const totalRevenue = (daily ?? []).reduce((n, r) => n + r.revenue_minor, 0);
  const totalSales = (daily ?? []).reduce((n, r) => n + r.sales, 0);
  const totalProfit = (daily ?? []).reduce((n, r) => n + r.gross_profit_minor, 0);
  const maxDay = Math.max(1, ...(daily ?? []).map((r) => r.revenue_minor));
  const chartDays = (daily ?? []).slice(-14);
  const branchTotal = (branches ?? []).reduce((n, r) => n + r.revenue_minor, 0);

  return (
    <View style={{ gap: 12 }}>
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
        <TouchableOpacity disabled={sharingCsv} onPress={shareSalesCsv} style={s.shareBtn} accessibilityRole="button">
          <Text style={[typography.labelMd, { color: c.primary }]}>{sharingCsv ? 'Preparing…' : 'Share CSV'}</Text>
        </TouchableOpacity>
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
                    <View style={[s.bar, { height: Math.max(6, Math.round((row.revenue_minor / maxDay) * 84)), backgroundColor: c.primary }]} />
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
        </>
      )}
    </View>
  );
};

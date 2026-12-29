/**
 * Advanced Business Insights.
 *
 * The four panels are the endpoints in `trade/insights.py`: weekly demand, days of cover, profit
 * by product, and a purchasing plan. Every figure is arithmetic over the trader's own ledger and
 * arrives with the inputs that produced it (`units_sold`, `days_observed`, `on_hand`), which is why
 * the screens show those numbers rather than a verdict. Nothing here is a language model, and the
 * copy does not pretend otherwise — a forecast is recent average daily sales.
 *
 * Access follows the bandwidth consent. Declining still leaves the rest of the app identical.
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { ActivityIndicator, ScrollView, StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { MaterialIcons } from '@expo/vector-icons';
import type { NavigationProp } from '@react-navigation/native';
import { typography, useTradeFairColors } from '@theme';
import { apiService } from '../../services/api';
import type { DemandTrendRow, ProfitInsights, PurchasePlan, StockForecastRow } from '../../services/api';
import { formatMinor } from '../../utils/delivery';

type Tab = 'trends' | 'cover' | 'profit' | 'buying';
const TABS: { id: Tab; label: string }[] = [
  { id: 'trends', label: 'Demand' },
  { id: 'cover', label: 'Stock cover' },
  { id: 'profit', label: 'Profit' },
  { id: 'buying', label: 'What to buy' },
];

const COVER_ORDER: Record<StockForecastRow['status'], number> = {
  out_of_stock: 0, critical: 1, low: 2, no_recent_sales: 3, healthy: 4,
};

interface Props { navigation: NavigationProp<any>; businessId: string }

export const InsightsScreen: React.FC<Props> = ({ navigation, businessId }) => {
  const c = useTradeFairColors();
  const s = useMemo(() => makeStyles(c), [c]);
  const [tab, setTab] = useState<Tab>('cover');
  const [consent, setConsent] = useState<boolean | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [trend, setTrend] = useState<DemandTrendRow[] | null>(null);
  const [cover, setCover] = useState<StockForecastRow[] | null>(null);
  const [profit, setProfit] = useState<ProfitInsights | null>(null);
  const [plan, setPlan] = useState<PurchasePlan | null>(null);

  useEffect(() => {
    apiService.getConsents().then((res) => {
      setConsent(res.success && res.data ? res.data.bandwidth_sharing?.granted === true : false);
    });
  }, []);

  const load = useCallback(async (which: Tab) => {
    setError(null);
    const fail = (message: string) => setError(message);
    if (which === 'trends' && trend === null) {
      const r = await apiService.demandTrends(businessId);
      if (r.success && r.data) setTrend(r.data); else fail(r.error ?? 'Could not load demand.');
    } else if (which === 'cover' && cover === null) {
      const r = await apiService.stockForecast(businessId);
      if (r.success && r.data) setCover(r.data); else fail(r.error ?? 'Could not load stock cover.');
    } else if (which === 'profit' && profit === null) {
      const r = await apiService.profitInsights(businessId);
      if (r.success && r.data) setProfit(r.data); else fail(r.error ?? 'Could not load profit.');
    } else if (which === 'buying' && plan === null) {
      const r = await apiService.purchaseRecommendations(businessId);
      if (r.success && r.data) setPlan(r.data); else fail(r.error ?? 'Could not build the plan.');
    }
  }, [businessId, trend, cover, profit, plan]);

  useEffect(() => {
    if (consent) load(tab);
  }, [consent, tab, load]);

  if (consent === null) {
    return (
      <View style={s.center}>
        <ActivityIndicator color={c.primary} />
      </View>
    );
  }

  if (!consent) {
    return (
      <SafeAreaView style={s.safe}>
        <View style={s.locked}>
          <Text accessibilityRole="header" style={[typography.headlineMd, { color: c.onSurface }]}>
            Advanced Business Insights
          </Text>
          <Text style={[typography.bodyMd, { color: c.onSurfaceVariant }]}>
            This is switched on for businesses that let TradeFair use a little unused bandwidth while
            the app is open. The app stays free either way — say yes or no in one tap.
          </Text>
          <TouchableOpacity style={s.primaryBtn} onPress={() => navigation.navigate('Consent')} accessibilityRole="button">
            <Text style={[typography.labelLg, { color: c.onPrimary }]}>See how it works</Text>
          </TouchableOpacity>
          <TouchableOpacity onPress={() => navigation.goBack()} accessibilityRole="button">
            <Text style={[typography.labelLg, { color: c.onSurfaceVariant }]}>Not now</Text>
          </TouchableOpacity>
        </View>
      </SafeAreaView>
    );
  }

  const loading = (tab === 'trends' && trend === null) || (tab === 'cover' && cover === null)
    || (tab === 'profit' && profit === null) || (tab === 'buying' && plan === null);

  return (
    <SafeAreaView style={s.safe}>
      <View style={[s.header, { borderColor: c.outlineVariant }]}>
        <TouchableOpacity onPress={() => navigation.goBack()} accessibilityRole="button" accessibilityLabel="Go back" style={[s.roundBtn, { borderColor: c.outlineVariant, backgroundColor: c.surface }]}>
          <MaterialIcons name="arrow-back" size={22} color={c.onSurface} />
        </TouchableOpacity>
        <Text accessibilityRole="header" style={[typography.titleLg, s.flex, { color: c.onSurface }]}>Insights</Text>
        <View style={s.spacer} />
      </View>
      <View style={s.tabRow}>
        {TABS.map((t) => (
          <TouchableOpacity
            key={t.id}
            onPress={() => setTab(t.id)}
            accessibilityRole="tab"
            accessibilityState={{ selected: tab === t.id }}
            style={[s.tab, tab === t.id && { backgroundColor: c.primaryContainer }]}
          >
            <Text style={[typography.labelMd, { color: tab === t.id ? c.onPrimaryContainer : c.onSurfaceVariant }]}>
              {t.label}
            </Text>
          </TouchableOpacity>
        ))}
      </View>
      <ScrollView contentContainerStyle={s.body} keyboardShouldPersistTaps="handled">
        {error && <Text style={[typography.bodyMd, { color: c.error }]}>{error}</Text>}
        {loading && !error && (
          <View style={s.center}>
            <ActivityIndicator color={c.primary} />
          </View>
        )}
        {!loading && !error && tab === 'trends' && <TrendPanel rows={trend ?? []} />}
        {!loading && !error && tab === 'cover' && <CoverPanel rows={cover ?? []} />}
        {!loading && !error && tab === 'profit' && <ProfitPanel data={profit} />}
        {!loading && !error && tab === 'buying' && <BuyingPanel data={plan} />}
        <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>
          Calculated from your recorded sales. Voided sales are never counted. Figures cover the whole
          business unless you are signed in to one branch.
        </Text>
      </ScrollView>
    </SafeAreaView>
  );
};

const TrendPanel: React.FC<{ rows: DemandTrendRow[] }> = ({ rows }) => {
  const c = useTradeFairColors();
  const s = makeStyles(c);
  if (!rows.length) return <Text style={s.empty}>No sales recorded in the last 8 weeks yet.</Text>;
  const arrow = (t: DemandTrendRow['trend']) => (t === 'rising' ? '↑' : t === 'falling' ? '↓' : '→');
  return (
    <>
      {rows.slice(0, 40).map((r) => (
        <View key={r.product_id} style={s.card}>
          <View style={s.cardHead}>
            <Text style={[typography.titleMd, s.flex, { color: c.onSurface }]}>{r.name}</Text>
            <Text style={[typography.labelMd, { color: r.trend === 'falling' ? c.error : r.trend === 'rising' ? c.success : c.onSurfaceVariant }]}>
              {arrow(r.trend)} {r.weekly_change_pct > 0 ? '+' : ''}
              {r.weekly_change_pct}%
            </Text>
          </View>
          <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>
            {r.total_units} units over 8 weeks · {r.avg_weekly_units} per week on average
          </Text>
        </View>
      ))}
    </>
  );
};

const CoverPanel: React.FC<{ rows: StockForecastRow[] }> = ({ rows }) => {
  const c = useTradeFairColors();
  const s = makeStyles(c);
  const ordered = [...rows].sort((a, b) => COVER_ORDER[a.status] - COVER_ORDER[b.status]);
  const counts = ordered.reduce<Record<string, number>>((acc, r) => ({ ...acc, [r.status]: (acc[r.status] ?? 0) + 1 }), {});
  if (!rows.length) return <Text style={s.empty}>Nothing with stock tracking switched on yet.</Text>;
  return (
    <>
      <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>
        {counts.out_of_stock ?? 0} out of stock · {counts.critical ?? 0} under a week · {counts.low ?? 0} under two weeks
      </Text>
      {ordered.slice(0, 60).map((r) => (
        <View key={r.product_id} style={s.card}>
          <View style={s.cardHead}>
            <Text style={[typography.titleMd, s.flex, { color: c.onSurface }]}>{r.name}</Text>
            <Text style={[typography.labelMd, { color: r.status === 'out_of_stock' || r.status === 'critical' ? c.error : c.onSurfaceVariant }]}>
              {r.status.replace(/_/g, ' ')}
            </Text>
          </View>
          <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>
            {r.on_hand} {r.unit} on hand · sells {r.avg_daily_units}/day · {r.days_of_cover === null ? 'no recent sales' : `${r.days_of_cover} days of cover`}
            {r.stockout_date ? ` · out by ${r.stockout_date}` : ''}
          </Text>
        </View>
      ))}
    </>
  );
};

const ProfitPanel: React.FC<{ data: ProfitInsights | null }> = ({ data }) => {
  const c = useTradeFairColors();
  const s = makeStyles(c);
  if (!data) return null;
  return (
    <>
      <View style={s.card}>
        <Text style={[typography.labelMd, { color: c.onSurfaceVariant }]}>Last {data.days} days</Text>
        <Text style={[typography.headlineMd, { color: c.onSurface }]}>{formatMinor(data.net_profit_minor)}</Text>
        <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>
          {formatMinor(data.revenue_minor)} sales − {formatMinor(data.cogs_minor)} cost of goods − {formatMinor(data.expenses_minor)} expenses
          {data.gross_margin_pct !== null ? ` · ${data.gross_margin_pct}% gross margin` : ''}
        </Text>
      </View>
      {!!data.notes.length && <Text style={[typography.bodySm, { color: c.warning }]}>{data.notes.join(' ')}</Text>}
      {data.top_products.map((p) => (
        <View key={`${p.product_id ?? p.name}-top`} style={s.card}>
          <View style={s.cardHead}>
            <Text style={[typography.titleMd, s.flex, { color: c.onSurface }]}>{p.name}</Text>
            <Text style={[typography.labelMd, { color: c.success }]}>best seller</Text>
          </View>
          <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>
            {p.units} units · {formatMinor(p.gross_profit_minor)} profit
            {p.margin_pct !== null ? ` · ${p.margin_pct}%` : ''}
          </Text>
        </View>
      ))}
      {data.weakest_products.map((p) => (
        <View key={`${p.product_id ?? p.name}-weak`} style={s.card}>
          <View style={s.cardHead}>
            <Text style={[typography.titleMd, s.flex, { color: c.onSurface }]}>{p.name}</Text>
            <Text style={[typography.labelMd, { color: c.error }]}>thinnest</Text>
          </View>
          <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>
            {p.units} units · {formatMinor(p.gross_profit_minor)} profit
            {p.margin_pct !== null ? ` · ${p.margin_pct}%` : ''}
          </Text>
        </View>
      ))}
    </>
  );
};

const BuyingPanel: React.FC<{ data: PurchasePlan | null }> = ({ data }) => {
  const c = useTradeFairColors();
  const s = makeStyles(c);
  if (!data) return null;
  if (!data.items.length) return <Text style={s.empty}>Nothing needs restocking at the moment.</Text>;
  return (
    <>
      <View style={s.card}>
        <Text style={[typography.labelMd, { color: c.onSurfaceVariant }]}>Suggested purchase total</Text>
        <Text style={[typography.headlineMd, { color: c.onSurface }]}>{formatMinor(data.estimated_total_minor)}</Text>
        <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>
          Covers {data.lead_time_days} days of delivery time plus {data.cover_days} days of trade. You decide what to order.
        </Text>
      </View>
      {data.items.map((r) => (
        <View key={r.product_id} style={s.card}>
          <View style={s.cardHead}>
            <Text style={[typography.titleMd, s.flex, { color: c.onSurface }]}>{r.name}</Text>
            <Text style={[typography.labelMd, { color: r.status === 'out_of_stock' ? c.error : c.onSurfaceVariant }]}>
              {r.suggested_quantity} {r.unit}
            </Text>
          </View>
          <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>{r.reason}</Text>
        </View>
      ))}
    </>
  );
};

const makeStyles = (c: ReturnType<typeof useTradeFairColors>) =>
  StyleSheet.create({
    safe: { flex: 1, backgroundColor: c.background },
    center: { padding: 24, alignItems: 'center', justifyContent: 'center' },
    header: { flexDirection: 'row', alignItems: 'center', gap: 12, paddingHorizontal: 16, paddingVertical: 10, borderBottomWidth: StyleSheet.hairlineWidth },
    roundBtn: { width: 36, height: 36, borderRadius: 18, borderWidth: 1, alignItems: 'center', justifyContent: 'center' },
    spacer: { width: 40 },
    tabRow: { flexDirection: 'row', flexWrap: 'wrap', gap: 8, paddingHorizontal: 16, paddingBottom: 8 },
    tab: { paddingHorizontal: 12, paddingVertical: 8, borderRadius: 999, borderWidth: 1, borderColor: c.divider },
    body: { padding: 16, gap: 12 },
    card: { gap: 4, padding: 14, borderRadius: 12, borderWidth: 1, borderColor: c.divider, backgroundColor: c.subtle },
    cardHead: { flexDirection: 'row', alignItems: 'center', gap: 8 },
    flex: { flex: 1 },
    empty: { color: c.onSurfaceVariant, paddingVertical: 16 },
    primaryBtn: { alignItems: 'center', paddingVertical: 12, borderRadius: 10, backgroundColor: c.primary, alignSelf: 'stretch' },
    locked: { flex: 1, justifyContent: 'center', gap: 14, padding: 24, alignItems: 'center', textAlign: 'center' },
  });

import React, { useCallback, useEffect, useState } from 'react';
import { KeyboardAvoidingView, Platform, RefreshControl, ScrollView, StyleSheet, Text, TouchableOpacity, View, useWindowDimensions } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { MaterialIcons } from '@expo/vector-icons';
import { SyncStrip } from '../components/SyncStrip';
import type { NavigationProp } from '@react-navigation/native';
import { typography, useTradeFairColors } from '@theme';
import { formatNaira } from '@utils/format';
import { apiService } from '../services/api';
import { MarketNavigation, type MarketTab } from './MarketNavigation';
import { BusinessCalculator } from '../components/common/BusinessCalculator';
import { NotificationsPanel } from './market/NotificationsPanel';
import { SalesAnalyticsPanel } from './market/SalesAnalyticsPanel';
import { SuggestionCards } from '../components/SuggestionCards';
import { useAppLocale } from '../i18n';

interface Props { navigation: NavigationProp<any>; businessName: string; businessId: string }
type IconName = React.ComponentProps<typeof MaterialIcons>['name'];

// Horizontal quick-operations strip from the Business Hub design: six doors
// that are always one tap away. Labels follow the design; routes map to the
// nearest real screen (the business panels live under the WorkspaceMarket tab).
const quickActions: { title: string; icon: IconName; route: string; params?: Record<string, unknown> }[] = [
  { title: 'Add stock', icon: 'add-box', route: 'Inventory' },
  { title: 'Expenses', icon: 'receipt-long', route: 'WorkspaceMarket', params: { tab: 'Business' } },
  { title: 'Customers', icon: 'group', route: 'WorkspaceMarket', params: { tab: 'Business' } },
  { title: 'Employees', icon: 'badge', route: 'TeamInvite' },
  { title: 'Branches', icon: 'store', route: 'WorkspaceMarket', params: { tab: 'Business' } },
  { title: 'Reports', icon: 'analytics', route: 'Insights' },
];

// Core shortcuts — the everyday doors, as a grid below the strip.
const actions: { title: string; icon: IconName; route: string }[] = [
  { title: 'Record Sale', icon: 'receipt-long', route: 'RecordSale' },
  { title: 'Inventory', icon: 'inventory-2', route: 'Inventory' },
  { title: 'Orders', icon: 'shopping-bag', route: 'SellerOrders' },
  { title: 'Marketplace', icon: 'explore', route: 'MarketHome' },
  { title: 'Messages', icon: 'chat', route: 'Messages' },
  { title: 'Debt Ledger', icon: 'account-balance-wallet', route: 'DebtBook' },
  { title: 'Insights', icon: 'insights', route: 'Insights' },
  { title: 'Calculator', icon: 'calculate', route: 'Calculator' },
];

// Secondary doors as simple list rows (Business tools section below), not tiles.
const toolRows: { title: string; icon: IconName; route: string }[] = [
  { title: 'Storefront', icon: 'storefront', route: 'Storefront' },
  { title: 'Sell on marketplace', icon: 'sell', route: 'MyListings' },
  { title: 'Get paid online', icon: 'account-balance', route: 'PayoutAccount' },
  { title: 'Delivery jobs', icon: 'local-shipping', route: 'Delivery' },
  { title: 'Team access', icon: 'group', route: 'TeamInvite' },
  { title: 'Invitations', icon: 'mail-outline', route: 'Invitations' },
  { title: 'Tools & perks', icon: 'redeem', route: 'Perks' },
  { title: 'Where to buy', icon: 'location-searching', route: 'MarketIntel' },
  { title: 'AI Assistant', icon: 'support-agent', route: 'Assistant' },
  { title: 'App language', icon: 'language', route: 'LanguageSettings' },
];
const today = () => new Date().toLocaleDateString('en-CA', { timeZone: 'Africa/Lagos' });

export function HomeWorkspaceScreen({ navigation, businessName, businessId }: Props) {
  const c = useTradeFairColors();
  const { t } = useAppLocale();
  const { width } = useWindowDimensions();
  const [refreshing, setRefreshing] = useState(false);
  // Bumped by pull-to-refresh so the suggestion cards reload with everything else. They keep their own
  // fetch state because a card that fails offline must not blank the metrics above it.
  const [suggestKey, setSuggestKey] = useState(0);
  const [stats, setStats] = useState<{ revenue: number | null; sales: number | null; low: number | null; debts: number | null; stale: string | null }>({
    revenue: null, sales: null, low: null, debts: null, stale: null,
  });
  // Cached reads: opening the app in a shop with no signal should still show today's numbers, with
  // the age stated rather than hidden.
  const load = useCallback(async () => {
    const [dash, debts] = await Promise.all([
      apiService.cachedDashboard(businessId, today()),
      apiService.cachedDebts(businessId),
    ]);
    const d = dash.value;
    setStats({
      revenue: d ? d.revenue_minor / 100 : null,
      sales: d?.sales_count ?? null,
      low: d?.products_below_reorder.length ?? null,
      debts: debts.value ? debts.value.receivables_total_minor / 100 : null,
      stale: dash.staleness ?? debts.staleness ?? null,
    });
  }, [businessId]);
  useEffect(() => { load(); }, [load]);
  const refresh = async () => {
    setRefreshing(true);
    try {
      // Feed first: if the server moved stock or money since this device last
      // looked, `load` must not be served the cached copies readThrough would
      // otherwise fall back to. pullBusinessChanges never throws and keeps its
      // cursor on a transport failure, so an offline pull-to-refresh degrades
      // to exactly yesterday's behaviour (labelled stale numbers).
      await apiService.pullBusinessChanges(businessId);
      await load();
      setSuggestKey((n) => n + 1);
    } finally {
      setRefreshing(false);
    }
  };
  const go = (route: string, params?: Record<string, unknown>) =>
    navigation.navigate(route, params);
  const selectTab = (tab: MarketTab) => {
    if (tab !== 'Business') navigation.navigate('WorkspaceMarket', { tab });
  };
  const staleNote = stats.stale ? `Numbers from ${stats.stale} on this device` : null;
  const revenue = stats.revenue === null ? '—' : formatNaira(stats.revenue);
  const ledger = [
    { label: 'Sales', value: stats.sales === null ? '—' : String(stats.sales) },
    { label: 'Low stock', value: stats.low === null ? '—' : String(stats.low) },
    { label: 'Debts due', value: stats.debts === null ? '—' : formatNaira(stats.debts) },
  ];

  return <SafeAreaView style={[s.safe, { backgroundColor: c.background }]}>
    <KeyboardAvoidingView style={s.safe} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
    <SyncStrip businessId={businessId} onSynced={load} />
    {/* Solid emerald Business Command Header — business identity, revenue hero, 3-col mini-ledger. */}
    <View style={[s.header, { backgroundColor: c.primary }]}>
      <View style={s.headerRow}>
        <View style={s.flex}>
          <Text style={[typography.titleMd, { color: c.onPrimary }]} numberOfLines={1}>{businessName}</Text>
          <Text style={[typography.labelSm, { color: c.onPrimary, opacity: 0.85 }]}>All branches</Text>
        </View>
        <View style={s.headerActions}>
          <TouchableOpacity onPress={() => go('RecordSale')} accessibilityRole="button"
            style={[s.recordSale, { backgroundColor: c.surface }]}>
            <MaterialIcons name="add" size={18} color={c.primary} />
            <Text style={[typography.labelMd, { color: c.primary }]}>Record sale</Text>
          </TouchableOpacity>
          <TouchableOpacity onPress={() => go('Messages')} accessibilityRole="button" accessibilityLabel="Notifications"
            style={[s.iconBtn, { backgroundColor: c.primaryContainer, borderColor: c.primaryContainer }]}>
            <MaterialIcons name="notifications" size={22} color={c.onPrimaryContainer} />
          </TouchableOpacity>
        </View>
      </View>
      {/* Hero revenue */}
      <View style={s.heroRow}>
        <View style={s.flex}>
          <Text style={[typography.labelSm, { color: c.onPrimary, opacity: 0.85 }]}>Total revenue · today</Text>
          <Text style={[typography.displayLgMobile, s.numbers, { color: c.onPrimary }]}>{revenue}</Text>
        </View>
      </View>
      {/* Edge-to-edge 3-column mini-ledger */}
      <View style={[s.ledger, { backgroundColor: c.primaryContainer }]}>
        {ledger.map((col, i) => (
          <View key={col.label} style={[s.ledgerCell, i < ledger.length - 1 && { borderRightWidth: 1, borderColor: c.onPrimaryContainer }]}>
            <Text style={[typography.labelSm, { color: c.onPrimaryContainer }]}>{col.label}</Text>
            <Text style={[typography.titleLg, s.numbers, { color: c.onPrimaryContainer }]}>{col.value}</Text>
          </View>
        ))}
      </View>
      {staleNote ? (
        <Text accessibilityLiveRegion="polite" style={[typography.bodySm, { color: c.onPrimary, opacity: 0.75 }]}>{staleNote}</Text>
      ) : null}
    </View>
    {/* Horizontal quick-operations strip */}
    <View style={[s.strip, { borderColor: c.outlineVariant, backgroundColor: c.surface }]}>
      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={s.stripContent}>
        {quickActions.map(a => (
          <TouchableOpacity key={a.title} onPress={() => go(a.route, a.params)} accessibilityRole="button"
            style={s.quickCell}>
            <MaterialIcons name={a.icon} size={24} color={c.primary} />
            <Text style={[typography.labelSm, s.quickLabel, { color: c.onSurface }]}>{a.title}</Text>
          </TouchableOpacity>
        ))}
      </ScrollView>
    </View>
    <ScrollView style={s.scroll} contentContainerStyle={s.scrollContent} keyboardShouldPersistTaps="handled"
      refreshControl={<RefreshControl refreshing={refreshing} onRefresh={refresh} tintColor={c.primary} />}
      showsVerticalScrollIndicator={false}>
      {!!stats.low && <TouchableOpacity onPress={() => go('Inventory')} style={[s.alert, { backgroundColor: c.tertiaryContainer }]}>
        <MaterialIcons name="warning" size={23} color="#370E00" />
        <Text style={[typography.labelLg, s.flex, { color: '#370E00' }]}>{stats.low} items low on stock</Text>
        <Text style={[typography.labelMd, { color: '#370E00' }]}>View stock →</Text>
      </TouchableOpacity>}
      <View style={[s.section, { borderColor: c.divider }]}>
        <Text accessibilityRole="header" style={[typography.titleLg, { color: c.onSurface }]}>Shortcuts</Text>
        <View style={s.grid}>
          {actions.map(a => <TouchableOpacity key={a.title} onPress={() => go(a.route)} accessibilityRole="button"
            style={[s.action, { width: width >= 600 ? '23%' : '31%', backgroundColor: c.subtle, borderColor: c.divider }]}>
            <MaterialIcons name={a.icon} size={25} color={c.primary} />
            <Text maxFontSizeMultiplier={1.1} style={[typography.labelMd, s.actionText, { color: c.onSurface }]}>
              {a.title === 'AI Assistant' ? t('assistantTitle') : a.title === 'App language' ? t('languageSettings') : a.title}
            </Text>
          </TouchableOpacity>) }
        </View>
      </View>
      <View style={[s.section, { borderColor: c.divider }]}>
        <Text accessibilityRole="header" style={[typography.titleLg, { color: c.onSurface }]}>Latest updates</Text>
        <NotificationsPanel navigation={navigation} businessId={businessId} limit={4} />
      </View>
      <View style={[s.section, { borderColor: c.divider }]}>
        <Text accessibilityRole="header" style={[typography.titleLg, { color: c.onSurface }]}>Sales analytics</Text>
        <SalesAnalyticsPanel businessId={businessId} refreshKey={suggestKey} />
      </View>
      <View style={[s.section, { borderColor: c.divider }]}>
        <Text accessibilityRole="header" style={[typography.titleLg, { color: c.onSurface }]}>Business tools</Text>
        {toolRows.map(r => <TouchableOpacity key={r.title} onPress={() => go(r.route)} style={[s.saleRow, { borderColor: c.divider, backgroundColor: c.subtle }]} accessibilityRole="button">
          <MaterialIcons name={r.icon} size={24} color={c.primary} />
          <Text style={[typography.labelLg, s.flex, { color: c.onSurface }]}>{r.title}</Text>
          <MaterialIcons name="chevron-right" size={22} color={c.onSurfaceVariant} />
        </TouchableOpacity>) }
      </View>
      {/* Recommendations sit above the calculator: they are the one part of this screen that tells the
          trader something they did not already know, and it has to be seen before the arithmetic. */}
      <View style={s.section}>
        <SuggestionCards businessId={businessId} refreshKey={suggestKey} onOpenInventory={() => go('Inventory')} />
      </View>
      <View style={s.section}><BusinessCalculator onApply={value => navigation.navigate('RecordSale', { calculatorPrice: value })} /></View>
      <View style={s.section}>
        <Text style={[typography.titleLg, { color: c.onSurface }]}>Sales & invoices</Text>
        <TouchableOpacity onPress={() => go('RecordSale')} style={[s.saleRow, { borderColor: c.divider, backgroundColor: c.subtle }]}>
          <MaterialIcons name="receipt-long" size={24} color={c.primary} />
          <View style={s.flex}><Text style={[typography.titleMd, { color: c.onSurface }]}>Open POS</Text>
            <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>Add items and record a sale</Text></View>
          <MaterialIcons name="chevron-right" size={22} color={c.onSurfaceVariant} />
        </TouchableOpacity>
      </View>
    </ScrollView>
    <MarketNavigation selected="Business" onSelect={selectTab} businessId={businessId} onAssistant={() => go('Assistant')} />
    </KeyboardAvoidingView>
  </SafeAreaView>;
}
const s = StyleSheet.create({
  safe: { flex: 1 }, scroll: { flex: 1, minHeight: 0 }, scrollContent: { flexGrow: 1 }, flex: { flex: 1, minWidth: 0 },
  header: { paddingHorizontal: 16, paddingTop: 14, paddingBottom: 16, gap: 14 },
  headerRow: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 8 },
  headerActions: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  recordSale: { flexDirection: 'row', alignItems: 'center', gap: 4, paddingHorizontal: 12, paddingVertical: 8, borderRadius: 8 },
  iconBtn: { width: 36, height: 36, borderRadius: 8, borderWidth: 1, alignItems: 'center', justifyContent: 'center' },
  heroRow: { flexDirection: 'row', alignItems: 'flex-end', justifyContent: 'space-between' },
  ledger: { flexDirection: 'row', paddingVertical: 10 },
  ledgerCell: { flex: 1, paddingHorizontal: 8, alignItems: 'center', gap: 2 },
  strip: { borderBottomWidth: 1, paddingVertical: 4 },
  stripContent: { flexDirection: 'row', paddingHorizontal: 4 },
  quickCell: { paddingHorizontal: 16, paddingVertical: 10, alignItems: 'center', gap: 4, minWidth: 80 },
  quickLabel: { textAlign: 'center' },
  numbers: { fontVariant: ['tabular-nums'] },
  alert: { flexDirection: 'row', alignItems: 'center', gap: 8, padding: 15, marginHorizontal: 16, marginTop: 16, borderRadius: 12 },
  section: { padding: 16, gap: 12, borderBottomWidth: StyleSheet.hairlineWidth },
  grid: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  action: { minHeight: 75, borderRadius: 10, borderWidth: 1, alignItems: 'center', justifyContent: 'center', padding: 7, gap: 5 },
  actionText: { textAlign: 'center' }, saleRow: { borderWidth: 1, borderRadius: 10, padding: 12, flexDirection: 'row', alignItems: 'center', gap: 10 },
});

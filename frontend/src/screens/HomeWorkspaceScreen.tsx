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
import { SuggestionCards } from '../components/SuggestionCards';
import { useAppLocale } from '../i18n';

interface Props { navigation: NavigationProp<any>; businessName: string; businessId: string }
type IconName = React.ComponentProps<typeof MaterialIcons>['name'];
const actions: { title: string; icon: IconName; route: string }[] = [
  { title: 'Record Sale', icon: 'receipt-long', route: 'RecordSale' },
  { title: 'Inventory', icon: 'inventory-2', route: 'Inventory' },
  { title: 'Open POS', icon: 'point-of-sale', route: 'RecordSale' },
  { title: 'Team Access', icon: 'group', route: 'TeamInvite' },
  { title: 'Storefront', icon: 'storefront', route: 'Storefront' },
  { title: 'Debt Ledger', icon: 'account-balance-wallet', route: 'DebtBook' },
  { title: 'Invitations', icon: 'mail-outline', route: 'Invitations' },
  // The marketplace doors. Registered in App.tsx's workspace stage; without these
  // tiles the buyer-side screens exist but nothing in the workspace can reach them.
  { title: 'Order requests', icon: 'shopping-bag', route: 'SellerOrders' },
  { title: 'Sell on marketplace', icon: 'sell', route: 'MyListings' },
  { title: 'Browse marketplace', icon: 'explore', route: 'MarketHome' },
  { title: 'Get paid online', icon: 'account-balance', route: 'PayoutAccount' },
  { title: 'Tools & perks', icon: 'redeem', route: 'Perks' },
  { title: 'Messages', icon: 'chat', route: 'Messages' },
  { title: 'Delivery jobs', icon: 'local-shipping', route: 'Delivery' },
  { title: 'Business insights', icon: 'insights', route: 'Insights' },
  { title: 'Where to buy', icon: 'location-searching', route: 'MarketIntel' },
  // One tap to the calculator pad, rather than scrolling the workspace to the embedded panel.
  { title: 'Calculator', icon: 'calculate', route: 'Calculator' },
  { title: 'AI Assistant', icon: 'support-agent', route: 'Assistant' },
  { title: 'App language', icon: 'language', route: 'LanguageSettings' },
  { title: 'Notifications', icon: 'notifications-none', route: 'Notifications' },
  { title: 'Branch analytics', icon: 'insights', route: 'Analytics' },
  { title: 'Suppliers', icon: 'inventory', route: 'Suppliers' },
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
      await load();
      setSuggestKey((n) => n + 1);
    } finally {
      setRefreshing(false);
    }
  };
  const go = (route: string) => navigation.navigate(route);
  const selectTab = (tab: MarketTab) => {
    if (tab !== 'Business') navigation.navigate('WorkspaceMarket', { tab });
  };
  const staleNote = stats.stale ? `Numbers from ${stats.stale} on this device` : null;
  const metrics = [
    ['Revenue today', stats.revenue === null ? '—' : formatNaira(stats.revenue), 'Home'],
    ['Sales today', stats.sales === null ? '—' : String(stats.sales), 'RecordSale'],
    ['Low stock', stats.low === null ? '—' : String(stats.low), 'Inventory'],
    ['Debts due', stats.debts === null ? '—' : formatNaira(stats.debts), 'DebtBook'],
  ];
  return <SafeAreaView style={[s.safe, { backgroundColor: c.background }]}>
    <KeyboardAvoidingView style={s.safe} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
    <SyncStrip businessId={businessId} onSynced={load} />
    <ScrollView style={s.scroll} contentContainerStyle={s.scrollContent} keyboardShouldPersistTaps="handled"
      refreshControl={<RefreshControl refreshing={refreshing} onRefresh={refresh} tintColor={c.primary} />}
      showsVerticalScrollIndicator={false}>
      <View style={[s.hero, { backgroundColor: c.primaryContainer }]}>
        <View style={s.heroRow}>
          <View style={s.flex}>
            <Text style={[typography.headlineMd, { color: c.onPrimaryContainer }]}>{businessName}</Text>
            <Text style={[typography.bodySm, { color: c.onPrimaryContainer }]}>Business workspace · NGN</Text>
          </View>
          <TouchableOpacity onPress={() => go('RecordSale')} accessibilityRole="button" style={s.sale}>
            <MaterialIcons name="add" size={19} color="#00210B" />
            <Text style={[typography.labelMd, { color: '#00210B' }]}>Record Sale</Text>
          </TouchableOpacity>
        </View>
        <View style={s.metrics}>
          {metrics.map(([label, value, route]) => <TouchableOpacity key={label} onPress={() => route !== 'Home' && go(route)}
            disabled={route === 'Home'} style={s.metric} accessibilityRole={route === 'Home' ? 'text' : 'button'}>
            <Text style={[typography.labelSm, { color: '#164B2A' }]}>{label}</Text>
            <Text style={[typography.titleLg, s.numbers, { color: '#00210B' }]}>{value}</Text>
          </TouchableOpacity>)}
        </View>
        {staleNote ? (
          <Text accessibilityLiveRegion="polite" style={[typography.bodySm, { color: c.onSurfaceVariant }]}>{staleNote}</Text>
        ) : null}
      </View>
      {!!stats.low && <TouchableOpacity onPress={() => go('Inventory')} style={[s.alert, { backgroundColor: c.tertiaryContainer }]}>
        <MaterialIcons name="warning" size={23} color="#370E00" />
        <Text style={[typography.labelLg, s.flex, { color: '#370E00' }]}>{stats.low} items low on stock</Text>
        <Text style={[typography.labelMd, { color: '#370E00' }]}>View stock →</Text>
      </TouchableOpacity>}
      <View style={[s.section, { borderColor: c.divider }]}>
        <Text accessibilityRole="header" style={[typography.titleLg, { color: c.onSurface }]}>Quick actions</Text>
        <View style={s.grid}>
          {actions.map(a => <TouchableOpacity key={a.title} onPress={() => go(a.route)} accessibilityRole="button"
            style={[s.action, { width: width >= 600 ? '23%' : '31%', backgroundColor: c.subtle, borderColor: c.divider }]}>
            <MaterialIcons name={a.icon} size={25} color={c.primary} />
            <Text maxFontSizeMultiplier={1.1} style={[typography.labelMd, s.actionText, { color: c.onSurface }]}>
              {a.title === 'AI Assistant' ? t('assistantTitle') : a.title === 'App language' ? t('languageSettings') : a.title}
            </Text>
          </TouchableOpacity>)}
        </View>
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
    <MarketNavigation selected="Business" onSelect={selectTab} onLanguagePress={() => go('LanguageSettings')} />
    </KeyboardAvoidingView>
  </SafeAreaView>;
}
const s = StyleSheet.create({
  safe: { flex: 1 }, scroll: { flex: 1, minHeight: 0 }, scrollContent: { flexGrow: 1 }, flex: { flex: 1, minWidth: 0 }, hero: { padding: 16, gap: 16 },
  heroRow: { flexDirection: 'row', alignItems: 'center', gap: 10 },
  sale: { flexDirection: 'row', alignItems: 'center', gap: 4, paddingHorizontal: 10, paddingVertical: 9, borderRadius: 8, backgroundColor: '#FFFFFF' },
  metrics: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  metric: { width: '48%', backgroundColor: 'rgba(255,255,255,0.45)', borderRadius: 10, padding: 12, gap: 2 },
  numbers: { fontVariant: ['tabular-nums'] }, alert: { flexDirection: 'row', alignItems: 'center', gap: 8, padding: 15 },
  section: { padding: 16, gap: 12, borderBottomWidth: StyleSheet.hairlineWidth }, grid: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  action: { minHeight: 75, borderRadius: 10, borderWidth: 1, alignItems: 'center', justifyContent: 'center', padding: 7, gap: 5 },
  actionText: { textAlign: 'center' }, saleRow: { borderWidth: 1, borderRadius: 10, padding: 12, flexDirection: 'row', alignItems: 'center', gap: 10 },
});

import React, { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, Modal, ScrollView, StyleSheet, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { MaterialIcons } from '@expo/vector-icons';
import type { NavigationProp } from '@react-navigation/native';
import { typography, useTradeFairColors } from '@theme';
import { formatNaira, parseNaira } from '@utils/format';
import { apiService } from '../services/api';
import { BusinessCalculator } from '../components/common/BusinessCalculator';

interface Row { id: string; title: string; detail: string; amount?: string; warn?: boolean; inStock?: boolean }
interface Props { navigation: NavigationProp<any>; businessId: string; kind: 'inventory' | 'debts' }

export function BusinessListScreen({ navigation, businessId, kind }: Props) {
  const c = useTradeFairColors();
  const inventory = kind === 'inventory';
  const [rows, setRows] = useState<Row[] | null>(null);
  const [error, setError] = useState('');
  const [total, setTotal] = useState<number | null>(null);
  const [filter, setFilter] = useState('All');
  const [query, setQuery] = useState('');
  const [adding, setAdding] = useState(false);
  const [name, setName] = useState('');
  const [price, setPrice] = useState('');
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState('');
  const load = useCallback(async () => {
    setError('');
    if (inventory) {
      const res = await apiService.listProducts(businessId);
      if (!res.success || !res.data) { setError(res.error ?? 'Could not load products.'); return; }
      setRows(res.data.map(p => ({ id: p.id, title: p.name,
        detail: p.track_stock ? `${p.on_hand ?? 0} ${p.unit} in stock` : 'Not stock-tracked',
        amount: p.sale_price_minor == null ? undefined : formatNaira(p.sale_price_minor / 100),
        inStock: p.track_stock && (p.on_hand ?? 0) > 0,
        warn: p.track_stock && p.reorder_level != null && (p.on_hand ?? 0) <= p.reorder_level })));
    } else {
      const res = await apiService.getDebts(businessId);
      if (!res.success || !res.data) { setError(res.error ?? 'Could not load debts.'); return; }
      setRows(res.data.receivables.map(r => ({ id: r.customer_id, title: r.name ?? 'Customer',
        detail: 'Outstanding balance', amount: formatNaira(r.outstanding_minor / 100) })));
      setTotal(res.data.receivables_total_minor / 100);
    }
  }, [businessId, inventory]);
  useEffect(() => { load(); }, [load]);
  const add = async () => {
    const minor = Math.round(parseNaira(price) * 100);
    if (name.trim().length < 2 || !Number.isFinite(minor) || minor <= 0) { setFormError('Enter a product name and a price above zero.'); return; }
    setBusy(true); setFormError('');
    const res = await apiService.createProduct(businessId, { name: name.trim(), sale_price_minor: minor, track_stock: true });
    setBusy(false);
    if (!res.success) { setFormError(res.error ?? 'Could not add the product.'); return; }
    setAdding(false); setName(''); setPrice(''); setFilter('All'); await load();
  };
  const low = rows?.filter(r => r.warn).length ?? 0;
  const filters = inventory ? ['All', 'Low Stock', 'In Stock'] : ['All'];
  const visible = (rows ?? []).filter(r =>
    (!query || r.title.toLowerCase().includes(query.toLowerCase())) &&
    (filter === 'All' || (filter === 'Low Stock' ? r.warn : r.inStock)));
  return <SafeAreaView style={[s.safe, { backgroundColor: c.background }]}>
    <View style={[s.header, { borderColor: c.divider }]}>
      <TouchableOpacity onPress={() => navigation.goBack()} accessibilityLabel="Go back"><MaterialIcons name="arrow-back" size={24} color={c.onSurface} /></TouchableOpacity>
      <Text style={[typography.titleLg, s.flex, { color: c.onSurface }]}>{inventory ? 'Inventory & Stock' : 'Customer & Debt Ledger'}</Text>
      {inventory && <TouchableOpacity onPress={() => setAdding(true)} style={[s.add, { backgroundColor: c.primaryContainer }]}>
        <MaterialIcons name="add" size={18} color={c.onPrimaryContainer} /><Text style={[typography.labelMd, { color: c.onPrimaryContainer }]}>Add SKU</Text>
      </TouchableOpacity>}
    </View>
    <ScrollView contentContainerStyle={s.body} keyboardShouldPersistTaps="handled">
      {inventory ? <>
        {!!low && <View style={[s.summary, { backgroundColor: c.tertiaryContainer }]}>
          <MaterialIcons name="warning" size={24} color="#370E00" />
          <View style={s.flex}><Text style={[typography.titleMd, { color: '#370E00' }]}>{low} SKUs below threshold</Text>
            <Text style={[typography.bodySm, { color: '#370E00' }]}>Review stock levels</Text></View>
        </View>}
        <View style={[s.search, { backgroundColor: c.field, borderColor: c.divider }]}>
          <MaterialIcons name="search" size={21} color={c.onSurfaceVariant} />
          <TextInput value={query} onChangeText={setQuery} placeholder="Search inventory" placeholderTextColor={c.outline} style={[s.flex, { color: c.onSurface, fontSize: 15 }]} />
        </View>
        <View style={s.wrap}>{filters.map(f => <TouchableOpacity key={f} onPress={() => setFilter(f)}
          style={[s.chip, { borderColor: c.divider, backgroundColor: filter === f ? c.primaryContainer : c.surface }]}>
          <Text style={[typography.labelMd, { color: filter === f ? c.onPrimaryContainer : c.onSurface }]}>{f}</Text>
        </TouchableOpacity>)}</View>
      </> : <View style={[s.summary, { backgroundColor: c.primaryContainer }]}>
        <View style={s.flex}><Text style={[typography.labelMd, { color: c.onPrimaryContainer }]}>Total Debts Due</Text>
          <Text style={[typography.headlineMd, { color: c.onPrimaryContainer }]}>{total === null ? '—' : formatNaira(total)}</Text>
          <Text style={[typography.bodySm, { color: c.onPrimaryContainer }]}>{rows?.length ?? '—'} buyers</Text></View>
          <MaterialIcons name="account-balance-wallet" size={30} color={c.onPrimaryContainer} />
      </View>}
      {error ? <View style={s.center}><Text style={{ color: c.error }}>{error}</Text>
        <TouchableOpacity onPress={load}><Text style={{ color: c.primary }}>Try again</Text></TouchableOpacity></View>
        : rows === null ? <ActivityIndicator color={c.primary} />
        : visible.length === 0 ? <Text style={[typography.bodyMd, s.empty, { color: c.onSurfaceVariant }]}>{inventory ? 'No matching products yet.' : 'No outstanding customer balances.'}</Text>
        : visible.map(r => <View key={r.id} style={[s.row, { backgroundColor: c.subtle, borderColor: c.divider }]}>
          <View style={[s.rowIcon, { backgroundColor: c.surfaceContainer }]}><MaterialIcons name={inventory ? 'inventory-2' : 'person'} size={22} color={c.primary} /></View>
          <View style={s.flex}><Text style={[typography.titleMd, { color: c.onSurface }]}>{r.title}</Text>
            <Text style={[typography.bodySm, { color: r.warn ? c.error : c.onSurfaceVariant }]}>{r.detail}</Text></View>
          {!!r.amount && <Text style={[typography.labelLg, { color: c.onSurface }]}>{r.amount}</Text>}
        </View>)}
    </ScrollView>
    <Modal visible={adding} animationType="slide" onRequestClose={() => { if (!busy) setAdding(false); }}>
      <SafeAreaView style={[s.safe, { backgroundColor: c.background }]}>
        <View style={[s.header, { borderColor: c.divider }]}>
          <TouchableOpacity onPress={() => !busy && setAdding(false)}><MaterialIcons name="close" size={24} color={c.onSurface} /></TouchableOpacity>
          <Text style={[typography.titleLg, { color: c.onSurface }]}>Add SKU</Text><View style={{ width: 24 }} />
        </View>
        <ScrollView contentContainerStyle={s.body} keyboardShouldPersistTaps="handled">
          <Text style={[typography.titleMd, { color: c.onSurface }]}>Listing details</Text>
          {([['Product name', name, setName], ['Sale price (NGN)', price, setPrice]] as const).map(([label, value, setter]) =>
            <View key={label} style={{ gap: 5 }}><Text style={[typography.labelMd, { color: c.onSurface }]}>{label}</Text>
              <TextInput value={value} onChangeText={setter} keyboardType={label.includes('price') ? 'decimal-pad' : 'default'}
                placeholder={label} placeholderTextColor={c.outline} style={[s.input, { color: c.onSurface, backgroundColor: c.field, borderColor: c.divider }]} /></View>)}
          <BusinessCalculator onApply={value => setPrice(String(Math.round(value * 100) / 100))} applyLabel="Use as sale price" />
          {!!formError && <Text style={{ color: c.error }}>{formError}</Text>}
          <TouchableOpacity disabled={busy} onPress={add} style={[s.save, { backgroundColor: c.primaryContainer }]}>
            <Text style={[typography.labelLg, { color: c.onPrimaryContainer }]}>{busy ? 'Saving…' : 'Add product'}</Text>
          </TouchableOpacity>
        </ScrollView>
      </SafeAreaView>
    </Modal>
  </SafeAreaView>;
}
const s = StyleSheet.create({
  safe: { flex: 1 }, flex: { flex: 1, minWidth: 0 },
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 10, padding: 16, minHeight: 58, borderBottomWidth: StyleSheet.hairlineWidth },
  add: { flexDirection: 'row', alignItems: 'center', gap: 3, borderRadius: 8, padding: 9 },
  body: { padding: 16, gap: 12, width: '100%', maxWidth: 680, alignSelf: 'center' },
  summary: { borderRadius: 10, padding: 16, flexDirection: 'row', alignItems: 'center', gap: 10 },
  search: { flexDirection: 'row', alignItems: 'center', gap: 8, borderRadius: 22, borderWidth: 1, paddingHorizontal: 12, minHeight: 44 },
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: 7 }, chip: { borderWidth: 1, borderRadius: 18, paddingHorizontal: 12, paddingVertical: 7 },
  row: { flexDirection: 'row', alignItems: 'center', gap: 10, borderWidth: 1, borderRadius: 10, padding: 12 },
  rowIcon: { width: 40, height: 40, borderRadius: 8, alignItems: 'center', justifyContent: 'center' },
  empty: { textAlign: 'center', marginTop: 24 }, center: { alignItems: 'center', gap: 8, padding: 16 },
  input: { borderWidth: 1, borderRadius: 10, padding: 12, fontSize: 15 }, save: { borderRadius: 9, padding: 14, alignItems: 'center' },
});
export default BusinessListScreen;

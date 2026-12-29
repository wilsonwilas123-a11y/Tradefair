import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { ActivityIndicator, Alert, Modal, ScrollView, StyleSheet, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { MaterialIcons } from '@expo/vector-icons';
import type { NavigationProp } from '@react-navigation/native';
import { typography, useTradeFairColors } from '@theme';
import { formatNaira } from '@utils/format';
import { parseDecimalText, sanitizeDecimalText } from '@utils/input';
import { apiService, type Product, type StockMovement } from '../services/api';
import { BusinessCalculator } from '../components/common/BusinessCalculator';
import { BusinessHubHeader } from '../components/BusinessHubHeader';
import { SuppliersPanel } from './market/SuppliersPanel';
import { CustomersPanel } from './market/CustomersPanel';
import { ExpensesPanel } from './market/ExpensesPanel';
import { shareCsvFile } from '../utils/shareCsv';
import { newReference } from '../utils/reference';

/**
 * Inventory & Stock (Stitch #12) and Customer & Debt Ledger (Stitch #27), in
 * their white-variant layouts but built on theme tokens so they follow the
 * white default (and an explicit Dark/System choice) instead of freezing one
 * palette. Every figure is a live backend read: products/stock from the trade
 * catalogue, debt totals and overdue aging from the reports API. Actions that
 * Stitch mockups show but the backend cannot honour (Remind / Mark Paid are
 * not debt endpoints) are deliberately absent rather than decorative.
 */
interface Row { id: string; title: string; detail: string; amount?: string; warn?: boolean; inStock?: boolean; sku?: string | null; product?: Product }
interface Props { navigation: NavigationProp<any>; businessId: string; kind: 'inventory' | 'debts' }

const MOVEMENT_LABELS: Record<string, string> = {
  purchase_in: 'Received', sale_out: 'Sold', return_in: 'Returned',
  transfer_in: 'Transfer in', transfer_out: 'Transfer out',
  adjustment: 'Adjustment', void_reversal: 'Void reversal',
};

/** The stored quantity's sign is fixed by kind, so the display signs it the same way. */
function signedMovementQuantity(m: StockMovement): number {
  if (m.kind === 'adjustment') return m.quantity;
  const magnitude = Math.abs(m.quantity);
  return m.kind === 'sale_out' || m.kind === 'transfer_out' ? -magnitude : magnitude;
}

export function BusinessListScreen({ navigation, businessId, kind }: Props) {
  const c = useTradeFairColors();
  const inventory = kind === 'inventory';
  const [rows, setRows] = useState<Row[] | null>(null);
  const [error, setError] = useState('');
  const [total, setTotal] = useState<number | null>(null);
  const [overdue, setOverdue] = useState<number | null>(null);
  const [filter, setFilter] = useState<'All' | 'Low Stock' | 'In Stock'>('All');
  const [query, setQuery] = useState('');
  const [adding, setAdding] = useState(false);
  const [name, setName] = useState('');
  const [price, setPrice] = useState('');
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState('');
  const [adjusting, setAdjusting] = useState<Product | null>(null);
  const [counted, setCounted] = useState('');
  const [reason, setReason] = useState('');
  const [adjustError, setAdjustError] = useState('');
  const [segment, setSegment] = useState<'receivables' | 'suppliers' | 'expenses'>('receivables');
  const [businessName, setBusinessName] = useState('');
  const [inventoryValue, setInventoryValue] = useState<number | null>(null);
  const [receiving, setReceiving] = useState<Product | null>(null);
  const [receiveQty, setReceiveQty] = useState('');
  const [receiveCost, setReceiveCost] = useState('');
  const [receiveNote, setReceiveNote] = useState('');
  const [receiveError, setReceiveError] = useState('');
  const [editing, setEditing] = useState<Product | null>(null);
  const [editName, setEditName] = useState('');
  const [editPrice, setEditPrice] = useState('');
  const [editCost, setEditCost] = useState('');
  const [editSku, setEditSku] = useState('');
  const [editReorder, setEditReorder] = useState('');
  const [editCategory, setEditCategory] = useState('');
  const [editBarcode, setEditBarcode] = useState('');
  const [historyProduct, setHistoryProduct] = useState<Product | null>(null);
  const [historyMovements, setHistoryMovements] = useState<StockMovement[] | null>(null);
  const [historyError, setHistoryError] = useState('');
  const [shareBusy, setShareBusy] = useState(false);
  const [shareError, setShareError] = useState('');
  const [editError, setEditError] = useState('');

  const load = useCallback(async () => {
    setError('');
    if (inventory) {
      const res = await apiService.listProducts(businessId);
      if (!res.success || !res.data) { setError(res.error ?? 'Could not load products.'); return; }
      setRows(res.data.map(p => ({ id: p.id, title: p.name, sku: p.sku, product: p,
        detail: p.track_stock ? `${p.on_hand ?? 0} ${p.unit} in stock` : 'Not stock-tracked',
        amount: p.sale_price_minor == null ? undefined : formatNaira(p.sale_price_minor / 100),
        inStock: p.track_stock && (p.on_hand ?? 0) > 0,
        warn: p.track_stock && p.reorder_level != null && (p.on_hand ?? 0) <= p.reorder_level })));
    } else {
      const [debts, aging] = await Promise.all([
        apiService.getDebts(businessId),
        apiService.getReceivablesAging(businessId),
      ]);
      if (!debts.success || !debts.data) { setError(debts.error ?? 'Could not load debts.'); return; }
      setRows(debts.data.receivables.map(r => ({ id: r.customer_id, title: r.name ?? 'Customer',
        detail: 'Outstanding balance', amount: formatNaira(r.outstanding_minor / 100) })));
      setTotal(debts.data.receivables_total_minor / 100);
      if (aging.success && aging.data) {
        const b = aging.data.buckets_minor;
        setOverdue((b['31_60'] + b['61_90'] + b['over_90']) / 100);
      }
    }
  }, [businessId, inventory]);
  useEffect(() => { load(); }, [load]);

  // Business identity for the emerald hub header. Fetched once; falls back to
  // the screen's own label if the profile is unavailable.
  useEffect(() => {
    let cancelled = false;
    apiService.getBusinessProfile(businessId).then((res) => {
      if (!cancelled && res.success && res.data) setBusinessName(res.data.name);
    });
    return () => { cancelled = true; };
  }, [businessId]);

  // Total inventory valuation (sale price × on-hand across stock-tracked products),
  // shown as the header hero metric per the inventory design.
  useEffect(() => {
    if (!inventory) { setInventoryValue(null); return; }
    setInventoryValue((rows ?? []).reduce((sum, r) => {
      const p = r.product;
      if (!p || p.sale_price_minor == null) return sum;
      const onHand = p.track_stock ? (p.on_hand ?? 0) : 0;
      return sum + (p.sale_price_minor / 100) * onHand;
    }, 0));
  }, [rows, inventory]);

  const add = async () => {
    const minor = Math.round((parseDecimalText(price) ?? 0) * 100);
    if (name.trim().length < 2 || !Number.isFinite(minor) || minor <= 0) { setFormError('Enter a product name and a price above zero.'); return; }
    setBusy(true); setFormError('');
    const outcome = await apiService.recordProduct(businessId, { name: name.trim(), sale_price_minor: minor, track_stock: true, client_reference: newReference('product') }, name.trim());
    setBusy(false);
    if (outcome.state === 'rejected') { setFormError(outcome.error); return; }
    if (outcome.state === 'queued') {
      Alert.alert('Saved on this device', `${name.trim()} will be added to your products automatically when you are back online.`);
    }
    setAdding(false); setName(''); setPrice(''); setFilter('All'); await load();
  };

  const submitAdjust = async () => {
    if (!adjusting) return;
    const qty = (parseDecimalText(counted) ?? NaN);
    if (!Number.isFinite(qty) || qty < 0) { setAdjustError('Enter the quantity you counted, e.g. 28.'); return; }
    if (reason.trim().length < 3) { setAdjustError('Say why the count changed (at least 3 characters).'); return; }
    setBusy(true); setAdjustError('');
    const outcome = await apiService.recordStockAdjust(businessId, {
      product_id: adjusting.id, counted_quantity: qty, reason: reason.trim(),
      client_reference: newReference('stock'),
    }, `Stock count · ${adjusting.name}`);
    setBusy(false);
    if (outcome.state === 'rejected') { setAdjustError(outcome.error); return; }
    if (outcome.state === 'queued') {
      Alert.alert('Saved on this device', `The count for ${adjusting.name} will be applied automatically when you are back online.`);
    }
    setAdjusting(null); setCounted(''); setReason(''); await load();
  };

  const openReceive = (product: Product) => {
    setReceiving(product); setReceiveQty(''); setReceiveCost(''); setReceiveNote(''); setReceiveError('');
  };

  const submitReceive = async () => {
    if (!receiving) return;
    const qty = (parseDecimalText(receiveQty) ?? NaN);
    if (!Number.isFinite(qty) || qty <= 0) { setReceiveError('Enter a quantity above zero.'); return; }
    let unitPrice: number | undefined;
    if (receiveCost.trim()) {
      const minor = Math.round((parseDecimalText(receiveCost) ?? 0) * 100);
      if (!Number.isFinite(minor) || minor < 0) { setReceiveError('Enter a valid unit cost, or leave it blank.'); return; }
      unitPrice = minor;
    }
    setBusy(true); setReceiveError('');
    const outcome = await apiService.recordStockReceive(businessId, {
      lines: [{ product_id: receiving.id, quantity: qty, ...(unitPrice !== undefined ? { unit_price_minor: unitPrice } : {}) }],
      ...(receiveNote.trim() ? { note: receiveNote.trim() } : {}),
      client_reference: newReference('stock'),
    }, `Receive · ${receiving.name} x${qty}`);
    setBusy(false);
    if (outcome.state === 'rejected') { setReceiveError(outcome.error); return; }
    if (outcome.state === 'queued') {
      Alert.alert('Saved on this device', `The delivery for ${receiving.name} will be booked automatically when you are back online.`);
    }
    setReceiving(null); await load();
  };

  const openEdit = (product: Product) => {
    setEditing(product);
    setEditName(product.name);
    setEditPrice(product.sale_price_minor == null ? '' : String(product.sale_price_minor / 100));
    setEditCost(product.cost_price_minor == null ? '' : String(product.cost_price_minor / 100));
    setEditSku(product.sku ?? '');
    setEditReorder(product.reorder_level == null ? '' : String(product.reorder_level));
    setEditCategory(product.category ?? '');
    setEditBarcode(product.barcode ?? '');
    setEditError('');
  };

  const submitEdit = async () => {
    if (!editing) return;
    if (editName.trim().length < 1) { setEditError('Enter a product name.'); return; }
    const patch: { name: string; sku: string | null; category: string | null; barcode: string | null; sale_price_minor?: number; cost_price_minor?: number; reorder_level?: number } = {
      name: editName.trim(), sku: editSku.trim() || null,
      category: editCategory.trim() || null, barcode: editBarcode.trim() || null,
    };
    if (editPrice.trim()) {
      const minor = Math.round((parseDecimalText(editPrice) ?? 0) * 100);
      if (!Number.isFinite(minor) || minor < 0) { setEditError('Enter a valid sale price, or clear it.'); return; }
      patch.sale_price_minor = minor;
    }
    if (editCost.trim()) {
      const minor = Math.round((parseDecimalText(editCost) ?? 0) * 100);
      if (!Number.isFinite(minor) || minor < 0) { setEditError('Enter a valid cost price, or clear it.'); return; }
      patch.cost_price_minor = minor;
    }
    if (editReorder.trim()) {
      const level = (parseDecimalText(editReorder) ?? NaN);
      if (!Number.isFinite(level) || level < 0) { setEditError('Enter a reorder level of zero or more, or clear it.'); return; }
      patch.reorder_level = level;
    }
    setBusy(true); setEditError('');
    const res = await apiService.updateProduct(businessId, editing.id, patch);
    setBusy(false);
    if (!res.success) { setEditError(res.error ?? 'Could not save the product.'); return; }
    setEditing(null); await load();
  };

  const shareStockCsv = async () => {
    setShareBusy(true);
    setShareError('');
    const res = await apiService.stockReportCsv(businessId);
    if (!res.success || typeof res.data !== 'string') {
      setShareBusy(false);
      setShareError(res.error ?? 'Could not prepare the CSV.');
      return;
    }
    try {
      const shared = await shareCsvFile('stock.csv', res.data);
      if (!shared) setShareError('Sharing is not available on this device.');
    } catch {
      setShareError('Could not share the CSV.');
    }
    setShareBusy(false);
  };

  const openHistory = async (product: Product) => {
    setHistoryProduct(product);
    setHistoryMovements(null);
    setHistoryError('');
    const res = await apiService.listStockMovements(businessId, { product_id: product.id, limit: 50 });
    if (res.success && res.data) setHistoryMovements(res.data);
    else setHistoryError(res.error ?? 'Could not load stock history.');
  };

  const low = rows?.filter(r => r.warn).length ?? 0;
  const inStockCount = rows?.filter(r => r.inStock).length ?? 0;
  const filterOptions: { key: 'All' | 'Low Stock' | 'In Stock'; label: string }[] = inventory
    ? [{ key: 'All', label: `All (${rows?.length ?? 0})` }, { key: 'Low Stock', label: `Low Stock (${low})` }, { key: 'In Stock', label: `In Stock (${inStockCount})` }]
    : [{ key: 'All', label: 'All' }];
  const visible = useMemo(() => (rows ?? []).filter(r =>
    (!query || r.title.toLowerCase().includes(query.toLowerCase())) &&
    (filter === 'All' || (filter === 'Low Stock' ? r.warn : r.inStock))), [rows, query, filter]);

  const invLedger = [
    { label: 'Below threshold', value: String(low) },
    { label: 'Total SKUs', value: String(rows?.length ?? 0) },
    { label: 'In stock', value: String(inStockCount) },
  ];

  return <SafeAreaView style={[s.safe, { backgroundColor: c.background }]}>
    {inventory ? (
      <BusinessHubHeader
        businessName={businessName || 'Inventory & Stock'}
        branchLabel="All branches"
        heroLabel="Total inventory value"
        heroValue={inventoryValue === null ? '—' : formatNaira(inventoryValue)}
        ledger={invLedger}
        onBack={() => navigation.goBack()}
        actionLabel="Add SKU"
        actionIcon="add"
        onAction={() => setAdding(true)}
      />
    ) : (
      <BusinessHubHeader
        businessName={businessName || 'Customer & Debt Ledger'}
        branchLabel="All branches"
        heroLabel="Debts due"
        heroValue={total === null ? '—' : formatNaira(total)}
        ledger={[
          { label: 'Outstanding', value: total === null ? '—' : formatNaira(total) },
          { label: 'Overdue', value: overdue === null ? '—' : formatNaira(overdue) },
          { label: 'Customers', value: String(rows?.length ?? 0) },
        ]}
        onBack={() => navigation.goBack()}
        actionLabel="Record sale"
        onAction={() => navigation.navigate('RecordSale')}
      />
    )}
    <ScrollView contentContainerStyle={s.body} keyboardShouldPersistTaps="handled">
      {inventory ? <>
        {!!low && <View style={[s.summary, { backgroundColor: c.tertiaryContainer }]}>
          <MaterialIcons name="warning" size={24} color={c.onTertiaryContainer} />
          <View style={s.flex}><Text style={[typography.titleMd, { color: c.onTertiaryContainer }]}>{low} SKUs below threshold</Text>
            <Text style={[typography.bodySm, { color: c.onTertiaryContainer }]}>{rows?.length ?? 0} total SKUs · review stock levels</Text></View>
        </View>}
        <TouchableOpacity disabled={shareBusy} onPress={shareStockCsv} accessibilityRole="button"
          style={[s.adjust, { borderColor: c.divider, backgroundColor: c.surface, alignSelf: 'flex-start' }]}>
          <Text style={[typography.labelMd, { color: c.primary }]}>{shareBusy ? 'Preparing…' : 'Share stock CSV'}</Text>
        </TouchableOpacity>
        {!!shareError && <Text style={{ color: c.error }}>{shareError}</Text>}
        <View style={[s.search, { backgroundColor: c.field, borderColor: c.divider }]}>
          <MaterialIcons name="search" size={21} color={c.onSurfaceVariant} />
          <TextInput value={query} onChangeText={setQuery} placeholder="Search inventory" placeholderTextColor={c.outline} style={[s.flex, { color: c.onSurface, fontSize: 15 }]} accessibilityLabel="Search inventory" />
        </View>
        <View style={s.wrap}>{filterOptions.map(opt => <TouchableOpacity key={opt.key} onPress={() => setFilter(opt.key)} accessibilityRole="button" accessibilityState={{ selected: filter === opt.key }}
          style={[s.chip, { borderColor: filter === opt.key ? c.primary : c.divider, backgroundColor: filter === opt.key ? c.primaryContainer : c.surface }]}>
          <Text style={[typography.labelMd, { color: filter === opt.key ? c.onPrimaryContainer : c.onSurface }]}>{opt.label}</Text>
        </TouchableOpacity>)}</View>
      </> : <>
        <View style={s.wrap}>{([['receivables', 'Owed to me'], ['suppliers', 'Suppliers'], ['expenses', 'Expenses & bills']] as const).map(([key, label]) => <TouchableOpacity key={key} onPress={() => setSegment(key)} accessibilityRole="button" accessibilityState={{ selected: segment === key }}
          style={[s.chip, { borderColor: segment === key ? c.primary : c.divider, backgroundColor: segment === key ? c.primaryContainer : c.surface }]}>
          <Text style={[typography.labelMd, { color: segment === key ? c.onPrimaryContainer : c.onSurface }]}>{label}</Text>
        </TouchableOpacity>)}</View>
        {segment === 'receivables' && <>
        <View style={[s.summary, { backgroundColor: c.primaryContainer }]}>
          <View style={s.flex}><Text style={[typography.labelMd, { color: c.onPrimaryContainer }]}>Total Debts Due</Text>
            <Text style={[typography.headlineMd, s.money, { color: c.onPrimaryContainer }]}>{total === null ? '—' : formatNaira(total)}</Text>
            <Text style={[typography.bodySm, { color: c.onPrimaryContainer }]}>{rows?.length ?? '—'} buyers{overdue !== null ? ` · ${formatNaira(overdue)} overdue (31+ days)` : ''}</Text></View>
          <MaterialIcons name="account-balance-wallet" size={30} color={c.onPrimaryContainer} />
        </View>
        <View style={[s.search, { backgroundColor: c.field, borderColor: c.divider }]}>
          <MaterialIcons name="search" size={21} color={c.onSurfaceVariant} />
          <TextInput value={query} onChangeText={setQuery} placeholder="Search customers" placeholderTextColor={c.outline} style={[s.flex, { color: c.onSurface, fontSize: 15 }]} accessibilityLabel="Search customers" />
        </View>
        </>}
      </>}
      {(inventory || segment === 'receivables') ? (error ? <View style={s.center}><Text style={{ color: c.error }}>{error}</Text>
        <TouchableOpacity onPress={load} accessibilityRole="button"><Text style={{ color: c.primary }}>Try again</Text></TouchableOpacity></View>
        : rows === null ? <ActivityIndicator color={c.primary} />
        : visible.length === 0 ? <Text style={[typography.bodyMd, s.empty, { color: c.onSurfaceVariant }]}>{inventory ? 'No matching products yet.' : 'No outstanding customer balances.'}</Text>
        : visible.map(r => <View key={r.id} style={[s.row, { backgroundColor: c.subtle, borderColor: c.divider }]}>
          <View style={[s.rowIcon, { backgroundColor: c.surfaceContainer }]}><MaterialIcons name={inventory ? 'inventory-2' : 'person'} size={22} color={c.primary} /></View>
          <View style={s.flex}>
            {!!r.sku && <Text style={[typography.monoSm, { color: c.onSurfaceVariant }]}>{r.sku}</Text>}
            <Text style={[typography.titleMd, { color: c.onSurface }]}>{r.title}</Text>
            <Text style={[typography.bodySm, { color: r.warn ? c.error : c.onSurfaceVariant }]}>
              {inventory && r.product?.track_stock ? `${r.product.on_hand ?? 0} left · ${r.detail}` : r.detail}
            </Text>
            {inventory && r.product ? (
              <View style={s.actionRow}>
                {r.product.track_stock ? <>
                  <TouchableOpacity onPress={() => { setAdjusting(r.product!); setAdjustError(''); }} accessibilityRole="button"
                    style={[s.adjust, { borderColor: c.divider, backgroundColor: c.surface }]}>
                    <Text style={[typography.labelMd, { color: c.primary }]}>Adjust</Text>
                  </TouchableOpacity>
                  <TouchableOpacity onPress={() => openReceive(r.product!)} accessibilityRole="button"
                    style={[s.adjust, { borderColor: c.divider, backgroundColor: c.surface }]}>
                    <Text style={[typography.labelMd, { color: c.primary }]}>Receive</Text>
                  </TouchableOpacity>
                  <TouchableOpacity onPress={() => openHistory(r.product!)} accessibilityRole="button"
                    style={[s.adjust, { borderColor: c.divider, backgroundColor: c.surface }]}>
                    <Text style={[typography.labelMd, { color: c.primary }]}>History</Text>
                  </TouchableOpacity>
                </> : null}
                <TouchableOpacity onPress={() => openEdit(r.product!)} accessibilityRole="button"
                  style={[s.adjust, { borderColor: c.divider, backgroundColor: c.surface }]}>
                  <Text style={[typography.labelMd, { color: c.primary }]}>Edit</Text>
                </TouchableOpacity>
              </View>
            ) : null}
          </View>
          {!!r.amount && <Text style={[typography.labelLg, s.money, { color: c.onSurface }]}>{r.amount}</Text>}
        </View>)) : null}
      {!inventory && segment === 'receivables' && <View style={{ marginTop: 12 }}><CustomersPanel businessId={businessId} /></View>}
      {!inventory && segment === 'suppliers' && <SuppliersPanel businessId={businessId} />}
      {!inventory && segment === 'expenses' && <ExpensesPanel businessId={businessId} />}
    </ScrollView>

    {/* Add SKU (Stitch #24 entry point kept from the original screen) */}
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
              <TextInput value={value} onChangeText={(v) => setter(label.includes('price') ? sanitizeDecimalText(v) : v)} keyboardType={label.includes('price') ? 'decimal-pad' : 'default'}
                placeholder={label} placeholderTextColor={c.outline} style={[s.input, { color: c.onSurface, backgroundColor: c.field, borderColor: c.divider }]} /></View>)}
          <BusinessCalculator onApply={value => setPrice(String(Math.round(value * 100) / 100))} applyLabel="Use as sale price" />
          {!!formError && <Text style={{ color: c.error }}>{formError}</Text>}
          <TouchableOpacity disabled={busy} onPress={add} style={[s.save, { backgroundColor: c.primaryContainer }]}>
            <Text style={[typography.labelLg, { color: c.onPrimaryContainer }]}>{busy ? 'Saving…' : 'Add product'}</Text>
          </TouchableOpacity>
        </ScrollView>
      </SafeAreaView>
    </Modal>

    {/* Counted-stock adjustment: the Stitch "Adjust" action, backed by POST /stock/adjust */}
    <Modal visible={adjusting !== null} animationType="slide" onRequestClose={() => { if (!busy) setAdjusting(null); }}>
      <SafeAreaView style={[s.safe, { backgroundColor: c.background }]}>
        <View style={[s.header, { borderColor: c.divider }]}>
          <TouchableOpacity onPress={() => !busy && setAdjusting(null)}><MaterialIcons name="close" size={24} color={c.onSurface} /></TouchableOpacity>
          <Text style={[typography.titleLg, { color: c.onSurface }]}>Adjust stock</Text><View style={{ width: 24 }} />
        </View>
        <ScrollView contentContainerStyle={s.body} keyboardShouldPersistTaps="handled">
          {!!adjusting && <>
            <Text style={[typography.titleMd, { color: c.onSurface }]}>{adjusting.name}</Text>
            <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>
              System shows {adjusting.on_hand ?? 0} {adjusting.unit}. Enter what you counted on the shelf — the difference is recorded as a stock adjustment with your reason.
            </Text>
            <View style={{ gap: 5 }}><Text style={[typography.labelMd, { color: c.onSurface }]}>Counted quantity</Text>
              <TextInput value={counted} onChangeText={(v) => setCounted(sanitizeDecimalText(v))} keyboardType="decimal-pad" placeholder={String(adjusting.on_hand ?? 0)}
                placeholderTextColor={c.outline} style={[s.input, s.money, { color: c.onSurface, backgroundColor: c.field, borderColor: c.divider }]} accessibilityLabel="Counted quantity" /></View>
            <View style={{ gap: 5 }}><Text style={[typography.labelMd, { color: c.onSurface }]}>Reason</Text>
              <TextInput value={reason} onChangeText={setReason} placeholder="e.g. Damaged units removed"
                placeholderTextColor={c.outline} style={[s.input, { color: c.onSurface, backgroundColor: c.field, borderColor: c.divider }]} accessibilityLabel="Reason for adjustment" /></View>
            {!!adjustError && <Text style={{ color: c.error }}>{adjustError}</Text>}
            <TouchableOpacity disabled={busy} onPress={submitAdjust} style={[s.save, { backgroundColor: c.primaryContainer }]}>
              <Text style={[typography.labelLg, { color: c.onPrimaryContainer }]}>{busy ? 'Saving…' : 'Save count'}</Text>
            </TouchableOpacity>
          </>}
        </ScrollView>
      </SafeAreaView>
    </Modal>

    {/* Receive stock: POST /stock/receive with one line for this product */}
    <Modal visible={receiving !== null} animationType="slide" onRequestClose={() => { if (!busy) setReceiving(null); }}>
      <SafeAreaView style={[s.safe, { backgroundColor: c.background }]}>
        <View style={[s.header, { borderColor: c.divider }]}>
          <TouchableOpacity onPress={() => !busy && setReceiving(null)}><MaterialIcons name="close" size={24} color={c.onSurface} /></TouchableOpacity>
          <Text style={[typography.titleLg, { color: c.onSurface }]}>Receive stock</Text><View style={{ width: 24 }} />
        </View>
        <ScrollView contentContainerStyle={s.body} keyboardShouldPersistTaps="handled">
          {!!receiving && <>
            <Text style={[typography.titleMd, { color: c.onSurface }]}>{receiving.name}</Text>
            <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>
              On hand now: {receiving.on_hand ?? 0} {receiving.unit}. Enter what arrived — stock goes up by that quantity.
            </Text>
            <View style={{ gap: 5 }}><Text style={[typography.labelMd, { color: c.onSurface }]}>Quantity received</Text>
              <TextInput value={receiveQty} onChangeText={(v) => setReceiveQty(sanitizeDecimalText(v))} keyboardType="decimal-pad" placeholder="e.g. 10"
                placeholderTextColor={c.outline} style={[s.input, { color: c.onSurface, backgroundColor: c.field, borderColor: c.divider }]} accessibilityLabel="Quantity received" /></View>
            <View style={{ gap: 5 }}><Text style={[typography.labelMd, { color: c.onSurface }]}>Unit cost (NGN, optional)</Text>
              <TextInput value={receiveCost} onChangeText={(v) => setReceiveCost(sanitizeDecimalText(v))} keyboardType="decimal-pad" placeholder="What you paid per unit"
                placeholderTextColor={c.outline} style={[s.input, { color: c.onSurface, backgroundColor: c.field, borderColor: c.divider }]} accessibilityLabel="Unit cost" /></View>
            <View style={{ gap: 5 }}><Text style={[typography.labelMd, { color: c.onSurface }]}>Note (optional)</Text>
              <TextInput value={receiveNote} onChangeText={setReceiveNote} placeholder="e.g. Delivery from Kano Roast"
                placeholderTextColor={c.outline} style={[s.input, { color: c.onSurface, backgroundColor: c.field, borderColor: c.divider }]} accessibilityLabel="Receive note" /></View>
            {!!receiveError && <Text style={{ color: c.error }}>{receiveError}</Text>}
            <TouchableOpacity disabled={busy} onPress={submitReceive} style={[s.save, { backgroundColor: c.primaryContainer }]}>
              <Text style={[typography.labelLg, { color: c.onPrimaryContainer }]}>{busy ? 'Saving…' : 'Receive stock'}</Text>
            </TouchableOpacity>
          </>}
        </ScrollView>
      </SafeAreaView>
    </Modal>

    {/* Edit product: PATCH /products/{id} */}
    <Modal visible={editing !== null} animationType="slide" onRequestClose={() => { if (!busy) setEditing(null); }}>
      <SafeAreaView style={[s.safe, { backgroundColor: c.background }]}>
        <View style={[s.header, { borderColor: c.divider }]}>
          <TouchableOpacity onPress={() => !busy && setEditing(null)}><MaterialIcons name="close" size={24} color={c.onSurface} /></TouchableOpacity>
          <Text style={[typography.titleLg, { color: c.onSurface }]}>Edit product</Text><View style={{ width: 24 }} />
        </View>
        <ScrollView contentContainerStyle={s.body} keyboardShouldPersistTaps="handled">
          {!!editing && <>
            {([['Product name', editName, setEditName, 'default'], ['Sale price (NGN)', editPrice, setEditPrice, 'decimal-pad'], ['Cost price (NGN)', editCost, setEditCost, 'decimal-pad'], ['SKU (optional)', editSku, setEditSku, 'default'], ['Reorder level (optional)', editReorder, setEditReorder, 'decimal-pad'], ['Category (optional)', editCategory, setEditCategory, 'default'], ['Barcode (optional)', editBarcode, setEditBarcode, 'default']] as const).map(([label, value, setter, kb]) =>
              <View key={label} style={{ gap: 5 }}><Text style={[typography.labelMd, { color: c.onSurface }]}>{label}</Text>
                <TextInput value={value} onChangeText={(v) => setter(kb === 'decimal-pad' ? sanitizeDecimalText(v) : v)} keyboardType={kb}
                  placeholder={label} placeholderTextColor={c.outline} style={[s.input, { color: c.onSurface, backgroundColor: c.field, borderColor: c.divider }]} accessibilityLabel={label} /></View>)}
            <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>
              Leave a price blank to keep the current one. Stock on hand is changed with Adjust/Receive, not here.
            </Text>
            {!!editError && <Text style={{ color: c.error }}>{editError}</Text>}
            <TouchableOpacity disabled={busy} onPress={submitEdit} style={[s.save, { backgroundColor: c.primaryContainer }]}>
              <Text style={[typography.labelLg, { color: c.onPrimaryContainer }]}>{busy ? 'Saving…' : 'Save changes'}</Text>
            </TouchableOpacity>
          </>}
        </ScrollView>
      </SafeAreaView>
    </Modal>

    {/* Stock history: GET /stock/movements for this product, newest first */}
    <Modal visible={historyProduct !== null} animationType="slide" onRequestClose={() => setHistoryProduct(null)}>
      <SafeAreaView style={[s.safe, { backgroundColor: c.background }]}>
        <View style={[s.header, { borderColor: c.divider }]}>
          <TouchableOpacity onPress={() => setHistoryProduct(null)}><MaterialIcons name="close" size={24} color={c.onSurface} /></TouchableOpacity>
          <Text style={[typography.titleLg, { color: c.onSurface }]}>Stock history</Text><View style={{ width: 24 }} />
        </View>
        <ScrollView contentContainerStyle={s.body} keyboardShouldPersistTaps="handled">
          {!!historyProduct && <>
            <Text style={[typography.titleMd, { color: c.onSurface }]}>{historyProduct.name}</Text>
            <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>
              Every received, sold, returned or adjusted movement, newest first.
            </Text>
            {!!historyError && <Text style={{ color: c.error }}>{historyError}</Text>}
            {historyMovements === null && !historyError ? (
              <ActivityIndicator color={c.primary} />
            ) : historyMovements && historyMovements.length === 0 ? (
              <Text style={[typography.bodyMd, { color: c.onSurfaceVariant }]}>No stock movements recorded yet.</Text>
            ) : (historyMovements ?? []).map((m) => {
              const signed = signedMovementQuantity(m);
              return (
                <View key={m.id} style={[s.row, { backgroundColor: c.subtle, borderColor: c.divider }]}>
                  <View style={s.flex}>
                    <Text style={[typography.titleMd, { color: c.onSurface }]}>
                      {MOVEMENT_LABELS[m.kind] ?? m.kind}
                      {m.note ? ` · ${m.note}` : ''}
                    </Text>
                    <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>
                      {new Date(m.occurred_at).toLocaleString()}
                      {m.unit_cost_minor != null ? ` · cost ${formatNaira(m.unit_cost_minor / 100)}` : ''}
                    </Text>
                  </View>
                  <Text style={[typography.labelLg, s.money, { color: signed < 0 ? c.error : c.primary }]}>
                    {signed > 0 ? '+' : ''}{signed} {historyProduct.unit}
                  </Text>
                </View>
              );
            })}
          </>}
        </ScrollView>
      </SafeAreaView>
    </Modal>
  </SafeAreaView>;
}
const s = StyleSheet.create({
  safe: { flex: 1 }, flex: { flex: 1, minWidth: 0 }, money: { fontVariant: ['tabular-nums'] },
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 10, padding: 16, minHeight: 58, borderBottomWidth: StyleSheet.hairlineWidth },
  add: { flexDirection: 'row', alignItems: 'center', gap: 3, borderRadius: 8, padding: 9 },
  body: { padding: 16, gap: 12, width: '100%', maxWidth: 680, alignSelf: 'center' },
  summary: { borderRadius: 12, padding: 16, flexDirection: 'row', alignItems: 'center', gap: 10 },
  search: { flexDirection: 'row', alignItems: 'center', gap: 8, borderRadius: 22, borderWidth: 1, paddingHorizontal: 12, minHeight: 44 },
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: 7 }, chip: { borderWidth: 1, borderRadius: 18, paddingHorizontal: 12, paddingVertical: 7 },
  row: { flexDirection: 'row', alignItems: 'flex-start', gap: 10, borderWidth: 1, borderRadius: 12, padding: 12 },
  actionRow: { flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginTop: 8 },
  rowIcon: { width: 40, height: 40, borderRadius: 8, alignItems: 'center', justifyContent: 'center' },
  adjust: { borderWidth: 1, borderRadius: 8, paddingHorizontal: 10, paddingVertical: 7 },
  empty: { textAlign: 'center', marginTop: 24 }, center: { alignItems: 'center', gap: 8, padding: 16 },
  input: { borderWidth: 1, borderRadius: 10, padding: 12, fontSize: 15 }, save: { borderRadius: 9, padding: 14, alignItems: 'center' },
});
export default BusinessListScreen;

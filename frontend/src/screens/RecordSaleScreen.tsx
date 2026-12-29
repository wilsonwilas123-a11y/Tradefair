/**
 * Record a sale against the real catalogue. Products that do not exist yet are created
 * (untracked, so selling them does not need stock) so a trader can start selling at once.
 */
import React, { useEffect, useRef, useState } from 'react';
import {
  Alert,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { MaterialIcons } from '@expo/vector-icons';
import type { NavigationProp, RouteProp } from '@react-navigation/native';
import { typography, useTradeFairColors } from '@theme';
import { formatNaira } from '@utils/format';
import { parseDecimalText, sanitizeDecimalText } from '@utils/input';
import { newReference as makeReference } from '../utils/reference';
import { countUnsynced } from '../utils/outbox';
import { listOps } from '../services/outbox';
import { put as putCache } from '../services/cache';
import { apiService } from '../services/api';
import type { Product } from '../services/api';
import { BusinessCalculator } from '../components/common/BusinessCalculator';
import { RecentSalesPanel } from './market/RecentSalesPanel';

interface Props {
  navigation: NavigationProp<any>;
  route?: RouteProp<any>;
  businessId: string;
}

interface Line {
  productId: string;
  name: string;
  quantity: number;
  unitPriceMinor: number;
}

const METHODS: { label: string; method: 'cash' | 'transfer' | 'card' | null }[] = [
  { label: 'Cash', method: 'cash' },
  { label: 'Bank Transfer', method: 'transfer' },
  { label: 'POS', method: 'card' },
  { label: 'Credit', method: null }, // sold now, paid later: no payment row
];

// The reference must survive retries of the same basket, so it lives in a ref, not a local.
const newReference = () => makeReference('sale');

export const RecordSaleScreen: React.FC<Props> = ({ navigation, route, businessId }) => {
  const colors = useTradeFairColors();
  const styles = makeStyles(colors);
  const [products, setProducts] = useState<Product[]>([]);
  const [name, setName] = useState('');
  const [quantity, setQuantity] = useState('1');
  const [price, setPrice] = useState(() => {
    const value = route?.params?.calculatorPrice;
    return typeof value === 'number' && Number.isFinite(value) && value >= 0 ? String(value) : '';
  });
  const [cashReceived, setCashReceived] = useState('');
  const [lines, setLines] = useState<Line[]>([]);
  const [method, setMethod] = useState(METHODS[0]);
  const [busy, setBusy] = useState(false);
  const [cacheNote, setCacheNote] = useState<string | null>(null);
  const reference = useRef(newReference());

  useEffect(() => {
    apiService.cachedProducts(businessId).then((res) => {
      // Offline this is the only way a trader can pick items at all, so it is used - but the screen
      // says where the numbers came from rather than pretending they are live.
      if (res.value) setProducts(res.value);
      if (res.fromCache) setCacheNote(`Product list from ${res.staleness ?? 'earlier'} on this device.`);
    });
  }, [businessId]);

  const typed = name.trim().toLowerCase();
  const match = products.find((p) => p.name.toLowerCase() === typed);
  const suggestions = typed
    ? products.filter((p) => p.name.toLowerCase().includes(typed) && p !== match).slice(0, 4)
    : [];
  const total = lines.reduce((sum, l) => sum + l.quantity * l.unitPriceMinor, 0);
  const draftQuantity = parseDecimalText(quantity) ?? NaN;
  const draftPrice = parseDecimalText(price) ?? 0;
  const draftTotal = Number.isFinite(draftQuantity * draftPrice) && draftQuantity > 0 && draftPrice > 0
    ? Math.round(draftQuantity * Math.round(draftPrice * 100)) / 100 : null;
  const receivedMinor = cashReceived.trim() ? Math.round((parseDecimalText(cashReceived) ?? 0) * 100) : null;
  const changeMinor = receivedMinor === null ? null : receivedMinor - total;

  const pick = (p: Product) => {
    setName(p.name);
    if (p.sale_price_minor != null) setPrice(String(p.sale_price_minor / 100));
  };

  const addLine = async () => {
    const qty = parseDecimalText(quantity) ?? NaN;
    const minor = Math.round((parseDecimalText(price) ?? 0) * 100);
    if (!name.trim() || !(qty > 0) || !(minor > 0)) {
      Alert.alert('Check the item', 'Enter a product, a quantity and a price above zero.');
      return;
    }
    setBusy(true);
    let product = match;
    if (!product) {
      const outcome = await apiService.recordProduct(businessId, {
        name: name.trim(),
        sale_price_minor: minor,
        track_stock: false,
        client_reference: makeReference('product'),
      }, name.trim());
      if (outcome.state === 'rejected') {
        setBusy(false);
        Alert.alert('Could not add product', outcome.error);
        return;
      }
      if (outcome.state === 'queued') {
        // Held on the device, so there is no product id to attach this line to yet;
        // it joins the picker automatically once synced.
        setBusy(false);
        Alert.alert('Saved on this device', `${name.trim()} will be added to your products when you are back online. You can add it to a sale once it has synced.`);
        setName('');
        setQuantity('1');
        setPrice('');
        return;
      }
      if (outcome.state === 'already') {
        // An earlier attempt landed but its answer was lost: fetch the row by the id the server named.
        const list = outcome.id ? await apiService.listProducts(businessId) : null;
        const found = list && list.data ? list.data.find((p) => p.id === outcome.id) : undefined;
        if (!found) {
          setBusy(false);
          Alert.alert('Product already saved', `${name.trim()} is already in your products. Reopen the picker to add it to this sale.`);
          return;
        }
        product = found;
        setProducts((prev) => [...prev, found]);
        putCache('products', businessId, [...products, found]);
      } else {
        product = outcome.data as Product;
        setProducts((prev) => [...prev, outcome.data as Product]);
        putCache('products', businessId, [...products, outcome.data as Product]);
      }
    }
    setLines((prev) => [
      ...prev,
      { productId: product.id, name: product.name, quantity: qty, unitPriceMinor: minor },
    ]);
    setName('');
    setQuantity('1');
    setPrice('');
    setBusy(false);
  };

  const complete = async () => {
    if (lines.length === 0) {
      Alert.alert('Nothing to record', 'Add at least one item.');
      return;
    }
    if (method.method === 'cash' && changeMinor !== null && changeMinor < 0) {
      Alert.alert('Cash is short', 'Check the amount received or choose another payment method.');
      return;
    }
    setBusy(true);
    const body = {
      lines: lines.map((l) => ({
        product_id: l.productId,
        quantity: l.quantity,
        unit_price_minor: l.unitPriceMinor,
      })),
      payments: method.method ? [{ amount_minor: total, method: method.method }] : [],
      client_reference: reference.current,
    };
    const outcome = await apiService.recordSale(businessId, body, `${lines[0].name}${lines.length > 1 ? ` +${lines.length - 1} more` : ''} · ${formatNaira(total / 100)}`);
    setBusy(false);

    if (outcome.state === 'synced' || outcome.state === 'already') {
      // A live 409 whose detail names an existing row is the same outcome as a success: the ledger
      // has this sale once, which is the only thing the trader cares about.
      reference.current = newReference();
      Alert.alert('Sale recorded', formatNaira(total / 100), [{ text: 'OK', onPress: () => navigation.goBack() }]);
      return;
    }
    if (outcome.state === 'queued') {
      // Kept on the device. The reference travels with it, so the replay cannot create a second copy.
      const counts = countUnsynced(await listOps(businessId));
      reference.current = newReference();
      Alert.alert(
        'Saved on this device',
        `${formatNaira(total / 100)} will be added to your books automatically when you are back online.` +
          (counts.pending > 1 ? ` (${counts.pending} unsynced.)` : ''),
        [{ text: 'OK', onPress: () => navigation.goBack() }],
      );
      return;
    }
    // Rejected means the server answered and refused. Retrying would produce the same answer, so the
    // trader sees the reason now: not enough stock, wrong product, a limit. Fixable at the counter.
    Alert.alert('Sale not saved', outcome.error);
  };

  return (
    <SafeAreaView style={styles.safe}>
      <View style={[styles.header, { borderColor: colors.outlineVariant }]}>
        <TouchableOpacity onPress={() => navigation.goBack()} accessibilityLabel="Go back" style={[styles.roundBtn, { borderColor: colors.outlineVariant, backgroundColor: colors.surface }]}>
          <MaterialIcons name="arrow-back" size={22} color={colors.onSurface} />
        </TouchableOpacity>
        <Text style={[styles.title, styles.flex]}>Sales & Invoices</Text>
        <View style={{ width: 36 }} />
      </View>
      <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
        <View style={[styles.hero, { backgroundColor: colors.primaryContainer }]}>
          <Text style={[typography.labelMd, { color: colors.onPrimaryContainer }]}>Current POS sale</Text>
          <Text style={[typography.headlineMd, { color: colors.onPrimaryContainer }]}>{formatNaira(total / 100)}</Text>
          <Text style={[typography.bodySm, { color: colors.onPrimaryContainer }]}>{lines.length} line items · NGN</Text>
        </View>
        <Text style={[typography.titleLg, { color: colors.onSurface }]}>Quick checkout method</Text>
        <View style={styles.row}>
          {METHODS.map((m, i) => <TouchableOpacity key={m.label}
            accessibilityRole="radio" accessibilityState={{ checked: m === method }}
            style={[styles.method, { borderColor: m === method ? colors.primary : colors.divider,
              backgroundColor: m === method ? colors.primaryContainer : colors.subtle }]} onPress={() => setMethod(m)}>
            <MaterialIcons name={(['payments', 'account-balance', 'credit-card', 'schedule'] as const)[i]} size={22}
              color={m === method ? colors.onPrimaryContainer : colors.primary} />
            <Text style={[typography.labelMd, { color: m === method ? colors.onPrimaryContainer : colors.onSurface }]}>{m.label}</Text>
          </TouchableOpacity>)}
        </View>
        <Text style={[typography.titleLg, { color: colors.onSurface }]}>Add sale items</Text>
        {cacheNote ? (
          <Text accessibilityLiveRegion="polite" style={[typography.bodySm, { color: colors.onSurfaceVariant }]}>
            {cacheNote}
          </Text>
        ) : null}
        <TextInput style={[styles.input, { backgroundColor: colors.field, borderColor: colors.divider, color: colors.onSurface }]}
          value={name} onChangeText={setName} placeholder="Search or enter product" placeholderTextColor={colors.outline} />
        {suggestions.map(p => <TouchableOpacity key={p.id} onPress={() => pick(p)}>
          <Text style={styles.suggestion}>{p.name}</Text>
        </TouchableOpacity>)}
        <View style={styles.row}>
          <TextInput style={[styles.input, styles.flex, { backgroundColor: colors.field, borderColor: colors.divider, color: colors.onSurface }]}
            value={quantity} onChangeText={(v) => setQuantity(sanitizeDecimalText(v))} keyboardType="decimal-pad" placeholder="Quantity" placeholderTextColor={colors.outline} />
          <TextInput style={[styles.input, styles.flex, { backgroundColor: colors.field, borderColor: colors.divider, color: colors.onSurface }]}
            value={price} onChangeText={(v) => setPrice(sanitizeDecimalText(v))} keyboardType="decimal-pad" placeholder="Unit price (₦)" placeholderTextColor={colors.outline} />
        </View>
        {draftTotal !== null && <View style={[styles.calculation, { backgroundColor: colors.subtle, borderColor: colors.divider }]}>
          <Text style={[typography.bodyMd, { color: colors.onSurfaceVariant }]}>{draftQuantity} × {formatNaira(draftPrice, true)}</Text>
          <Text style={[typography.titleMd, { color: colors.primary }]}>Item total · {formatNaira(draftTotal, true)}</Text>
        </View>}
        <BusinessCalculator onApply={value => setPrice(String(Math.round(value * 100) / 100))} />
        <TouchableOpacity style={styles.secondary} onPress={addLine} disabled={busy}>
          <Text style={styles.secondaryText}>Add item</Text>
        </TouchableOpacity>
        <Text style={[typography.titleLg, { color: colors.onSurface }]}>Sale ledger</Text>
        {lines.length === 0 && <Text style={[typography.bodyMd, { color: colors.onSurfaceVariant }]}>Items added to this sale will appear here.</Text>}
        {lines.map((l, i) => <View key={`${l.productId}-${i}`} style={[styles.lineCard, { borderColor: colors.divider, backgroundColor: colors.subtle }]}>
          <View style={styles.flex}><Text style={[typography.titleMd, { color: colors.onSurface }]}>{l.name}</Text>
            <Text style={[typography.bodySm, { color: colors.onSurfaceVariant }]}>{l.quantity} × {formatNaira(l.unitPriceMinor / 100)}</Text></View>
          <Text style={[typography.labelLg, { color: colors.onSurface }]}>{formatNaira(l.quantity * l.unitPriceMinor / 100)}</Text>
          <TouchableOpacity onPress={() => setLines(lines.filter((_, j) => j !== i))} accessibilityLabel="Remove item">
            <MaterialIcons name="close" size={20} color={colors.error} /></TouchableOpacity>
        </View>)}
        <Text style={[typography.titleLg, { color: colors.onSurface }]}>Sale total · {formatNaira(total / 100, true)}</Text>
        {method.method === 'cash' && <View style={{ gap: 7 }}>
          <Text style={[typography.labelLg, { color: colors.onSurface }]}>Cash received (optional)</Text>
          <TextInput value={cashReceived} onChangeText={(v) => setCashReceived(sanitizeDecimalText(v))} keyboardType="decimal-pad" placeholder="Amount in ₦"
            placeholderTextColor={colors.outline} style={[styles.input, { backgroundColor: colors.field, borderColor: colors.divider, color: colors.onSurface }]} />
          {changeMinor !== null && <Text style={[typography.titleMd, { color: changeMinor < 0 ? colors.error : colors.primary }]}>
            {changeMinor < 0 ? 'Shortfall' : 'Change to return'} · {formatNaira(Math.abs(changeMinor) / 100, true)}
          </Text>}
        </View>}
        <TouchableOpacity style={[styles.primary, { backgroundColor: colors.primaryContainer }, busy && styles.dim]} onPress={complete} disabled={busy}>
          <Text style={[typography.labelLg, { color: colors.onPrimaryContainer }]}>{busy ? 'Saving…' : 'Complete sale'}</Text>
        </TouchableOpacity>
        <RecentSalesPanel businessId={businessId} navigation={navigation} />
      </ScrollView>
    </SafeAreaView>
  );
};

const makeStyles = (colors: ReturnType<typeof useTradeFairColors>) => StyleSheet.create({
  safe: { flex: 1, backgroundColor: colors.background },
  hero: { padding: 16, borderRadius: 10, gap: 4 },
  calculation: { padding: 12, borderWidth: 1, borderRadius: 10, gap: 3 },
  method: { flexGrow: 1, minWidth: '43%', padding: 12, borderWidth: 1, borderRadius: 10, flexDirection: 'row', alignItems: 'center', gap: 8 },
  lineCard: { flexDirection: 'row', alignItems: 'center', gap: 8, borderWidth: 1, borderRadius: 10, padding: 12 },
  header: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', paddingHorizontal: 16, paddingVertical: 10, backgroundColor: colors.surface, borderBottomWidth: StyleSheet.hairlineWidth },
  roundBtn: { width: 36, height: 36, borderRadius: 18, borderWidth: 1, alignItems: 'center', justifyContent: 'center' },
  title: { ...typography.titleLg, color: colors.onSurface },
  link: { color: colors.primary, fontWeight: '600' },
  body: { padding: 16, gap: 12 },
  input: {
    borderWidth: 1,
    borderColor: colors.outlineVariant,
    borderRadius: 12,
    padding: 12,
    fontSize: 16,
    color: colors.onSurface,
    backgroundColor: colors.surfaceContainerLow,
  },
  row: { flexDirection: 'row', gap: 8, flexWrap: 'wrap' },
  flex: { flex: 1 },
  suggestion: { color: colors.primary, paddingVertical: 4 },
  secondary: { borderWidth: 1, borderColor: colors.primary, borderRadius: 12, padding: 12, alignItems: 'center' },
  secondaryText: { color: colors.primary, fontWeight: '700' },
  line: { flexDirection: 'row', alignItems: 'center', gap: 8, paddingVertical: 6 },
  pill: { borderWidth: 1, borderColor: colors.outlineVariant, borderRadius: 20, paddingHorizontal: 14, paddingVertical: 8 },
  pillOn: { backgroundColor: colors.primary, borderColor: colors.primary },
  pillText: { color: colors.onSurface },
  pillOnText: { color: colors.onPrimary, fontWeight: '700' },
  total: { fontSize: 20, fontWeight: '700', color: colors.onSurface },
  primary: { backgroundColor: colors.primary, borderRadius: 12, padding: 14, alignItems: 'center' },
  primaryText: { color: colors.onPrimary, fontWeight: '700', fontSize: 15 },
  dim: { opacity: 0.6 },
});

export default RecordSaleScreen;

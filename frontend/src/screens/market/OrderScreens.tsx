/** Order lists and the order page, for the buyer and for the seller's desk. */
import React, { useCallback, useEffect, useState } from 'react';
import { Alert, FlatList, Linking, RefreshControl, ScrollView, StyleSheet, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import type { NavigationProp, RouteProp } from '@react-navigation/native';
import { useTradeFairColors } from '@theme';
import { formatNaira } from '@utils/format';
import { canBookDelivery } from '../../utils/delivery';
import { SyncStrip } from '../../components/SyncStrip';
import { apiService } from '../../services/api';
import { ATTESTATION_ACTIONS, attestForAction } from '../../utils/attestation';
import type { MarketOrder, OnlinePayment, PaymentChannel } from '../../services/api';
import { Button, Chip, Header, STATUS_LABEL, styles } from './common';
import { OrderTrackingPanel } from './OrderTrackingPanel';

const FILTERS = [undefined, 'requested', 'approved', 'shipped', 'completed', 'rejected', 'cancelled'] as const;

interface ListProps {
  navigation: NavigationProp<any>;
  /** Present for the seller's desk, absent for a buyer's own orders. */
  businessId?: string;
}

export const OrderListScreen: React.FC<ListProps> = ({ navigation, businessId }) => {
  const c = useTradeFairColors();
  const [status, setStatus] = useState<string | undefined>(businessId ? 'requested' : undefined);
  const [orders, setOrders] = useState<MarketOrder[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(async () => {
    const res = businessId ? await apiService.sellerOrders(businessId, status) : await apiService.myOrders(status);
    if (res.success && res.data) {
      setOrders(res.data.items);
      setError(null);
    } else setError(res.error ?? 'Could not load orders.');
  }, [businessId, status]);

  useEffect(() => {
    load();
    const unsubscribe = navigation.addListener('focus', load); // refresh after acting on an order
    return unsubscribe;
  }, [load, navigation]);

  return (
    <SafeAreaView style={styles.safe}>
      <Header title={businessId ? 'Order requests' : 'My orders'} onBack={() => navigation.goBack()} />
      {!businessId && <SyncStrip scope={apiService.buyerScope()} onSynced={load} />}
      <Text style={[styles.muted, { paddingHorizontal: 16, paddingTop: 12 }]}>
        {`${orders.length} ${businessId ? 'order requests' : 'total orders'}`}
      </Text>
      <View style={[styles.body, { paddingBottom: 0 }]}>
        <View style={styles.wrap}>
          {FILTERS.map((f) => (
            <Chip key={f ?? 'all'} label={f ? STATUS_LABEL[f] : 'All'} on={status === f} onPress={() => setStatus(f)} />
          ))}
        </View>
      </View>
      <FlatList
        data={orders}
        keyExtractor={(o) => o.id}
        contentContainerStyle={styles.body}
        refreshControl={
          <RefreshControl
            refreshing={refreshing}
            onRefresh={async () => {
              setRefreshing(true);
              await load();
              setRefreshing(false);
            }}
          />
        }
        ListEmptyComponent={<Text style={styles.empty}>{error ?? 'No orders here.'}</Text>}
        renderItem={({ item }) => (
          // Android order card: 16dp rounded surface with a status pill on the top row.
          <TouchableOpacity
            style={[ol.card, { backgroundColor: c.surface, borderColor: c.divider }]}
            onPress={() =>
              navigation.navigate('OrderDetail', { orderId: item.id, side: businessId ? 'seller' : 'buyer', businessId })
            }
          >
            <View style={ol.topRow}>
              <Text style={[styles.text, ol.flex]} numberOfLines={1}>
                {item.order_number} · {businessId ? item.buyer?.name : item.seller?.name}
              </Text>
              <View style={[ol.pill, { backgroundColor: c.primaryContainer }]}>
                <Text style={[ol.pillText, { color: c.onPrimaryContainer }]}>{STATUS_LABEL[item.status]}</Text>
              </View>
            </View>
            <Text style={styles.muted}>
              {item.items.length} item{item.items.length === 1 ? '' : 's'}
            </Text>
            <Text style={styles.price}>{formatNaira(item.total_minor / 100)}</Text>
          </TouchableOpacity>
        )}
      />
    </SafeAreaView>
  );
};

// Android orders screens: 16dp cards with 1dp divider outline and a status pill.
const ol = StyleSheet.create({
  card: { borderWidth: 1, borderRadius: 16, padding: 14, gap: 8, elevation: 2 },
  topRow: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  flex: { flex: 1 },
  pill: { borderRadius: 999, paddingHorizontal: 10, paddingVertical: 4 },
  pillText: { fontSize: 12, fontWeight: '700' },
  hero: { borderBottomLeftRadius: 28, borderBottomRightRadius: 28, padding: 18, paddingBottom: 24, gap: 6, marginHorizontal: -16, marginTop: -16 },
});

type DetailProps = {
  navigation: NavigationProp<any>;
  route: RouteProp<{ OrderDetail: { orderId: string; side: 'buyer' | 'seller'; businessId?: string } }, 'OrderDetail'>;
};

const PAID: { label: string; value?: string }[] = [
  { label: 'Not paid yet' },
  { label: 'Paid cash', value: 'cash' },
  { label: 'Paid by transfer', value: 'transfer' },
  { label: 'Paid by card', value: 'card' },
];

export const OrderDetailScreen: React.FC<DetailProps> = ({ navigation, route }) => {
  const c = useTradeFairColors();
  const { orderId, side, businessId } = route.params;
  const [order, setOrder] = useState<MarketOrder | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState('');
  const [paid, setPaid] = useState(PAID[0]);
  const [busy, setBusy] = useState(false);
  const [payments, setPayments] = useState<OnlinePayment[]>([]);
  const [channels, setChannels] = useState<PaymentChannel[] | null>(null);

  // Channels come from the server: an unconfigured rail is absent rather than a dead button.
  const loadChannels = useCallback(async () => {
    const res = await apiService.listPaymentChannels(orderId);
    if (res.success && res.data) setChannels(res.data.items);
  }, [orderId]);

  const loadPayments = useCallback(async () => {
    if (side !== 'buyer') return;
    const p = await apiService.orderPayments(orderId);
    if (p.success && p.data) setPayments(p.data);
    loadChannels();
  }, [side, orderId, loadChannels]);

  const load = useCallback(async () => {
    loadPayments();
    const res =
      side === 'seller' && businessId ? await apiService.sellerOrder(businessId, orderId) : await apiService.myOrder(orderId);
    if (res.success && res.data) setOrder(res.data);
    else setError(res.error ?? 'Could not load this order.');
  }, [side, businessId, orderId, loadPayments]);

  useEffect(() => {
    load();
  }, [load]);

  const act = async (action: 'approve' | 'reject' | 'ship' | 'complete' | 'cancel' | 'received') => {
    if ((action === 'reject' || (action === 'cancel' && side === 'seller')) && note.trim().length < 3) {
      Alert.alert('Add a reason', 'Tell the buyer why, in a few words.');
      return;
    }
    setBusy(true);
    const res =
      side === 'seller' && businessId
        ? await apiService.sellerOrderAction(businessId, orderId, action as never, {
            note: note.trim() || undefined,
            ...(action === 'complete' && paid.value ? { paid_method: paid.value } : {}),
          })
        : await apiService.buyerOrderAction(orderId, action === 'received' ? 'received' : 'cancel');
    setBusy(false);
    if (res.success && res.data) {
      setOrder(res.data);
      setNote('');
    } else Alert.alert('Could not update the order', res.error ?? 'Try again.');
  };

  const pay = async (channel = 'paystack') => {
    setBusy(true);
    // Payment initiation is attestation-gated server-side (same grant
    // scope as billing checkout); mint it best-effort first.
    await attestForAction(ATTESTATION_ACTIONS.paymentCheckout).catch(() => false);
    const res = await apiService.payOrder(orderId, channel);
    setBusy(false);
    if (res.success && res.data) {
      // The provider's own https link. On a phone with that wallet installed, the provider's
      // universal-link handling opens the app — TradeFair never invents a scheme URL.
      const url = res.data.checkout_url ?? res.data.authorization_url;
      Linking.openURL(url).catch(() => Alert.alert('Could not open the payment page'));
      loadPayments();
    } else Alert.alert('Cannot pay online', res.error ?? 'Try again.');
  };

  // Back from the payment page: ask the server (which asks Paystack) rather than trusting the browser.
  const checkPayment = async () => {
    const open = payments.find((p) => p.status === 'initialized');
    if (!open) return;
    setBusy(true);
    const res = await apiService.verifyPayment(open.reference);
    setBusy(false);
    await loadPayments();
    if (res.success && res.data?.status !== 'success') Alert.alert('Not paid yet', 'We have not received this payment.');
  };

  const chat = async () => {
    const code = order?.seller?.seller_code;
    if (side === 'buyer' && code) {
      const res = await apiService.startChat(code);
      if (res.success && res.data) navigation.navigate('ChatThread', { conversation: res.data });
    } else navigation.navigate('Messages');
  };

  if (!order) {
    return (
      <SafeAreaView style={styles.safe}>
        <Header title="Order" onBack={() => navigation.goBack()} />
        <Text style={styles.empty}>{error ?? 'Loading…'}</Text>
      </SafeAreaView>
    );
  }

  const s = order.status;
  return (
    <SafeAreaView style={styles.safe}>
      <Header title={order.order_number} onBack={() => navigation.goBack()} />
      <ScrollView contentContainerStyle={styles.body}>
        {/* Android order detail: status hero band with rounded bottom corners. */}
        <View style={[ol.hero, { backgroundColor: c.primary }]}>
          <Text style={[styles.h1, { color: '#FFFFFF' }]}>{STATUS_LABEL[s]}</Text>
          <Text style={{ color: 'rgba(255,255,255,0.86)' }}>{side === 'seller' ? `From ${order.buyer?.name}` : `To ${order.seller?.name}`}</Text>
        </View>
        <View style={[ol.card, { backgroundColor: c.surface, borderColor: c.divider }]}>
          {order.items.map((i, n) => (
            <View key={n} style={styles.row}>
              <Text style={[styles.text, styles.flex]}>
                {i.quantity} {i.unit} × {i.description}
              </Text>
              <Text style={styles.text}>{formatNaira(i.line_total_minor / 100)}</Text>
            </View>
          ))}
          <Text style={styles.price}>Total {formatNaira(order.total_minor / 100)}</Text>
        </View>
        {order.buyer_note ? <Text style={styles.text}>Buyer's note: {order.buyer_note}</Text> : null}
        {order.seller_note ? <Text style={styles.text}>Seller's note: {order.seller_note}</Text> : null}

        <Text style={styles.h2}>Progress</Text>
        {order.history.map((h, n) => (
          <Text key={n} style={styles.muted}>
            {new Date(h.at).toLocaleString()} · {STATUS_LABEL[h.status] ?? h.status}
            {h.note ? ` — ${h.note}` : ''}
          </Text>
        ))}
        <Text style={styles.h2}>Tracking</Text>
        <OrderTrackingPanel order={order} side={side} businessId={businessId} />

        {(side === 'seller' && ['requested', 'approved', 'shipped'].includes(s)) ||
        (side === 'buyer' && s === 'requested') ? (
          <TextInput
            style={styles.input}
            value={note}
            onChangeText={setNote}
            placeholder={side === 'seller' ? 'Note or reason' : 'Reason (optional)'}
            placeholderTextColor={c.outline}
            maxLength={500}
          />
        ) : null}

        {side === 'seller' && s === 'requested' ? (
          <>
            <Button label="Approve" onPress={() => act('approve')} disabled={busy} />
            <Button label="Decline" tone="danger" onPress={() => act('reject')} disabled={busy} />
          </>
        ) : null}
        {side === 'seller' && s === 'approved' ? <Button label="Mark as shipped" onPress={() => act('ship')} disabled={busy} /> : null}
        {/* The server books from approved or shipped and refuses the rest, so the button matches. */}
        {side === 'seller' && businessId && canBookDelivery(s) ? (
          <Button
            label="Arrange delivery"
            tone="plain"
            disabled={busy}
            onPress={() => navigation.navigate('Delivery', { orderId, orderTotalMinor: order.total_minor })}
          />
        ) : null}
        {side === 'seller' && (s === 'approved' || s === 'shipped') ? (
          <>
            <Text style={styles.h2}>Finish the order (records the sale)</Text>
            <View style={styles.wrap}>
              {PAID.map((p) => (
                <Chip key={p.label} label={p.label} on={paid.label === p.label} onPress={() => setPaid(p)} />
              ))}
            </View>
            <Button label="Complete and record sale" onPress={() => act('complete')} disabled={busy} />
            <Button label="Cancel order" tone="danger" onPress={() => act('cancel')} disabled={busy} />
          </>
        ) : null}
        {side === 'buyer' && s === 'requested' ? (
          <Button label="Cancel request" tone="danger" onPress={() => act('cancel')} disabled={busy} />
        ) : null}
        {side === 'buyer' && s === 'shipped' ? (
          <Button label="I received it" onPress={() => act('received')} disabled={busy} />
        ) : null}
        {side === 'buyer' && ['approved', 'shipped', 'completed'].includes(s) ? (
          payments.some((p) => p.status === 'success') ? (
            <>
              <Text style={styles.price}>Paid online · {formatNaira(payments.filter((p) => p.status === 'success').reduce((n, p) => n + p.amount_minor, 0) / 100)}</Text>
              {/* "Paid" is not the whole truth: on a wallet rail TradeFair still holds the money. */}
              {payments.some((p) => p.status === 'success' && p.settlement === 'remit_by_tradefair') ? (
                <Text style={styles.muted}>
                  TradeFair received this payment and will pay the seller out. Your order is confirmed either way.
                </Text>
              ) : null}
            </>
          ) : (
            <>
              <Text style={styles.h2}>Pay online</Text>
              {(channels ?? []).map((ch) => (
                <TouchableOpacity
                  key={ch.id}
                  style={styles.card}
                  onPress={() => pay(ch.id)}
                  disabled={busy}
                  accessibilityRole="button"
                  accessibilityLabel={`Pay with ${ch.label}`}
                >
                  <Text style={styles.text}>{ch.label}</Text>
                  <Text style={styles.muted}>{ch.blurb}</Text>
                </TouchableOpacity>
              ))}
              {channels && channels.length === 0 ? (
                <Text style={styles.muted}>Online payment is not set up yet. Arrange it with the seller directly.</Text>
              ) : null}
              {payments.some((p) => p.status === 'initialized') ? (
                <Button label="I've paid, check now" tone="plain" onPress={checkPayment} disabled={busy} />
              ) : null}
            </>
          )
        ) : null}
        <Button label={side === 'buyer' ? 'Message seller' : 'Open messages'} tone="plain" onPress={chat} />
      </ScrollView>
    </SafeAreaView>
  );
};

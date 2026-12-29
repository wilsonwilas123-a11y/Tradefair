/** Order lists and the order page, for the buyer and for the seller's desk. */
import React, { useCallback, useEffect, useState } from 'react';
import { Alert, FlatList, Linking, RefreshControl, ScrollView, StyleSheet, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { MaterialIcons } from '@expo/vector-icons';
import type { NavigationProp, RouteProp } from '@react-navigation/native';
import { typography, useTradeFairColors } from '@theme';
import { formatNaira } from '@utils/format';
import { canBookDelivery } from '../../utils/delivery';
import { SyncStrip } from '../../components/SyncStrip';
import { apiService } from '../../services/api';
import { ATTESTATION_ACTIONS, attestForAction } from '../../utils/attestation';
import type { MarketOrder, OnlinePayment, PaymentChannel } from '../../services/api';
import { Button, Chip, STATUS_LABEL, styles } from './common';
import { OrderTrackingPanel } from './OrderTrackingPanel';
import { BusinessHubHeader } from '../../components/BusinessHubHeader';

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
  const [businessName, setBusinessName] = useState('');

  useEffect(() => {
    if (!businessId) return;
    let cancelled = false;
    apiService.getBusinessProfile(businessId).then((res) => {
      if (!cancelled && res.success && res.data) setBusinessName(res.data.name);
    });
    return () => { cancelled = true; };
  }, [businessId]);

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

  const salesTotal = orders.reduce((sum, o) => sum + o.total_minor, 0);
  const requested = orders.filter((o) => o.status === 'requested').length;
  const completed = orders.filter((o) => o.status === 'completed').length;

  return (
    <SafeAreaView style={styles.safe}>
      {businessId ? (
        <BusinessHubHeader
          businessName={businessName || 'Orders'}
          branchLabel="All branches"
          heroLabel="Collected sales"
          heroValue={formatNaira(salesTotal / 100)}
          badge={`${orders.length} orders`}
          ledger={[
            { label: 'Requested', value: String(requested) },
            { label: 'Completed', value: String(completed) },
            { label: 'Total value', value: formatNaira(salesTotal / 100) },
          ]}
          onBack={() => navigation.goBack()}
          actionLabel="Record sale"
          onAction={() => navigation.navigate('RecordSale')}
        />
      ) : (
        <View style={[orderStyles.topBar, { borderColor: c.outlineVariant, backgroundColor: c.surface }]}>
          <TouchableOpacity onPress={() => navigation.goBack()} accessibilityLabel="Go back" style={[orderStyles.roundBtn, { borderColor: c.outlineVariant, backgroundColor: c.surface }]}>
            <MaterialIcons name="arrow-back" size={22} color={c.onSurface} />
          </TouchableOpacity>
          <Text style={[typography.titleLg, orderStyles.flex, { color: c.onSurface }]}>{businessId ? 'Order requests' : 'My orders'}</Text>
          <View style={{ width: 36 }} />
        </View>
      )}
      {!businessId && <SyncStrip scope={apiService.buyerScope()} onSynced={load} />}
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
          <TouchableOpacity
            style={styles.card}
            onPress={() =>
              navigation.navigate('OrderDetail', { orderId: item.id, side: businessId ? 'seller' : 'buyer', businessId })
            }
          >
            <Text style={styles.text}>
              {item.order_number} · {businessId ? item.buyer?.name : item.seller?.name}
            </Text>
            <Text style={styles.muted}>
              {item.items.length} item{item.items.length === 1 ? '' : 's'} · {STATUS_LABEL[item.status]}
            </Text>
            <Text style={styles.price}>{formatNaira(item.total_minor / 100)}</Text>
          </TouchableOpacity>
        )}
      />
    </SafeAreaView>
  );
};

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
        <View style={[orderStyles.topBar, { borderColor: c.outlineVariant, backgroundColor: c.surface }]}>
          <TouchableOpacity onPress={() => navigation.goBack()} accessibilityLabel="Go back" style={[orderStyles.roundBtn, { borderColor: c.outlineVariant, backgroundColor: c.surface }]}>
            <MaterialIcons name="arrow-back" size={22} color={c.onSurface} />
          </TouchableOpacity>
          <Text style={[typography.titleLg, orderStyles.flex, { color: c.onSurface }]}>Order</Text>
          <View style={{ width: 36 }} />
        </View>
        <Text style={styles.empty}>{error ?? 'Loading…'}</Text>
      </SafeAreaView>
    );
  }

  const s = order.status;
  return (
    <SafeAreaView style={styles.safe}>
      <View style={[orderStyles.topBar, { borderColor: c.outlineVariant, backgroundColor: c.surface }]}>
        <TouchableOpacity onPress={() => navigation.goBack()} accessibilityLabel="Go back" style={[orderStyles.roundBtn, { borderColor: c.outlineVariant, backgroundColor: c.surface }]}>
          <MaterialIcons name="arrow-back" size={22} color={c.onSurface} />
        </TouchableOpacity>
        <Text style={[typography.titleLg, orderStyles.flex, { color: c.onSurface }]} numberOfLines={1}>{order.order_number}</Text>
        <View style={{ width: 36 }} />
      </View>
      <ScrollView contentContainerStyle={styles.body}>
        <Text style={styles.h1}>{STATUS_LABEL[s]}</Text>
        <Text style={styles.muted}>{side === 'seller' ? `From ${order.buyer?.name}` : `To ${order.seller?.name}`}</Text>
        <View style={styles.card}>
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

const orderStyles = StyleSheet.create({
  topBar: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 8, paddingHorizontal: 16, paddingVertical: 10, borderBottomWidth: StyleSheet.hairlineWidth },
  roundBtn: { width: 36, height: 36, borderRadius: 18, borderWidth: 1, alignItems: 'center', justifyContent: 'center' },
  flex: { flex: 1, minWidth: 0 },
});

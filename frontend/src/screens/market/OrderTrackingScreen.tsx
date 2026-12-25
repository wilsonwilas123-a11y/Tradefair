/**
 * Order Tracking & Delivery (Stitch #21, white variant).
 *
 * The timeline is the order's own server history — real statuses with real
 * timestamps — plus, for the seller, the delivery job booked for the order
 * (partner, tracking code, its event history) when one exists. Stitch shows a
 * rider name, minutes-away ETA and a share PIN; the backend sends none of
 * those fields, so they are deliberately absent rather than invented.
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { ActivityIndicator, Alert, RefreshControl, ScrollView, StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { MaterialIcons } from '@expo/vector-icons';
import type { NavigationProp, RouteProp } from '@react-navigation/native';
import { typography, useTradeFairColors } from '@theme';
import { formatNaira } from '@utils/format';
import { canBookDelivery } from '../../utils/delivery';
import { apiService } from '../../services/api';
import type { DeliveryRequestOut, MarketOrder } from '../../services/api';
import { STATUS_LABEL } from './common';

type Props = {
  navigation: NavigationProp<any>;
  route: RouteProp<{ OrderTracking: { orderId: string; side: 'buyer' | 'seller'; businessId?: string } }, 'OrderTracking'>;
};

const STEPS = ['requested', 'approved', 'shipped', 'completed'] as const;
const STEP_COPY: Record<string, { buyer: string; seller: string }> = {
  requested: { buyer: 'Order sent to the seller', seller: 'Order request received' },
  approved: { buyer: 'Seller approved — preparing your order', seller: 'Approved — preparing the order' },
  shipped: { buyer: 'Seller marked it as shipped', seller: 'Marked as shipped' },
  completed: { buyer: 'Completed', seller: 'Completed and recorded' },
};

function makeStyles(c: ReturnType<typeof useTradeFairColors>) {
  return StyleSheet.create({
    safe: { flex: 1, backgroundColor: c.background },
    header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 10, padding: 16, minHeight: 58, borderBottomWidth: StyleSheet.hairlineWidth, borderColor: c.divider },
    body: { padding: 16, gap: 14, width: '100%', maxWidth: 680, alignSelf: 'center' },
    banner: { borderRadius: 12, padding: 16, backgroundColor: c.primaryContainer },
    card: { backgroundColor: c.subtle, borderWidth: 1, borderColor: c.divider, borderRadius: 14, padding: 14, gap: 6 },
    step: { flexDirection: 'row', gap: 12 },
    stepIcon: { width: 34, height: 34, borderRadius: 17, alignItems: 'center', justifyContent: 'center' },
    stepLine: { width: 2, flex: 1, marginLeft: 16 },
    muted: { color: c.onSurfaceVariant },
    plain: { borderWidth: 1, borderColor: c.primary, borderRadius: 10, padding: 14, alignItems: 'center' },
    primaryBtn: { backgroundColor: c.primaryContainer, borderRadius: 10, padding: 14, alignItems: 'center' },
    center: { alignItems: 'center', gap: 10, padding: 24 },
    error: { color: c.error },
  });
}

export const OrderTrackingScreen: React.FC<Props> = ({ navigation, route }) => {
  const c = useTradeFairColors();
  const s = useMemo(() => makeStyles(c), [c]);
  const { orderId, side, businessId } = route.params;
  const [order, setOrder] = useState<MarketOrder | null>(null);
  const [delivery, setDelivery] = useState<DeliveryRequestOut | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(async () => {
    setError('');
    const res = side === 'seller' && businessId
      ? await apiService.sellerOrder(businessId, orderId)
      : await apiService.myOrder(orderId);
    if (!res.success || !res.data) {
      setError(res.error ?? 'Could not load this order.');
      return;
    }
    setOrder(res.data);
    if (side === 'seller' && businessId) {
      const jobs = await apiService.listDeliveries(businessId);
      if (jobs.success && jobs.data) {
        setDelivery(jobs.data.find((j) => j.order_id === orderId) ?? null);
      }
    }
  }, [side, businessId, orderId]);

  useEffect(() => {
    load();
  }, [load]);

  const refresh = async () => {
    setRefreshing(true);
    await load();
    setRefreshing(false);
  };

  const received = async () => {
    setBusy(true);
    const res = await apiService.buyerOrderAction(orderId, 'received');
    setBusy(false);
    if (res.success && res.data) setOrder(res.data);
    else Alert.alert('Could not confirm receipt', res.error ?? 'Try again.');
  };

  const chat = async () => {
    const code = order?.seller?.seller_code;
    if (side === 'buyer' && code) {
      const res = await apiService.startChat(code);
      if (res.success && res.data) {
        navigation.navigate('ChatThread', { conversation: res.data });
        return;
      }
    }
    navigation.navigate('Messages');
  };

  if (!order) {
    return (
      <SafeAreaView style={s.safe}>
        <View style={s.header}>
          <TouchableOpacity onPress={() => navigation.goBack()} accessibilityLabel="Go back">
            <MaterialIcons name="arrow-back" size={24} color={c.onSurface} />
          </TouchableOpacity>
          <Text style={[typography.titleLg, { color: c.onSurface }]}>Order tracking</Text>
          <View style={{ width: 24 }} />
        </View>
        <View style={s.center}>
          {!!error ? <Text style={s.error}>{error}</Text> : <ActivityIndicator color={c.primary} />}
        </View>
      </SafeAreaView>
    );
  }

  const terminal = order.status === 'rejected' || order.status === 'cancelled';
  const currentIndex = STEPS.indexOf(order.status as (typeof STEPS)[number]);
  const atFor = (status: string) =>
    [...order.history].reverse().find((h) => h.status === status)?.at;
  const noteFor = (status: string) =>
    [...order.history].reverse().find((h) => h.status === status)?.note;

  return (
    <SafeAreaView style={s.safe}>
      <View style={s.header}>
        <TouchableOpacity onPress={() => navigation.goBack()} accessibilityLabel="Go back">
          <MaterialIcons name="arrow-back" size={24} color={c.onSurface} />
        </TouchableOpacity>
        <Text style={[typography.titleLg, { flex: 1, textAlign: 'center', color: c.onSurface }]}>{order.order_number}</Text>
        <View style={{ width: 24 }} />
      </View>
      <ScrollView
        contentContainerStyle={s.body}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={refresh} tintColor={c.primary} />}
      >
        <View style={s.banner}>
          <Text style={[typography.headlineMd, { color: c.onPrimaryContainer }]}>
            {STATUS_LABEL[order.status] ?? order.status}
          </Text>
          <Text style={[typography.bodySm, { color: c.onPrimaryContainer }]}>
            {side === 'buyer' ? `From ${order.seller?.name ?? 'the seller'}` : `For ${order.buyer?.name ?? 'the buyer'}`}
            {order.seller_note ? ` · ${order.seller_note}` : ''}
          </Text>
        </View>

        <Text style={[typography.titleMd, { color: c.onSurface }]}>Delivery progress</Text>
        {terminal ? (
          <View style={s.card}>
            <Text style={[typography.bodyMd, { color: c.onSurface }]}>
              This order ended as {STATUS_LABEL[order.status] ?? order.status}
              {order.history.length ? ` on ${new Date(order.history[order.history.length - 1].at).toLocaleString()}` : ''}.
            </Text>
            {order.seller_note ? <Text style={s.muted}>{order.seller_note}</Text> : null}
          </View>
        ) : (
          STEPS.map((step, i) => {
            const done = currentIndex >= i;
            const at = atFor(step);
            const note = noteFor(step);
            return (
              <View key={step} style={s.step}>
                <View style={{ alignItems: 'center' }}>
                  <View style={[s.stepIcon, { backgroundColor: done ? c.primaryContainer : c.surfaceContainer }]}>
                    <MaterialIcons
                      name={done ? 'check' : step === 'shipped' ? 'local-shipping' : 'schedule'}
                      size={18}
                      color={done ? c.onPrimaryContainer : c.onSurfaceVariant}
                    />
                  </View>
                  {i < STEPS.length - 1 ? <View style={[s.stepLine, { backgroundColor: currentIndex > i ? c.primary : c.divider }]} /> : null}
                </View>
                <View style={{ flex: 1, paddingBottom: 14, gap: 2 }}>
                  <Text style={[typography.titleMd, { color: done ? c.onSurface : c.onSurfaceVariant }]}>
                    {STEP_COPY[step][side]}
                  </Text>
                  {at ? (
                    <Text style={[typography.bodySm, s.muted]}>{new Date(at).toLocaleString()}</Text>
                  ) : (
                    <Text style={[typography.bodySm, s.muted]}>Not yet</Text>
                  )}
                  {!!note && <Text style={[typography.bodySm, s.muted]}>{note}</Text>}
                </View>
              </View>
            );
          })
        )}

        {delivery ? (
          <View style={s.card}>
            <Text style={[typography.titleMd, { color: c.onSurface }]}>Delivery job · {delivery.partner}</Text>
            <Text style={s.muted}>Tracking code {delivery.tracking_code} · {delivery.status}</Text>
            <Text style={s.muted}>Pickup: {delivery.pickup_address}</Text>
            <Text style={s.muted}>Dropoff: {delivery.dropoff_address}</Text>
            {delivery.history.map((h, i) => (
              <Text key={i} style={[typography.bodySm, s.muted]}>
                {new Date(h.at).toLocaleString()} · {h.status}{h.note ? ` — ${h.note}` : ''}
              </Text>
            ))}
          </View>
        ) : null}

        <View style={s.card}>
          <Text style={[typography.titleMd, { color: c.onSurface }]}>Items</Text>
          {order.items.map((item, i) => (
            <View key={i} style={{ flexDirection: 'row', justifyContent: 'space-between', gap: 8 }}>
              <Text style={{ flex: 1, color: c.onSurface }}>{item.quantity} {item.unit} × {item.description}</Text>
              <Text style={{ color: c.onSurface }}>{formatNaira(item.line_total_minor / 100)}</Text>
            </View>
          ))}
          <Text style={[typography.labelLg, { color: c.primary }]}>Total {formatNaira(order.total_minor / 100)}</Text>
        </View>

        {side === 'buyer' && order.status === 'shipped' ? (
          <TouchableOpacity disabled={busy} onPress={received} style={s.primaryBtn} accessibilityRole="button">
            <Text style={[typography.labelLg, { color: c.onPrimaryContainer }]}>{busy ? 'Confirming…' : 'I received it — confirm'}</Text>
          </TouchableOpacity>
        ) : null}
        {side === 'seller' && businessId && canBookDelivery(order.status) ? (
          <TouchableOpacity
            style={s.plain}
            accessibilityRole="button"
            onPress={() => navigation.navigate('Delivery', { orderId, orderTotalMinor: order.total_minor })}
          >
            <Text style={[typography.labelLg, { color: c.primary }]}>Arrange delivery</Text>
          </TouchableOpacity>
        ) : null}
        <TouchableOpacity onPress={chat} style={s.plain} accessibilityRole="button">
          <Text style={[typography.labelLg, { color: c.primary }]}>
            {side === 'buyer' ? 'Message seller' : 'Message buyer'}
          </Text>
        </TouchableOpacity>
      </ScrollView>
    </SafeAreaView>
  );
};

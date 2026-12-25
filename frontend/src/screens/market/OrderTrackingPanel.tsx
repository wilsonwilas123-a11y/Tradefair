/**
 * Order tracking panel (Stitch #21) — a component inside the Order Detail
 * screen, not a separate screen.
 *
 * The timeline is the order's own server history (real statuses, real
 * timestamps); for the seller it also shows the delivery job booked for the
 * order when one exists. Rider name/ETA/PIN from the mockup are absent —
 * the backend sends no such fields. Actions (confirm receipt, arrange
 * delivery, message) stay as buttons on Order Detail itself.
 */
import React, { useEffect, useMemo, useState } from 'react';
import { ActivityIndicator, StyleSheet, Text, View } from 'react-native';
import { MaterialIcons } from '@expo/vector-icons';
import { typography, useTradeFairColors } from '@theme';
import { apiService } from '../../services/api';
import type { DeliveryRequestOut, MarketOrder } from '../../services/api';
import { STATUS_LABEL } from './common';

const STEPS = ['requested', 'approved', 'shipped', 'completed'] as const;
const STEP_COPY: Record<string, { buyer: string; seller: string }> = {
  requested: { buyer: 'Order sent to the seller', seller: 'Order request received' },
  approved: { buyer: 'Seller approved — preparing your order', seller: 'Approved — preparing the order' },
  shipped: { buyer: 'Seller marked it as shipped', seller: 'Marked as shipped' },
  completed: { buyer: 'Completed', seller: 'Completed and recorded' },
};

function makeStyles(c: ReturnType<typeof useTradeFairColors>) {
  return StyleSheet.create({
    banner: { borderRadius: 12, padding: 14, backgroundColor: c.primaryContainer, gap: 2 },
    card: { backgroundColor: c.subtle, borderWidth: 1, borderColor: c.divider, borderRadius: 14, padding: 14, gap: 6 },
    step: { flexDirection: 'row', gap: 12 },
    stepIcon: { width: 34, height: 34, borderRadius: 17, alignItems: 'center', justifyContent: 'center' },
    stepLine: { width: 2, flex: 1, marginLeft: 16 },
    muted: { color: c.onSurfaceVariant },
  });
}

interface Props {
  order: MarketOrder;
  side: 'buyer' | 'seller';
  businessId?: string;
}

export const OrderTrackingPanel: React.FC<Props> = ({ order, side, businessId }) => {
  const c = useTradeFairColors();
  const s = useMemo(() => makeStyles(c), [c]);
  const [delivery, setDelivery] = useState<DeliveryRequestOut | null>(null);
  const [loadingDelivery, setLoadingDelivery] = useState(side === 'seller' && !!businessId);

  useEffect(() => {
    if (side !== 'seller' || !businessId) return;
    let active = true;
    apiService.listDeliveries(businessId).then((jobs) => {
      if (!active) return;
      setLoadingDelivery(false);
      if (jobs.success && jobs.data) {
        setDelivery(jobs.data.find((j) => j.order_id === order.id) ?? null);
      }
    });
    return () => {
      active = false;
    };
  }, [side, businessId, order.id]);

  const terminal = order.status === 'rejected' || order.status === 'cancelled';
  const currentIndex = STEPS.indexOf(order.status as (typeof STEPS)[number]);
  const eventFor = (status: string) => [...order.history].reverse().find((h) => h.status === status);

  return (
    <View style={{ gap: 12 }}>
      <View style={s.banner}>
        <Text style={[typography.titleMd, { color: c.onPrimaryContainer }]}>
          {STATUS_LABEL[order.status] ?? order.status}
        </Text>
        <Text style={[typography.bodySm, { color: c.onPrimaryContainer }]}>
          {side === 'buyer' ? `From ${order.seller?.name ?? 'the seller'}` : `For ${order.buyer?.name ?? 'the buyer'}`}
        </Text>
      </View>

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
          const event = eventFor(step);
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
                {event ? (
                  <Text style={[typography.bodySm, s.muted]}>{new Date(event.at).toLocaleString()}</Text>
                ) : (
                  <Text style={[typography.bodySm, s.muted]}>Not yet</Text>
                )}
                {!!event?.note && <Text style={[typography.bodySm, s.muted]}>{event.note}</Text>}
              </View>
            </View>
          );
        })
      )}

      {loadingDelivery ? (
        <View style={{ alignItems: 'flex-start' }}>
          <ActivityIndicator color={c.primary} />
        </View>
      ) : delivery ? (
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
    </View>
  );
};

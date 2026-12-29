/**
 * Delivery booking for a marketplace order.
 *
 * The partner contract is the one the patch introduced: a business enables delivery partners,
 * books a job against an approved order, and the partner reports progress back through
 * `POST /partners/{slug}/webhook`. TradeFair charges the business a flat fee plus a percentage
 * only when the job reaches `delivered`, so the estimate shown here uses the server's own integer
 * formula (`utils/delivery.deliveryFeeMinor`) and is labelled an estimate.
 *
 * Booking is refused server-side for branch-assigned staff and for an order that already has a job
 * in flight; both come back as errors and are shown rather than worked around.
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { ActivityIndicator, Alert, ScrollView, StyleSheet, Switch, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { MaterialIcons } from '@expo/vector-icons';
import type { NavigationProp } from '@react-navigation/native';
import { typography, useTradeFairColors } from '@theme';
import { apiService } from '../../services/api';
import type { DeliveryPartner, DeliveryRateOption, DeliveryRatesOut, DeliveryRequestOut } from '../../services/api';
import { addressLooksValid, deliveryFeeMinor, deliveryStatusLabel, formatMinor, isInFlight } from '../../utils/delivery';
import { sanitizePhoneText } from '@utils/input';
import { ShopMap } from '../../maps/ShopMap';

interface Props { navigation: NavigationProp<any>; businessId: string; orderId?: string; orderTotalMinor?: number }

export const DeliveryScreen: React.FC<Props> = ({ navigation, businessId, orderId, orderTotalMinor = 0 }) => {
  const c = useTradeFairColors();
  const s = useMemo(() => makeStyles(c), [c]);
  const [partners, setPartners] = useState<DeliveryPartner[] | null>(null);
  const [jobs, setJobs] = useState<DeliveryRequestOut[] | null>(null);
  const [pick, setPick] = useState<string | null>(null);
  const [pickup, setPickup] = useState('');
  const [dropoff, setDropoff] = useState('');
  const [phone, setPhone] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [rates, setRates] = useState<DeliveryRatesOut | null>(null);
  const [ratesLoading, setRatesLoading] = useState(false);
  const [ratesError, setRatesError] = useState<string | null>(null);
  const [courierChoice, setCourierChoice] = useState<string | null>(null);

  const load = useCallback(async () => {
    const [p, d] = await Promise.all([apiService.listDeliveryPartners(businessId), apiService.listDeliveries(businessId)]);
    if (p.success && p.data) {
      setPartners(p.data.filter((x) => x.kind === 'delivery'));
      setPick((current) => current ?? p.data!.find((x) => x.enabled)?.id ?? null);
    } else setError(p.error ?? 'Could not load delivery partners.');
    if (d.success && d.data) setJobs(d.data);
  }, [businessId]);

  useEffect(() => {
    load();
  }, [load]);

  // A new partner invalidates the previous courier quotes.
  useEffect(() => {
    setRates(null);
    setRatesError(null);
    setCourierChoice(null);
  }, [pick]);

  const loadRates = async () => {
    if (!chosen) return;
    setRatesLoading(true);
    setRatesError(null);
    const res = await apiService.getDeliveryRates(businessId, chosen.id, {
      ...(pickup.trim() ? { pickup_address: pickup.trim() } : {}),
      ...(dropoff.trim() ? { dropoff_address: dropoff.trim() } : {}),
    });
    setRatesLoading(false);
    if (res.success && res.data) {
      setRates(res.data);
      setCourierChoice(null);
    } else setRatesError(res.error ?? 'Could not fetch courier prices.');
  };

  const chosen = partners?.find((p) => p.id === pick) ?? null;
  const estimate = chosen ? deliveryFeeMinor({ feeFlatMinor: chosen.fee_flat_minor, feeBps: chosen.fee_bps, orderTotalMinor }) : 0;

  const toggle = async (partner: DeliveryPartner, enabled: boolean) => {
    const res = await apiService.setDeliveryPartner(businessId, partner.id, enabled);
    if (!res.success) {
      Alert.alert('Could not change that', res.error ?? 'Only the business owner can switch partners on or off.');
      return;
    }
    setPartners((list) => (list ?? []).map((p) => (p.id === partner.id ? { ...p, enabled } : p)));
    if (enabled && !pick) setPick(partner.id);
  };

  const book = async () => {
    if (!orderId) return Alert.alert('Pick an order', 'Open the order, then arrange its delivery.');
    if (!chosen) return Alert.alert('No partner selected', 'Switch on a delivery partner first.');
    if (!addressLooksValid(pickup)) return Alert.alert('Check the pickup address', 'The server needs 5 to 255 characters.');
    if (!addressLooksValid(dropoff)) return Alert.alert('Check the drop-off address', 'The server needs 5 to 255 characters.');
    setBusy(true);
    setError(null);
    const res = await apiService.requestDelivery(businessId, {
      order_id: orderId,
      partner_id: chosen.id,
      pickup_address: pickup.trim(),
      dropoff_address: dropoff.trim(),
      ...(phone.trim() ? { contact_phone: phone.trim() } : {}),
      ...(courierChoice ? { courier_service: courierChoice } : {}),
    });
    setBusy(false);
    if (res.success && res.data) {
      setJobs((list) => [res.data!, ...(list ?? [])]);
      Alert.alert('Rider requested', `${res.data.partner} · ${res.data.tracking_code}`);
    } else setError(res.error ?? 'Could not request a rider.');
  };

  if (!partners) {
    return (
      <View style={s.center}>
        <ActivityIndicator color={c.primary} />
      </View>
    );
  }

  return (
    <SafeAreaView style={s.safe}>
      <ScrollView contentContainerStyle={s.body} keyboardShouldPersistTaps="handled">
        <View style={[s.header, { borderColor: c.outlineVariant }]}>
          <TouchableOpacity onPress={() => navigation.goBack()} accessibilityRole="button" accessibilityLabel="Go back" style={[s.roundBtn, { borderColor: c.outlineVariant, backgroundColor: c.surface }]}>
            <MaterialIcons name="arrow-back" size={22} color={c.onSurface} />
          </TouchableOpacity>
          <Text accessibilityRole="header" style={[typography.titleLg, s.flex, { color: c.onSurface }]}>Delivery</Text>
          <View style={s.spacer} />
        </View>

        <View style={s.card}>
          <Text style={[typography.labelMd, { color: c.onSurfaceVariant }]}>Partners for this business</Text>
          {partners.length === 0 && (
            <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>
              No delivery partner is available yet. Ask TradeFair to connect one; jobs are only ever
              sent to a partner you have switched on.
            </Text>
          )}
          {partners.map((p) => (
            <View key={p.id} style={s.row}>
              <TouchableOpacity
                style={s.rowText}
                onPress={() => p.enabled && setPick(p.id)}
                accessibilityRole="radio"
                accessibilityState={{ selected: pick === p.id, disabled: !p.enabled }}
              >
                <Text style={[typography.titleMd, { color: p.enabled ? c.onSurface : c.onSurfaceVariant }]}>{p.name}</Text>
                <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>
                  {formatMinor(p.fee_flat_minor)}
                  {p.fee_bps ? ` + ${(p.fee_bps / 100).toLocaleString('en-NG', { maximumFractionDigits: 2 })}% of the order` : ''}
                  {' · charged when delivered'}
                </Text>
              </TouchableOpacity>
              <Switch
                value={p.enabled}
                onValueChange={(v) => toggle(p, v)}
                accessibilityRole="switch"
                accessibilityLabel={`Use ${p.name}`}
              />
            </View>
          ))}
          {chosen && orderTotalMinor > 0 && (
            <Text style={[typography.bodySm, { color: c.primary }]}>
              Estimated fee for this order: {formatMinor(estimate)}
            </Text>
          )}
          {!orderId && (
            <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>
              Open an approved order to send a rider to it.
            </Text>
          )}
        </View>

        {orderId && (
          <View style={s.card}>
            <Text style={[typography.titleMd, { color: c.onSurface }]}>Send a rider</Text>
            <TextInput
              style={s.input}
              value={pickup}
              onChangeText={setPickup}
              placeholder="Pickup address"
              placeholderTextColor={c.outline}
              accessibilityLabel="Pickup address"
            />
            <TextInput
              style={s.input}
              value={dropoff}
              onChangeText={setDropoff}
              placeholder="Drop-off address"
              placeholderTextColor={c.outline}
              accessibilityLabel="Drop-off address"
            />
            <TextInput
              style={s.input}
              value={phone}
              onChangeText={(v) => setPhone(sanitizePhoneText(v))}
              placeholder="Contact number for the rider (optional)"
              placeholderTextColor={c.outline}
              keyboardType="phone-pad"
              accessibilityLabel="Contact number for the rider"
            />
            <TouchableOpacity
              style={[s.ratesBtn, { borderColor: c.divider }]}
              onPress={() => void loadRates()}
              disabled={ratesLoading || !chosen}
              accessibilityRole="button"
            >
              {ratesLoading
                ? <ActivityIndicator color={c.primary} />
                : <Text style={[typography.labelMd, { color: c.primary }]}>Check courier prices</Text>}
            </TouchableOpacity>
            {ratesError ? <Text style={[typography.bodySm, { color: c.error }]}>{ratesError}</Text> : null}
            {rates && !rates.configured ? (
              <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>
                Live courier prices aren't connected for this partner yet — the partner's own fee applies.
              </Text>
            ) : null}
            {rates?.configured && rates.options.length ? (
              <View style={s.rateList}>
                <TouchableOpacity
                  style={s.rateRow}
                  onPress={() => setCourierChoice(null)}
                  accessibilityRole="radio"
                  accessibilityState={{ selected: courierChoice === null }}
                >
                  <Text style={[typography.labelMd, { color: c.onSurface, flex: 1 }]}>
                    Cheapest available{courierChoice === null ? ' ✓' : ''}
                  </Text>
                </TouchableOpacity>
                {rates.options.map((o: DeliveryRateOption) => {
                  const value = o.service || o.courier;
                  const selected = courierChoice === value;
                  return (
                    <TouchableOpacity
                      key={`${o.courier}-${o.service}-${o.amount_minor}`}
                      style={s.rateRow}
                      onPress={() => setCourierChoice(value)}
                      accessibilityRole="radio"
                      accessibilityState={{ selected }}
                    >
                      <Text style={[typography.labelMd, { color: c.onSurface, flex: 1 }]}>
                        {o.courier}{o.service ? ` · ${o.service}` : ''}{selected ? ' ✓' : ''}
                      </Text>
                      <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>
                        {o.currency} {(o.amount_minor / 100).toLocaleString(undefined, { maximumFractionDigits: 2 })}
                        {o.eta_days != null ? ` · ${o.eta_days}d` : ''}
                      </Text>
                    </TouchableOpacity>
                  );
                })}
              </View>
            ) : null}
            {rates?.configured && !rates.options.length ? (
              <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>
                No courier options returned for this route yet — the cheapest available will be booked.
              </Text>
            ) : null}
            <TouchableOpacity style={s.primaryBtn} onPress={book} disabled={busy} accessibilityRole="button">
              {busy ? (
                <ActivityIndicator color={c.onPrimary} />
              ) : (
                <Text style={[typography.labelLg, { color: c.onPrimary }]}>Request a rider</Text>
              )}
            </TouchableOpacity>
          </View>
        )}

        {error && (
          <Text style={[typography.bodyMd, { color: c.error }]} accessibilityLiveRegion="polite">
            {error}
          </Text>
        )}

        <View style={s.card}>
          <Text style={[typography.titleMd, { color: c.onSurface }]}>Delivery jobs</Text>
          {!jobs?.length && <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>Nothing sent yet.</Text>}
          {(jobs ?? []).map((j) => (
            <View key={j.id} style={s.job}>
              <View style={s.cardHead}>
                <Text style={[typography.titleMd, s.flex, { color: c.onSurface }]}>{j.partner}</Text>
                <Text style={[typography.labelMd, { color: isInFlight(j.status) ? c.warning : c.success }]}>
                  {deliveryStatusLabel(j.status)}
                </Text>
              </View>
              <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>
                {j.tracking_code} · {j.dropoff_address}
                {j.fee_minor !== null ? ` · charged ${formatMinor(j.fee_minor)}` : ''}
              </Text>
              {/* Live jobs get pins (pickup + drop-off) from the coordinates
                  snapshotted at booking; finished jobs keep the text trail. */}
              {isInFlight(j.status) && (j.pickup_lat != null || j.dropoff_lat != null) && (
                <ShopMap
                  height={150}
                  pins={[
                    ...(j.pickup_lat != null && j.pickup_lng != null
                      ? [{ lat: j.pickup_lat, lng: j.pickup_lng, label: `Pickup · ${j.pickup_address}` }]
                      : []),
                    ...(j.dropoff_lat != null && j.dropoff_lng != null
                      ? [{ lat: j.dropoff_lat, lng: j.dropoff_lng, label: `Drop-off · ${j.dropoff_address}` }]
                      : []),
                  ]}
                />
              )}
              {j.history.length > 0 && (
                <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>
                  {j.history.map((h) => deliveryStatusLabel(h.status)).join(' → ')}
                </Text>
              )}
            </View>
          ))}
        </View>
      </ScrollView>
    </SafeAreaView>
  );
};

const makeStyles = (c: ReturnType<typeof useTradeFairColors>) =>
  StyleSheet.create({
    safe: { flex: 1, backgroundColor: c.background },
    center: { flex: 1, alignItems: 'center', justifyContent: 'center' },
    body: { padding: 16, gap: 14 },
    header: { flexDirection: 'row', alignItems: 'center', gap: 12, paddingHorizontal: 16, paddingVertical: 10, borderBottomWidth: StyleSheet.hairlineWidth },
    roundBtn: { width: 36, height: 36, borderRadius: 18, borderWidth: 1, alignItems: 'center', justifyContent: 'center' },
    spacer: { width: 40 },
    card: { gap: 10, padding: 14, borderRadius: 12, borderWidth: 1, borderColor: c.divider, backgroundColor: c.subtle },
    cardHead: { flexDirection: 'row', alignItems: 'center', gap: 8 },
    row: { flexDirection: 'row', alignItems: 'center', gap: 10 },
    rowText: { flex: 1, gap: 2 },
    flex: { flex: 1 },
    job: { gap: 3, paddingTop: 10, borderTopWidth: 1, borderTopColor: c.divider },
    input: { borderWidth: 1, borderColor: c.divider, borderRadius: 10, paddingHorizontal: 12, paddingVertical: 10, backgroundColor: c.field, color: c.onSurface },
    primaryBtn: { alignItems: 'center', paddingVertical: 12, borderRadius: 10, backgroundColor: c.primary },
    ratesBtn: { alignItems: 'center', paddingVertical: 10, borderRadius: 10, borderWidth: 1 },
    rateList: { gap: 2 },
    rateRow: { flexDirection: 'row', alignItems: 'center', gap: 8, paddingVertical: 8 },
  });

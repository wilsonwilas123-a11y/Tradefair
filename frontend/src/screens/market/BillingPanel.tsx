/**
 * Plans & billing panel — a component inside the buyer profile, not a screen.
 *
 * Prices and features come from `GET /billing/plans` (operator data seeded by
 * `scripts/seed_billing_catalog.py`); nothing is priced in the client.
 * Subscribing starts a provider checkout (Paystack hosted page) and access
 * changes only when the provider's signed webhook lands — returning from
 * payment simply re-reads entitlements. Purchases are additive: an AI tier,
 * Chat Saver, Remove Ads and Verified Seller can all be active at once, which
 * is why "Active" is judged per plan against the feature union.
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { ActivityIndicator, AppState, Linking, Modal, Platform, StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { WebView } from 'react-native-webview';
import { useFocusEffect } from '@react-navigation/native';
import { typography, useTradeFairColors } from '@theme';
import { formatNaira } from '@utils/format';
import { apiService } from '../../services/api';
import type { EntitlementView, PlanView } from '../../services/api';
import { invalidateEntitlements, loadEntitlements } from '../../utils/entitlements';
import { formPostHtml, PROVIDER_LABELS, resolveCheckoutAction } from '../../utils/checkout';
import { ATTESTATION_ACTIONS, attestForAction } from '../../utils/attestation';

const FEATURE_LABELS: Record<string, string> = {
  'chat:persist': 'Chats stay saved (no 5-hour clearing)',
  'ads:none': 'No ads in TradeFair',
  'seller:verified': 'Verified badge + products at the top',
  'ai:daily:unlimited': 'Unlimited AI questions',
  'platform:full_access': 'Full access',
};

function featureLabel(feature: string): string {
  if (FEATURE_LABELS[feature]) return FEATURE_LABELS[feature];
  if (feature.startsWith('ai:daily:')) return `${feature.slice('ai:daily:'.length)} AI questions a day`;
  return feature;
}

function priceLabel(plan: PlanView): string {
  if (plan.price_minor_units == null) return 'Free';
  const amount = formatNaira(plan.price_minor_units / 100);
  if (plan.billing_interval === 'month') return `${amount}/month`;
  if (plan.billing_interval === 'year') return `${amount}/year`;
  return `${amount} once`;
}

function makeStyles(c: ReturnType<typeof useTradeFairColors>) {
  return StyleSheet.create({
    card: { backgroundColor: c.subtle, borderWidth: 1, borderColor: c.divider, borderRadius: 14, padding: 14, gap: 6 },
    muted: { color: c.onSurfaceVariant },
    error: { color: c.error },
    ok: { color: c.primary },
    center: { alignItems: 'center', paddingVertical: 16 },
    features: { gap: 2 },
    subscribeBtn: { backgroundColor: c.primaryContainer, borderRadius: 9, padding: 12, alignItems: 'center', marginTop: 6 },
    activeChip: { borderWidth: 1, borderColor: c.primary, borderRadius: 14, paddingHorizontal: 10, paddingVertical: 4 },
    providerRow: { flexDirection: 'row', alignItems: 'center', gap: 8, flexWrap: 'wrap' },
    providerChip: { borderWidth: 1, borderRadius: 16, paddingHorizontal: 12, paddingVertical: 6 },
    modalHead: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', padding: 16 },
  });
}

export const BillingPanel: React.FC = () => {
  const c = useTradeFairColors();
  const s = useMemo(() => makeStyles(c), [c]);
  const [plans, setPlans] = useState<PlanView[] | null>(null);
  const [view, setView] = useState<EntitlementView | null>(null);
  const [error, setError] = useState('');
  const [note, setNote] = useState('');
  const [buyingKey, setBuyingKey] = useState<string | null>(null);
  const [providers, setProviders] = useState<string[]>([]);
  const [provider, setProvider] = useState<string | null>(null);
  const [formCheckout, setFormCheckout] = useState<{ url: string; fields: Record<string, string> } | null>(null);

  const load = useCallback(async (force: boolean) => {
    if (force) invalidateEntitlements();
    const [plansRes, entitlements, providersRes] = await Promise.all([
      apiService.getPlans(), loadEntitlements(force), apiService.getPaymentProviders(),
    ]);
    if (providersRes.success && providersRes.data) {
      setProviders(providersRes.data.providers);
      setProvider((current) => current ?? providersRes.data!.providers[0] ?? null);
    }
    setView(entitlements);
    if (plansRes.success && plansRes.data) {
      setPlans(plansRes.data);
    } else {
      setPlans((prev) => prev ?? []);
      setError(plansRes.error ?? 'Could not load plans.');
    }
  }, []);

  useFocusEffect(
    useCallback(() => {
      load(false);
    }, [load]),
  );

  useEffect(() => {
    const subscription = AppState.addEventListener('change', (state) => {
      // Returning from the payment page: re-read access (the webhook decides).
      if (state === 'active') load(true);
    });
    return () => subscription.remove();
  }, [load]);

  const buy = async (plan: PlanView) => {
    setBuyingKey(plan.key);
    setError('');
    setNote('');
    const channel = Platform.OS === 'ios' ? 'ios' : Platform.OS === 'android' ? 'android' : 'web';
    // Genuine-device proof before money moves (no-op while the server has
    // enforcement off — see utils/attestation.ts and the server's generic
    // refusal when a grant is required but missing).
    await attestForAction(ATTESTATION_ACTIONS.paymentCheckout).catch(() => false);
    const res = await apiService.startCheckout(plan.key, provider ?? undefined, channel);
    setBuyingKey(null);
    if (!res.success || !res.data) {
      setError(res.error ?? 'Could not start checkout.');
      return;
    }
    // Store-billing channels: the purchase itself happens in the App
    // Store / Google Play sheet, then the server verifies it. The native
    // purchase sheet lands with the store product setup; until then this
    // is honest about what blocks the purchase instead of opening a
    // gateway page the stores would reject.
    if (
      (res.data.required_rail === 'google_play_billing' || res.data.required_rail === 'apple_iap') &&
      res.data.checkout?.state === 'awaiting_store_purchase'
    ) {
      setNote(
        res.data.required_rail === 'apple_iap'
          ? 'This purchase uses Apple In-App Purchase. Store billing is being connected — no charge was made.'
          : 'This purchase uses Google Play Billing. Store billing is being connected — no charge was made.',
      );
      return;
    }
    const action = resolveCheckoutAction(res.data.provider, res.data.checkout);
    if (action.kind === 'unavailable') {
      setNote('Online payments are not configured on this server yet — no charge was made.');
      return;
    }
    // Form-post rails (Interswitch) have no URL to open: post the fields in a WebView.
    if (action.kind === 'form') {
      setFormCheckout(action);
      return;
    }
    try {
      await Linking.openURL(action.url);
    } catch {
      setError('Could not open the payment page.');
    }
  };

  if (plans === null) {
    return (
      <View style={s.center}>
        <ActivityIndicator color={c.primary} />
      </View>
    );
  }

  const features = view?.features ?? [];
  const isActive = (plan: PlanView) =>
    !plan.is_default && plan.features.length > 0 && plan.features.every((f) => features.includes(f));

  return (
    <View style={{ gap: 10 }}>
      {!!error ? <Text style={s.error}>{error}</Text> : null}
      {!!note ? <Text style={[typography.bodySm, s.ok]}>{note}</Text> : null}
      {plans.length === 0 ? (
        <Text style={[typography.bodyMd, s.muted]}>
          No plans are available yet. Core features stay free while they are being set up.
        </Text>
      ) : null}
      {providers.length > 1 ? (
        <View style={s.providerRow}>
          <Text style={[typography.labelMd, s.muted]}>Pay with</Text>
          {providers.map((name) => (
            <TouchableOpacity
              key={name}
              onPress={() => setProvider(name)}
              accessibilityRole="radio"
              accessibilityState={{ selected: provider === name }}
              style={[s.providerChip, {
                borderColor: provider === name ? c.primary : c.divider,
                backgroundColor: provider === name ? c.primaryContainer : c.subtle,
              }]}
            >
              <Text style={[typography.labelMd, { color: provider === name ? c.onPrimaryContainer : c.onSurface }]}>
                {PROVIDER_LABELS[name] ?? name}
              </Text>
            </TouchableOpacity>
          ))}
        </View>
      ) : null}
      {plans.map((plan) => {
        const active = isActive(plan);
        return (
          <View key={plan.key} style={s.card}>
            <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
              <Text style={[typography.titleMd, { color: c.onSurface }]}>{plan.name}</Text>
              {active ? (
                <View style={[s.activeChip, { backgroundColor: c.primaryContainer }]}>
                  <Text style={[typography.labelMd, { color: c.onPrimaryContainer }]}>Active</Text>
                </View>
              ) : null}
            </View>
            <Text style={[typography.labelLg, { color: c.onSurface }]}>{priceLabel(plan)}</Text>
            {!!plan.description ? <Text style={[typography.bodySm, s.muted]}>{plan.description}</Text> : null}
            <View style={s.features}>
              {plan.features.map((f) => (
                <Text key={f} style={[typography.bodySm, s.muted]}>
                  {'• '}{featureLabel(f)}
                </Text>
              ))}
            </View>
            {plan.price_minor_units != null && !active ? (
              <TouchableOpacity
                disabled={buyingKey !== null}
                onPress={() => buy(plan)}
                style={s.subscribeBtn}
                accessibilityRole="button"
              >
                <Text style={[typography.labelMd, { color: c.onPrimaryContainer }]}>
                  {buyingKey === plan.key ? 'Opening payment…' : `Subscribe — ${priceLabel(plan)}`}
                </Text>
              </TouchableOpacity>
            ) : null}
          </View>
        );
      })}
      <Text style={[typography.bodySm, s.muted]}>
        Payments are processed securely by the provider. Premium access starts only after payment
        is verified — if a purchase does not activate, reopen this section after a few seconds.
      </Text>
      <Modal visible={formCheckout !== null} animationType="slide" onRequestClose={() => setFormCheckout(null)}>
        <View style={s.modalHead}>
          <Text style={[typography.titleMd, { color: c.onSurface }]}>Secure payment</Text>
          <TouchableOpacity onPress={() => { setFormCheckout(null); void load(true); }} accessibilityRole="button">
            <Text style={[typography.labelLg, { color: c.primary }]}>Close</Text>
          </TouchableOpacity>
        </View>
        {formCheckout ? (
          <WebView source={{ html: formPostHtml(formCheckout.url, formCheckout.fields) }} javaScriptEnabled originWhitelist={['*']} />
        ) : null}
      </Modal>
    </View>
  );
};

/**
 * Self-serve seller ads panel — inside Storefront settings, not a screen.
 *
 * Sellers draft a promotion (title/message/link + flight days at the flat
 * daily rate the server charges), pay through the same billing rails as
 * subscriptions, and the campaign serves in Feed/Discover while its paid
 * window is open. Nothing serves before the payment webhook verifies.
 * Pause/resume is free inside the paid window; impressions/clicks are the
 * server's counters, shown as reported.
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  ActivityIndicator, Linking, Modal, Share, StyleSheet, Text, TextInput, TouchableOpacity, View,
} from 'react-native';
import { MaterialIcons } from '@expo/vector-icons';
import { WebView } from 'react-native-webview';
import { typography, useTradeFairColors } from '@theme';
import { formatNaira } from '@utils/format';
import { apiService } from '../../services/api';
import type { SellerAdCampaign } from '../../services/api';
import { formPostHtml, PROVIDER_LABELS, resolveCheckoutAction } from '../../utils/checkout';

const STATUS_LABELS: Record<string, string> = {
  pending_payment: 'Awaiting payment',
  active: 'Running',
  paused: 'Paused',
  ended: 'Ended',
};

function makeStyles(c: ReturnType<typeof useTradeFairColors>) {
  return StyleSheet.create({
    card: { backgroundColor: c.subtle, borderWidth: 1, borderColor: c.divider, borderRadius: 14, padding: 14, gap: 8 },
    head: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
    muted: { color: c.onSurfaceVariant },
    error: { color: c.error },
    ok: { color: c.primary },
    center: { alignItems: 'center', paddingVertical: 14 },
    input: { borderWidth: 1, borderColor: c.divider, borderRadius: 10, padding: 11, fontSize: 15, backgroundColor: c.field, color: c.onSurface },
    daysRow: { flexDirection: 'row', alignItems: 'center', gap: 12 },
    stepBtn: { width: 36, height: 36, borderRadius: 18, borderWidth: 1, borderColor: c.divider, alignItems: 'center', justifyContent: 'center' },
    primaryBtn: { backgroundColor: c.primaryContainer, borderRadius: 9, padding: 12, alignItems: 'center' },
    rowBtns: { flexDirection: 'row', gap: 8, flexWrap: 'wrap' },
    chip: { borderWidth: 1, borderColor: c.primary, borderRadius: 14, paddingHorizontal: 10, paddingVertical: 4 },
    ghostBtn: { borderWidth: 1, borderColor: c.divider, borderRadius: 8, paddingHorizontal: 12, paddingVertical: 8, backgroundColor: c.surface },
    payBtn: { borderRadius: 8, paddingHorizontal: 12, paddingVertical: 8, backgroundColor: c.primaryContainer },
    providerRow: { flexDirection: 'row', alignItems: 'center', gap: 8, flexWrap: 'wrap' },
    providerChip: { borderWidth: 1, borderRadius: 16, paddingHorizontal: 12, paddingVertical: 6 },
    modalHead: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', padding: 16 },
    campaign: { borderTopWidth: 1, borderTopColor: c.divider, paddingTop: 10, gap: 4 },
  });
}

export const SellerAdsPanel: React.FC<{ businessId: string }> = ({ businessId }) => {
  const c = useTradeFairColors();
  const s = useMemo(() => makeStyles(c), [c]);
  const [campaigns, setCampaigns] = useState<SellerAdCampaign[] | null>(null);
  const [error, setError] = useState('');
  const [note, setNote] = useState('');
  const [title, setTitle] = useState('');
  const [body, setBody] = useState('');
  const [link, setLink] = useState('');
  const [days, setDays] = useState(3);
  const [busy, setBusy] = useState(false);
  const [providers, setProviders] = useState<string[]>([]);
  const [provider, setProvider] = useState<string | null>(null);
  const [formCheckout, setFormCheckout] = useState<{ url: string; fields: Record<string, string> } | null>(null);

  const load = useCallback(async () => {
    const [adsRes, providersRes] = await Promise.all([
      apiService.listSellerAds(businessId),
      apiService.getPaymentProviders(),
    ]);
    if (adsRes.success && adsRes.data) setCampaigns(adsRes.data);
    else { setCampaigns((p) => p ?? []); setError(adsRes.error ?? 'Could not load your ads.'); }
    if (providersRes.success && providersRes.data) {
      setProviders(providersRes.data.providers);
      setProvider((cur) => cur ?? providersRes.data!.providers[0] ?? null);
    }
  }, [businessId]);

  useEffect(() => { void load(); }, [load]);

  const create = async () => {
    if (!title.trim() || !body.trim()) { setError('Add a headline and a short message for your ad.'); return; }
    setBusy(true); setError(''); setNote('');
    const res = await apiService.createSellerAd(businessId, {
      title: title.trim(), body: body.trim(), days,
      ...(link.trim() ? { link_url: link.trim() } : {}),
    });
    setBusy(false);
    if (!res.success || !res.data) { setError(res.error ?? 'Could not draft the ad.'); return; }
    setTitle(''); setBody(''); setLink('');
    setNote(`Draft saved — ${formatNaira(res.data.amount_minor / 100)} for ${days} day(s). Pay to start it running.`);
    await load();
  };

  const pay = async (campaign: SellerAdCampaign) => {
    setBusy(true); setError(''); setNote('');
    const res = await apiService.purchaseSellerAd(businessId, campaign.id, provider ?? undefined);
    setBusy(false);
    if (!res.success || !res.data) { setError(res.error ?? 'Could not start payment.'); return; }
    const action = resolveCheckoutAction(res.data.provider, res.data.checkout);
    if (action.kind === 'unavailable') {
      setNote('Online payments are not configured on this server yet — no charge was made.');
      return;
    }
    if (action.kind === 'form') { setFormCheckout(action); return; }
    try { await Linking.openURL(action.url); }
    catch { setError('Could not open the payment page.'); }
    setNote('Complete the payment, then reopen this panel — your ad starts as soon as the payment is verified.');
  };

  const toggle = async (campaign: SellerAdCampaign) => {
    const next = campaign.status === 'active' ? 'paused' : 'active';
    const res = await apiService.setSellerAdStatus(businessId, campaign.id, next);
    if (!res.success) { setError(res.error ?? 'Could not change the ad.'); return; }
    await load();
  };

  const share = async (campaign: SellerAdCampaign) => {
    const text = `${campaign.title} — ${campaign.body}${campaign.link_url ? `\n${campaign.link_url}` : ''}`;
    try {
      await Linking.openURL(`https://wa.me/?text=${encodeURIComponent(text)}`);
    } catch {
      await Share.share({ message: text }).catch(() => {});
    }
  };

  return (
    <View style={s.card}>
      <View style={s.head}>
        <Text style={[typography.titleMd, { color: c.onSurface }]}>Promote your shop</Text>
        <TouchableOpacity onPress={() => void load()} accessibilityRole="button" accessibilityLabel="Refresh ads" hitSlop={8}>
          <MaterialIcons name="refresh" size={20} color={c.primary} />
        </TouchableOpacity>
      </View>
      <Text style={[typography.bodySm, s.muted]}>
        Paid ads run in buyers’ Feed at a flat daily rate. Your ad starts only after payment is verified.
      </Text>

      <TextInput value={title} onChangeText={setTitle} placeholder="Ad headline" placeholderTextColor={c.outline}
        style={s.input} accessibilityLabel="Ad headline" />
      <TextInput value={body} onChangeText={setBody} placeholder="What should buyers know?" placeholderTextColor={c.outline}
        style={s.input} multiline accessibilityLabel="Ad message" />
      <TextInput value={link} onChangeText={setLink} placeholder="Link (optional)" placeholderTextColor={c.outline}
        autoCapitalize="none" autoCorrect={false} keyboardType="url" style={s.input} accessibilityLabel="Ad link (optional)" />
      <View style={s.daysRow}>
        <Text style={[typography.labelMd, { color: c.onSurface }]}>Run for</Text>
        <TouchableOpacity style={s.stepBtn} disabled={days <= 1} onPress={() => setDays((d) => Math.max(1, d - 1))}
          accessibilityRole="button" accessibilityLabel="Fewer days">
          <MaterialIcons name="remove" size={18} color={c.onSurface} />
        </TouchableOpacity>
        <Text style={[typography.titleMd, { color: c.onSurface }]}>{days} day{days === 1 ? '' : 's'}</Text>
        <TouchableOpacity style={s.stepBtn} disabled={days >= 90} onPress={() => setDays((d) => Math.min(90, d + 1))}
          accessibilityRole="button" accessibilityLabel="More days">
          <MaterialIcons name="add" size={18} color={c.onSurface} />
        </TouchableOpacity>
      </View>
      {providers.length > 1 ? (
        <View style={s.providerRow}>
          <Text style={[typography.labelMd, s.muted]}>Pay with</Text>
          {providers.map((name) => (
            <TouchableOpacity key={name} onPress={() => setProvider(name)} accessibilityRole="radio"
              accessibilityState={{ selected: provider === name }}
              style={[s.providerChip, {
                borderColor: provider === name ? c.primary : c.divider,
                backgroundColor: provider === name ? c.primaryContainer : c.subtle,
              }]}>
              <Text style={[typography.labelMd, { color: provider === name ? c.onPrimaryContainer : c.onSurface }]}>
                {PROVIDER_LABELS[name] ?? name}
              </Text>
            </TouchableOpacity>
          ))}
        </View>
      ) : null}
      {!!error ? <Text style={[typography.bodySm, s.error]}>{error}</Text> : null}
      {!!note ? <Text style={[typography.bodySm, s.ok]}>{note}</Text> : null}
      <TouchableOpacity style={s.primaryBtn} disabled={busy} onPress={() => void create()} accessibilityRole="button">
        <Text style={[typography.labelLg, { color: c.onPrimaryContainer }]}>{busy ? 'Saving…' : 'Draft this ad'}</Text>
      </TouchableOpacity>

      {campaigns === null ? (
        <View style={s.center}><ActivityIndicator color={c.primary} /></View>
      ) : campaigns.length === 0 ? (
        <Text style={[typography.bodySm, s.muted]}>No campaigns yet — draft your first ad above.</Text>
      ) : campaigns.map((ad) => (
        <View key={ad.id} style={s.campaign}>
          <View style={s.head}>
            <Text style={[typography.titleMd, { color: c.onSurface, flex: 1 }]}>{ad.title}</Text>
            <View style={s.chip}>
              <Text style={[typography.labelMd, { color: c.primary }]}>{STATUS_LABELS[ad.status] ?? ad.status}</Text>
            </View>
          </View>
          <Text style={[typography.bodySm, s.muted]} numberOfLines={2}>{ad.body}</Text>
          <Text style={[typography.bodySm, s.muted]}>
            {formatNaira(ad.amount_minor / 100)} · {ad.days} day{ad.days === 1 ? '' : 's'}
            {ad.ends_at ? ` · ends ${new Date(ad.ends_at).toLocaleDateString()}` : ''}
            {' · '}{ad.impressions} views · {ad.clicks} taps
          </Text>
          <View style={s.rowBtns}>
            {ad.status === 'pending_payment' ? (
              <TouchableOpacity style={s.payBtn} disabled={busy} onPress={() => void pay(ad)} accessibilityRole="button">
                <Text style={[typography.labelMd, { color: c.onPrimaryContainer }]}>
                  Pay {formatNaira(ad.amount_minor / 100)} to run it
                </Text>
              </TouchableOpacity>
            ) : null}
            {ad.status === 'active' || ad.status === 'paused' ? (
              <TouchableOpacity style={s.ghostBtn} onPress={() => void toggle(ad)} accessibilityRole="button">
                <Text style={[typography.labelMd, { color: c.onSurface }]}>{ad.status === 'active' ? 'Pause' : 'Resume'}</Text>
              </TouchableOpacity>
            ) : null}
            <TouchableOpacity style={s.ghostBtn} onPress={() => void share(ad)} accessibilityRole="button">
              <Text style={[typography.labelMd, { color: c.onSurface }]}>Share</Text>
            </TouchableOpacity>
          </View>
        </View>
      ))}

      <Modal visible={formCheckout !== null} animationType="slide" onRequestClose={() => setFormCheckout(null)}>
        <View style={s.modalHead}>
          <Text style={[typography.titleMd, { color: c.onSurface }]}>Secure payment</Text>
          <TouchableOpacity onPress={() => { setFormCheckout(null); void load(); }} accessibilityRole="button">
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

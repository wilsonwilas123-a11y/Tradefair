/** Business Tools & Perks (optional, never a pop-up) and the seller's payout account. */
import React, { useEffect, useMemo, useState } from 'react';
import { Alert, FlatList, Linking, StyleSheet, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { MaterialIcons } from '@expo/vector-icons';
import type { NavigationProp } from '@react-navigation/native';
import { typography, useTradeFairColors } from '@theme';
import { apiService } from '../../services/api';
import { ATTESTATION_ACTIONS, attestForAction } from '../../utils/attestation';
import { setBandwidthConsent } from '../../services/bandwidth';
import type { Perk } from '../../services/api';
import { Button, styles } from './common';

export const PerksScreen: React.FC<{ navigation: NavigationProp<any> }> = ({ navigation }) => {
  const c = useTradeFairColors();
  const [items, setItems] = useState<Perk[] | null>(null);
  const [disclosure, setDisclosure] = useState('');
  const [error, setError] = useState<string | null>(null);
  // null while loading, then "the answer the server holds for this user".
  const [sharing, setSharing] = useState<boolean | null>(null);

  useEffect(() => {
    apiService.listPerks().then((r) => {
      if (r.success && r.data) {
        setItems(r.data.items);
        setDisclosure(r.data.disclosure);
      } else setError(r.error ?? 'Could not load offers.');
    });
    // Read back rather than assume: a choice made on another device must show here too.
    apiService.getConsents().then((r) => {
      if (r.success && r.data) {
        const granted = r.data.bandwidth_sharing?.granted === true;
        setSharing(granted);
        setBandwidthConsent(granted);
      } else setSharing(false);
    });
  }, []);

  const open = async (perk: Perk) => {
    const res = await apiService.clickPerk(perk.id);
    if (res.success && res.data) Linking.openURL(res.data.url).catch(() => Alert.alert('Could not open the link'));
    else Alert.alert('Offer unavailable', res.error ?? 'Try again later.');
  };

  return (
    <SafeAreaView style={styles.safe}>
      <View style={[ppStyles.topBar, { borderColor: c.outlineVariant, backgroundColor: c.surface }]}>
        <TouchableOpacity onPress={() => navigation.goBack()} accessibilityLabel="Go back" style={[ppStyles.roundBtn, { borderColor: c.outlineVariant, backgroundColor: c.surface }]}>
          <MaterialIcons name="arrow-back" size={22} color={c.onSurface} />
        </TouchableOpacity>
        <Text style={[typography.titleLg, ppStyles.flex, { color: c.onSurface }]}>Business tools &amp; perks</Text>
        <View style={{ width: 36 }} />
      </View>

      <FlatList
        data={items ?? []}
        keyExtractor={(p) => p.id}
        contentContainerStyle={styles.body}
        ListHeaderComponent={
          <View style={styles.card}>
            <Text style={styles.text}>Keep TradeFair free</Text>
            <Text style={styles.muted}>
              {sharing === null
                ? 'Checking your choice…'
                : sharing
                  ? 'You are sharing unused bandwidth while the app is open. Advanced Business Insights are unlocked.'
                  : 'You are not sharing bandwidth. Every ledger, marketplace and chat feature works the same either way.'}
            </Text>
            <Button label={sharing ? 'Change bandwidth setting' : 'See how it works'} tone="plain" onPress={() => navigation.navigate('Consent')} />
            {sharing === true && (
              <Button label="Open Business insights" tone="plain" onPress={() => navigation.navigate('Insights')} />
            )}
            {disclosure ? <Text style={styles.muted}>{disclosure}</Text> : null}
          </View>
        }
        ListEmptyComponent={<Text style={styles.empty}>{error ?? (items ? 'No offers right now.' : 'Loading…')}</Text>}
        renderItem={({ item }) => (
          <View style={styles.card}>
            <Text style={styles.text}>{item.title}</Text>
            <Text style={styles.muted}>
              {item.partner_name} · {item.category}
            </Text>
            <Text style={styles.text}>{item.description}</Text>
            <Button label={item.cta} tone="plain" onPress={() => open(item)} />
          </View>
        )}
      />
    </SafeAreaView>
  );
};

export const PayoutAccountScreen: React.FC<{ navigation: NavigationProp<any>; businessId: string }> = ({
  navigation,
  businessId,
}) => {
  const c = useTradeFairColors();
  const [current, setCurrent] = useState<string | null>(null);
  const [banks, setBanks] = useState<{ code: string; name: string }[]>([]);
  const [filter, setFilter] = useState('');
  const [bank, setBank] = useState<{ code: string; name: string } | null>(null);
  const [number, setNumber] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState<{ bank_name: string; account_last4: string; effective_at: string } | null>(null);
  const [frozen, setFrozen] = useState(false);
  const [codeSent, setCodeSent] = useState(false);
  const [code, setCode] = useState('');
  const [needsPassword, setNeedsPassword] = useState(false);
  const [password, setPassword] = useState('');

  const refresh = async () => {
    const r = await apiService.getPayoutAccount(businessId);
    if (!r.data) return;
    setCurrent(r.data.configured ? `${r.data.bank_name} · ••••${r.data.account_last4}` : null);
    setPending(r.data.pending ?? null);
    setFrozen(!!r.data.frozen);
  };

  useEffect(() => {
    refresh().catch(() => undefined);
    apiService.listBanks().then((r) => (r.data ? setBanks(r.data) : setError(r.error ?? 'Online payments are not available right now.')));
  }, [businessId]);

  const shown = useMemo(
    () => banks.filter((b) => b.name.toLowerCase().includes(filter.trim().toLowerCase())).slice(0, 8),
    [banks, filter],
  );

  const sendCode = async () => {
    setBusy(true);
    const res = await apiService.requestPayoutStepUp(businessId);
    setBusy(false);
    if (res.success && res.data) {
      setCodeSent(true);
      setNeedsPassword(res.data.extra_verification_required);
      Alert.alert('Code sent', 'We texted a confirmation code to your verified phone number. Enter it below to confirm the change.');
    } else Alert.alert('Could not send the code', res.error ?? 'Check that your phone number is verified, then try again.');
  };

  const save = async () => {
    if (!bank || !/^\d{10}$/.test(number)) {
      Alert.alert('Check the details', 'Choose your bank and enter the 10-digit account number.');
      return;
    }
    if (!codeSent) return sendCode();
    if (!/^\d{6}$/.test(code)) {
      Alert.alert('Enter the code', 'Type the 6-digit code we texted to your verified phone.');
      return;
    }
    setBusy(true);
    // Device attestation for the payout-destination change (server gates
    // it while enforcement is on; best-effort here — the server decides,
    // and a missing grant surfaces as the generic verification error).
    await attestForAction(ATTESTATION_ACTIONS.payoutAccount).catch(() => false);
    const res = await apiService.setPayoutAccount(businessId, bank.code, number, code, needsPassword ? password : undefined);
    setBusy(false);
    if (res.success && res.data) {
      setNumber('');
      setCode('');
      setCodeSent(false);
      setPassword('');
      await refresh();
      const when = res.data.pending?.effective_at
        ? new Date(res.data.pending.effective_at).toLocaleString()
        : 'after the safety hold';
      Alert.alert('Change saved',
        `The new account takes effect on ${when}. Until then, payments still go to your current account. We sent you an SMS about this change — if it wasn't you, tap "Report a problem" below right away.`);
    } else Alert.alert('Could not save', res.error ?? 'Check the number and try again.');
  };

  const cancelPending = () => {
    Alert.alert('Cancel this change?', 'The new account will not take effect and payments keep going to your current account.', [
      { text: 'Keep it', style: 'cancel' },
      {
        text: 'Cancel change',
        style: 'destructive',
        onPress: async () => {
          const res = await apiService.cancelPendingPayout(businessId);
          if (res.success) { await refresh(); Alert.alert('Cancelled', 'The pending payout account change was cancelled.'); }
          else Alert.alert('Could not cancel', res.error ?? 'Try again.');
        },
      },
    ]);
  };

  const reportProblem = () => {
    Alert.alert('Wasn\'t you? Report it',
      'This freezes payouts for this business right away, cancels the pending change, and signs out your other sessions while support reviews. Your current account stays on file.',
      [
        { text: 'Not a problem', style: 'cancel' },
        {
          text: 'Report & freeze payouts',
          style: 'destructive',
          onPress: async () => {
            const res = await apiService.reportPayoutCompromise(businessId);
            if (res.success) { await refresh(); Alert.alert('Reported', 'Payouts are frozen and your other sessions were signed out. Support will review and be in touch.'); }
            else Alert.alert('Could not report', res.error ?? 'Try again.');
          },
        },
      ],
    );
  };

  return (
    <SafeAreaView style={styles.safe}>
      <View style={[ppStyles.topBar, { borderColor: c.outlineVariant, backgroundColor: c.surface }]}>
        <TouchableOpacity onPress={() => navigation.goBack()} accessibilityLabel="Go back" style={[ppStyles.roundBtn, { borderColor: c.outlineVariant, backgroundColor: c.surface }]}>
          <MaterialIcons name="arrow-back" size={22} color={c.onSurface} />
        </TouchableOpacity>
        <Text style={[typography.titleLg, ppStyles.flex, { color: c.onSurface }]}>Get paid online</Text>
        <View style={{ width: 36 }} />
      </View>
      <View style={styles.body}>
        <Text style={styles.text}>
          Buyers can pay you inside TradeFair by card or bank transfer. The money goes straight to your bank account;
          TradeFair keeps a small fee on each payment.
        </Text>
        {current ? <Text style={styles.price}>Current account: {current}</Text> : null}
        {frozen ? (
          <Text style={styles.error}>
            Payouts for this business are frozen after a compromise report. Support is reviewing — no payments
            will start until it's lifted.
          </Text>
        ) : null}
        {pending ? (
          <Text style={styles.text}>
            New account {pending.bank_name} · ••••{pending.account_last4} takes effect on{' '}
            {new Date(pending.effective_at).toLocaleString()}. Until then, payments still go to your current
            account.
          </Text>
        ) : null}
        {error ? <Text style={styles.error}>{error}</Text> : null}
        <TextInput
          style={styles.input}
          value={filter}
          onChangeText={setFilter}
          placeholder="Search your bank"
          placeholderTextColor={c.outline}
        />
        {shown.map((b) => (
          <TouchableOpacity key={b.code} onPress={() => setBank(b)}>
            <Text style={bank?.code === b.code ? styles.price : styles.text}>{b.name}</Text>
          </TouchableOpacity>
        ))}
        <TextInput
          style={styles.input}
          value={number}
          onChangeText={(v) => setNumber(v.replace(/\D/g, '').slice(0, 10))}
          keyboardType="number-pad"
          placeholder="Account number"
          placeholderTextColor={c.outline}
        />
        {codeSent ? (
          <>
            <TextInput
              style={styles.input}
              value={code}
              onChangeText={(v) => setCode(v.replace(/\D/g, '').slice(0, 6))}
              keyboardType="number-pad"
              placeholder="6-digit SMS code"
              placeholderTextColor={c.outline}
            />
            {needsPassword ? (
              <TextInput
                style={styles.input}
                value={password}
                onChangeText={setPassword}
                secureTextEntry
                placeholder="Confirm your account password"
                placeholderTextColor={c.outline}
              />
            ) : null}
          </>
        ) : null}
        <Button
          label={busy ? 'Saving…' : !codeSent ? 'Send confirmation code' : current || pending ? 'Confirm change' : 'Confirm account'}
          onPress={save}
          disabled={busy || frozen}
        />
        {pending ? <Button label="Cancel this change" onPress={cancelPending} disabled={busy} /> : null}
        {pending ? <Button label="Report a problem with this change" onPress={reportProblem} disabled={busy} /> : null}
      </View>
    </SafeAreaView>
  );
};

const ppStyles = StyleSheet.create({
  topBar: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 8, paddingHorizontal: 16, paddingVertical: 10, borderBottomWidth: StyleSheet.hairlineWidth },
  roundBtn: { width: 36, height: 36, borderRadius: 18, borderWidth: 1, alignItems: 'center', justifyContent: 'center' },
  flex: { flex: 1, minWidth: 0 },
});

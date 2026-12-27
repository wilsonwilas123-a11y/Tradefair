/** Business Tools & Perks (optional, never a pop-up) and the seller's payout account. */
import React, { useEffect, useMemo, useState } from 'react';
import { Alert, FlatList, Linking, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import type { NavigationProp } from '@react-navigation/native';
import { useTradeFairColors } from '@theme';
import { apiService } from '../../services/api';
import { ATTESTATION_ACTIONS, attestForAction } from '../../utils/attestation';
import { setBandwidthConsent } from '../../services/bandwidth';
import type { Perk } from '../../services/api';
import { Button, Header, styles } from './common';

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
      <Header title="Business tools & perks" onBack={() => navigation.goBack()} />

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

  useEffect(() => {
    apiService.getPayoutAccount(businessId).then((r) => {
      if (r.data?.configured) setCurrent(`${r.data.bank_name} · ••••${r.data.account_last4}`);
    });
    apiService.listBanks().then((r) => (r.data ? setBanks(r.data) : setError(r.error ?? 'Online payments are not available right now.')));
  }, [businessId]);

  const shown = useMemo(
    () => banks.filter((b) => b.name.toLowerCase().includes(filter.trim().toLowerCase())).slice(0, 8),
    [banks, filter],
  );

  const save = async () => {
    if (!bank || !/^\d{10}$/.test(number)) {
      Alert.alert('Check the details', 'Choose your bank and enter the 10-digit account number.');
      return;
    }
    setBusy(true);
    // Device attestation for the payout-destination change (server gates
    // it while enforcement is on; best-effort here — the server decides,
    // and a missing grant surfaces as the generic verification error).
    await attestForAction(ATTESTATION_ACTIONS.payoutAccount).catch(() => false);
    const res = await apiService.setPayoutAccount(businessId, bank.code, number);
    setBusy(false);
    if (res.success && res.data) {
      setCurrent(`${res.data.bank_name} · ••••${res.data.account_last4}`);
      setNumber('');
      Alert.alert('Saved', `Payments will be paid to ${res.data.account_name ?? 'this account'}.`);
    } else Alert.alert('Could not save', res.error ?? 'Check the number and try again.');
  };

  return (
    <SafeAreaView style={styles.safe}>
      <Header title="Get paid online" onBack={() => navigation.goBack()} />
      <View style={styles.body}>
        <Text style={styles.text}>
          Buyers can pay you inside TradeFair by card or bank transfer. The money goes straight to your bank account;
          TradeFair keeps a small fee on each payment.
        </Text>
        {current ? <Text style={styles.price}>Current account: {current}</Text> : null}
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
        <Button label={busy ? 'Saving…' : current ? 'Change account' : 'Save account'} onPress={save} disabled={busy} />
      </View>
    </SafeAreaView>
  );
};

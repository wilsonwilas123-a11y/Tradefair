import React, { useEffect, useState } from 'react';
import { ScrollView, StyleSheet, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import AsyncStorage from '@react-native-async-storage/async-storage';
import { MaterialIcons } from '@expo/vector-icons';
import { typography, useTradeFairColors } from '@theme';
import { apiService, type User } from '../services/api';

const interests = ['Food & Groceries', 'Hospitality', 'Electronics', 'Fashion', 'Home Craft'];
interface Props { user: User | null; onComplete: () => void; onBusiness: () => void; onNameChange: (name: string) => void }
export function BuyerProfileSetupScreen({ user, onComplete, onBusiness, onNameChange }: Props) {
  const c = useTradeFairColors();
  const [name, setName] = useState(user?.full_name ?? '');
  const [location, setLocation] = useState('');
  const [chosen, setChosen] = useState<string[]>([]);
  const [ready, setReady] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const key = 'tradefair_buyer_preferences:' + (user?.id ?? 'local');
  useEffect(() => {
    let active = true;
    AsyncStorage.getItem(key).then(value => {
      if (!value || !active) return;
      try { const prefs = JSON.parse(value); setLocation(prefs.location ?? ''); setChosen(Array.isArray(prefs.interests) ? prefs.interests : []); } catch {}
    }).catch(() => {});
    return () => { active = false; };
  }, [key]);
  const save = async () => {
    if (!name.trim()) { setError('Enter your name to continue.'); return; }
    setBusy(true); setError('');
    try {
      if (name.trim() !== user?.full_name) {
        const res = await apiService.updateProfile({ full_name: name.trim() });
        if (!res.success) { setError(res.error ?? 'Could not save your name.'); return; }
        onNameChange(name.trim());
      }
      await AsyncStorage.setItem(key, JSON.stringify({ location: location.trim(), interests: chosen }));
      setReady(true);
    } catch { setError('Could not save your preferences. Please try again.'); }
    finally { setBusy(false); }
  };
  const toggle = (v: string) => setChosen(old => old.includes(v) ? old.filter(x => x !== v) : [...old, v]);
  return <SafeAreaView style={[s.safe, { backgroundColor: c.background }]}>
    <View style={[s.header, { borderColor: c.divider }]}>
      <TouchableOpacity onPress={ready ? () => setReady(false) : onComplete} accessibilityLabel="Go back">
        <MaterialIcons name="arrow-back" size={24} color={c.onSurface} /></TouchableOpacity>
      <Text style={[typography.labelLg, s.flex, { color: c.onSurface }]}>{ready ? 'Step 3 of 3 · Ready' : 'Step 2 of 3'}</Text>
      {!ready && <TouchableOpacity onPress={() => setReady(true)}><Text style={[typography.labelMd, { color: c.primary }]}>Skip</Text></TouchableOpacity>}
    </View>
    {ready ? <View style={s.ready}>
      <MaterialIcons name="verified" size={54} color={c.primary} />
      <Text style={[typography.headlineMd, { color: c.onSurface }]}>You’re ready to trade{name ? ', ' + name.split(' ')[0] : ''}!</Text>
      <Text style={[typography.bodyMd, { color: c.onSurfaceVariant }]}>Explore the marketplace and source products from sellers.</Text>
      <View style={[s.info, { backgroundColor: c.field }]}>
        <Text style={[typography.labelMd, { color: c.onSurfaceVariant }]}>Market Hub</Text>
        <Text style={[typography.titleMd, { color: c.onSurface }]}>{location || 'Not selected'}</Text>
        <Text style={[typography.labelMd, { color: c.onSurfaceVariant }]}>Interests</Text>
        <Text style={[typography.bodyMd, { color: c.onSurface }]}>{chosen.join(' · ') || 'Not selected'}</Text>
      </View>
      <TouchableOpacity onPress={onComplete} style={[s.cta, { backgroundColor: c.primaryContainer }]}>
        <Text style={[typography.labelLg, { color: c.onPrimaryContainer }]}>Explore Marketplace  →</Text></TouchableOpacity>
      <TouchableOpacity onPress={onBusiness} style={[s.cta, { borderColor: c.divider, borderWidth: 1 }]}>
        <Text style={[typography.labelLg, { color: c.onSurface }]}>Open Business Hub</Text></TouchableOpacity>
    </View> : <ScrollView contentContainerStyle={s.body} keyboardShouldPersistTaps="handled">
      <Text style={[typography.headlineMd, { color: c.onSurface }]}>Set up your profile</Text>
      <Text style={[typography.bodyMd, { color: c.onSurfaceVariant }]}>Help local sellers know where to reach you.</Text>
      {([['Full name or business name', name, setName], ['Primary market hub', location, setLocation]] as const).map(([label, value, set]) =>
        <View key={label} style={s.field}><Text style={[typography.labelLg, { color: c.onSurface }]}>{label}</Text>
          <TextInput value={value} onChangeText={set} placeholder={label === 'Primary market hub' ? 'e.g. Ikeja, Lagos' : label}
            placeholderTextColor={c.outline} style={[s.input, { color: c.onSurface, backgroundColor: c.field, borderColor: c.divider }]} /></View>)}
      {!!user?.phone && <View style={s.field}><Text style={[typography.labelLg, { color: c.onSurface }]}>WhatsApp / Phone number</Text>
        <Text style={[typography.bodyMd, { color: c.onSurfaceVariant }]}>{user.phone}</Text></View>}
      <Text style={[typography.labelLg, { color: c.onSurface }]}>Categories you care about</Text>
      <View style={s.chips}>{interests.map(v => <TouchableOpacity key={v} onPress={() => toggle(v)}
        style={[s.chip, { borderColor: c.divider, backgroundColor: chosen.includes(v) ? c.primaryContainer : c.field }]}>
        <Text style={[typography.labelMd, { color: chosen.includes(v) ? c.onPrimaryContainer : c.onSurface }]}>{v}</Text></TouchableOpacity>)}</View>
      <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>Market preferences are saved on this device.</Text>
      {!!error && <Text style={{ color: c.error }}>{error}</Text>}
      <TouchableOpacity disabled={busy} onPress={save} style={[s.cta, { backgroundColor: c.primaryContainer }]}>
        <Text style={[typography.labelLg, { color: c.onPrimaryContainer }]}>{busy ? 'Saving…' : 'Save & Finish'}</Text></TouchableOpacity>
    </ScrollView>}
  </SafeAreaView>;
}
const s = StyleSheet.create({
  safe: { flex: 1 }, flex: { flex: 1 }, header: { minHeight: 58, flexDirection: 'row', alignItems: 'center', gap: 12, paddingHorizontal: 16, borderBottomWidth: StyleSheet.hairlineWidth },
  body: { padding: 18, gap: 14, width: '100%', maxWidth: 620, alignSelf: 'center' }, field: { gap: 6 },
  input: { borderWidth: 1, borderRadius: 10, padding: 12, fontSize: 15 }, chips: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  chip: { borderWidth: 1, paddingHorizontal: 12, paddingVertical: 8, borderRadius: 20 },
  cta: { minHeight: 48, borderRadius: 10, alignItems: 'center', justifyContent: 'center', padding: 12 },
  ready: { flex: 1, justifyContent: 'center', gap: 14, padding: 24 }, info: { padding: 16, borderRadius: 10, gap: 6 },
});

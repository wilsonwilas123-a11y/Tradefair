import React, { useEffect, useState } from 'react';
import { ActivityIndicator, ScrollView, StyleSheet, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import AsyncStorage from '@react-native-async-storage/async-storage';
import { MaterialIcons } from '@expo/vector-icons';
import { typography, useTradeFairColors } from '@theme';
import { apiService, type User } from '../services/api';
import { LocationPicker } from '../maps/LocationPicker';
import type { SavedLocation } from '../maps/html';

const interests = ['Food & Groceries', 'Hospitality', 'Electronics', 'Fashion', 'Home Craft'];
interface Props { user: User | null; onComplete: () => void; onBusiness: () => void; onNameChange: (name: string) => void }
export function BuyerProfileSetupScreen({ user, onComplete, onBusiness, onNameChange }: Props) {
  const c = useTradeFairColors();
  const [name, setName] = useState(user?.full_name ?? '');
  const [location, setLocation] = useState('');
  // Default delivery address pinned on the map. Initialized from the saved
  // server value so reopening setup shows the pin already dropped.
  const [pin, setPin] = useState<SavedLocation | null>(
    user?.default_delivery_lat != null && user?.default_delivery_lng != null && user?.default_delivery_address
      ? { lat: user.default_delivery_lat, lng: user.default_delivery_lng, formatted_address: user.default_delivery_address }
      : null,
  );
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
      // Pin resolved -> save as the account's default delivery address. The
      // server stores it verbatim and reuses it at checkout/booking; the
      // device copy below keeps the old behaviour when no pin was dropped.
      if (pin) {
        const saved = await apiService.setDeliveryAddress(pin);
        if (!saved.success) { setError(saved.error ?? 'Could not save your delivery address.'); return; }
      }
      await AsyncStorage.setItem(key, JSON.stringify({ location: pin?.formatted_address ?? location.trim(), interests: chosen }));
      setReady(true);
    } catch { setError('Could not save your preferences. Please try again.'); }
    finally { setBusy(false); }
  };
  const toggle = (v: string) => setChosen(old => old.includes(v) ? old.filter(x => x !== v) : [...old, v]);
  return <SafeAreaView style={[s.safe, { backgroundColor: c.background }]}>
    <View style={[s.header, { borderColor: c.divider }]}>
      <TouchableOpacity onPress={ready ? () => setReady(false) : onComplete} accessibilityRole="button" accessibilityLabel="Go back" style={s.iconButton}>
        <MaterialIcons name="arrow-back" size={24} color={c.onSurface} /></TouchableOpacity>
      <Text accessibilityRole="header" style={[typography.labelLg, s.flex, { color: c.onSurface }]}>{ready ? 'Workspace ready' : 'Final step'}</Text>
      {!ready && <TouchableOpacity onPress={() => setReady(true)} accessibilityRole="button" accessibilityLabel="Skip profile setup" style={s.textButton}>
        <Text style={[typography.labelMd, { color: c.primary }]}>Skip</Text></TouchableOpacity>}
    </View>
    {ready ? <View style={s.ready}>
      <MaterialIcons name="verified" size={54} color={c.primary} />
      <Text style={[typography.headlineMd, { color: c.onSurface }]}>You’re ready to trade{name ? ', ' + name.split(' ')[0] : ''}!</Text>
      <Text style={[typography.bodyMd, { color: c.onSurfaceVariant }]}>Explore the marketplace and source products from sellers.</Text>
      <View style={[s.info, { backgroundColor: c.field }]}>
        <Text style={[typography.labelMd, { color: c.onSurfaceVariant }]}>Default delivery address</Text>
        <Text style={[typography.titleMd, { color: c.onSurface }]}>{pin?.formatted_address || location || 'Not selected'}</Text>
        <Text style={[typography.labelMd, { color: c.onSurfaceVariant }]}>Interests</Text>
        <Text style={[typography.bodyMd, { color: c.onSurface }]}>{chosen.join(' · ') || 'Not selected'}</Text>
      </View>
      <TouchableOpacity onPress={onComplete} accessibilityRole="button" style={[s.cta, s.row, { backgroundColor: c.primaryContainer }]}>
        <Text style={[typography.labelLg, { color: c.onPrimaryContainer }]}>Explore Marketplace</Text>
        <MaterialIcons name="arrow-forward" size={18} color={c.onPrimaryContainer} /></TouchableOpacity>
      <TouchableOpacity onPress={onBusiness} accessibilityRole="button" style={[s.cta, { borderColor: c.divider, borderWidth: 1 }]}>
        <Text style={[typography.labelLg, { color: c.onSurface }]}>Open Business Hub</Text></TouchableOpacity>
    </View> : <ScrollView contentContainerStyle={s.body} keyboardShouldPersistTaps="handled">
      <Text style={[typography.headlineMd, { color: c.onSurface }]}>Set up your profile</Text>
      <Text style={[typography.bodyMd, { color: c.onSurfaceVariant }]}>Help local sellers know where to reach you.</Text>
      <View style={s.field}><Text style={[typography.labelLg, { color: c.onSurface }]}>Full name or business name</Text>
        <TextInput value={name} onChangeText={(v) => { setName(v); if (error) setError(''); }} placeholder="Full name or business name"
          accessibilityLabel="Full name or business name" autoComplete="name" textContentType="name" returnKeyType="done"
          placeholderTextColor={c.outline} style={[s.input, typography.bodyLg, { color: c.onSurface, backgroundColor: c.field, borderColor: error && !name.trim() ? c.error : c.divider }]} /></View>
      <LocationPicker
        label="Default delivery address"
        value={pin}
        onChange={setPin}
        manualAddress={location}
        onManualAddress={setLocation}
      />
      {!!user?.phone && <View style={s.field}><Text style={[typography.labelLg, { color: c.onSurface }]}>WhatsApp / Phone number</Text>
        <Text style={[typography.bodyMd, { color: c.onSurfaceVariant }]}>{user.phone}</Text></View>}
      <Text style={[typography.labelLg, { color: c.onSurface }]}>Categories you care about</Text>
      <View style={s.chips}>{interests.map(v => <TouchableOpacity key={v} onPress={() => toggle(v)}
        accessibilityRole="checkbox" accessibilityState={{ checked: chosen.includes(v) }}
        style={[s.chip, { borderColor: c.divider, backgroundColor: chosen.includes(v) ? c.primaryContainer : c.field }]}>
        <Text style={[typography.labelMd, { color: chosen.includes(v) ? c.onPrimaryContainer : c.onSurface }]}>{v}</Text></TouchableOpacity>)}</View>
      <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>Market preferences are saved on this device.</Text>
      {!!error && <View style={[s.row, s.errorBox, { backgroundColor: c.errorContainer }]} accessibilityLiveRegion="polite" accessibilityRole="alert">
        <MaterialIcons name="error-outline" size={18} color={c.onErrorContainer} />
        <Text style={[typography.bodySm, s.flex, { color: c.onErrorContainer }]}>{error}</Text></View>}
      <TouchableOpacity disabled={busy} onPress={save} accessibilityRole="button" accessibilityState={{ disabled: busy, busy }}
        style={[s.cta, s.row, { backgroundColor: c.primaryContainer, opacity: busy ? 0.7 : 1 }]}>
        {busy && <ActivityIndicator size="small" color={c.onPrimaryContainer} />}
        <Text style={[typography.labelLg, { color: c.onPrimaryContainer }]}>{busy ? 'Saving…' : 'Save & Finish'}</Text></TouchableOpacity>
    </ScrollView>}
  </SafeAreaView>;
}
const s = StyleSheet.create({
  iconButton: { width: 44, height: 44, alignItems: 'center', justifyContent: 'center' },
  textButton: { minHeight: 44, paddingHorizontal: 8, justifyContent: 'center' },
  row: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  errorBox: { padding: 12, borderRadius: 10 },
  safe: { flex: 1 }, flex: { flex: 1 }, header: { minHeight: 58, flexDirection: 'row', alignItems: 'center', gap: 8, paddingHorizontal: 8, borderBottomWidth: StyleSheet.hairlineWidth },
  body: { padding: 18, gap: 14, width: '100%', maxWidth: 620, alignSelf: 'center' }, field: { gap: 6 },
  input: { borderWidth: 1, borderRadius: 12, paddingHorizontal: 14, minHeight: 48 }, chips: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  chip: { borderWidth: 1, paddingHorizontal: 14, minHeight: 40, justifyContent: 'center', borderRadius: 999 },
  cta: { minHeight: 48, borderRadius: 12, alignItems: 'center', justifyContent: 'center', padding: 12 },
  ready: { flex: 1, justifyContent: 'center', gap: 14, padding: 24 }, info: { padding: 16, borderRadius: 10, gap: 6 },
});

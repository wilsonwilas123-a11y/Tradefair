import React, { useState } from 'react';
import { KeyboardAvoidingView, Platform, ScrollView, StyleSheet, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { MaterialIcons } from '@expo/vector-icons';
import { businessCategories } from '@constants/business-data';
import { typography, useTradeFairColors } from '@theme';
import { TradeFairMark } from './auth/AuthShared';
import type { BusinessSetupFormData } from '../types/design-system.types';

interface Props {
  onContinue: (data: BusinessSetupFormData) => void | Promise<void>;
  onComplete: () => void;
  onSkip: () => void;
}
type Model = BusinessSetupFormData['businessType'];

export const BusinessSetupScreen: React.FC<Props> = ({ onContinue, onComplete, onSkip }) => {
  const c = useTradeFairColors();
  const [name, setName] = useState('');
  const [category, setCategory] = useState('');
  const [model, setModel] = useState<Model>('');
  const [location, setLocation] = useState('');
  const [team, setTeam] = useState('1–5 staff');
  const [saving, setSaving] = useState(false);
  const [ready, setReady] = useState(false);
  const [error, setError] = useState('');
  const save = async () => {
    if (name.trim().length < 2 || !category || !model || !location.trim()) {
      setError('Add your business name, category, selling model and main branch location.');
      return;
    }
    setSaving(true); setError('');
    try {
      await onContinue({ businessName: name.trim(), category, businessType: model, country: 'NG', state: 'Lagos',
        city: location.trim(), currency: 'NGN', timezone: 'Africa/Lagos', hasEmployees: team !== '1–5 staff' ? true : undefined });
      setReady(true);
    } catch (e: any) { setError(e?.message || 'Could not save your workspace. Please try again.'); }
    finally { setSaving(false); }
  };
  const chip = (label: string, selected: boolean, onPress: () => void) =>
    <TouchableOpacity key={label} onPress={() => { onPress(); setError(''); }} accessibilityRole="radio" accessibilityState={{ checked: selected }}
      style={[s.chip, { borderColor: selected ? c.primary : c.divider, backgroundColor: selected ? c.primaryContainer : c.field }]}>
      <Text style={[typography.labelMd, { color: selected ? c.onPrimaryContainer : c.onSurface }]}>{label}</Text>
    </TouchableOpacity>;
  return <SafeAreaView style={[s.safe, { backgroundColor: c.background }]}>
    <View style={[s.header, { borderColor: c.divider }]}>
      <TouchableOpacity onPress={onSkip} accessibilityLabel="Exit business setup" style={s.headerButton}>
        <MaterialIcons name="arrow-back" size={22} color={c.onSurface} />
      </TouchableOpacity>
      <TradeFairMark size={30} />
      <Text style={[typography.labelLg, s.flex, { color: c.onSurface }]}>{ready ? 'Workspace ready' : 'Step 2 of 3 · Merchant'}</Text>
      {!ready && <TouchableOpacity onPress={onSkip}><Text style={[typography.labelMd, { color: c.primary }]}>Skip</Text></TouchableOpacity>}
    </View>
    {ready ? <View style={s.ready}>
      <MaterialIcons name="verified" size={50} color={c.primary} />
      <Text style={[typography.headlineMd, { color: c.onSurface }]}>Your business workspace is ready</Text>
      <Text style={[typography.bodyMd, { color: c.onSurfaceVariant }]}>{name.trim()} is ready for inventory, sales and storefront management.</Text>
      <TouchableOpacity style={[s.cta, { backgroundColor: c.primaryContainer }]} onPress={onComplete}>
        <Text style={[typography.labelLg, { color: c.onPrimaryContainer }]}>Open Business Hub</Text>
      </TouchableOpacity>
    </View> : <KeyboardAvoidingView style={s.safe} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <ScrollView contentContainerStyle={s.body} keyboardShouldPersistTaps="handled">
        <Text accessibilityRole="header" style={[typography.headlineMd, { color: c.onSurface }]}>Set up your business</Text>
        <Text style={[typography.bodyMd, { color: c.onSurfaceVariant }]}>Configure your storefront details and operating model for Lagos & nationwide buyers.</Text>
        <Text style={[typography.labelLg, { color: c.onSurface }]}>Business / Storefront name</Text>
        <View style={[s.inputBox, { backgroundColor: c.field, borderColor: c.divider }]}>
          <MaterialIcons name="storefront" size={21} color={c.onSurfaceVariant} />
          <TextInput value={name} onChangeText={setName} placeholder="e.g. Lekki Roasters" placeholderTextColor={c.outline} style={[s.input, { color: c.onSurface }]} />
        </View>
        <Text style={[typography.labelLg, { color: c.onSurface }]}>Business category</Text>
        <View style={s.chips}>{businessCategories.map(item => chip(item.label, category === item.id, () => setCategory(item.id)))}</View>
        <Text style={[typography.labelLg, { color: c.onSurface }]}>How do you sell?</Text>
        <View style={s.chips}>{([['retailer', 'Retail'], ['wholesaler', 'Wholesale'], ['both', 'Both']] as const).map(([value, label]) =>
          chip(label, model === value, () => setModel(value)))}</View>
        <Text style={[typography.labelLg, { color: c.onSurface }]}>Main branch location</Text>
        <View style={[s.inputBox, { backgroundColor: c.field, borderColor: c.divider }]}>
          <MaterialIcons name="location-on" size={21} color={c.onSurfaceVariant} />
          <TextInput value={location} onChangeText={setLocation} placeholder="e.g. Ikeja, Lagos" placeholderTextColor={c.outline} style={[s.input, { color: c.onSurface }]} />
        </View>
        <Text style={[typography.labelLg, { color: c.onSurface }]}>Team size</Text>
        <View style={s.chips}>{['1–5 staff', '6–20 staff', '20+ staff'].map(v => chip(v, team === v, () => setTeam(v)))}</View>
        {!!error && <Text style={{ color: c.error }}>{error}</Text>}
        <TouchableOpacity disabled={saving} onPress={save} style={[s.cta, { backgroundColor: c.primaryContainer, opacity: saving ? 0.6 : 1 }]}>
          <Text style={[typography.labelLg, { color: c.onPrimaryContainer }]}>{saving ? 'Saving…' : 'Launch Storefront'}</Text>
          <MaterialIcons name="arrow-forward" size={20} color={c.onPrimaryContainer} />
        </TouchableOpacity>
      </ScrollView>
    </KeyboardAvoidingView>}
  </SafeAreaView>;
};
const s = StyleSheet.create({
  safe: { flex: 1 }, flex: { flex: 1 }, header: { flexDirection: 'row', alignItems: 'center', gap: 10, paddingHorizontal: 16, minHeight: 58, borderBottomWidth: StyleSheet.hairlineWidth },
  headerButton: { minWidth: 36, minHeight: 44, justifyContent: 'center' },
  body: { width: '100%', maxWidth: 620, alignSelf: 'center', padding: 18, gap: 13, paddingBottom: 28 },
  inputBox: { minHeight: 48, borderWidth: 1, borderRadius: 10, flexDirection: 'row', alignItems: 'center', gap: 8, paddingHorizontal: 12 },
  input: { flex: 1, fontSize: 15, paddingVertical: 10 }, chips: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  chip: { borderWidth: 1, borderRadius: 18, paddingHorizontal: 12, paddingVertical: 8 },
  cta: { minHeight: 48, padding: 12, borderRadius: 8, flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 8, marginTop: 10 },
  ready: { flex: 1, padding: 24, justifyContent: 'center', gap: 12 },
});

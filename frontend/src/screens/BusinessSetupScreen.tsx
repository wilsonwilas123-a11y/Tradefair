/**
 * Business setup — step 2 of 3.
 *
 * What changed from the previous version, and why it was worth changing:
 *
 * - The state was **hardcoded to Lagos** while the form claimed a nationwide business, and the location
 *   was one free-text box. A trader in Ibadan got a Lagos business record, and nothing downstream could
 *   use the location: the market screens filter `state` as an exact string, and a delivery or a buyer's
 *   map needs more than a free line.
 * - Location is now **state → LGA / area → shop position → the name of that market or street**. The
 *   position question is the load-bearing one: most Nigerian markets are in no mapping service, so a map
 *   pin would fail more often than it works, whereas "Inside Computer Village, Line 4" is how the shop
 *   is actually found. The free-text `address` remains for anyone who prefers it.
 * - Staff is a **choice that includes "Just me (No staff)"**. The old screen offered only team sizes,
 *   which told a one-person shop that it was doing setup wrong.
 *
 * The market and street boxes complete from what other traders already entered, so the list grows with
 * use instead of depending on a dataset someone has to maintain.
 */
import React, { useMemo, useState } from 'react';
import { KeyboardAvoidingView, Platform, ScrollView, StyleSheet, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { SafeAreaView, useSafeAreaInsets } from 'react-native-safe-area-context';
import { MaterialIcons } from '@expo/vector-icons';
import {
  businessCategories, countries, getStatesByCountry, lgaOptionsFor, shopPositions, shopPositionById, staffOptions,
} from '@constants/business-data';
import { typography, useTradeFairColors } from '@theme';
import { SelectField } from '../components/common/SelectField';
import { ShopLocationField } from '../components/common/ShopLocationField';
import { TradeFairMark } from './auth/AuthShared';
import type { BusinessSetupFormData } from '../types/design-system.types';
import { LocationPicker } from '../maps/LocationPicker';
import type { SavedLocation } from '../maps/html';

interface Props {
  onContinue: (data: BusinessSetupFormData) => void | Promise<void>;
  onComplete: () => void;
  onSkip: () => void;
}
type Model = BusinessSetupFormData['businessType'];
type Position = NonNullable<BusinessSetupFormData['shopPosition']>;

const STEP = 2;
const STEPS = 3;

export const BusinessSetupScreen: React.FC<Props> = ({ onContinue, onComplete, onSkip }) => {
  const c = useTradeFairColors();
  const insets = useSafeAreaInsets();
  const s = useMemo(() => makeStyles(c), [c]);
  const [country, setCountry] = useState('NG');
  // Country drives the state list, the LGA/area suggestions, and the currency/timezone sent to the backend.
  const countryOptions = useMemo(() => countries.map((c) => ({ label: c.name, value: c.code })), []);
  const states = useMemo(
    () => (country ? getStatesByCountry(country).map((state) => ({ label: state.name, value: state.code })) : []),
    [country],
  );
  const countryConfig: Record<string, { currency: string; timezone: string }> = {
    NG: { currency: 'NGN', timezone: 'Africa/Lagos' },
    GH: { currency: 'GHS', timezone: 'Africa/Accra' },
    KE: { currency: 'KES', timezone: 'Africa/Nairobi' },
  };
  const categories = useMemo(() => businessCategories.map((item) => ({ label: item.label, value: item.id })), []);
  const staff = useMemo(() => staffOptions.map((item) => ({ label: item.label, value: item.id })), []);

  const [name, setName] = useState('');
  const [category, setCategory] = useState('');
  const [model, setModel] = useState<Model>('');
  const [state, setState] = useState('');
  const [lga, setLga] = useState('');
  const [position, setPosition] = useState<Position | ''>('');
  const [marketName, setMarketName] = useState('');
  const [streetName, setStreetName] = useState('');
  const [lineBlock, setLineBlock] = useState('');
  const [staffBand, setStaffBand] = useState('none');
  // Optional shop pin for riders/buyers on the map. The market/street text
  // above stays the human directions; the pin only says where on the map.
  const [pin, setPin] = useState<SavedLocation | null>(null);
  const [saving, setSaving] = useState(false);
  const [ready, setReady] = useState(false);
  const [error, setError] = useState('');

  const chosen = shopPositionById(position);
  const lgas = lgaOptionsFor(state);
  const siteValue = chosen?.kind === 'market' ? marketName : streetName;
  const setSiteValue = chosen?.kind === 'market' ? setMarketName : setStreetName;

  // Mirrors `normalise_site` in backend/app/modules/businesses/schemas.py. Caught here rather than
  // there so the trader is told while the form is still on screen, instead of after a round trip.
  const validate = (): string => {
    if (name.trim().length < 2) return 'Add your business or storefront name.';
    if (!category) return 'Pick the category that fits closest — buyers search by it.';
    if (!model) return 'Say how you sell: retail, wholesale or both.';
    if (!country) return 'Choose your country.';
    if (!state) return 'Choose your state.';
    if (!lga.trim()) return 'Add your LGA or area.';
    if (!chosen) return 'Choose where the shop sits: inside a market, on a street or along a road.';
    if (!siteValue.trim()) return chosen.kind === 'market'
      ? 'Name the market, so buyers and riders can find you in it.'
      : 'Name the street or road.';
    return '';
  };

  const save = async () => {
    const problem = validate();
    if (problem) { setError(problem); return; }
    const site = shopPositionById(position);
    if (!site) { setError('Choose where the shop sits.'); return; }
    setSaving(true); setError('');
    const staffChoice = staffOptions.find((item) => item.id === staffBand);
    try {
      await onContinue({
        businessName: name.trim(),
        category,
        businessType: model,
        country,
        state,
        city: lga.trim(),
        currency: countryConfig[country]?.currency ?? 'NGN',
        timezone: countryConfig[country]?.timezone ?? 'Africa/Lagos',
        // Re-checked rather than trusted from `validate()`: TypeScript narrows a `const` only inside
        // the block that tested it, and a fallback here would silently send a position the trader
        // never chose. `validate` already refuses this case, so the branch is unreachable in practice.
        shopPosition: site.id,
        marketName: site.kind === 'market' ? marketName.trim() : undefined,
        streetName: site.kind === 'street' ? streetName.trim() : undefined,
        lineBlock: lineBlock.trim() || undefined,
        staffBand,
        hasEmployees: staffChoice?.hasEmployees,
        ...(pin ? { location: pin } : {}),
      });
      setReady(true);
    } catch (e: any) {
      setError(e?.message || 'Could not save your workspace. Please try again.');
    } finally {
      setSaving(false);
    }
  };

  const chip = (label: string, selected: boolean, onPress: () => void, icon?: string) =>
    <TouchableOpacity key={label} onPress={() => { onPress(); setError(''); }} accessibilityRole="radio"
      accessibilityState={{ checked: selected }} style={[s.chip, {
        borderColor: selected ? c.primary : c.divider,
        backgroundColor: selected ? c.primaryContainer : c.field,
      }]}>
      {!!icon && <MaterialIcons name={icon as never} size={16} color={selected ? c.onPrimaryContainer : c.onSurfaceVariant} />}
      <Text style={[typography.labelMd, { color: selected ? c.onPrimaryContainer : c.onSurface }]}>{label}</Text>
    </TouchableOpacity>;

  return <SafeAreaView style={[s.safe, { backgroundColor: c.background }]}>
    {/* Shared onboarding step header: TradeFair mark + step label, save/exit, progress bar. */}
    <View>
      <View style={[s.header, { borderColor: c.divider, paddingTop: insets.top }]}>
        <View style={s.headerLeft}>
          <View style={[s.logoMark, { backgroundColor: c.primary }]}>
            <MaterialIcons name="storefront" size={16} color={c.onPrimary} />
          </View>
          <Text style={[typography.labelMd, s.stepLabel, { color: c.onSurface }]} numberOfLines={1}>
            {ready ? 'Workspace ready' : `Step ${STEP} of ${STEPS} · Merchant`}
          </Text>
        </View>
        {!ready && <TouchableOpacity onPress={onSkip} accessibilityRole="button" accessibilityLabel="Skip setup"
          style={[s.skipButton, { borderColor: c.divider }]} hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}>
          <Text style={[typography.labelMd, { color: c.onSurfaceVariant }]}>Skip</Text>
        </TouchableOpacity>}
        {ready && <View style={s.headerButton} />}
      </View>
      {!ready && (
        <View style={[s.progressTrack, { backgroundColor: c.surfaceContainer }]} accessibilityElementsHidden>
          <View style={[s.progressFill, { backgroundColor: c.primary, width: `${(STEP / STEPS) * 100}%` }]} />
        </View>
      )}
    </View>

    {ready ? <View style={s.ready}>
      <MaterialIcons name="verified" size={50} color={c.primary} />
      <Text style={[typography.headlineMd, { color: c.onSurface }]}>Your business workspace is ready</Text>
      <Text style={[typography.bodyMd, { color: c.onSurfaceVariant }]}>
        {name.trim()} is set up for inventory, sales and storefront management
        {chosen ? ` · ${chosen.label.toLowerCase()}` : ''}.
      </Text>
      <TouchableOpacity style={[s.cta, { backgroundColor: c.primaryContainer }]} onPress={onComplete} accessibilityRole="button">
        <Text style={[typography.labelLg, { color: c.onPrimaryContainer }]}>Open Business Hub</Text>
      </TouchableOpacity>
    </View> : <KeyboardAvoidingView style={s.safe} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <ScrollView contentContainerStyle={s.body} keyboardShouldPersistTaps="handled">
        <Text accessibilityRole="header" style={[typography.headlineMd, { color: c.onSurface }]}>Set up your business</Text>
        <Text style={[typography.bodyMd, { color: c.onSurfaceVariant }]}>
          Configure your storefront details and operating model for Lagos & nationwide buyers.
        </Text>

        <Text style={[typography.labelLg, { color: c.onSurface }]}>Business / Storefront name *</Text>
        <View style={[s.inputBox, { backgroundColor: c.field, borderColor: c.divider }]}>
          <MaterialIcons name="storefront" size={21} color={c.onSurfaceVariant} />
          <TextInput value={name} onChangeText={setName} placeholder="e.g. Lekki Roasters"
            placeholderTextColor={c.outline} style={[s.input, { color: c.onSurface }]}
            accessibilityLabel="Business or storefront name" />
        </View>

        <SelectField label="Business category" value={category} options={categories} onValueChange={setCategory}
          placeholder="Select your category" sheetTitle="Business category" required
          helper="Buyers searching the marketplace filter on this." />

        <Text style={[typography.labelLg, { color: c.onSurface }]}>How do you sell?</Text>
        <View style={s.chips}>{([['retailer', 'Retail'], ['wholesaler', 'Wholesale'], ['both', 'Both']] as const).map(([value, label]) =>
          chip(label, model === value, () => setModel(value)))}</View>

        <SelectField label="Country" value={country} options={countryOptions} placeholder="Select country"
          sheetTitle="Country" required
          onValueChange={(next) => { setCountry(next); setState(''); setLga(''); }} />

        <SelectField label="State" value={state} options={states} placeholder={country ? 'Select state' : 'Pick a country first'}
          sheetTitle="State" required
          helper={!country ? 'Choose your country to see its states and regions.' : undefined}
          onValueChange={(next) => { setState(next); setLga(''); }} />

        <ShopLocationField label="LGA / Area" value={lga} onChangeText={setLga} kind="area"
          state={state || undefined} localOptions={lgas} placeholder={state ? 'e.g. Ikeja' : 'Pick a state first'}
          required helper={lgas.length ? `Lists the ${lgas.length} areas in ${state}, or type your own.`
            : `${state || 'This area'} has no list yet — type the LGA or area you are known by.`} />

        <Text style={[typography.labelLg, { color: c.onSurface }]}>Shop position *</Text>
        <View style={s.chips}>{shopPositions.map((option) =>
          chip(option.label, position === option.id, () => setPosition(option.id), option.icon))}</View>

        {chosen && (
          <>
            <ShopLocationField label={chosen.siteLabel} value={siteValue} onChangeText={setSiteValue}
              kind={chosen.kind} state={state || undefined} placeholder={chosen.sitePlaceholder} required
              helper="Shows existing TradeFair locations starting with your text, or type a new one." />
            <Text style={[typography.labelLg, { color: c.onSurface }]}>
              {chosen.kind === 'market' ? 'Line / Block & Shop No.' : 'Shop number or nearest landmark'}
            </Text>
            <View style={[s.inputBox, { backgroundColor: c.field, borderColor: c.divider }]}>
              <MaterialIcons name="tag" size={20} color={c.onSurfaceVariant} />
              <TextInput value={lineBlock} onChangeText={setLineBlock}
                placeholder={chosen.kind === 'market' ? 'e.g. Line 4, Shop B12' : 'e.g. Opposite Total filling station'}
                placeholderTextColor={c.outline} style={[s.input, { color: c.onSurface }]}
                accessibilityLabel={chosen.kind === 'market' ? 'Line, block and shop number' : 'Shop number or nearest landmark'} />
            </View>
          </>
        )}

        <LocationPicker
          label="Pin your shop on the map (optional)"
          value={pin}
          onChange={setPin}
        />
        <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>
          Helps buyers and riders find you. Inside a big market the pin may only land at the gate —
          your Line/Block directions above still matter.
        </Text>

        <View style={[s.rule, { backgroundColor: c.divider }]} />
        <SelectField label="Staff" value={staffBand} options={staff} onValueChange={setStaffBand}
          sheetTitle="Staff" placeholder="Just me (No staff)"
          helper="Optional. You can add staff later — hiring someone updates this for you." />

        {!!error && <Text accessibilityLiveRegion="polite" style={[typography.labelMd, { color: c.error }]}>{error}</Text>}
        <TouchableOpacity disabled={saving} onPress={save} style={[s.cta, { backgroundColor: c.primaryContainer, opacity: saving ? 0.6 : 1 }]}
          accessibilityRole="button">
          <Text style={[typography.labelLg, { color: c.onPrimaryContainer }]}>{saving ? 'Saving…' : 'Launch Storefront'}</Text>
          <MaterialIcons name="rocket-launch" size={18} color={c.onPrimaryContainer} />
        </TouchableOpacity>
      </ScrollView>
    </KeyboardAvoidingView>}
  </SafeAreaView>;
};

type Colors = ReturnType<typeof useTradeFairColors>;

function makeStyles(c: Colors) {
  return StyleSheet.create({
    safe: { flex: 1 },
    flex: { flex: 1 },
    center: { textAlign: 'center' },
    header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 10, paddingHorizontal: 16, minHeight: 58, borderBottomWidth: StyleSheet.hairlineWidth },
    headerButton: { minWidth: 44, minHeight: 44, justifyContent: 'center' },
    skipButton: { minWidth: 64, minHeight: 40, paddingHorizontal: 12, borderRadius: 20, alignItems: 'center', justifyContent: 'center', borderWidth: 1, backgroundColor: c.surface },
    headerLeft: { flexDirection: 'row', alignItems: 'center', gap: 10, minWidth: 0 },
    logoMark: { width: 28, height: 28, borderRadius: 8, alignItems: 'center', justifyContent: 'center', flexShrink: 0 },
    stepLabel: { flex: 1, minWidth: 0 },
    progressTrack: { height: 4 },
    progressFill: { height: 4, borderRadius: 2 },
    body: { width: '100%', maxWidth: 620, alignSelf: 'center', padding: 18, gap: 13, paddingBottom: 28 },
    inputBox: { minHeight: 48, borderWidth: 1, borderRadius: 10, flexDirection: 'row', alignItems: 'center', gap: 8, paddingHorizontal: 12 },
    // Transparent: Android draws a thick default box inside `inputBox` otherwise.
    input: { flex: 1, fontSize: 15, paddingVertical: 10, backgroundColor: 'transparent' },
    chips: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
    chip: { borderWidth: 1, borderRadius: 18, paddingHorizontal: 12, paddingVertical: 8, flexDirection: 'row', alignItems: 'center', gap: 6 },
    twoUp: { flexDirection: 'row', gap: 10 },
    twoUpCell: { flex: 1 },
    rule: { height: StyleSheet.hairlineWidth },
    cta: { minHeight: 48, padding: 12, borderRadius: 8, flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 8, marginTop: 10 },
    ready: { flex: 1, padding: 24, justifyContent: 'center', gap: 12 },
  });
}

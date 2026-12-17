import React, { useMemo, useState } from 'react';
import {
  KeyboardAvoidingView,
  Platform,
  Pressable,
  SafeAreaView,
  ScrollView,
  StatusBar,
  StyleSheet,
  Text,
  View,
  useWindowDimensions,
} from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { Input, SelectField } from '@components/common';
import { businessCategories, countries, getStatesByCountry } from '@constants/business-data';
import { colors, fontFamily } from '@theme';
import type { BusinessSetupFormData } from '../types/design-system.types';

type SetupData = BusinessSetupFormData & {
  subcategory: string;
  registrationStatus: string;
  locationMode: 'physical' | 'online';
  city: string;
  postalCode: string;
  serviceArea: string;
  activities: string[];
  phone: string;
  email: string;
  whatsapp: string;
  website: string;
  social: string;
  employeeRange: string;
  branchRange: string;
  sells: string;
  inventory: string;
  supplierFrequency: string;
  currency: string;
  timezone: string;
  dateFormat: string;
  modules: string[];
  storefrontBio: string;
  showCityOnly: boolean;
  showPrices: boolean;
  enableChat: boolean;
};

interface BusinessSetupScreenProps {
  onContinue: (data: BusinessSetupFormData) => void | Promise<void>;
  onComplete: () => void;
  onSkip: () => void;
}

const C = {
  primary: '#005F37', primarySoft: '#E8F4E8', ink: '#181D19', muted: '#4B544D',
  faint: '#778078', line: '#D5DDD6', surface: '#FFFFFF', canvas: '#F7FAF7',
  charcoal: '#181D19', amber: '#B45309', amberSoft: '#FEF3C7',
  success: '#0F7A4A', warning: '#B45309',
};

const moduleOptions = [
  ['inventory', 'Inventory & stock tracking', 'SKUs, low-stock alerts, and stock counts.'],
  ['sales', 'Sales & POS invoicing', 'Receipts, quotes, and customer invoices.'],
  ['expenses', 'Expenses & supplier bills', 'Track purchases, operating costs, and profit.'],
  ['customers', 'Customer & credit ledger', 'Manage buyer profiles and balances due.'],
  ['team', 'Team & branch permissions', 'Add staff and manage their access.'],
  ['storefront', 'Public social storefront', 'Showcase products on TradeFair Marketplace.'],
] as const;

const activityOptions = [
  'Physical storefront', 'Online business', 'Wholesale supplier', 'Retail seller',
  'Manufacturer or producer', 'Distributor', 'Service provider', 'Both online and physical',
];

function ChoiceChip({ label, selected, onPress }: { label: string; selected: boolean; onPress: () => void }) {
  return (
    <Pressable onPress={onPress} style={[styles.choiceChip, selected && styles.choiceChipSelected]} accessibilityRole="checkbox" accessibilityState={{ checked: selected }}>
      {selected && <Ionicons name="checkmark" size={14} color={C.primary} />}
      <Text style={[styles.choiceChipText, selected && styles.choiceChipTextSelected]}>{label}</Text>
    </Pressable>
  );
}

function SelectCard({ title, description, selected, onPress, icon }: {
  title: string; description?: string; selected: boolean; onPress: () => void; icon?: keyof typeof Ionicons.glyphMap;
}) {
  return (
    <Pressable onPress={onPress} style={[styles.selectCard, selected && styles.selectCardSelected]} accessibilityRole="radio" accessibilityState={{ selected }}>
      {icon && <Ionicons name={icon} size={20} color={selected ? C.primary : C.muted} />}
      <View style={styles.selectCardCopy}>
        <Text style={styles.selectCardTitle}>{title}</Text>
        {!!description && <Text style={styles.selectCardDescription}>{description}</Text>}
      </View>
      <View style={[styles.radio, selected && styles.radioSelected]}>{selected && <View style={styles.radioDot} />}</View>
    </Pressable>
  );
}

export const BusinessSetupScreen: React.FC<BusinessSetupScreenProps> = ({ onContinue, onComplete, onSkip }) => {
  const { width: windowWidth, height: windowHeight } = useWindowDimensions();
  const horizontalInset = windowWidth < 360 ? 16 : windowWidth >= 700 ? 32 : 22;
  const contentMaxWidth = windowWidth >= 700 ? 620 : 560;
  const compactHeight = windowHeight < 650;
  const [step, setStep] = useState(1);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [data, setData] = useState<SetupData>({
    businessName: '', category: '', businessType: '', country: 'NG', state: 'Lagos',
    description: '', subcategory: '', registrationStatus: '', locationMode: 'physical', city: '',
    postalCode: '', address: '', serviceArea: '', activities: [], phone: '', email: '', whatsapp: '',
    website: '', social: '', employeeRange: '', branchRange: '', sells: '', inventory: '',
    supplierFrequency: '', currency: 'NGN', timezone: 'Africa/Lagos', dateFormat: 'DD/MM/YYYY',
    modules: ['inventory', 'sales', 'expenses', 'customers'], storefrontBio: '', showCityOnly: true,
    showPrices: false, enableChat: true,
  });

  const states = useMemo(() => getStatesByCountry(data.country), [data.country]);
  const setField = <K extends keyof SetupData>(key: K, value: SetupData[K]) => {
    setData((current) => ({ ...current, [key]: value }));
    setError('');
  };
  const toggleListValue = (key: 'activities' | 'modules', value: string) => {
    setData((current) => ({
      ...current,
      [key]: current[key].includes(value)
        ? current[key].filter((item) => item !== value)
        : [...current[key], value],
    }));
    setError('');
  };

  const validateStep = (): boolean => {
    if (step === 2 && (data.businessName.trim().length < 2 || !data.category || !data.businessType)) {
      setError('Add your business name, category, and marketplace type to continue.');
      return false;
    }
    if (step === 3 && !data.country) {
      setError('Choose the country where your business operates.');
      return false;
    }
    if (step === 4 && data.activities.length === 0) {
      setError('Choose at least one way your business operates.');
      return false;
    }
    if (step === 5 && data.email && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(data.email.trim())) {
      setError('Enter a valid email address or leave it blank.');
      return false;
    }
    return true;
  };

  const moveForward = async () => {
    if (step < 9) {
      if (validateStep()) setStep((current) => current + 1);
      return;
    }
    if (step === 9) {
      setSaving(true);
      setError('');
      try {
        await onContinue({
          businessName: data.businessName.trim(), category: data.category,
          businessType: data.businessType, country: data.country, state: data.state,
          description: data.description?.trim() || undefined,
          city: data.city.trim() || undefined,
          address: data.locationMode === 'physical' ? data.address?.trim() || undefined : undefined,
          phone: data.phone.trim() || undefined,
          email: data.email.trim().toLowerCase() || undefined,
          currency: data.currency, timezone: data.timezone,
          hasEmployees: data.employeeRange !== 'Just me' && !!data.employeeRange,
          hasMultipleBranches: data.branchRange !== '1 location' && !!data.branchRange,
        });
        setStep(10);
      } catch (caught: any) {
        setError(caught?.message || 'We could not save your business yet. Please try again.');
      } finally {
        setSaving(false);
      }
    }
  };

  const back = () => {
    setError('');
    setStep((current) => Math.max(1, current - 1));
  };

  const renderStep = () => {
    switch (step) {
      case 1:
        return <>
          <View style={styles.introMark}><Ionicons name="storefront-outline" size={30} color={C.primary} /></View>
          <Text style={styles.eyebrow}>TRADEFAIR FOR BUSINESS</Text>
          <Text style={styles.pageTitle}>Set up your business workspace</Text>
          <Text style={styles.pageSubtitle}>A few details help us shape TradeFair around the way you sell.</Text>
          <View style={styles.benefitList}>
            {[
              ['storefront-outline', 'Your public storefront', 'Let customers discover your products and contact you.'],
              ['stats-chart-outline', 'Tools that fit your business', 'Set up inventory, sales, expenses, and reports.'],
              ['chatbubbles-outline', 'Chat and invoices in one place', 'Keep customer conversations beside your records.'],
            ].map(([icon, title, copy]) => <View style={styles.benefit} key={title}>
              <View style={styles.benefitIcon}><Ionicons name={icon as keyof typeof Ionicons.glyphMap} size={20} color={C.primary} /></View>
              <View style={styles.benefitCopy}><Text style={styles.benefitTitle}>{title}</Text><Text style={styles.benefitText}>{copy}</Text></View>
            </View>)}
          </View>
          <View style={styles.noteRow}><Ionicons name="time-outline" size={17} color={C.amber} /><Text style={styles.noteText}>Usually takes about 3 minutes. You can save and finish later.</Text></View>
        </>;
      case 2:
        return <>
          <PageHeading title="Tell us about your business" subtitle="Start with the details customers will recognize." />
          <Input label="Business name" value={data.businessName} onChangeText={(value) => setField('businessName', value)} placeholder="e.g. Nordic Roast Supply" autoCapitalize="words" />
          <Input label="Short description" value={data.description || ''} onChangeText={(value) => setField('description', value)} placeholder="What does your business do?" multiline />
          <FieldLabel>Business category</FieldLabel>
          <View style={styles.chipWrap}>{businessCategories.map((item) => <ChoiceChip key={item.id} label={item.label} selected={data.category === item.id} onPress={() => setField('category', item.id)} />)}</View>
          <Input label="Subcategory (optional)" value={data.subcategory} onChangeText={(value) => setField('subcategory', value)} placeholder="e.g. Organic produce, IT consulting" />
          <FieldLabel>Marketplace type</FieldLabel>
          <View style={styles.cardGroup}>
            {[
              ['retailer', 'Retailer', 'Sell directly to individual customers', 'storefront-outline'],
              ['wholesaler', 'Supplier', 'Supply shops and other businesses', 'cube-outline'],
              ['both', 'Both', 'Serve retail and wholesale customers', 'swap-horizontal-outline'],
            ].map(([value, label, copy, icon]) => <SelectCard key={value} title={label} description={copy} icon={icon as keyof typeof Ionicons.glyphMap} selected={data.businessType === value} onPress={() => setField('businessType', value as SetupData['businessType'])} />)}
          </View>
          <FieldLabel>Registration status</FieldLabel>
          <View style={styles.chipWrap}>{['Registered business', 'In registration', 'Not registered'].map((value) => <ChoiceChip key={value} label={value} selected={data.registrationStatus === value} onPress={() => setField('registrationStatus', value)} />)}</View>
        </>;
      case 3:
        return <>
          <PageHeading title="Where is your business based?" subtitle="Choose the main location customers should associate with your business." />
          <View style={styles.cardGroup}>
            <SelectCard title="Physical address" description="I have a shop, office, or workspace" icon="location-outline" selected={data.locationMode === 'physical'} onPress={() => setField('locationMode', 'physical')} />
            <SelectCard title="Online or service area only" description="I serve customers without a public storefront" icon="globe-outline" selected={data.locationMode === 'online'} onPress={() => setField('locationMode', 'online')} />
          </View>
          <SelectField label="Country" value={data.country} options={countries.map((item) => ({ label: item.name, value: item.code }))} onValueChange={(value) => { setField('country', value); setField('state', getStatesByCountry(value)[0]?.code || ''); }} />
          <SelectField label="State / region" value={data.state} options={states.map((item) => ({ label: item.name, value: item.code }))} onValueChange={(value) => setField('state', value)} />
          <Input label="City or town" value={data.city} onChangeText={(value) => setField('city', value)} placeholder="e.g. Ikeja" />
          {data.locationMode === 'physical' ? <>
            <Input label="Street address" value={data.address || ''} onChangeText={(value) => setField('address', value)} placeholder="Street, building, or shop number" />
            <Input label="Postal code (optional)" value={data.postalCode} onChangeText={(value) => setField('postalCode', value)} placeholder="Postal / ZIP code" />
          </> : <Input label="Service area" value={data.serviceArea} onChangeText={(value) => setField('serviceArea', value)} placeholder="e.g. Lagos Island, Nationwide" />}
          <View style={styles.privacyNote}><Ionicons name="shield-checkmark-outline" size={17} color={C.primary} /><Text style={styles.noteText}>You can show only your city and country on your public storefront.</Text></View>
        </>;
      case 4:
        return <>
          <PageHeading title="How does your business operate?" subtitle="Choose all the ways customers can buy from you." />
          <View style={styles.chipWrap}>{activityOptions.map((value) => <ChoiceChip key={value} label={value} selected={data.activities.includes(value)} onPress={() => toggleListValue('activities', value)} />)}</View>
          <FieldLabel>Marketplace classification</FieldLabel>
          <View style={styles.segmentRow}>{[
            ['wholesaler', 'Supplier'], ['retailer', 'Retailer'], ['both', 'Both'],
          ].map(([value, label]) => <Pressable key={value} onPress={() => setField('businessType', value as SetupData['businessType'])} style={[styles.segment, data.businessType === value && styles.segmentSelected]}><Text style={[styles.segmentText, data.businessType === value && styles.segmentTextSelected]}>{label}</Text></Pressable>)}</View>
          <View style={styles.privacyNote}><Ionicons name="information-circle-outline" size={18} color={C.primary} /><Text style={styles.noteText}>This helps TradeFair show your business to the right buyers and suppliers.</Text></View>
        </>;
      case 5:
        return <>
          <PageHeading title="Business contact details" subtitle="These details help customers reach you. You can leave any field blank." />
          <Input label="Business phone number" value={data.phone || ''} onChangeText={(value) => setField('phone', value)} placeholder="+234 803 000 0000" keyboardType="phone-pad" />
          <Input label="Business email" value={data.email || ''} onChangeText={(value) => setField('email', value)} placeholder="hello@yourbusiness.ng" keyboardType="email-address" autoCapitalize="none" />
          <Input label="WhatsApp business number" value={data.whatsapp} onChangeText={(value) => setField('whatsapp', value)} placeholder="+234 803 000 0000" keyboardType="phone-pad" />
          <Input label="Website" value={data.website} onChangeText={(value) => setField('website', value)} placeholder="https://yourbusiness.com" autoCapitalize="none" />
          <Input label="Social media handle" value={data.social} onChangeText={(value) => setField('social', value)} placeholder="Instagram, TikTok, or LinkedIn" autoCapitalize="none" />
          <View style={styles.privacyNote}><Ionicons name="lock-closed-outline" size={17} color={C.primary} /><Text style={styles.noteText}>Your phone and email stay private unless you choose to show them on your storefront.</Text></View>
        </>;
      case 6:
        return <>
          <PageHeading title="Size & daily operations" subtitle="A quick picture helps us prepare the right tools." />
          <FieldLabel>How many employees work here?</FieldLabel>
          <View style={styles.chipWrap}>{['Just me', '2–10', '11–50', '50+'].map((v) => <ChoiceChip key={v} label={v} selected={data.employeeRange === v} onPress={() => setField('employeeRange', v)} />)}</View>
          <FieldLabel>How many branches or locations?</FieldLabel>
          <View style={styles.chipWrap}>{['1 location', '2–5 branches', '6+ branches'].map((v) => <ChoiceChip key={v} label={v} selected={data.branchRange === v} onPress={() => setField('branchRange', v)} />)}</View>
          <FieldLabel>What do you sell?</FieldLabel>
          <View style={styles.segmentRow}>{['Products', 'Services', 'Both'].map((v) => <Pressable key={v} onPress={() => setField('sells', v)} style={[styles.segment, data.sells === v && styles.segmentSelected]}><Text style={[styles.segmentText, data.sells === v && styles.segmentTextSelected]}>{v}</Text></Pressable>)}</View>
          <FieldLabel>Do you currently track inventory?</FieldLabel>
          <View style={styles.chipWrap}>{['Yes, track stock', 'Not yet'].map((v) => <ChoiceChip key={v} label={v} selected={data.inventory === v} onPress={() => setField('inventory', v)} />)}</View>
          <FieldLabel>Do you purchase stock from suppliers?</FieldLabel>
          <View style={styles.chipWrap}>{['Regularly', 'Occasionally', 'No'].map((v) => <ChoiceChip key={v} label={v} selected={data.supplierFrequency === v} onPress={() => setField('supplierFrequency', v)} />)}</View>
        </>;
      case 7:
        return <>
          <PageHeading title="Preferences & modules" subtitle="Set your regional defaults and choose the tools you want to see." />
          <SelectField label="Primary business currency" value={data.currency} options={[
            { label: 'NGN (₦) — Nigerian Naira', value: 'NGN' }, { label: 'USD ($) — US Dollar', value: 'USD' },
            { label: 'GBP (£) — British Pound', value: 'GBP' }, { label: 'EUR (€) — Euro', value: 'EUR' }, { label: 'KES (KSh) — Kenyan Shilling', value: 'KES' },
          ]} onValueChange={(value) => setField('currency', value)} />
          <SelectField label="Time zone" value={data.timezone} options={[
            { label: 'Africa/Lagos (UTC+01:00)', value: 'Africa/Lagos' }, { label: 'Africa/Nairobi (UTC+03:00)', value: 'Africa/Nairobi' },
            { label: 'Europe/London (UTC+00:00)', value: 'Europe/London' }, { label: 'America/New_York (UTC−05:00)', value: 'America/New_York' },
          ]} onValueChange={(value) => setField('timezone', value)} />
          <FieldLabel>Date format</FieldLabel><View style={styles.chipWrap}>{['DD/MM/YYYY', 'MM/DD/YYYY', 'YYYY-MM-DD'].map((v) => <ChoiceChip key={v} label={v} selected={data.dateFormat === v} onPress={() => setField('dateFormat', v)} />)}</View>
          <FieldLabel>Active workspace modules</FieldLabel>
          {moduleOptions.map(([value, title, copy]) => <Pressable key={value} style={styles.moduleRow} onPress={() => toggleListValue('modules', value)} accessibilityRole="checkbox" accessibilityState={{ checked: data.modules.includes(value) }}>
            <View style={[styles.checkbox, data.modules.includes(value) && styles.checkboxSelected]}>{data.modules.includes(value) && <Ionicons name="checkmark" size={15} color={C.surface} />}</View>
            <View style={styles.moduleCopy}><Text style={styles.moduleTitle}>{title}</Text><Text style={styles.moduleDescription}>{copy}</Text></View>
          </Pressable>)}
        </>;
      case 8:
        return <>
          <PageHeading title="Preview & configure your storefront" subtitle="Choose what buyers can see when they discover your business." />
          <View style={styles.storePreview}>
            <View style={styles.storeCover}><Ionicons name="image-outline" size={24} color={C.faint} /><Text style={styles.storeCoverText}>Your storefront cover</Text></View>
            <View style={styles.storeIdentity}><View style={styles.storeAvatar}><Ionicons name="storefront-outline" size={22} color={C.primary} /></View><View style={styles.storeIdentityCopy}><Text style={styles.storeName}>{data.businessName || 'Your business'}</Text><Text style={styles.storeMeta}>{[data.city, data.state, data.country].filter(Boolean).join(', ')}</Text></View></View>
            <Text style={styles.storeBio}>{data.storefrontBio || data.description || 'Your business description will appear here.'}</Text>
            <View style={styles.storeActions}><Text style={styles.storeButton}>Contact seller</Text><Text style={styles.storeButton}>Follow</Text></View>
          </View>
          <Input label="Storefront bio" value={data.storefrontBio} onChangeText={(value) => setField('storefrontBio', value.slice(0, 160))} placeholder="Tell buyers what makes your business useful." multiline />
          <ToggleRow title="Show city & country only" description="Keep your exact street address private." value={data.showCityOnly} onChange={() => setField('showCityOnly', !data.showCityOnly)} />
          <ToggleRow title="Display product pricing publicly" description="Let buyers see your prices without asking for a quote." value={data.showPrices} onChange={() => setField('showPrices', !data.showPrices)} />
          <ToggleRow title="Accept inquiries via TradeFair Chat" description="Show a Contact seller button on your storefront." value={data.enableChat} onChange={() => setField('enableChat', !data.enableChat)} />
        </>;
      case 9:
        return <>
          <PageHeading title="Review & confirm" subtitle="Check your details. You can go back to change any section." />
          <ReviewSection title="Business identity" onEdit={() => setStep(2)} lines={[data.businessName || 'Business name not set', businessCategories.find((item) => item.id === data.category)?.label || 'Category not selected', data.description || 'No description added']} />
          <ReviewSection title="Location" onEdit={() => setStep(3)} lines={[[data.city, data.state, countries.find((item) => item.code === data.country)?.name].filter(Boolean).join(', '), data.locationMode === 'physical' ? data.address || 'No street address added' : data.serviceArea || 'Online / service area only']} />
          <ReviewSection title="Operating model" onEdit={() => setStep(4)} lines={[data.businessType === 'wholesaler' ? 'Supplier' : data.businessType === 'both' ? 'Retailer and supplier' : 'Retailer', ...data.activities]} />
          <ReviewSection title="Contact channels" onEdit={() => setStep(5)} lines={[data.phone || 'No business phone added', data.email || 'No business email added']} />
          <ReviewSection title="Daily operations" onEdit={() => setStep(6)} lines={[data.employeeRange || 'Team size not selected', data.branchRange || 'Branch count not selected', data.inventory || 'Inventory preference not selected']} />
          <ReviewSection title="Preferences & modules" onEdit={() => setStep(7)} lines={[`${data.currency} · ${data.timezone}`, `${data.modules.length} modules selected`]} />
          <ReviewSection title="Storefront visibility" onEdit={() => setStep(8)} lines={[data.storefrontBio || data.description || 'No storefront bio added', data.enableChat ? 'TradeFair Chat inquiries enabled' : 'TradeFair Chat inquiries hidden']} />
          <View style={styles.privacyNote}><Ionicons name="shield-checkmark-outline" size={18} color={C.primary} /><Text style={styles.noteText}>Your workspace is private to your team. Public storefront details follow the visibility choices above.</Text></View>
        </>;
      case 10:
        return <View style={styles.completeWrap}>
          <View style={styles.completeBadge}><Ionicons name="checkmark" size={38} color={C.surface} /></View>
          <Text style={styles.eyebrow}>READY TO GO</Text>
          <Text style={[styles.pageTitle, styles.completeTitle]}>Your business workspace is ready</Text>
          <Text style={[styles.pageSubtitle, styles.completeSubtitle]}>We’ve set up a workspace for {data.businessName}. Start with your first sale, stock entry, or customer record.</Text>
          <View style={styles.completeList}>{['Your business profile is saved', 'Your workspace modules are ready', 'You can add products whenever you like'].map((line) => <View style={styles.completeLine} key={line}><Ionicons name="checkmark-circle" size={19} color={C.success} /><Text style={styles.completeLineText}>{line}</Text></View>)}</View>
        </View>;
      default: return null;
    }
  };

  const pageTitle = step === 1 ? 'Welcome to TradeFair' : step === 10 ? 'Workspace ready' : `Step ${step} of 9`;

  return (
    <SafeAreaView style={styles.safeArea}>
      <StatusBar barStyle="dark-content" />
      {step > 1 && step < 10 && <View style={[styles.topBar, { paddingHorizontal: horizontalInset, maxWidth: windowWidth >= 700 ? 700 : undefined, width: '100%', alignSelf: 'center' }]}>
        <Pressable onPress={back} style={styles.backButton} accessibilityRole="button" accessibilityLabel="Go back"><Ionicons name="arrow-back" size={22} color={C.ink} /></Pressable>
        <View style={styles.progressCopy}><Text style={styles.progressLabel}>{pageTitle}</Text><View style={styles.progressTrack}><View style={[styles.progressFill, { width: `${Math.min(100, ((step - 1) / 8) * 100)}%` }]} /></View></View>
        <Pressable onPress={onSkip} style={styles.exitButton}><Text style={styles.exitText}>Save & exit</Text></Pressable>
      </View>}
      <KeyboardAvoidingView style={styles.flex} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        {step === 1 && <View style={[styles.introTop, { paddingHorizontal: horizontalInset, maxWidth: windowWidth >= 700 ? 700 : undefined, width: '100%', alignSelf: 'center' }]}><View style={styles.brandLockup}><View style={styles.brandIcon}><Ionicons name="storefront" size={19} color={C.surface} /></View><Text style={styles.brandWord}>TradeFair</Text><View style={styles.merchantBadge}><Ionicons name="shield-checkmark" size={12} color={C.amber} /><Text style={styles.merchantBadgeText}>Merchant</Text></View></View><Pressable onPress={onSkip}><Text style={styles.exitText}>Save & exit</Text></Pressable></View>}
        <ScrollView contentContainerStyle={[styles.scrollContent, step === 1 && styles.introScroll, step === 10 && styles.completeScroll, { paddingHorizontal: horizontalInset, paddingTop: compactHeight ? 16 : step === 1 ? 20 : 25, paddingBottom: compactHeight ? 20 : 28 }]} keyboardShouldPersistTaps="handled" showsVerticalScrollIndicator={false}>
          <View style={[styles.content, { maxWidth: contentMaxWidth, gap: compactHeight ? 14 : 18 }]}>{renderStep()}</View>
        </ScrollView>
        {step !== 10 && <View style={[styles.bottomBar, { paddingHorizontal: horizontalInset, maxWidth: windowWidth >= 700 ? 700 : undefined, width: '100%', alignSelf: 'center' }]}>
          {!!error && <Text style={styles.errorText}>{error}</Text>}
          {step === 1 ? <Pressable style={styles.primaryButton} onPress={() => setStep(2)}><Text style={styles.primaryButtonText}>Set up my workspace</Text><Ionicons name="arrow-forward" size={18} color={C.surface} /></Pressable>
            : <Pressable style={[styles.primaryButton, saving && styles.buttonDisabled]} onPress={moveForward} disabled={saving}><Text style={styles.primaryButtonText}>{saving ? 'Saving your workspace…' : step === 9 ? 'Create workspace' : 'Continue'}</Text>{!saving && <Ionicons name="arrow-forward" size={18} color={C.surface} />}</Pressable>}
          {step > 1 && <Text style={styles.footerHint}>You can edit these details later in business settings.</Text>}
        </View>}
        {step === 10 && <View style={[styles.bottomBar, { paddingHorizontal: horizontalInset, maxWidth: windowWidth >= 700 ? 700 : undefined, width: '100%', alignSelf: 'center' }]}><Pressable style={styles.primaryButton} onPress={onComplete}><Text style={styles.primaryButtonText}>Open my workspace</Text><Ionicons name="arrow-forward" size={18} color={C.surface} /></Pressable></View>}
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
};

function PageHeading({ title, subtitle }: { title: string; subtitle: string }) {
  return <View style={styles.pageHeading}><Text style={styles.pageTitle}>{title}</Text><Text style={styles.pageSubtitle}>{subtitle}</Text></View>;
}

function FieldLabel({ children }: { children: React.ReactNode }) {
  return <Text style={styles.fieldLabel}>{children}</Text>;
}

function ToggleRow({ title, description, value, onChange }: { title: string; description: string; value: boolean; onChange: () => void }) {
  return <Pressable style={styles.toggleRow} onPress={onChange} accessibilityRole="switch" accessibilityState={{ checked: value }}>
    <View style={styles.toggleCopy}><Text style={styles.moduleTitle}>{title}</Text><Text style={styles.moduleDescription}>{description}</Text></View>
    <View style={[styles.toggleTrack, value && styles.toggleTrackOn]}><View style={[styles.toggleThumb, value && styles.toggleThumbOn]} /></View>
  </Pressable>;
}

function ReviewSection({ title, lines, onEdit }: { title: string; lines: string[]; onEdit: () => void }) {
  return <View style={styles.reviewSection}><View style={styles.reviewHeading}><Text style={styles.reviewTitle}>{title}</Text><Pressable onPress={onEdit}><Text style={styles.editText}>Edit</Text></Pressable></View>{lines.filter(Boolean).map((line, index) => <Text key={`${title}-${index}`} style={styles.reviewLine}>{line}</Text>)}</View>;
}

const styles = StyleSheet.create({
  flex: { flex: 1 }, safeArea: { flex: 1, backgroundColor: C.surface },
  topBar: { minHeight: 70, paddingHorizontal: 20, flexDirection: 'row', alignItems: 'center', gap: 12, borderBottomWidth: 1, borderBottomColor: '#E8ECE8', backgroundColor: C.surface },
  backButton: { width: 38, height: 42, alignItems: 'flex-start', justifyContent: 'center' },
  progressCopy: { flex: 1, gap: 8 }, progressLabel: { color: C.muted, fontFamily: fontFamily.label, fontSize: 11 }, progressTrack: { width: '100%', height: 4, overflow: 'hidden', borderRadius: 4, backgroundColor: '#E8ECE8' }, progressFill: { height: 4, borderRadius: 4, backgroundColor: C.primary },
  exitButton: { paddingVertical: 10, paddingHorizontal: 4 }, exitText: { color: C.muted, fontFamily: fontFamily.label, fontSize: 12 },
  introTop: { minHeight: 60, flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: 22, borderBottomWidth: 1, borderBottomColor: '#E8ECE8' },
  brandLockup: { flexDirection: 'row', alignItems: 'center', gap: 10 }, brandIcon: { width: 36, height: 36, borderRadius: 10, backgroundColor: C.primary, alignItems: 'center', justifyContent: 'center' }, brandWord: { color: C.charcoal, fontFamily: fontFamily.title, fontSize: 17 },
  merchantBadge: { flexDirection: 'row', alignItems: 'center', gap: 4, backgroundColor: C.amberSoft, borderRadius: 999, paddingHorizontal: 9, paddingVertical: 5 }, merchantBadgeText: { color: C.amber, fontFamily: fontFamily.label, fontSize: 10 },
  scrollContent: { flexGrow: 1, paddingHorizontal: 22, paddingTop: 25, paddingBottom: 28 }, introScroll: { justifyContent: 'center', paddingTop: 20 }, completeScroll: { justifyContent: 'center' }, content: { width: '100%', maxWidth: 560, alignSelf: 'center', gap: 18 },
  introMark: { width: 56, height: 56, borderRadius: 17, backgroundColor: C.primarySoft, alignItems: 'center', justifyContent: 'center' },
  eyebrow: { color: C.primary, fontFamily: fontFamily.label, fontSize: 11, letterSpacing: 1.2, marginBottom: -10 },
  pageHeading: { gap: 7, marginBottom: 6 }, pageTitle: { color: C.ink, fontFamily: fontFamily.headline, fontSize: 27, lineHeight: 34, letterSpacing: -0.35 }, pageSubtitle: { color: C.muted, fontFamily: fontFamily.body, fontSize: 14, lineHeight: 21 },
  benefitList: { gap: 15, marginTop: 4 }, benefit: { flexDirection: 'row', alignItems: 'flex-start', gap: 13 }, benefitIcon: { width: 38, height: 38, borderRadius: 11, backgroundColor: C.primarySoft, alignItems: 'center', justifyContent: 'center' }, benefitCopy: { flex: 1, gap: 2, paddingTop: 1 }, benefitTitle: { color: C.ink, fontFamily: fontFamily.title, fontSize: 14 }, benefitText: { color: C.muted, fontFamily: fontFamily.body, fontSize: 12, lineHeight: 18 },
  noteRow: { flexDirection: 'row', alignItems: 'center', gap: 8, marginTop: 5 }, noteText: { flex: 1, color: C.muted, fontFamily: fontFamily.body, fontSize: 12, lineHeight: 18 }, privacyNote: { flexDirection: 'row', alignItems: 'flex-start', gap: 9, backgroundColor: '#F3F8F4', borderRadius: 10, padding: 12, marginTop: 2 },
  fieldLabel: { color: C.ink, fontFamily: fontFamily.label, fontSize: 13, marginBottom: -8 }, chipWrap: { flexDirection: 'row', flexWrap: 'wrap', gap: 9 }, choiceChip: { minHeight: 38, flexDirection: 'row', alignItems: 'center', gap: 6, borderWidth: 1, borderColor: C.line, borderRadius: 9, paddingHorizontal: 12, paddingVertical: 8, backgroundColor: C.surface }, choiceChipSelected: { borderColor: C.primary, backgroundColor: C.primarySoft }, choiceChipText: { color: C.muted, fontFamily: fontFamily.body, fontSize: 12 }, choiceChipTextSelected: { color: C.primary, fontFamily: fontFamily.label },
  cardGroup: { gap: 9 }, selectCard: { minHeight: 61, flexDirection: 'row', alignItems: 'center', gap: 11, borderWidth: 1, borderColor: C.line, borderRadius: 10, paddingHorizontal: 13, paddingVertical: 10, backgroundColor: C.surface }, selectCardSelected: { borderColor: C.primary, backgroundColor: '#F7FBF8' }, selectCardCopy: { flex: 1, gap: 2 }, selectCardTitle: { color: C.ink, fontFamily: fontFamily.label, fontSize: 13 }, selectCardDescription: { color: C.muted, fontFamily: fontFamily.body, fontSize: 11, lineHeight: 16 }, radio: { width: 19, height: 19, borderWidth: 1, borderColor: '#AAB4AC', borderRadius: 12, alignItems: 'center', justifyContent: 'center' }, radioSelected: { borderColor: C.primary }, radioDot: { width: 9, height: 9, borderRadius: 6, backgroundColor: C.primary },
  segmentRow: { flexDirection: 'row', borderWidth: 1, borderColor: C.line, borderRadius: 9, padding: 3, backgroundColor: '#F6F8F6' }, segment: { flex: 1, minHeight: 37, alignItems: 'center', justifyContent: 'center', borderRadius: 7 }, segmentSelected: { backgroundColor: C.primary }, segmentText: { color: C.muted, fontFamily: fontFamily.label, fontSize: 12 }, segmentTextSelected: { color: C.surface },
  moduleRow: { minHeight: 61, flexDirection: 'row', alignItems: 'center', gap: 11, borderBottomWidth: 1, borderBottomColor: '#E8ECE8', paddingVertical: 8 }, checkbox: { width: 19, height: 19, borderRadius: 5, borderWidth: 1, borderColor: '#AAB4AC', alignItems: 'center', justifyContent: 'center' }, checkboxSelected: { borderColor: C.primary, backgroundColor: C.primary }, moduleCopy: { flex: 1, gap: 3 }, moduleTitle: { color: C.ink, fontFamily: fontFamily.label, fontSize: 13 }, moduleDescription: { color: C.muted, fontFamily: fontFamily.body, fontSize: 11, lineHeight: 16 },
  storePreview: { borderWidth: 1, borderColor: C.line, borderRadius: 13, overflow: 'hidden', backgroundColor: C.surface }, storeCover: { minHeight: 90, backgroundColor: '#EEF3EE', alignItems: 'center', justifyContent: 'center', gap: 4 }, storeCoverText: { color: C.faint, fontFamily: fontFamily.body, fontSize: 11 }, storeIdentity: { flexDirection: 'row', alignItems: 'center', gap: 10, padding: 13 }, storeAvatar: { width: 42, height: 42, borderRadius: 12, backgroundColor: C.primarySoft, alignItems: 'center', justifyContent: 'center' }, storeIdentityCopy: { gap: 3 }, storeName: { color: C.ink, fontFamily: fontFamily.title, fontSize: 15 }, storeMeta: { color: C.muted, fontFamily: fontFamily.body, fontSize: 11 }, storeBio: { color: C.muted, fontFamily: fontFamily.body, fontSize: 12, lineHeight: 18, paddingHorizontal: 13, paddingBottom: 12 }, storeActions: { flexDirection: 'row', gap: 8, paddingHorizontal: 13, paddingBottom: 13 }, storeButton: { color: C.primary, fontFamily: fontFamily.label, fontSize: 11, borderWidth: 1, borderColor: C.line, borderRadius: 7, paddingHorizontal: 12, paddingVertical: 8 },
  toggleRow: { flexDirection: 'row', alignItems: 'center', gap: 12, borderBottomWidth: 1, borderBottomColor: '#E8ECE8', paddingVertical: 12 }, toggleCopy: { flex: 1, gap: 3 }, toggleTrack: { width: 43, height: 25, borderRadius: 14, padding: 3, backgroundColor: '#D7DED8', justifyContent: 'center' }, toggleTrackOn: { backgroundColor: C.primary }, toggleThumb: { width: 19, height: 19, borderRadius: 12, backgroundColor: C.surface }, toggleThumbOn: { alignSelf: 'flex-end' },
  reviewSection: { borderWidth: 1, borderColor: C.line, borderRadius: 10, padding: 13, gap: 6 }, reviewHeading: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' }, reviewTitle: { color: C.ink, fontFamily: fontFamily.title, fontSize: 14 }, editText: { color: C.primary, fontFamily: fontFamily.label, fontSize: 12 }, reviewLine: { color: C.muted, fontFamily: fontFamily.body, fontSize: 12, lineHeight: 17 },
  completeWrap: { alignItems: 'center', justifyContent: 'center', gap: 15, paddingVertical: 24 }, completeBadge: { width: 76, height: 76, borderRadius: 24, backgroundColor: C.primary, alignItems: 'center', justifyContent: 'center', marginBottom: 2 }, completeTitle: { textAlign: 'center' }, completeSubtitle: { textAlign: 'center', maxWidth: 320 }, completeList: { alignSelf: 'stretch', gap: 13, marginTop: 8, padding: 16, borderRadius: 12, backgroundColor: '#F3F8F4' }, completeLine: { flexDirection: 'row', alignItems: 'center', gap: 9 }, completeLineText: { color: C.ink, fontFamily: fontFamily.body, fontSize: 13 },
  bottomBar: { paddingHorizontal: 22, paddingTop: 12, paddingBottom: Platform.OS === 'android' ? 16 : 10, borderTopWidth: 1, borderTopColor: '#E8ECE8', backgroundColor: C.surface }, primaryButton: { minHeight: 52, flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 8, backgroundColor: C.primary, borderRadius: 9, paddingHorizontal: 18 }, primaryButtonText: { color: C.surface, fontFamily: fontFamily.label, fontSize: 14 }, buttonDisabled: { opacity: 0.65 }, footerHint: { color: C.faint, fontFamily: fontFamily.body, fontSize: 10, textAlign: 'center', marginTop: 8 }, errorText: { color: '#B42318', fontFamily: fontFamily.body, fontSize: 12, lineHeight: 17, marginBottom: 8 },
});

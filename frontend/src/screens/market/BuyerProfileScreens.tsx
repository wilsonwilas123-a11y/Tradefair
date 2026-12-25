import React, { useMemo, useState } from 'react';
import { ScrollView, StyleSheet, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { MaterialIcons } from '@expo/vector-icons';
import type { NavigationProp } from '@react-navigation/native';
import { typography, useThemePreference, useTradeFairColors, type ThemePreference } from '@theme';
import { useAppLocale } from '../../i18n';
import { apiService, type User } from '../../services/api';

/**
 * Buyer Profile (Stitch #16) and Buyer Settings (Stitch #17) in the white
 * variants. Only real account data is shown: name/avatar come from the signed-in
 * `User`, saving goes through PATCH /auth/me, and the theme row writes the
 * persisted theme preference (white default). Stitch's fake extras — order
 * counts, wallets, payment methods, KYC badges, location permissions — are
 * omitted because the backend has no such buyer fields; a decorative mock of
 * them would be a lie on a money surface.
 */

function makeStyles(c: ReturnType<typeof useTradeFairColors>) {
  return StyleSheet.create({
    safe: { flex: 1, backgroundColor: c.background },
    header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 10, padding: 16, minHeight: 58, borderBottomWidth: StyleSheet.hairlineWidth, borderColor: c.divider },
    body: { padding: 16, gap: 14, width: '100%', maxWidth: 680, alignSelf: 'center' },
    avatar: { width: 92, height: 92, borderRadius: 46, backgroundColor: c.primaryContainer, alignItems: 'center', justifyContent: 'center' },
    avatarText: { ...typography.headlineMd, color: c.onPrimaryContainer },
    sectionLabel: { ...typography.labelLg, color: c.onSurfaceVariant, marginTop: 10 },
    card: { backgroundColor: c.subtle, borderWidth: 1, borderColor: c.divider, borderRadius: 14, padding: 14, gap: 8 },
    input: { borderWidth: 1, borderColor: c.divider, borderRadius: 10, padding: 12, fontSize: 15, color: c.onSurface, backgroundColor: c.field },
    save: { backgroundColor: c.primaryContainer, borderRadius: 9, padding: 14, alignItems: 'center' },
    row: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 10, paddingVertical: 6 },
    chip: { flexDirection: 'row', alignItems: 'center', gap: 4, borderWidth: 1, borderRadius: 18, paddingHorizontal: 12, paddingVertical: 7 },
    primary: { color: c.primary },
    error: { color: c.error },
    muted: { color: c.onSurfaceVariant },
    center: { alignItems: 'center', gap: 12, marginTop: 8 },
  });
}

const initials = (name: string) =>
  name.trim().split(/\s+/).slice(0, 2).map(w => w.charAt(0).toUpperCase()).join('') || '?';

interface BuyerProfileProps {
  navigation: NavigationProp<any>;
  user?: User | null;
  onUserChange?: (user: User) => void;
}

export function BuyerProfileScreen({ navigation, user, onUserChange }: BuyerProfileProps) {
  const c = useTradeFairColors();
  const styles = useMemo(() => makeStyles(c), [c]);
  const { t } = useAppLocale();
  const [draftName, setDraftName] = useState(user?.full_name ?? '');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [saved, setSaved] = useState(false);

  const save = async () => {
    const name = draftName.trim();
    if (name.length < 2) { setError('Enter your full name (at least 2 characters).'); return; }
    setBusy(true); setError(''); setSaved(false);
    const res = await apiService.updateProfile({ full_name: name });
    setBusy(false);
    if (!res.success || !res.data) { setError(res.error ?? 'Could not save your profile.'); return; }
    onUserChange?.(res.data);
    setSaved(true);
  };

  const contact = user?.phone ?? user?.email ?? null;
  const verified = !!user?.is_phone_verified || !!user?.is_email_verified;

  return (
    <SafeAreaView style={styles.safe}>
      <View style={styles.header}>
        <TouchableOpacity onPress={() => navigation.goBack()} accessibilityLabel="Go back">
          <MaterialIcons name="arrow-back" size={24} color={c.onSurface} />
        </TouchableOpacity>
        <Text style={[typography.titleLg, { color: c.onSurface }]}>{t('buyerProfileTitle')}</Text>
        <View style={{ width: 24 }} />
      </View>
      <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
        <View style={styles.center}>
          <View style={styles.avatar}>
            <Text style={styles.avatarText}>{initials(user?.full_name ?? draftName ?? '')}</Text>
          </View>
          <Text style={[typography.headlineMd, { color: c.onSurface }]}>{user?.full_name ?? '—'}</Text>
          {!!contact && <Text style={[typography.bodySm, styles.muted]}>{contact}</Text>}
          <Text style={[typography.labelMd, verified ? styles.primary : styles.muted]}>
            {verified ? t('verifiedLabel') : t('notVerifiedLabel')}
          </Text>
        </View>

        <Text style={styles.sectionLabel}>{t('account')}</Text>
        <View style={styles.card}>
          <Text style={[typography.labelMd, { color: c.onSurface }]}>{t('fullNameLabel')}</Text>
          <TextInput
            value={draftName}
            onChangeText={v => { setDraftName(v); setSaved(false); }}
            placeholder={t('fullNameLabel')}
            placeholderTextColor={c.outline}
            style={styles.input}
            accessibilityLabel={t('fullNameLabel')}
          />
          {!!error && <Text style={styles.error}>{error}</Text>}
          {saved && <Text style={[typography.bodySm, styles.primary]}>{t('profileSaved')}</Text>}
          <TouchableOpacity disabled={busy} onPress={save} style={styles.save} accessibilityRole="button">
            <Text style={[typography.labelLg, { color: c.onPrimaryContainer }]}>
              {busy ? '…' : 'Save changes'}
            </Text>
          </TouchableOpacity>
        </View>
      </ScrollView>
    </SafeAreaView>
  );
}

interface BuyerSettingsProps {
  navigation: NavigationProp<any>;
  onOpenAISettings?: () => void;
  onOpenLanguage?: () => void;
  onSignOut?: () => void;
}

export function BuyerSettingsScreen({ navigation, onOpenAISettings, onOpenLanguage, onSignOut }: BuyerSettingsProps) {
  const c = useTradeFairColors();
  const styles = useMemo(() => makeStyles(c), [c]);
  const { t, locale } = useAppLocale();
  const { preference, setPreference } = useThemePreference();

  const themeOptions: { value: ThemePreference; label: string }[] = [
    { value: 'light', label: t('themeLight') },
    { value: 'dark', label: t('themeDark') },
    { value: 'system', label: t('themeSystem') },
  ];

  const navRow = (icon: React.ComponentProps<typeof MaterialIcons>['name'], label: string, onPress?: () => void, danger = false) => (
    <TouchableOpacity onPress={onPress} style={styles.row} accessibilityRole="button" accessibilityLabel={label}>
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: 10 }}>
        <MaterialIcons name={icon} size={22} color={danger ? c.error : c.primary} />
        <Text style={[typography.bodyLg, danger ? { color: c.error } : { color: c.onSurface }]}>{label}</Text>
      </View>
      {!danger && <MaterialIcons name="chevron-right" size={22} color={c.onSurfaceVariant} />}
    </TouchableOpacity>
  );

  return (
    <SafeAreaView style={styles.safe}>
      <View style={styles.header}>
        <TouchableOpacity onPress={() => navigation.goBack()} accessibilityLabel="Go back">
          <MaterialIcons name="arrow-back" size={24} color={c.onSurface} />
        </TouchableOpacity>
        <Text style={[typography.titleLg, { color: c.onSurface }]}>{t('appSettingsTitle')}</Text>
        <View style={{ width: 24 }} />
      </View>
      <ScrollView contentContainerStyle={styles.body}>
        <Text style={styles.sectionLabel}>{t('preferences')}</Text>
        <View style={styles.card}>
          <Text style={[typography.titleMd, { color: c.onSurface }]}>{t('appearance')}</Text>
          <Text style={[typography.bodySm, styles.muted]}>{t('themeDefaultNote')}</Text>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
            {themeOptions.map(opt => {
              const active = preference === opt.value;
              return (
                <TouchableOpacity
                  key={opt.value}
                  onPress={() => setPreference(opt.value)}
                  accessibilityRole="button"
                  accessibilityState={{ selected: active }}
                  style={[styles.chip, { borderColor: active ? c.primary : c.divider, backgroundColor: active ? c.primaryContainer : c.surface }]}
                >
                  <Text style={[typography.labelMd, { color: active ? c.onPrimaryContainer : c.onSurface }]}>{opt.label}</Text>
                </TouchableOpacity>
              );
            })}
          </View>
        </View>
        <View style={styles.card}>
          {navRow('smart-toy', t('aiSettingsTitle'), onOpenAISettings)}
          {navRow('language', t('languageSettings'), onOpenLanguage)}
        </View>
        <View style={styles.card}>
          {navRow('logout', 'Sign out', onSignOut, true)}
        </View>
        <Text style={[typography.bodySm, styles.muted]}>TradeFair · {locale}</Text>
      </ScrollView>
    </SafeAreaView>
  );
}

import React, { useMemo, useState } from 'react';
import { Alert, Image, ScrollView, StyleSheet, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { MaterialIcons } from '@expo/vector-icons';
import type { NavigationProp } from '@react-navigation/native';
import { typography, useThemePreference, useTradeFairColors, type ThemePreference } from '@theme';
import { useAppLocale } from '../../i18n';
import { apiService, type User } from '../../services/api';
import { pickAvatarPhoto } from '../../utils/photos';
import { SavedItemsPanel } from './SavedItemsPanel';
import { NotificationsPanel } from './NotificationsPanel';
import { BillingPanel } from './BillingPanel';

/**
 * Buyer Profile (Stitch #16) with Settings (Stitch #17) merged in as sections —
 * one Profile screen, like a normal app. In the white
 * variants. Only real account data is shown: name/avatar come from the signed-in
 * `User`, saving goes through PATCH /auth/me, and the theme row writes the
 * persisted theme preference (white default). Stitch's fake extras — order
 * counts, wallets, payment methods, KYC badges, location permissions — are
 * omitted because the backend has no such buyer fields; a decorative mock of
 * them would be a lie on a money surface.
 */

// Android profile hub band. Local to this screen; the shared makeStyles above is unchanged.
const ls = StyleSheet.create({
  band: { borderBottomLeftRadius: 28, borderBottomRightRadius: 28, padding: 16, paddingBottom: 28, gap: 14, marginHorizontal: -16, marginTop: -16 },
  topBar: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  backBtn: { width: 36, height: 36, borderRadius: 18, backgroundColor: 'rgba(255,255,255,0.16)', alignItems: 'center', justifyContent: 'center' },
});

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

/** Uploaded pictures come back as server-relative paths; provider pictures
 * (Google) are absolute URLs. One resolver for both. */
const resolveAvatarUri = (url: string | null | undefined): string | null => {
  if (!url) return null;
  return url.startsWith('http://') || url.startsWith('https://') ? url : apiService.mediaUrl(url);
};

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
  const [photoBusy, setPhotoBusy] = useState(false);
  const [error, setError] = useState('');
  const [saved, setSaved] = useState(false);

  const avatarUri = resolveAvatarUri(user?.avatar_url);

  // The profile picture is the one gallery upload allowed (the server
  // re-encodes it EXIF-free either way) — docs/IMAGE_UPLOAD_POLICY.md.
  const applyPhoto = async (source: 'camera' | 'library') => {
    const picked = await pickAvatarPhoto(source);
    if (!picked) return; // cancelled or permission denied — nothing to undo
    setPhotoBusy(true);
    setError('');
    setSaved(false);
    const res = await apiService.uploadAvatar(picked);
    setPhotoBusy(false);
    if (!res.success || !res.data) {
      Alert.alert('Photo not set', res.error ?? 'Could not set your photo. Try again.');
      return;
    }
    onUserChange?.(res.data);
    setSaved(true);
  };

  const changePhoto = () => {
    Alert.alert('Profile photo', 'Choose a new picture for your profile.', [
      { text: 'Take photo', onPress: () => void applyPhoto('camera') },
      { text: 'Choose from gallery', onPress: () => void applyPhoto('library') },
      { text: 'Cancel', style: 'cancel' },
    ]);
  };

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
      <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
        {/* Android profile hub: emerald identity band with 28dp rounded bottom corners */}
        <View style={[ls.band, { backgroundColor: c.primary }]}>
          <View style={ls.topBar}>
            <TouchableOpacity onPress={() => navigation.goBack()} accessibilityLabel="Go back" style={ls.backBtn}>
              <MaterialIcons name="arrow-back" size={20} color="#FFFFFF" />
            </TouchableOpacity>
            <Text style={[typography.titleLg, { color: '#FFFFFF' }]}>{t('buyerProfileTitle')}</Text>
            <View style={{ width: 36 }} />
          </View>
        <View style={styles.center}>
          {avatarUri ? (
            <Image source={{ uri: avatarUri }} style={styles.avatar} accessibilityLabel="Profile photo" />
          ) : (
            <View style={styles.avatar}>
              <Text style={styles.avatarText}>{initials(user?.full_name ?? draftName ?? '')}</Text>
            </View>
          )}
          <Text style={[typography.headlineMd, { color: '#FFFFFF' }]}>{user?.full_name ?? '—'}</Text>
          {!!contact && <Text style={[typography.bodySm, { color: 'rgba(255,255,255,0.84)' }]}>{contact}</Text>}
          <Text style={[typography.labelMd, { color: verified ? '#FDE400' : 'rgba(255,255,255,0.84)' }]}>
            {verified ? t('verifiedLabel') : t('notVerifiedLabel')}
          </Text>
          <TouchableOpacity
            onPress={changePhoto}
            disabled={photoBusy}
            accessibilityRole="button"
            accessibilityLabel="Change profile photo"
          >
            <Text style={[typography.labelLg, { color: '#FDE400' }]}>{photoBusy ? 'Working…' : 'Change photo'}</Text>
          </TouchableOpacity>
        </View>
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

        <Text style={styles.sectionLabel}>Saved items</Text>
        <SavedItemsPanel navigation={navigation} />

        <Text style={styles.sectionLabel}>Latest updates</Text>
        <NotificationsPanel navigation={navigation} limit={6} />
      </ScrollView>
    </SafeAreaView>
  );
}

export function BuyerAccountSettingsScreen({ navigation, user, onOpenAISettings, onOpenLanguage, onSignOut }: BuyerProfileProps & {
  onOpenAISettings?: () => void;
  onOpenLanguage?: () => void;
  onSignOut?: () => void;
}) {
  const c = useTradeFairColors();
  const { t } = useAppLocale();
  const { preference, setPreference } = useThemePreference();
  const themeOptions: { value: ThemePreference; label: string }[] = [
    { value: 'light', label: t('themeLight') },
    { value: 'dark', label: t('themeDark') },
    { value: 'system', label: t('themeSystem') },
  ];
  const contact = user?.phone ?? user?.email ?? 'Not added';
  const verified = !!user?.is_phone_verified || !!user?.is_email_verified;
  const styles = StyleSheet.create({
    safe: { flex: 1, backgroundColor: c.background },
    header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', padding: 16, minHeight: 58, borderBottomWidth: StyleSheet.hairlineWidth, borderColor: c.divider },
    body: { padding: 16, gap: 14, width: '100%', maxWidth: 680, alignSelf: 'center' },
    card: { backgroundColor: c.subtle, borderWidth: 1, borderColor: c.divider, borderRadius: 14, padding: 14, gap: 12 },
    row: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 10, minHeight: 48 },
    chip: { flexDirection: 'row', alignItems: 'center', gap: 4, borderWidth: 1, borderRadius: 18, paddingHorizontal: 12, paddingVertical: 7 },
    label: { ...typography.labelLg, color: c.onSurfaceVariant, marginTop: 4 },
  });
  const settingRow = (icon: React.ComponentProps<typeof MaterialIcons>['name'], label: string, onPress?: () => void) => (
    <TouchableOpacity onPress={onPress} style={styles.row} accessibilityRole="button" accessibilityLabel={label}>
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: 10 }}>
        <MaterialIcons name={icon} size={22} color={c.primary} />
        <Text style={[typography.bodyLg, { color: c.onSurface }]}>{label}</Text>
      </View>
      <MaterialIcons name="chevron-right" size={22} color={c.onSurfaceVariant} />
    </TouchableOpacity>
  );
  return <SafeAreaView style={styles.safe}>
    <View style={styles.header}>
      <TouchableOpacity onPress={() => navigation.goBack()} accessibilityLabel="Go back"><MaterialIcons name="arrow-back" size={24} color={c.onSurface} /></TouchableOpacity>
      <Text style={[typography.titleLg, { color: c.onSurface }]}>Account & Settings</Text>
      <View style={{ width: 24 }} />
    </View>
    <ScrollView contentContainerStyle={styles.body}>
      <Text style={styles.label}>Account</Text>
      <View style={styles.card}>
        <View>
          <Text style={[typography.labelMd, { color: c.onSurfaceVariant }]}>Phone or email</Text>
          <Text style={[typography.bodyLg, { color: c.onSurface }]}>{contact}</Text>
          <Text style={[typography.bodySm, { color: verified ? c.primary : c.onSurfaceVariant }]}>{verified ? 'Verified' : 'Not verified'}</Text>
        </View>
        <View style={[styles.row, { borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: c.divider, paddingTop: 8 }]}>
          <View style={{ flexDirection: 'row', alignItems: 'center', gap: 10 }}>
            <MaterialIcons name="currency-exchange" size={22} color={c.primary} />
            <Text style={[typography.bodyLg, { color: c.onSurface }]}>Currency</Text>
          </View>
          <Text style={[typography.labelMd, { color: c.onSurfaceVariant }]}>NGN · ₦</Text>
        </View>
      </View>
      <Text style={styles.label}>{t('preferences')}</Text>
      <View style={styles.card}>
        <Text style={[typography.titleMd, { color: c.onSurface }]}>{t('appearance')}</Text>
        <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>{t('themeDefaultNote')}</Text>
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
          {themeOptions.map(option => {
            const active = preference === option.value;
            return <TouchableOpacity key={option.value} onPress={() => setPreference(option.value)} accessibilityRole="button"
              accessibilityState={{ selected: active }} style={[styles.chip, { borderColor: active ? c.primary : c.divider, backgroundColor: active ? c.primaryContainer : c.surface }]}>
              <Text style={[typography.labelMd, { color: active ? c.onPrimaryContainer : c.onSurface }]}>{option.label}</Text>
            </TouchableOpacity>;
          })}
        </View>
        <View style={{ borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: c.divider }}>
          {settingRow('lock-outline', 'Password & security', () => navigation.navigate('ForgotPassword'))}
          {settingRow('language', t('languageSettings'), onOpenLanguage)}
          {settingRow('smart-toy', t('aiSettingsTitle'), onOpenAISettings)}
          {user?.age_band === '13_15' || user?.age_band === '16_17'
            ? settingRow('verified-user', 'Parent consent', () => navigation.navigate('ParentConsent'))
            : null}
        </View>
      </View>
      <Text style={styles.label}>Alerts & updates</Text>
      <View style={styles.card}><NotificationsPanel navigation={navigation} limit={6} /></View>
      {onSignOut ? <View style={styles.card}>
        <TouchableOpacity onPress={onSignOut} style={styles.row} accessibilityRole="button">
          <View style={{ flexDirection: 'row', alignItems: 'center', gap: 10 }}>
            <MaterialIcons name="logout" size={22} color={c.error} />
            <Text style={[typography.bodyLg, { color: c.error }]}>Sign out</Text>
          </View>
        </TouchableOpacity>
      </View> : null}
    </ScrollView>
  </SafeAreaView>;
}

export function BuyerBillingScreen({ navigation }: { navigation: NavigationProp<any> }) {
  const c = useTradeFairColors();
  return <SafeAreaView style={{ flex: 1, backgroundColor: c.background }}>
    <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', padding: 16, minHeight: 58, borderBottomWidth: StyleSheet.hairlineWidth, borderColor: c.divider }}>
      <TouchableOpacity onPress={() => navigation.goBack()} accessibilityLabel="Go back"><MaterialIcons name="arrow-back" size={24} color={c.onSurface} /></TouchableOpacity>
      <Text style={[typography.titleLg, { color: c.onSurface }]}>Subscription</Text>
      <View style={{ width: 24 }} />
    </View>
    <ScrollView contentContainerStyle={{ padding: 16, gap: 14, width: '100%', maxWidth: 680, alignSelf: 'center' }}>
      <BillingPanel />
    </ScrollView>
  </SafeAreaView>;
}


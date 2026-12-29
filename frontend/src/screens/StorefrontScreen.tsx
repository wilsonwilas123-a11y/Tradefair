/**
 * TradeFair - Storefront (owner only)
 *
 * The shop's public face, split from the operating record on purpose. `PATCH /businesses/{id}`
 * still takes currency, timezone, city and category for anyone with `business:manage`; everything
 * here is identity — the name shoppers see, the number they call, the logo and banner — and the
 * backend refuses it from anyone but the owner. A manager on the shop floor cannot re-point the
 * business at their own phone number and keep trading under the same name.
 *
 * Two behaviours this screen has to get right:
 *   - `null` clears a field, and the backend rejects keys it does not know, so the patch is built
 *     from the fields that actually changed rather than the whole form object.
 *   - a 403 here is not a network error. It means this account is staff, not owner. Show that and
 *     stop, because the form fields are still on screen and a retry will fail the same way.
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  ActivityIndicator,
  ScrollView,
  StyleSheet,
  Switch,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { Ionicons } from '@expo/vector-icons';
import { useTradeFairColors } from '@theme';
import { sanitizePhoneText } from '@utils/input';
import { StorefrontPreview } from './StorefrontPreview';
import { BranchesPanel } from './market/BranchesPanel';
import { SellerAdsPanel } from './market/SellerAdsPanel';
import { apiService } from '../services/api';
import type { Storefront, StorefrontUpdate } from '../services/api';

interface StorefrontScreenProps {
  businessId: string;
  onBack?: () => void;
}

type FieldKey =
  | 'name'
  | 'description'
  | 'tagline'
  | 'announcement'
  | 'logo_url'
  | 'cover_image_url'
  | 'contact_phone'
  | 'contact_email'
  | 'contact_whatsapp';

const TEXT_FIELDS: { key: FieldKey; label: string; multiline?: boolean; placeholder?: string }[] = [
  { key: 'name', label: 'Business name' },
  { key: 'tagline', label: 'Tagline', placeholder: 'Open till 10pm everyday' },
  { key: 'description', label: 'About the shop', multiline: true },
  { key: 'announcement', label: 'Announcement banner', placeholder: 'Shown at the top of your listing' },
  { key: 'logo_url', label: 'Logo URL', placeholder: 'https://…' },
  { key: 'cover_image_url', label: 'Cover image URL', placeholder: 'https://…' },
  { key: 'contact_phone', label: 'Public phone number' },
  { key: 'contact_email', label: 'Public email' },
  { key: 'contact_whatsapp', label: 'WhatsApp number' },
];

export default function StorefrontScreen({ businessId, onBack }: StorefrontScreenProps) {
  const colors = useTradeFairColors();
  const styles = useStyles();
  const [preview, setPreview] = useState(true);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [original, setOriginal] = useState<Storefront | null>(null);
  const [draft, setDraft] = useState<Partial<Record<FieldKey, string | null>>>({});
  const [discoverable, setDiscoverable] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [savedAt, setSavedAt] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    const res = await apiService.getStorefront(businessId);
    if (res.success && res.data) {
      setOriginal(res.data);
      setDiscoverable(res.data.is_discoverable);
      setDraft({
        name: res.data.name,
        description: res.data.description,
        tagline: res.data.tagline,
        announcement: res.data.announcement,
        logo_url: res.data.logo_url,
        cover_image_url: res.data.cover_image_url,
        contact_phone: res.data.contact_phone,
        contact_email: res.data.contact_email,
        contact_whatsapp: res.data.contact_whatsapp,
      });
    } else {
      setError(res.error ?? 'Could not load the storefront.');
    }
    setLoading(false);
  }, [businessId]);

  useEffect(() => {
    load();
  }, [load]);

  // Only changed keys are sent. Sending the whole object would rewrite untouched fields with empty
  // strings, which on this endpoint means "clear the banner", not "no change".
  const patch = useMemo<StorefrontUpdate>(() => {
    if (!original) return {};
    const out: Record<string, unknown> = {};
    (Object.keys(draft) as FieldKey[]).forEach((key) => {
      const before = original[key];
      const after = draft[key];
      if ((before ?? null) !== (after === '' ? null : after ?? null)) {
        out[key] = after === '' ? null : after;
      }
    });
    if (discoverable !== original.is_discoverable) out.is_discoverable = discoverable;
    return out as StorefrontUpdate;
  }, [draft, discoverable, original]);

  const dirty = Object.keys(patch).length > 0;

  const save = async () => {
    setSaving(true);
    setError(null);
    const res = await apiService.updateStorefront(businessId, patch);
    if (res.success && res.data) {
      setOriginal(res.data);
      setSavedAt(res.data.storefront_updated_at);
    } else if (res.status === 403) {
      setError('Only the owner can change the shop name, logo or contact details.');
    } else if (res.status === 422) {
      // The backend validates URLs and the email shape; its message names the field, so pass it on.
      setError(res.error ?? 'Some of those values are not valid.');
    } else {
      setError(res.error ?? 'Could not save the storefront.');
    }
    setSaving(false);
  };

  return (
    <SafeAreaView style={styles.safe}>
      <View style={styles.header}>
        <TouchableOpacity onPress={onBack ?? load} accessibilityLabel="Back" style={styles.roundBtn}>
          <Ionicons name={onBack ? 'arrow-back' : 'refresh'} size={22} color={colors.onSurface} />
        </TouchableOpacity>
        <Text style={styles.title}>{preview ? 'Storefront' : 'Edit Storefront'}</Text>
        <TouchableOpacity onPress={() => setPreview(!preview)} accessibilityLabel={preview ? 'Edit storefront' : 'Preview storefront'} style={styles.roundBtn}>
          <Ionicons name={preview ? 'create-outline' : 'eye-outline'} size={22} color={colors.primary} />
        </TouchableOpacity>
      </View>

      {loading ? (
        <View style={styles.center}>
          <ActivityIndicator size="large" color={colors.primary} />
        </View>
      ) : preview && !error ? (
        <StorefrontPreview businessId={businessId} name={draft.name} tagline={draft.tagline} description={draft.description}
          cover={draft.cover_image_url} logo={draft.logo_url} announcement={draft.announcement}
          phone={draft.contact_phone} email={draft.contact_email}
          location={[original?.city, original?.state].filter(Boolean).join(' · ')}
          verified={original?.verification_status === 'verified'} />
      ) : (
        <ScrollView contentContainerStyle={styles.content}>
          <View style={styles.ownerNote}>
            <Ionicons name="lock-closed-outline" size={17} color={colors.primary} />
            <Text style={styles.ownerNoteText}>
              These settings are yours alone. Staff keep working from the permissions you gave them,
              and their own profile photo and name stay separate from this shop.
            </Text>
          </View>

          {error ? (
            <View style={styles.errorBox}>
              <Text style={styles.errorText}>{error}</Text>
            </View>
          ) : null}

          {TEXT_FIELDS.map((field) => (
            <View key={field.key} style={styles.field}>
              <Text style={styles.label}>{field.label}</Text>
              <TextInput
                style={[styles.input, field.multiline && styles.inputMultiline]}
                value={draft[field.key] ?? ''}
                placeholder={field.placeholder}
                placeholderTextColor={colors.outline}
                keyboardType={field.key === 'contact_email' ? 'email-address'
                  : field.key === 'logo_url' || field.key === 'cover_image_url' ? 'url'
                  : field.key === 'contact_phone' || field.key === 'contact_whatsapp' ? 'phone-pad' : 'default'}
                autoCapitalize={field.key === 'name' || field.key === 'description' || field.key === 'tagline' || field.key === 'announcement' ? 'sentences' : 'none'}
                autoCorrect={field.key === 'name' || field.key === 'description' || field.key === 'tagline' || field.key === 'announcement'}
                multiline={field.multiline}
                onChangeText={(value) => setDraft((prev) => ({ ...prev, [field.key]: field.key === 'contact_phone' || field.key === 'contact_whatsapp' ? sanitizePhoneText(value) : value }))}
              />
            </View>
          ))}

          <View style={styles.switchRow}>
            <View style={{ flex: 1 }}>
              <Text style={styles.label}>Appear in marketplace</Text>
              <Text style={styles.hint}>
                {original?.verification_status === 'verified'
                  ? 'Verified listing'
                  : 'Buyers see an "unverified" badge until your documents clear'}
              </Text>
            </View>
            <Switch value={discoverable} onValueChange={setDiscoverable} />
          </View>

          {savedAt ? (
            <Text style={styles.savedAt}>
              Last changed {new Date(savedAt).toLocaleString()} by you
            </Text>
          ) : null}

          <View style={styles.branches}>
            <BranchesPanel businessId={businessId} />
          </View>
          <View style={styles.branches}>
            <SellerAdsPanel businessId={businessId} />
          </View>
        </ScrollView>
      )}

      {dirty && !loading ? (
        <View style={styles.footer}>
          <TouchableOpacity
            style={[styles.save, saving && styles.saveBusy]}
            onPress={save}
            disabled={saving}
          >
            {saving ? (
              <ActivityIndicator size="small" color={colors.onPrimary} />
            ) : (
              <Text style={styles.saveText}>Save {Object.keys(patch).length} change(s)</Text>
            )}
          </TouchableOpacity>
        </View>
      ) : null}
    </SafeAreaView>
  );
}

const useStyles = () => {
  const colors = useTradeFairColors();
  return React.useMemo(
    () =>
      StyleSheet.create({
        safe: { flex: 1, backgroundColor: colors.surface },
        header: {
          flexDirection: 'row',
          alignItems: 'center',
          justifyContent: 'space-between',
          paddingHorizontal: 16,
          paddingVertical: 10,
          borderBottomWidth: StyleSheet.hairlineWidth,
          borderColor: colors.outlineVariant,
        },
        roundBtn: {
          width: 36,
          height: 36,
          borderRadius: 18,
          borderWidth: 1,
          borderColor: colors.outlineVariant,
          alignItems: 'center',
          justifyContent: 'center',
          backgroundColor: colors.surface,
        },
        title: { fontSize: 19, fontWeight: '700', color: colors.onSurface },
        center: { flex: 1, alignItems: 'center', justifyContent: 'center' },
        content: { padding: 20, gap: 4, paddingBottom: 110 },
        ownerNote: {
          flexDirection: 'row',
          gap: 8,
          padding: 12,
          borderRadius: 10,
          backgroundColor: colors.primaryContainer,
          marginBottom: 16,
        },
        ownerNoteText: { flex: 1, fontSize: 13, lineHeight: 19, color: colors.onPrimaryContainer },
        errorBox: {
          padding: 12,
          borderRadius: 10,
          backgroundColor: colors.errorContainer,
          marginBottom: 14,
        },
        errorText: { color: colors.onErrorContainer, fontSize: 13, lineHeight: 19 },
        field: { marginBottom: 14 },
        label: { fontSize: 14, fontWeight: '600', color: colors.onSurface, marginBottom: 6 },
        hint: { fontSize: 12, color: colors.onSurfaceVariant, marginTop: 2 },
        input: {
          borderWidth: 1,
          borderColor: colors.outlineVariant,
          borderRadius: 10,
          paddingHorizontal: 12,
          paddingVertical: 11,
          fontSize: 15,
          color: colors.onSurface,
          backgroundColor: colors.surfaceContainerLow,
        },
        inputMultiline: { minHeight: 84, textAlignVertical: 'top' },
        switchRow: {
          flexDirection: 'row',
          alignItems: 'center',
          paddingVertical: 14,
          borderTopWidth: 1,
          borderTopColor: colors.outlineVariant,
          marginTop: 6,
        },
        savedAt: { fontSize: 12, color: colors.onSurfaceVariant, marginTop: 12 },
        branches: { marginTop: 28 },
        footer: {
          position: 'absolute',
          left: 0,
          right: 0,
          bottom: 0,
          padding: 20,
          borderTopWidth: 1,
          borderTopColor: colors.outlineVariant,
          backgroundColor: colors.surface,
        },
        save: {
          backgroundColor: colors.primary,
          borderRadius: 12,
          paddingVertical: 14,
          alignItems: 'center',
        },
        saveBusy: { opacity: 0.75 },
        saveText: { color: colors.onPrimary, fontSize: 15, fontWeight: '700' },
      }),
    [colors]
  );
};

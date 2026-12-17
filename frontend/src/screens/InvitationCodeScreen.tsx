/**
 * First screen for an employee after sign-in: enter the owner's code, review
 * what it grants, then accept or decline. Nothing is created until accept.
 */
import React, { useState } from 'react';
import {
  ActivityIndicator,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { colors } from '@theme';
import { apiService } from '../services/api';
import type { InvitationCodePreview } from '../services/api';

interface Props {
  onJoined: (business: { id: string; name: string }) => void;
  onLogout: () => void;
}

export default function InvitationCodeScreen({ onJoined, onLogout }: Props) {
  const [code, setCode] = useState('');
  const [offer, setOffer] = useState<InvitationCodePreview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const run = async (work: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    await work();
    setBusy(false);
  };

  const check = () =>
    run(async () => {
      const res = await apiService.previewInvitationCode(code);
      if (res.success && res.data) setOffer(res.data);
      else setError(res.error ?? 'Could not check that code.');
    });

  const accept = () =>
    run(async () => {
      const res = await apiService.acceptInvitationCode(code);
      if (res.success && res.data) {
        onJoined({ id: res.data.business_id, name: res.data.business_name });
      } else {
        setOffer(null);
        setError(res.error ?? 'Could not join that business.');
      }
    });

  const decline = () =>
    run(async () => {
      const res = await apiService.declineInvitationCode(code);
      if (res.success) {
        setOffer(null);
        setCode('');
      } else {
        setError(res.error ?? 'Could not decline that invitation.');
      }
    });

  const openExisting = () =>
    run(async () => {
      const res = await apiService.listMyBusinesses();
      const first = res.data?.[0];
      if (first) onJoined({ id: first.id, name: first.name });
      else setError(res.error ?? 'You have not joined a business yet.');
    });

  const button = (label: string, onPress: () => void, disabled = false) => (
    <TouchableOpacity
      style={[styles.button, (busy || disabled) && styles.dim]}
      onPress={onPress}
      disabled={busy || disabled}
      accessibilityRole="button"
    >
      {busy ? (
        <ActivityIndicator color={colors.onPrimary} />
      ) : (
        <Text style={styles.buttonText}>{label}</Text>
      )}
    </TouchableOpacity>
  );

  const link = (label: string, onPress: () => void) => (
    <TouchableOpacity onPress={onPress} disabled={busy} accessibilityRole="button">
      <Text style={styles.link}>{label}</Text>
    </TouchableOpacity>
  );

  return (
    <SafeAreaView style={styles.safe}>
      <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
        {offer ? (
          <>
            <Text style={styles.title}>{offer.business.name}</Text>
            <Text style={styles.text}>
              {offer.inviter_name} invited you as {offer.role_name}
              {offer.branch_name ? ` at ${offer.branch_name}` : ''}.
            </Text>
            <Text style={styles.label}>You will be able to</Text>
            {offer.permissions.map((permission) => (
              <Text key={permission} style={styles.text}>
                {permission.replace(':', ': ').replace(/_/g, ' ')}
              </Text>
            ))}
          </>
        ) : (
          <>
            <Text style={styles.title}>Enter your invitation code</Text>
            <Text style={styles.text}>Ask the business owner for your code.</Text>
            <TextInput
              style={[styles.input, error ? styles.inputError : null]}
              value={code}
              onChangeText={(value) => {
                setCode(value.toUpperCase());
                setError(null);
              }}
              autoCapitalize="characters"
              autoCorrect={false}
              placeholder="XXXX-XXXX-XXXX"
              placeholderTextColor={colors.outline}
              accessibilityLabel="Invitation code"
            />
          </>
        )}

        {error ? <Text style={styles.error}>{error}</Text> : null}

        {offer ? (
          <View style={styles.stack}>
            {button('Accept and join', accept)}
            {link('Decline', decline)}
          </View>
        ) : (
          <View style={styles.stack}>
            {button('Continue', check, !code.trim())}
            {link('I already joined a business', openExisting)}
            {link('Log out', onLogout)}
          </View>
        )}
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: '#FFFFFF' },
  body: { flexGrow: 1, justifyContent: 'center', padding: 24, gap: 10 },
  title: { fontSize: 23, fontWeight: '700', color: colors.onSurface },
  text: { fontSize: 14, lineHeight: 20, color: colors.onSurfaceVariant },
  label: { fontSize: 14, fontWeight: '600', color: colors.onSurface, marginTop: 8 },
  input: {
    borderWidth: 1,
    borderColor: colors.outlineVariant,
    borderRadius: 12,
    padding: 14,
    fontSize: 18,
    letterSpacing: 2,
    color: colors.onSurface,
  },
  inputError: { borderColor: '#B91C1C' },
  error: { color: '#B91C1C', fontSize: 13 },
  stack: { gap: 14, marginTop: 10 },
  button: {
    backgroundColor: colors.primary,
    borderRadius: 12,
    paddingVertical: 14,
    alignItems: 'center',
  },
  dim: { opacity: 0.6 },
  buttonText: { color: colors.onPrimary, fontSize: 15, fontWeight: '700' },
  link: { textAlign: 'center', color: colors.primary, fontSize: 14, fontWeight: '600' },
});

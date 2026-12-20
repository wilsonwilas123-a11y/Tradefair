/**
 * First screen for an employee after sign-in: enter the owner's code, review
 * what it grants, then accept or decline. Nothing is created until accept.
 *
 * A code is not the only door. An owner can also invite a phone number or an email address, and
 * `GET /me/invitations` returns those the moment the account's verified contact matches — so this
 * screen asks for them on arrival and lists them above the code box. Without that, a person who was
 * invited the ordinary way sees a field they have nothing to type in, and the route that already
 * worked for them is invisible.
 */
import React, { useCallback, useEffect, useState } from 'react';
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
import { MaterialIcons } from '@expo/vector-icons';
import { typography, useTradeFairColors } from '@theme';
import { apiService } from '../services/api';
import type { InvitationCodePreview, InviteeInvitation } from '../services/api';

interface Props {
  onJoined: (business: { id: string; name: string }) => void;
  onLogout: () => void;
}

export default function InvitationCodeScreen({ onJoined, onLogout }: Props) {
  const colors = useTradeFairColors();
  const styles = makeStyles(colors);
  const [code, setCode] = useState('');
  const [offer, setOffer] = useState<InvitationCodePreview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [invitations, setInvitations] = useState<InviteeInvitation[]>([]);
  const [loadingInvitations, setLoadingInvitations] = useState(true);
  const [busyInvitationId, setBusyInvitationId] = useState<string | null>(null);

  const loadInvitations = useCallback(async () => {
    setLoadingInvitations(true);
    const res = await apiService.getMyInvitations();
    if (res.success && res.data) {
      setInvitations(res.data);
    } else {
      setError(res.error ?? 'Could not load your invitations.');
    }
    setLoadingInvitations(false);
  }, []);

  useEffect(() => {
    loadInvitations();
  }, [loadInvitations]);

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

  const acceptMatchedInvitation = async (invitation: InviteeInvitation) => {
    setBusyInvitationId(invitation.id);
    setError(null);
    const res = await apiService.acceptInvitation(invitation.id);
    if (res.success && res.data) {
      onJoined({ id: res.data.business_id, name: res.data.business_name });
    } else {
      setError(res.error ?? 'Could not accept that invitation.');
      if (res.status === 409) await loadInvitations();
    }
    setBusyInvitationId(null);
  };

  const declineMatchedInvitation = async (invitation: InviteeInvitation) => {
    setBusyInvitationId(invitation.id);
    setError(null);
    const res = await apiService.declineInvitation(invitation.id);
    if (res.success) {
      setInvitations((items) => items.filter((item) => item.id !== invitation.id));
    } else {
      setError(res.error ?? 'Could not decline that invitation.');
    }
    setBusyInvitationId(null);
  };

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
        <ActivityIndicator color={colors.onPrimaryContainer} />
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
      <View style={styles.header}>
        <Text style={styles.headerText}>TradeFair</Text>
        <Text style={styles.headerStep}>Step 2 of 3 · Employee</Text>
      </View>
      <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
        {!offer && <View style={styles.heading}>
          <Text style={styles.title}>Join your shop team</Text>
          <Text style={styles.text}>Enter the invite code from your business owner to access your team workspace.</Text>
          <View style={styles.codeIcon}><MaterialIcons name="badge" size={25} color={colors.onPrimaryContainer} /></View>
        </View>}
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
            <Text style={styles.label}>Invitations for you</Text>
            {loadingInvitations ? (
              <ActivityIndicator color={colors.primary} />
            ) : invitations.length ? (
              invitations.map((invitation) => (
                <View key={invitation.id} style={styles.invitationCard}>
                  <Text style={styles.invitationTitle}>{invitation.business.name}</Text>
                  <Text style={styles.text}>
                    {invitation.inviter_name} invited you as {invitation.role_name ?? 'a team member'}
                    {invitation.branch_name ? ` at ${invitation.branch_name}` : ''}.
                  </Text>
                  {invitation.message ? (
                    <Text style={styles.text}>{invitation.message}</Text>
                  ) : null}
                  <Text style={styles.invitationMeta}>
                    Sent to your {invitation.channel}
                  </Text>
                  <View style={styles.invitationActions}>
                    <TouchableOpacity
                      style={styles.acceptButton}
                      onPress={() => acceptMatchedInvitation(invitation)}
                      disabled={busyInvitationId !== null}
                      accessibilityRole="button"
                    >
                      {busyInvitationId === invitation.id ? (
                        <ActivityIndicator color={colors.onPrimaryContainer} />
                      ) : (
                        <Text style={styles.buttonText}>Accept</Text>
                      )}
                    </TouchableOpacity>
                    <TouchableOpacity
                      onPress={() => declineMatchedInvitation(invitation)}
                      disabled={busyInvitationId !== null}
                      accessibilityRole="button"
                    >
                      <Text style={styles.link}>Decline</Text>
                    </TouchableOpacity>
                  </View>
                </View>
              ))
            ) : (
              <Text style={styles.text}>No invitations matched your verified contact.</Text>
            )}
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

const makeStyles = (colors: ReturnType<typeof useTradeFairColors>) => StyleSheet.create({
  safe: { flex: 1, backgroundColor: colors.background },
  header: { minHeight: 58, flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: 18, borderBottomWidth: StyleSheet.hairlineWidth, borderBottomColor: colors.divider },
  headerText: { ...typography.titleLg, color: colors.onSurface },
  headerStep: { ...typography.labelMd, color: colors.primary },
  heading: { gap: 8, marginBottom: 12 },
  codeIcon: { width: 44, height: 44, borderRadius: 9, backgroundColor: colors.primaryContainer, justifyContent: 'center', alignItems: 'center' },
  body: { flexGrow: 1, padding: 20, gap: 10 },
  title: { ...typography.headlineMd, color: colors.onSurface },
  text: { fontSize: 14, lineHeight: 20, color: colors.onSurfaceVariant },
  label: { fontSize: 14, fontWeight: '600', color: colors.onSurface, marginTop: 8 },
  invitationCard: {
    borderWidth: 1,
    borderColor: colors.outlineVariant,
    borderRadius: 12,
    padding: 14,
    gap: 8,
  },
  invitationTitle: { fontSize: 16, fontWeight: '700', color: colors.onSurface },
  invitationMeta: { fontSize: 12, color: colors.onSurfaceVariant },
  invitationActions: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    marginTop: 4,
  },
  acceptButton: {
    backgroundColor: colors.primary,
    borderRadius: 9,
    minWidth: 100,
    minHeight: 40,
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: 16,
  },
  input: {
    borderWidth: 1,
    borderColor: colors.outlineVariant,
    borderRadius: 12,
    padding: 14,
    fontSize: 18,
    letterSpacing: 2,
    color: colors.onSurface,
  },
  inputError: { borderColor: colors.error },
  error: { color: colors.error, fontSize: 13 },
  stack: { gap: 14, marginTop: 10 },
  button: {
    backgroundColor: colors.primaryContainer,
    borderRadius: 12,
    paddingVertical: 14,
    alignItems: 'center',
  },
  dim: { opacity: 0.6 },
  buttonText: { color: colors.onPrimaryContainer, fontSize: 15, fontWeight: '700' },
  link: { textAlign: 'center', color: colors.primary, fontSize: 14, fontWeight: '600' },
});

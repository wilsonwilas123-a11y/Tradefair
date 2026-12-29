/**
 * TradeFair - Team invitations (owner only)
 *
 * An invitation is a claim on a contact, not on an account: the owner types an email address or a
 * phone number, and whoever later signs in with that *verified* contact is the person who can take
 * the seat. That single design choice explains most of what this screen has to say:
 *
 *   - the invite works before the recipient has a TradeFair account — that is the point — so a
 *     "no account found" error is the wrong response, and the copy must not promise one;
 *   - the token appears exactly once, in this create response. Reload the list and it is gone
 *     (only its SHA-256 hash is stored), so the share step cannot be deferred to "later";
 *   - `delivered` is best-effort. The backend writes the row first and then tries to send, so a
 *     `false` here means "the invite exists but the message did not go out", never "the invite
 *     failed". Hiding the invite on delivery failure would be the bug.
 *
 * Owner-only is enforced on the server, not by hiding this screen.
 */
import React, { useCallback, useEffect, useState } from 'react';
import {
  ActivityIndicator,
  ScrollView,
  Share,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { Ionicons } from '@expo/vector-icons';
import { useTradeFairColors } from '@theme';
import { sanitizePhoneText } from '@utils/input';
import { apiService } from '../services/api';
import type { BusinessRole, CreatedInvitation, Invitation } from '../services/api';
import { AuditEventsPanel } from './market/AuditEventsPanel';

interface TeamInviteScreenProps {
  businessId: string;
  onBack?: () => void;
}

export default function TeamInviteScreen({ businessId, onBack }: TeamInviteScreenProps) {
  const colors = useTradeFairColors();
  const styles = useStyles();
  const [roles, setRoles] = useState<BusinessRole[]>([]);
  const [invitations, setInvitations] = useState<Invitation[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [contact, setContact] = useState('');
  const [roleId, setRoleId] = useState<string | null>(null);
  const [message, setMessage] = useState('');
  const [error, setError] = useState<string | null>(null);
  // Held only in memory, and only until this screen unmounts — see the doc comment.
  const [issued, setIssued] = useState<CreatedInvitation | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    const [roleRes, inviteRes] = await Promise.all([
      apiService.listRoles(businessId),
      apiService.listInvitations(businessId),
    ]);
    if (roleRes.success && roleRes.data) {
      const list = roleRes.data;
      // The Owner role is not grantable — it is the person already holding the shop.
      setRoles(list.filter((role) => !role.is_system));
      if (!roleId && list.length) {
        const first = list.find((role) => !role.is_system);
        setRoleId(first ? first.id : null);
      }
    }
    if (inviteRes.success && inviteRes.data) setInvitations(inviteRes.data);
    setLoading(false);
  }, [businessId, roleId]);

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [businessId]);

  const looksLikePhone = /^[+()\d][\d\s()-]{7,}$/.test(contact.trim());

  const send = async (byCode = false) => {
    if (!roleId) {
      setError('Pick a role first — an invitation without permissions is not useful to anyone.');
      return;
    }
    setBusy(true);
    setError(null);
    // Exactly one channel, chosen by what was typed. The backend rejects both, and rejects neither.
    const payload = byCode
      ? { role_id: roleId, by_code: true, ...(message ? { message } : {}) }
      : looksLikePhone
      ? { role_id: roleId, phone: contact.trim(), ...(message ? { message } : {}) }
      : { role_id: roleId, email: contact.trim(), ...(message ? { message } : {}) };
    const res = await apiService.createInvitation(businessId, payload);
    if (res.success && res.data) {
      setIssued(res.data);
      setContact('');
      setMessage('');
      await load();
    } else if (res.status === 403) {
      setError('Only the owner can invite people to this business.');
    } else if (res.status === 409) {
      // One live invitation per contact. Point at the existing row rather than a duplicate.
      setError(res.error ?? 'That person already has an open invitation.');
    } else {
      setError(res.error ?? 'Could not send that invitation.');
    }
    setBusy(false);
  };

  const revoke = async (invitation: Invitation) => {
    const res = await apiService.revokeInvitation(businessId, invitation.id);
    if (res.success) {
      setInvitations((prev) => prev.filter((i) => i.id !== invitation.id));
    } else {
      setError(res.error ?? 'Could not revoke that invitation.');
    }
  };

  const share = async () => {
    if (!issued) return;
    await Share.share({
      message: issued.invite_url
        ? `Join me on TradeFair: ${issued.invite_url} (code ${issued.token})`
        : `Your TradeFair invitation code: ${issued.token}`,
    });
  };

  if (loading) {
    return (
      <SafeAreaView style={styles.center}>
        <ActivityIndicator size="large" color={colors.primary} />
      </SafeAreaView>
    );
  }

  return (
    <SafeAreaView style={styles.safe}>
      <View style={[styles.header, { borderColor: colors.outlineVariant }]}>
        <TouchableOpacity onPress={onBack} accessibilityLabel="Back" style={[styles.roundBtn, { borderColor: colors.outlineVariant, backgroundColor: colors.surface }]}>
          <Ionicons name="arrow-back" size={22} color={colors.onSurface} />
        </TouchableOpacity>
        <Text style={[styles.title, { flex: 1, minWidth: 0 }]} numberOfLines={1}>Team Access</Text>
        <View style={{ width: 36 }} />
      </View>

      <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{ paddingBottom: 24 }}>
      <View style={styles.form}>
        <Text style={styles.listTitle}>Invite a team member</Text>
        <Text style={styles.label}>Email address or phone number</Text>
        <TextInput
          style={styles.input}
          value={contact}
          autoCapitalize="none"
          autoCorrect={false}
          keyboardType={looksLikePhone ? 'phone-pad' : 'email-address'}
          placeholder="08034001234 or amike@shop.ng"
          placeholderTextColor={colors.outline}
          onChangeText={(v) => setContact(/[@a-zA-Z]/.test(v) ? v : sanitizePhoneText(v))}
        />

        <Text style={styles.label}>Role</Text>
        <View style={styles.roleRow}>
          {roles.length === 0 ? (
            <Text style={styles.hint}>Create a role first, then come back.</Text>
          ) : (
            roles.map((role) => (
              <TouchableOpacity
                key={role.id}
                style={[styles.roleChip, roleId === role.id && styles.roleChipOn]}
                onPress={() => setRoleId(role.id)}
              >
                <Text style={[styles.roleText, roleId === role.id && styles.roleTextOn]}>
                  {role.name}
                </Text>
              </TouchableOpacity>
            ))
          )}
        </View>
        {roleId ? (
          <Text style={styles.hint}>
            {(roles.find((r) => r.id === roleId)?.permissions.length ?? 0)} permissions granted
          </Text>
        ) : null}

        <TextInput
          style={[styles.input, styles.message]}
          value={message}
          multiline
          placeholder="Optional note in the invitation"
          placeholderTextColor={colors.outline}
          onChangeText={setMessage}
        />

        {error ? (
          <View style={styles.errorBox}>
            <Text style={styles.errorText}>{error}</Text>
          </View>
        ) : null}

        <TouchableOpacity style={[styles.send, busy && styles.sendBusy]} onPress={() => send()} disabled={busy}>
          {busy ? (
            <ActivityIndicator size="small" color={colors.onPrimary} />
          ) : (
            <Text style={styles.sendText}>Send invitation</Text>
          )}
        </TouchableOpacity>

        <TouchableOpacity onPress={() => send(true)} disabled={busy}>
          <Text style={[styles.dismiss, { textAlign: 'center' }]}>Get an invitation code instead</Text>
        </TouchableOpacity>

        <Text style={styles.footnote}>
          They do not need a TradeFair account yet. The invitation is claimed only by a signed-in
          account whose verified {looksLikePhone ? 'phone number' : 'email address'} matches.
        </Text>
      </View>

      {issued ? (
        <View style={styles.shareCard}>
          <Text style={styles.shareTitle}>{issued.channel === 'code' ? 'Invitation code' : `Invitation created for ${issued.contact}`}</Text>
          {issued.channel === 'code' ? (
            <Text style={styles.shareSent}>Give this code to your employee.</Text>
          ) : issued.delivered ? (
            <Text style={styles.shareSent}>Sent to them.</Text>
          ) : (
            <Text style={styles.shareManual}>
              Not sent automatically{issued.delivery_error ? `: ${issued.delivery_error}` : ''}.
              Share the link yourself.
            </Text>
          )}
          <Text style={styles.token}>{issued.token}</Text>
          <TouchableOpacity style={styles.shareBtn} onPress={share}>
            <Ionicons name="share-social-outline" size={17} color={colors.onPrimary} />
            <Text style={styles.shareBtnText}>Share</Text>
          </TouchableOpacity>
          <Text style={styles.tokenWarning}>
            This is shown once and works once. It is not stored in a form you can read back.
          </Text>
          <TouchableOpacity onPress={() => setIssued(null)}>
            <Text style={styles.dismiss}>Done</Text>
          </TouchableOpacity>
        </View>
      ) : null}

      <View style={styles.list}>
        <Text style={styles.listTitle}>Open invitations ({invitations.length})</Text>
        {invitations.length === 0 ? <Text style={styles.hint}>Nobody is waiting on an invitation.</Text> :
          invitations.map(item => <View key={item.id} style={styles.row}>
            <View style={{ flex: 1 }}>
              <Text style={styles.rowContact}>{item.contact || 'Code invitation'}</Text>
              <Text style={styles.rowMeta}>
                {item.role_name ?? 'no role'} · {item.channel} ·{' '}
                {new Date(item.expires_at).toLocaleDateString()}
                {item.is_expired ? ' · expired' : ''}
              </Text>
            </View>
            <TouchableOpacity onPress={() => revoke(item)} accessibilityLabel="Revoke invitation">
              <Ionicons name="close-circle-outline" size={22} color={colors.onSurfaceVariant} />
            </TouchableOpacity>
          </View>)}
      </View>
      <AuditEventsPanel businessId={businessId} />
      </ScrollView>
    </SafeAreaView>
  );
}

const useStyles = () => {
  const colors = useTradeFairColors();
  return React.useMemo(
    () =>
      StyleSheet.create({
        safe: { flex: 1, backgroundColor: colors.surface },
        center: { flex: 1, alignItems: 'center', justifyContent: 'center' },
        header: {
          flexDirection: 'row',
          alignItems: 'center',
          justifyContent: 'space-between',
          paddingHorizontal: 20,
          paddingVertical: 14,
          borderBottomWidth: StyleSheet.hairlineWidth, borderBottomColor: colors.divider,
        },
        title: { fontSize: 19, fontWeight: '700', color: colors.onSurface },
        roundBtn: { width: 36, height: 36, borderRadius: 18, borderWidth: 1, alignItems: 'center', justifyContent: 'center' },
        form: { padding: 20, gap: 8 },
        label: { fontSize: 14, fontWeight: '600', color: colors.onSurface, marginTop: 6 },
        input: {
          borderWidth: 1,
          borderColor: colors.outlineVariant,
          borderRadius: 10,
          paddingHorizontal: 12,
          paddingVertical: 11,
          fontSize: 15,
          color: colors.onSurface,
          backgroundColor: colors.field,
        },
        message: { minHeight: 70, textAlignVertical: 'top' },
        roleRow: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
        roleChip: {
          paddingHorizontal: 12,
          paddingVertical: 8,
          borderRadius: 999,
          borderWidth: 1,
          borderColor: colors.outlineVariant,
          backgroundColor: colors.field,
        },
        roleChipOn: { backgroundColor: colors.primary, borderColor: colors.primary },
        roleText: { fontSize: 13, color: colors.onSurface },
        roleTextOn: { color: colors.onPrimary, fontWeight: '600' },
        hint: { fontSize: 12, color: colors.onSurfaceVariant },
        errorBox: { padding: 12, borderRadius: 10, backgroundColor: colors.errorContainer, marginTop: 10 },
        errorText: { color: colors.onErrorContainer, fontSize: 13 },
        send: {
          marginTop: 14,
          backgroundColor: colors.primaryContainer,
          borderRadius: 12,
          paddingVertical: 14,
          alignItems: 'center',
        },
        sendBusy: { opacity: 0.75 },
        sendText: { color: colors.onPrimaryContainer, fontSize: 15, fontWeight: '700' },
        footnote: { fontSize: 12, color: colors.onSurfaceVariant, marginTop: 10, lineHeight: 18 },
        shareCard: {
          marginHorizontal: 20,
          padding: 16,
          borderRadius: 14,
          backgroundColor: colors.primaryContainer,
          gap: 8,
        },
        shareTitle: { fontSize: 15, fontWeight: '700', color: colors.onPrimaryContainer },
        shareSent: { fontSize: 13, color: colors.onPrimaryContainer },
        shareManual: { fontSize: 13, color: colors.tertiary, lineHeight: 19 },
        token: {
          fontSize: 14,
          fontFamily: 'monospace',
          color: colors.onSurface,
          backgroundColor: colors.surface,
          padding: 10,
          borderRadius: 8,
        },
        shareBtn: {
          flexDirection: 'row',
          alignItems: 'center',
          justifyContent: 'center',
          gap: 6,
          backgroundColor: colors.primary,
          borderRadius: 10,
          paddingVertical: 11,
        },
        shareBtnText: { color: colors.onPrimary, fontSize: 14, fontWeight: '600' },
        tokenWarning: { fontSize: 12, color: colors.onSurfaceVariant },
        dismiss: { fontSize: 14, color: colors.primary, fontWeight: '600', textAlign: 'right' },
        list: { paddingHorizontal: 20, marginTop: 20 },
        listTitle: {
          fontSize: 15,
          fontWeight: '700',
          color: colors.onSurface,
          marginBottom: 10,
        },
        row: {
          flexDirection: 'row',
          alignItems: 'center',
          gap: 12,
          paddingVertical: 12,
          borderTopWidth: 1,
          borderTopColor: colors.outlineVariant,
        },
        rowContact: { fontSize: 15, color: colors.onSurface, fontWeight: '600' },
        rowMeta: { fontSize: 12, color: colors.onSurfaceVariant, marginTop: 2 },
      }),
    [colors]
  );
};

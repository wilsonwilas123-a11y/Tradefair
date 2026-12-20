/**
 * TradeFair - Invitation Inbox
 *
 * What a person sees after signing up as staff. The backend has already done the matching:
 * `GET /me/invitations` returns only invitations whose contact equals a *verified* contact on this
 * account, so this screen never asks for a code and never lists an invitation the viewer cannot
 * claim.
 *
 * Accepting is the part worth commenting, because the tempting implementation is to treat a
 * non-200 as a failure. It isn't, necessarily:
 *   - `already_member: true` is a *success* with a note. Accept is retry-safe by design (the seat
 *     is created in one transaction with a unique (business, user) constraint), so a double tap or
 *     a second device returns the same membership rather than a second one.
 *   - 409 means the invitation moved — expired, revoked, declined, or the role was deleted. Reload
 *     the list; do not show a red error for something the owner did on purpose.
 *   - 403 means this account is not the invitee, or the contact on it is not verified yet. That one
 *     is genuinely the user's to fix, so it says what to verify.
 */
import React, { useCallback, useEffect, useState } from 'react';
import {
  ActivityIndicator,
  FlatList,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import type { ParamListBase } from '@react-navigation/native';
import type { NativeStackNavigationProp } from '@react-navigation/native-stack';
import { Ionicons } from '@expo/vector-icons';
import { useTradeFairColors } from '@theme';
import { apiService } from '../services/api';
import type { InviteeInvitation } from '../services/api';

interface InvitationInboxScreenProps {
  navigation: NativeStackNavigationProp<ParamListBase>;
  /**
   * App owns `currentBusiness`, and the workspace screen is only registered once it is set — so
   * navigating to 'Home' from here would land on an unregistered route. Hand the accepted business
   * up and let the caller switch.
   */
  onAccepted?: (business: { id: string; name: string }) => void;
  /** Set when the person came from "Join a business" rather than from inside a workspace. */
  onDismiss?: () => void;
}

const JOIN_MESSAGE =
  'An owner must invite you before you can access their business workspace. You can still browse the marketplace with your personal profile.';

function expiresIn(iso: string): string {
  const ms = new Date(iso).getTime() - Date.now();
  if (Number.isNaN(ms)) return '';
  if (ms <= 0) return 'expired';
  const days = Math.floor(ms / 86_400_000);
  if (days >= 1) return `expires in ${days} day${days === 1 ? '' : 's'}`;
  const hours = Math.max(1, Math.floor(ms / 3_600_000));
  return `expires in ${hours}h`;
}

export default function InvitationInboxScreen({
  navigation,
  onAccepted,
  onDismiss,
}: InvitationInboxScreenProps) {
  const colors = useTradeFairColors();
  const styles = useStyles();
  const [items, setItems] = useState<InviteeInvitation[]>([]);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    const res = await apiService.getMyInvitations();
    if (res.success && res.data) {
      setItems(res.data);
    } else {
      setNotice(res.error ?? 'Could not load your invitations.');
    }
    setLoading(false);
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const accept = async (invitation: InviteeInvitation) => {
    setBusyId(invitation.id);
    setNotice(null);
    const res = await apiService.acceptInvitation(invitation.id);
    if (res.success && res.data) {
      setBusyId(null);
      // `already_member` is a success, not a failure: accept is retry-safe, so a double tap or a
      // second device returns the same membership. Either way the seat is ours to walk into.
      onAccepted?.({
        id: res.data.business_id,
        name: res.data.business_name,
      });
      return;
    }
    if (res.status === 409) {
      // State moved underneath us. Say what happened and refresh; this is not an error to retry.
      setNotice(
        res.error ?? 'That invitation is no longer active. Ask the owner to send a new one.'
      );
      await load();
    } else if (res.status === 403) {
      setNotice(
        res.error ??
          'Verify your phone number or email first — the invitation has to match a verified contact on this account.'
      );
    } else {
      setNotice(res.error ?? 'Could not accept that invitation.');
    }
    setBusyId(null);
  };

  const decline = async (invitation: InviteeInvitation) => {
    setBusyId(invitation.id);
    const res = await apiService.declineInvitation(invitation.id);
    if (res.success) {
      setItems((prev) => prev.filter((i) => i.id !== invitation.id));
      setNotice('Invitation declined.');
    } else {
      setNotice(res.error ?? 'Could not decline that invitation.');
    }
    setBusyId(null);
  };

  const renderCard = ({ item }: { item: InviteeInvitation }) => (
    <View style={styles.card}>
      <View style={styles.cardHead}>
        <View style={styles.logoWrap}>
          <Ionicons name="storefront-outline" size={22} color={colors.primary} />
        </View>
        <View style={styles.cardHeadText}>
          <Text style={styles.businessName}>{item.business.name}</Text>
          <Text style={styles.inviter}>
            {item.inviter_name} invited you as {item.role_name ?? 'a team member'}
          </Text>
        </View>
        <TouchableOpacity
          onPress={load}
          accessibilityLabel="Refresh invitations"
          hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}
        >
          <Ionicons name="refresh" size={18} color={colors.onSurfaceVariant} />
        </TouchableOpacity>
      </View>

      {item.branch_name ? <Text style={styles.branch}>Branch: {item.branch_name}</Text> : null}
      {item.message ? <Text style={styles.message}>“{item.message}”</Text> : null}

      <View style={styles.permRow}>
        {item.permissions.length === 0 ? (
          <Text style={styles.permNone}>No specific permissions granted</Text>
        ) : (
          item.permissions.slice(0, 6).map((permission) => (
            <View key={permission} style={styles.permPill}>
              <Text style={styles.permText}>{permission}</Text>
            </View>
          ))
        )}
        {item.permissions.length > 6 ? (
          <Text style={styles.permMore}>+{item.permissions.length - 6} more</Text>
        ) : null}
      </View>

      <View style={styles.cardFoot}>
        <Text style={styles.expiry}>
          {expiresIn(item.expires_at)} · sent to your verified {item.channel}
        </Text>
        <View style={styles.actions}>
          <TouchableOpacity
            style={styles.decline}
            onPress={() => decline(item)}
            disabled={busyId === item.id}
          >
            <Text style={styles.declineText}>Decline</Text>
          </TouchableOpacity>
          <TouchableOpacity
            style={[styles.accept, busyId === item.id && styles.acceptBusy]}
            onPress={() => accept(item)}
            disabled={busyId === item.id}
          >
            {busyId === item.id ? (
              <ActivityIndicator size="small" color={colors.onPrimary} />
            ) : (
              <Text style={styles.acceptText}>Join workspace</Text>
            )}
          </TouchableOpacity>
        </View>
      </View>
    </View>
  );

  return (
    <SafeAreaView style={styles.safe}>
      <View style={styles.header}>
        <Text style={styles.title}>Invitations</Text>
        {onDismiss ? (
          <TouchableOpacity onPress={onDismiss} accessibilityLabel="Close invitations">
            <Ionicons name="close" size={24} color={colors.onSurface} />
          </TouchableOpacity>
        ) : null}
      </View>

      {notice ? (
        <View style={styles.notice}>
          <Text style={styles.noticeText}>{notice}</Text>
        </View>
      ) : null}

      {loading ? (
        <View style={styles.center}>
          <ActivityIndicator size="large" color={colors.primary} />
        </View>
      ) : (
        <FlatList
          data={items}
          keyExtractor={(item) => item.id}
          renderItem={renderCard}
          contentContainerStyle={items.length === 0 ? styles.emptyWrap : styles.list}
          ListEmptyComponent={
            <View style={styles.empty}>
              <Ionicons name="mail-unread-outline" size={34} color={colors.onSurfaceVariant} />
              <Text style={styles.emptyTitle}>No invitations yet</Text>
              <Text style={styles.emptyBody}>{JOIN_MESSAGE}</Text>
              {/* 'Home' is not registered until a business is loaded, so this cannot offer the
                  marketplace directly — that route does not exist yet in this app. What it can do
                  is hand the person back to the setup flow, which is the caller's decision. */}
              {onDismiss ? (
                <TouchableOpacity style={styles.browse} onPress={onDismiss}>
                  <Text style={styles.browseText}>Set up your own business instead</Text>
                </TouchableOpacity>
              ) : null}
            </View>
          }
        />
      )}
    </SafeAreaView>
  );
}

const useStyles = () => {
  const colors = useTradeFairColors();
  return React.useMemo(
    () =>
      StyleSheet.create({
        safe: { flex: 1, backgroundColor: colors.surfaceContainerLow },
        header: {
          flexDirection: 'row',
          alignItems: 'center',
          justifyContent: 'space-between',
          paddingHorizontal: 20,
          paddingVertical: 14,
        },
        title: { fontSize: 22, fontWeight: '700', color: colors.onSurface },
        notice: {
          marginHorizontal: 20,
          marginBottom: 10,
          padding: 12,
          borderRadius: 10,
          backgroundColor: '#FEF3C7',
        },
        noticeText: { color: colors.tertiary, fontSize: 13, lineHeight: 19 },
        center: { flex: 1, alignItems: 'center', justifyContent: 'center' },
        list: { padding: 20, gap: 14 },
        card: {
          backgroundColor: colors.surface,
          borderRadius: 14,
          padding: 16,
          borderWidth: 1,
          borderColor: colors.outlineVariant,
        },
        cardHead: { flexDirection: 'row', alignItems: 'center', gap: 10 },
        cardHeadText: { flex: 1 },
        logoWrap: {
          width: 40,
          height: 40,
          borderRadius: 12,
          backgroundColor: colors.primaryContainer,
          alignItems: 'center',
          justifyContent: 'center',
        },
        businessName: { fontSize: 16, fontWeight: '700', color: colors.onSurface },
        inviter: { fontSize: 13, color: colors.onSurfaceVariant, marginTop: 2 },
        branch: { fontSize: 13, color: colors.onSurfaceVariant, marginTop: 8 },
        message: { fontSize: 14, color: colors.onSurface, marginTop: 8, fontStyle: 'italic' },
        permRow: { flexDirection: 'row', flexWrap: 'wrap', gap: 6, marginTop: 12 },
        permPill: {
          backgroundColor: colors.surfaceContainer,
          borderRadius: 999,
          paddingHorizontal: 10,
          paddingVertical: 4,
        },
        permText: { fontSize: 12, color: colors.onSurface, fontFamily: 'monospace' },
        permMore: { fontSize: 12, color: colors.onSurfaceVariant, alignSelf: 'center' },
        permNone: { fontSize: 12, color: colors.onSurfaceVariant },
        cardFoot: { marginTop: 14 },
        expiry: { fontSize: 12, color: colors.onSurfaceVariant, marginBottom: 10 },
        actions: { flexDirection: 'row', gap: 10, justifyContent: 'flex-end' },
        decline: {
          paddingHorizontal: 14,
          paddingVertical: 10,
          borderRadius: 10,
          borderWidth: 1,
          borderColor: colors.outline,
        },
        declineText: { fontSize: 14, color: colors.onSurface },
        accept: {
          paddingHorizontal: 16,
          paddingVertical: 10,
          borderRadius: 10,
          backgroundColor: colors.primary,
          minWidth: 140,
          alignItems: 'center',
        },
        acceptBusy: { opacity: 0.7 },
        acceptText: { fontSize: 14, fontWeight: '600', color: colors.onPrimary },
        emptyWrap: { flexGrow: 1, alignItems: 'center', justifyContent: 'center', padding: 28 },
        empty: { alignItems: 'center', gap: 10 },
        emptyTitle: { fontSize: 17, fontWeight: '700', color: colors.onSurface },
        emptyBody: {
          fontSize: 14,
          color: colors.onSurfaceVariant,
          textAlign: 'center',
          lineHeight: 21,
          maxWidth: 320,
        },
        browse: {
          marginTop: 8,
          paddingHorizontal: 16,
          paddingVertical: 11,
          borderRadius: 10,
          borderWidth: 1,
          borderColor: colors.primary,
        },
        browseText: { fontSize: 14, color: colors.primary, fontWeight: '600' },
      }),
    [colors]
  );
};

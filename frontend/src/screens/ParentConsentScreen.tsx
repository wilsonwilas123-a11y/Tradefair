import React, { useCallback, useEffect, useState } from 'react';
import {
  ActivityIndicator,
  Linking,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from 'react-native';
import type { NavigationProp, ParamListBase, RouteProp } from '@react-navigation/native';
import { useAuthTokens } from '@theme/auth-tokens';
import { AuthLayout } from './auth/AuthLayout';
import {
  apiService,
  type AgeVerificationSessionInfo,
  type ParentalConsentInfo,
} from '../services/api';

/**
 * Parent/guardian consent for teen accounts (13-17) in strict-age
 * countries — see docs/STORE_POLICIES_AGE_PAYMENTS.md.
 *
 * Two modes in one screen:
 * - Teen mode (no token): the teen sends a consent request to a parent,
 *   sees the one-time manage token to relay, and can revoke. Consent only
 *   unlocks restricted services after the parent verifies their own ID.
 * - Manage mode (token in route params, or pasted): the parent reviews
 *   the request, verifies their ID through the provider's hosted flow,
 *   or revokes. No account is needed — the token is the capability.
 *
 * Strings are hardcoded English, matching AgePolicyGateScreen; the
 * backend gates are authoritative either way.
 */

interface ParentConsentScreenProps {
  navigation: NavigationProp<ParamListBase>;
  route?: RouteProp<ParamListBase, string>;
  onDone?: () => void;
}

export const ParentConsentScreen: React.FC<ParentConsentScreenProps> = ({
  navigation,
  route,
  onDone,
}) => {
  const tokens = useAuthTokens();
  const styles = makeStyles(tokens);
  const routeToken = (route?.params as { token?: string } | undefined)?.token ?? '';

  // Teen-side state
  const [consent, setConsent] = useState<ParentalConsentInfo | null>(null);
  const [needsConsent, setNeedsConsent] = useState<boolean | null>(null);
  const [parentName, setParentName] = useState('');
  const [parentEmail, setParentEmail] = useState('');
  const [freshToken, setFreshToken] = useState<string | null>(null);

  // Parent-side (manage) state
  const [manageToken, setManageToken] = useState(routeToken);
  const [manageConsent, setManageConsent] = useState<ParentalConsentInfo | null>(null);
  const [session, setSession] = useState<AgeVerificationSessionInfo | null>(null);

  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const manageMode = routeToken.length > 0 || manageConsent !== null;

  const loadTeenState = useCallback(async () => {
    const [mine, status] = await Promise.all([
      apiService.getMyParentalConsent(),
      apiService.getAgePolicyStatus(),
    ]);
    if (mine.success && mine.data) {
      setConsent((mine.data.consent as ParentalConsentInfo | null) ?? null);
    }
    if (status.success && status.data) {
      setNeedsConsent(Boolean(status.data.needs_parental_consent));
    }
  }, []);

  useEffect(() => {
    loadTeenState().catch(() => undefined);
  }, [loadTeenState]);

  const loadManage = useCallback(async (token: string) => {
    if (!token) return;
    setBusy(true);
    setError(null);
    const res = await apiService.getParentalConsentManage(token);
    setBusy(false);
    if (res.success && res.data) {
      setManageConsent(res.data);
    } else {
      setError(res.error || 'This consent link is not valid. Ask for a new one.');
    }
  }, []);

  useEffect(() => {
    if (routeToken) {
      loadManage(routeToken).catch(() => undefined);
    }
  }, [routeToken, loadManage]);

  const submitRequest = async () => {
    setError(null);
    setMessage(null);
    if (parentName.trim().length < 2) {
      setError("Enter the parent or guardian's name.");
      return;
    }
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(parentEmail.trim())) {
      setError('Enter a valid email address for the parent or guardian.');
      return;
    }
    setBusy(true);
    const res = await apiService.requestParentalConsent(parentName.trim(), parentEmail.trim());
    setBusy(false);
    if (res.success && res.data) {
      setConsent(res.data);
      setFreshToken(res.data.manage_token ?? null);
      setMessage('Request created. Share the code below with your parent or guardian.');
    } else {
      setError(res.error || 'Could not create the request. Try again.');
    }
  };

  const revokeMine = async () => {
    setBusy(true);
    setError(null);
    const res = await apiService.revokeMyParentalConsent();
    setBusy(false);
    if (res.success && res.data) {
      setConsent(res.data);
      setFreshToken(null);
      setMessage('Consent revoked. Restricted services are locked again.');
    } else {
      setError(res.error || 'Could not revoke. Try again.');
    }
  };

  const startParentVerification = async () => {
    setBusy(true);
    setError(null);
    setMessage(null);
    const res = await apiService.verifyParentalConsentManage(manageToken);
    setBusy(false);
    if (res.success && res.data) {
      setSession(res.data);
      if (res.data.flow_url) {
        await Linking.openURL(res.data.flow_url).catch(() => undefined);
      }
      setMessage('Finish the ID check, then tap “I have finished”.');
    } else {
      setError(res.error || 'ID verification is not available yet.');
    }
  };

  const finishParentVerification = async () => {
    if (!session) return;
    setBusy(true);
    setError(null);
    const res = await apiService.completeAgeVerification(session.provider_session_id);
    setBusy(false);
    if (res.success && res.data?.status === 'completed') {
      setMessage('Thank you — consent verified.');
      await loadManage(manageToken);
    } else {
      setError('The check could not be confirmed yet. Please try again.');
    }
  };

  const revokeManage = async () => {
    setBusy(true);
    setError(null);
    const res = await apiService.revokeParentalConsentManage(manageToken);
    setBusy(false);
    if (res.success && res.data) {
      setManageConsent(res.data);
      setMessage('Consent revoked.');
    } else {
      setError(res.error || 'Could not revoke. Try again.');
    }
  };

  const statusLine = (c: ParentalConsentInfo | null): string => {
    if (!c) return 'No request yet.';
    if (c.status === 'verified') return 'Verified — restricted services are unlocked.';
    if (c.status === 'revoked') return 'Revoked.';
    return 'Waiting for the parent or guardian to verify their ID.';
  };

  const content = manageMode ? (
    <View style={styles.form}>
      {!manageConsent ? (
        <>
          <Text style={styles.body} maxFontSizeMultiplier={1.2}>
            Paste the consent code you were given, or open this screen from the link you received.
          </Text>
          <TextInput
            value={manageToken}
            onChangeText={setManageToken}
            placeholder="Consent code"
            placeholderTextColor={tokens.colors.textSecondary}
            style={styles.input}
            autoCapitalize="none"
            autoCorrect={false}
          />
          <TouchableOpacity
            style={styles.submit}
            onPress={() => { loadManage(manageToken.trim()).catch(() => undefined); }}
            disabled={busy || !manageToken.trim()}
            accessibilityRole="button"
          >
            {busy ? (
              <ActivityIndicator color={tokens.colors.buttonPrimaryText} />
            ) : (
              <Text style={styles.submitText} maxFontSizeMultiplier={1.15}>
                Load request
              </Text>
            )}
          </TouchableOpacity>
        </>
      ) : (
        <>
          <View style={styles.notice}>
            <Text style={styles.noticeTitle} maxFontSizeMultiplier={1.15}>
              {manageConsent.teen_first_name
                ? `${manageConsent.teen_first_name} asked for your consent`
                : 'A teen asked for your consent'}
            </Text>
            <Text style={styles.noticeText} maxFontSizeMultiplier={1.2}>
              {statusLine(manageConsent)} To consent, verify your ID — TradeFair never sees your
              documents; the check happens with our verification partner.
            </Text>
          </View>
          {manageConsent.status === 'pending' ? (
            <>
              <TouchableOpacity
                style={styles.submit}
                onPress={startParentVerification}
                disabled={busy}
                accessibilityRole="button"
              >
                {busy && !session ? (
                  <ActivityIndicator color={tokens.colors.buttonPrimaryText} />
                ) : (
                  <Text style={styles.submitText} maxFontSizeMultiplier={1.15}>
                    Verify my ID and consent
                  </Text>
                )}
              </TouchableOpacity>
              {session ? (
                <TouchableOpacity
                  style={styles.secondary}
                  onPress={finishParentVerification}
                  disabled={busy}
                  accessibilityRole="button"
                >
                  <Text style={styles.secondaryText} maxFontSizeMultiplier={1.15}>
                    I have finished the check
                  </Text>
                </TouchableOpacity>
              ) : null}
              <TouchableOpacity
                style={styles.secondary}
                onPress={revokeManage}
                disabled={busy}
                accessibilityRole="button"
              >
                <Text style={styles.secondaryText} maxFontSizeMultiplier={1.15}>
                  I do not consent (revoke)
                </Text>
              </TouchableOpacity>
            </>
          ) : null}
        </>
      )}
    </View>
  ) : (
    <View style={styles.form}>
      <View style={styles.notice}>
        <Text style={styles.noticeTitle} maxFontSizeMultiplier={1.15}>
          A parent or guardian needs to consent
        </Text>
        <Text style={styles.noticeText} maxFontSizeMultiplier={1.2}>
          Your account is for ages 13–17 in a country with strict age rules. Buying plans,
          booking deliveries, selling ads and receiving payouts stay locked until a parent or
          guardian verifies their ID and consents. Browsing stays open.
        </Text>
      </View>

      <Text style={styles.body} maxFontSizeMultiplier={1.2}>
        Current status: {statusLine(consent)}
      </Text>

      {freshToken ? (
        <View style={styles.tokenBox}>
          <Text style={styles.tokenLabel} maxFontSizeMultiplier={1.15}>
            Share this code with your parent or guardian (shown once):
          </Text>
          <Text style={styles.token} selectable maxFontSizeMultiplier={1.2}>
            {freshToken}
          </Text>
          <Text style={styles.body} maxFontSizeMultiplier={1.2}>
            They open TradeFair, go to Parent consent, and paste the code. If you lose it, revoke
            below and send a new request.
          </Text>
        </View>
      ) : null}

      {!consent || consent.status === 'revoked' ? (
        <>
          <Text style={styles.fieldLabel} maxFontSizeMultiplier={1.15}>
            Parent or guardian name
          </Text>
          <TextInput
            value={parentName}
            onChangeText={setParentName}
            placeholder="Full name"
            placeholderTextColor={tokens.colors.textSecondary}
            style={styles.input}
            autoCapitalize="words"
          />
          <Text style={styles.fieldLabel} maxFontSizeMultiplier={1.15}>
            Parent or guardian email
          </Text>
          <TextInput
            value={parentEmail}
            onChangeText={setParentEmail}
            placeholder="name@example.com"
            placeholderTextColor={tokens.colors.textSecondary}
            style={styles.input}
            autoCapitalize="none"
            autoCorrect={false}
            keyboardType="email-address"
          />
          <TouchableOpacity
            style={styles.submit}
            onPress={submitRequest}
            disabled={busy}
            accessibilityRole="button"
          >
            {busy ? (
              <ActivityIndicator color={tokens.colors.buttonPrimaryText} />
            ) : (
              <Text style={styles.submitText} maxFontSizeMultiplier={1.15}>
                Send consent request
              </Text>
            )}
          </TouchableOpacity>
        </>
      ) : (
        <TouchableOpacity
          style={styles.secondary}
          onPress={revokeMine}
          disabled={busy}
          accessibilityRole="button"
        >
          <Text style={styles.secondaryText} maxFontSizeMultiplier={1.15}>
            Revoke consent
          </Text>
        </TouchableOpacity>
      )}

      <View style={styles.tokenBox}>
        <Text style={styles.tokenLabel} maxFontSizeMultiplier={1.15}>
          I am the parent or guardian and I have a code:
        </Text>
        <TextInput
          value={manageToken}
          onChangeText={setManageToken}
          placeholder="Consent code"
          placeholderTextColor={tokens.colors.textSecondary}
          style={styles.input}
          autoCapitalize="none"
          autoCorrect={false}
        />
        <TouchableOpacity
          style={styles.secondary}
          onPress={() => { loadManage(manageToken.trim()).catch(() => undefined); }}
          disabled={busy || !manageToken.trim()}
          accessibilityRole="button"
        >
          <Text style={styles.secondaryText} maxFontSizeMultiplier={1.15}>
            Open the consent request
          </Text>
        </TouchableOpacity>
      </View>

      <TouchableOpacity
        style={styles.secondary}
        onPress={() => {
          if (onDone) onDone();
          else if (navigation.canGoBack()) navigation.goBack();
        }}
        accessibilityRole="button"
      >
        <Text style={styles.secondaryText} maxFontSizeMultiplier={1.15}>
          {needsConsent ? 'Continue with limited access' : 'Done'}
        </Text>
      </TouchableOpacity>
    </View>
  );

  return (
    <AuthLayout
      showBack={!onDone}
      title="Parent consent"
      subtitle="A verified parent or guardian unlocks restricted services for teen accounts."
    >
      <View style={styles.form}>
        {error ? (
          <Text accessibilityLiveRegion="polite" style={styles.error} maxFontSizeMultiplier={1.2}>
            {error}
          </Text>
        ) : null}
        {message ? (
          <Text accessibilityLiveRegion="polite" style={styles.message} maxFontSizeMultiplier={1.2}>
            {message}
          </Text>
        ) : null}
        {content}
      </View>
    </AuthLayout>
  );
};

const makeStyles = (tokens: ReturnType<typeof useAuthTokens>) =>
  StyleSheet.create({
    form: { gap: 14, minWidth: 0, flexShrink: 1 },
    notice: {
      gap: 6,
      padding: 14,
      borderRadius: 12,
      borderWidth: 1,
      borderColor: tokens.colors.dividerLine,
      backgroundColor: tokens.colors.buttonSecondaryBg,
    },
    noticeTitle: { color: tokens.colors.textPrimary, fontSize: 14, fontWeight: '700' },
    noticeText: { flexShrink: 1, minWidth: 0, color: tokens.colors.textSecondary, fontSize: 13, lineHeight: 19 },
    body: { color: tokens.colors.textSecondary, fontSize: 13, lineHeight: 19 },
    fieldLabel: { color: tokens.colors.textPrimary, fontSize: 13, fontWeight: '700' },
    input: {
      borderWidth: 1,
      borderColor: tokens.colors.dividerLine,
      borderRadius: 12,
      paddingHorizontal: 12,
      paddingVertical: 12,
      fontSize: 15,
      color: tokens.colors.textPrimary,
      backgroundColor: tokens.colors.surface,
    },
    submit: {
      alignItems: 'center',
      paddingVertical: 14,
      borderRadius: 12,
      backgroundColor: tokens.colors.buttonPrimary,
      borderWidth: 1,
      borderColor: tokens.colors.buttonPrimary,
    },
    submitText: { color: tokens.colors.buttonPrimaryText, fontSize: 15, fontWeight: '700' },
    secondary: {
      alignItems: 'center',
      paddingVertical: 12,
      borderRadius: 12,
      borderWidth: 1,
      borderColor: tokens.colors.textSecondary,
      backgroundColor: tokens.colors.buttonSecondaryBg,
    },
    secondaryText: { color: tokens.colors.textPrimary, fontSize: 14, fontWeight: '700' },
    tokenBox: { gap: 6, padding: 12, borderWidth: 1, borderColor: tokens.colors.dividerLine, borderRadius: 12 },
    tokenLabel: { color: tokens.colors.textPrimary, fontSize: 13, fontWeight: '700' },
    token: { color: tokens.colors.textPrimary, fontSize: 13, fontFamily: 'monospace' },
    error: { color: tokens.colors.textError, fontSize: 13, lineHeight: 19 },
    message: { color: tokens.colors.textSecondary, fontSize: 13, lineHeight: 19 },
  });

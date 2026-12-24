import React, { useState } from 'react';
import { ActivityIndicator, StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import type { NavigationProp, ParamListBase } from '@react-navigation/native';
import { useAuthTokens } from '@theme/auth-tokens';
import { useAppLocale } from '../i18n';
import { AuthLayout } from './auth/AuthLayout';
import {
  AgePolicyFields,
  isValidDateOfBirth,
  type AgePolicyFieldErrors,
  type PolicyDocument,
} from './auth/AgePolicyFields';
import type { AgePolicyFields as AgePolicyPayload } from '../services/api';

interface AgePolicyGateScreenProps {
  navigation: NavigationProp<ParamListBase>;
  onComplete: (fields: AgePolicyPayload) => Promise<void>;
  onLogout: () => Promise<void>;
}

export const AgePolicyGateScreen: React.FC<AgePolicyGateScreenProps> = ({
  navigation,
  onComplete,
  onLogout,
}) => {
  const tokens = useAuthTokens();
  const styles = makeStyles(tokens);
  const [dateOfBirth, setDateOfBirth] = useState('');
  const [termsAccepted, setTermsAccepted] = useState(false);
  const [privacyAccepted, setPrivacyAccepted] = useState(false);
  const [errors, setErrors] = useState<AgePolicyFieldErrors>({});
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const openPolicy = (document: PolicyDocument) =>
    navigation.navigate('Policy', { document });

  const submit = async () => {
    const nextErrors: AgePolicyFieldErrors = {};
    if (!isValidDateOfBirth(dateOfBirth)) {
      nextErrors.dateOfBirth = 'Enter a valid date in YYYY-MM-DD format (not a future date).';
    }
    if (!termsAccepted) nextErrors.terms = 'Accept the Terms of Service to continue.';
    if (!privacyAccepted) nextErrors.privacy = 'Accept the Privacy Policy to continue.';
    setErrors(nextErrors);
    if (Object.keys(nextErrors).length > 0) return;

    setBusy(true);
    setMessage(null);
    try {
      await onComplete({
        date_of_birth: dateOfBirth,
        terms_accepted: true,
        privacy_accepted: true,
      });
    } catch (error: unknown) {
      setMessage(error instanceof Error ? error.message : 'Could not save your age and policy choices. Try again.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthLayout
      showBack={false}
      title="A quick account check"
      subtitle="We need your age and policy choices before you can continue using TradeFair."
    >
      <View style={styles.form}>
        <View style={styles.notice}>
          <Text style={styles.noticeTitle} maxFontSizeMultiplier={1.15}>Your account is temporarily limited</Text>
          <Text style={styles.noticeText} maxFontSizeMultiplier={1.2}>
            We could not confirm age-policy details for this account. Access stays paused until you
            complete this check. TradeFair uses your date of birth to apply the right protections;
            the server determines your age status.
          </Text>
        </View>
        <AgePolicyFields
          dateOfBirth={dateOfBirth}
          onDateOfBirthChange={(value) => {
            setDateOfBirth(value);
            setErrors((current) => ({ ...current, dateOfBirth: undefined }));
          }}
          termsAccepted={termsAccepted}
          onTermsAcceptedChange={(value) => {
            setTermsAccepted(value);
            setErrors((current) => ({ ...current, terms: undefined }));
          }}
          privacyAccepted={privacyAccepted}
          onPrivacyAcceptedChange={(value) => {
            setPrivacyAccepted(value);
            setErrors((current) => ({ ...current, privacy: undefined }));
          }}
          errors={errors}
          onOpenPolicy={openPolicy}
        />
        {message ? (
          <Text accessibilityLiveRegion="polite" style={styles.error} maxFontSizeMultiplier={1.2}>
            {message}
          </Text>
        ) : null}
        <TouchableOpacity
          style={[styles.submit, busy ? styles.disabled : null]}
          onPress={submit}
          disabled={busy}
          accessibilityRole="button"
          accessibilityState={{ disabled: busy }}
        >
          {busy ? <ActivityIndicator color={tokens.colors.buttonPrimaryText} /> : null}
          <Text style={styles.submitText} maxFontSizeMultiplier={1.15}>
            {busy ? 'Saving…' : 'Save and continue'}
          </Text>
        </TouchableOpacity>
        <TouchableOpacity style={styles.signOut} onPress={onLogout} accessibilityRole="button">
          <Text style={styles.signOutText} maxFontSizeMultiplier={1.15}>Sign out</Text>
        </TouchableOpacity>
      </View>
    </AuthLayout>
  );
};

const makeStyles = (tokens: ReturnType<typeof useAuthTokens>) =>
  StyleSheet.create({
    form: { gap: 18, minWidth: 0, flexShrink: 1 },
    notice: {
      gap: 6,
      padding: 14,
      borderRadius: 12,
      borderWidth: 1,
      borderColor: tokens.colors.dividerLine,
      backgroundColor: tokens.colors.buttonSecondaryBg,
    },
    noticeTitle: { color: tokens.colors.textPrimary, fontSize: 14, fontWeight: '700' },
    noticeText: {
      flexShrink: 1,
      minWidth: 0,
      color: tokens.colors.textSecondary,
      fontSize: 13,
      lineHeight: 19,
    },
    error: { color: tokens.colors.textError, fontSize: 13, lineHeight: 19 },
    submit: {
      minHeight: 52,
      borderRadius: 12,
      backgroundColor: tokens.colors.buttonPrimary,
      flexDirection: 'row',
      alignItems: 'center',
      justifyContent: 'center',
      gap: 8,
      paddingHorizontal: 12,
    },
    submitText: {
      color: tokens.colors.buttonPrimaryText,
      fontSize: 15,
      fontWeight: '700',
    },
    disabled: { opacity: 0.7 },
    signOut: { minHeight: 44, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 10 },
    signOutText: { color: tokens.colors.textLink, fontSize: 14, fontWeight: '700' },
  });

export default AgePolicyGateScreen;

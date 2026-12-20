import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Alert, StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import type { NavigationProp, ParamListBase } from '@react-navigation/native';
import { useAuthTokens, type AuthTokens } from '@theme/auth-tokens';
import { useResponsive } from '@utils/scaling';
import { AuthLayout } from './AuthLayout';
import { goBackSafe } from './authBack';
import { OtpInput } from './OtpInput';

const OTP_LENGTH = 6;

interface VerificationScreenProps {
  navigation: NavigationProp<ParamListBase>;
  onVerify: (code: string) => Promise<void>;
  onResend?: () => Promise<void>;
  contactMethod?: 'phone' | 'email';
  contactValue?: string;
  isSignup?: boolean;
}

export const VerificationScreen: React.FC<VerificationScreenProps> = ({
  navigation,
  onVerify,
  onResend,
  contactMethod = 'phone',
  contactValue,
  isSignup = false,
}) => {
  const authTokens = useAuthTokens();
  const styles = makeStyles(authTokens);
  const { scaleFont } = useResponsive();
  const [code, setCode] = useState('');
  const [error, setError] = useState<string | undefined>(undefined);
  const [errorKey, setErrorKey] = useState(0);
  const [loading, setLoading] = useState(false);
  const [resendLoading, setResendLoading] = useState(false);
  const [resendCooldown, setResendCooldown] = useState(0);
  const submittingRef = useRef(false);

  useEffect(() => {
    if (resendCooldown <= 0) {
      return;
    }
    const timer = setInterval(() => {
      setResendCooldown((c) => (c > 0 ? c - 1 : 0));
    }, 1000);
    return () => clearInterval(timer);
  }, [resendCooldown]);

  // Takes the code as an argument. The old version read `code` from state,
  // which was still the PREVIOUS value when auto-submit fired, so the last
  // digit was missing from what was verified.
  const submit = useCallback(
    async (value: string) => {
      if (submittingRef.current || value.length !== OTP_LENGTH) {
        return;
      }
      submittingRef.current = true;
      setError(undefined);
      setLoading(true);
      try {
        await onVerify(value);
      } catch (err: unknown) {
        const message = err instanceof Error ? err.message : 'That code is not right. Try again.';
        setError(message);
        setErrorKey((k) => k + 1);
        setCode('');
      } finally {
        submittingRef.current = false;
        setLoading(false);
      }
    },
    [onVerify],
  );

  const handleChange = useCallback(
    (digits: string) => {
      setCode(digits);
      setError(undefined);
      if (digits.length === OTP_LENGTH) {
        submit(digits);
      }
    },
    [submit],
  );

  const handleResend = async () => {
    if (!onResend || resendCooldown > 0 || resendLoading) {
      return;
    }
    setResendLoading(true);
    try {
      await onResend();
      setResendCooldown(60);
      setCode('');
      setError(undefined);
    } catch (err: unknown) {
      const message = err instanceof Error ? err.message : 'Could not resend code. Please try again.';
      Alert.alert('Failed to resend', message);
    } finally {
      setResendLoading(false);
    }
  };

  const formatContact = (value: string) => {
    if (contactMethod === 'phone') {
      const match = value.match(/^\+(\d{1,3})(\d{3})(\d{3})(\d{4})$/);
      if (match) {
        return `+${match[1]} ${match[2]} ${match[3]} ${match[4]}`;
      }
    }
    return value;
  };

  const footer = (
    <TouchableOpacity onPress={() => goBackSafe(navigation, 'RoleSelection')} hitSlop={{ top: 10, bottom: 10, left: 8, right: 8 }}>
      <Text style={styles.footerLink}>Back</Text>
    </TouchableOpacity>
  );

  const title = isSignup ? 'Verify your account' : 'Verify your identity';
  const canVerify = code.length === OTP_LENGTH && !loading;

  return (
    <AuthLayout
      showBack
      onBack={() => goBackSafe(navigation, 'RoleSelection')}
      title={title}
      subtitle={
        <>
          We&apos;ve sent a 6-digit code to{' '}
          <Text style={styles.contactHighlight}>{formatContact(contactValue || '')}</Text>.
        </>
      }
      footer={footer}
    >
      <View style={styles.form} testID="verify-form">
        {/* One component, one error message, shown once under the boxes */}
        <OtpInput
          value={code}
          onChangeText={handleChange}
          error={error}
          errorKey={errorKey}
          editable={!loading}
        />

        <TouchableOpacity
          style={[styles.primaryButton, !canVerify && styles.disabled]}
          onPress={() => submit(code)}
          disabled={!canVerify}
          activeOpacity={0.82}
          testID="verify-button"
        >
          <Text style={styles.primaryButtonText}>{loading ? 'Verifying…' : 'Verify'}</Text>
          {!loading && (
            <Ionicons name="checkmark" size={scaleFont(18)} color={authTokens.colors.buttonPrimaryText} />
          )}
        </TouchableOpacity>

        {onResend && (
          <TouchableOpacity
            style={styles.resendButton}
            onPress={handleResend}
            disabled={resendCooldown > 0 || resendLoading}
            activeOpacity={0.75}
          >
            <Text style={[styles.resendText, (resendCooldown > 0 || resendLoading) && styles.resendMuted]}>
              {resendCooldown > 0
                ? `Resend code in ${resendCooldown}s`
                : resendLoading
                  ? 'Sending…'
                  : "Didn't get the code? Resend"}
            </Text>
          </TouchableOpacity>
        )}
      </View>
    </AuthLayout>
  );
};

const makeStyles = (authTokens: AuthTokens) => StyleSheet.create({
  contactHighlight: {
    color: authTokens.colors.textPrimary,
    fontWeight: '600',
  },
  form: { gap: 20, alignItems: 'center' },
  primaryButton: {
    alignSelf: 'stretch',
    minHeight: 56,
    borderRadius: 12,
    backgroundColor: authTokens.colors.buttonPrimary,
    flexDirection: 'row',
    justifyContent: 'center',
    alignItems: 'center',
    gap: 9,
  },
  primaryButtonText: { color: authTokens.colors.buttonPrimaryText, fontSize: 16, fontWeight: '700' },
  disabled: { opacity: 0.5 },
  resendButton: { paddingVertical: 8 },
  resendText: {
    color: authTokens.colors.green,
    fontSize: 14,
    fontWeight: '600',
  },
  resendMuted: { color: authTokens.colors.textSecondary },
  footerLink: { color: authTokens.colors.textPrimary, fontSize: 15, fontWeight: '700' },
});
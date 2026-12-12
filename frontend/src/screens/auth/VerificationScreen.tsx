import React, { useCallback, useEffect, useState } from 'react';
import { Alert, KeyboardAvoidingView, Platform, ScrollView, StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import type { NavigationProp, ParamListBase } from '@react-navigation/native';
import { AnimatedInput } from '@components/common';
import { authTokens } from '@theme/auth-tokens';
import { useResponsive } from '@utils/scaling';
import { AuthLayout } from './AuthLayout';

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
  const { scaleFont } = useResponsive();
  const [code, setCode] = useState(['', '', '', '', '', '']);
  const [error, setError] = useState<string | undefined>(undefined);
  const [loading, setLoading] = useState(false);
  const [resendLoading, setResendLoading] = useState(false);
  const [resendCooldown, setResendCooldown] = useState(0);

  useEffect(() => {
    if (resendCooldown > 0) {
      const timer = setInterval(() => {
        setResendCooldown((c) => (c > 0 ? c - 1 : 0));
      }, 1000);
      return () => clearInterval(timer);
    }
  }, [resendCooldown]);

  const handleCodeChange = useCallback((index: number, value: string) => {
    if (value.length > 1) return;
    const nextCode = [...code];
    nextCode[index] = value;
    setCode(nextCode);
    setError(undefined);

    if (nextCode.every((c) => c)) {
      handleVerify();
    }
  }, [code]);

  const handleVerify = async () => {
    const fullCode = code.join('');
    if (fullCode.length !== 6) return;

    setError(undefined);
    setLoading(true);
    try {
      await onVerify(fullCode);
    } catch (err: unknown) {
      const message = err instanceof Error ? err.message : 'Invalid code. Please try again.';
      setError(message);
    } finally {
      setLoading(false);
    }
  };

  const handleResend = async () => {
    if (!onResend || resendCooldown > 0) return;
    setResendLoading(true);
    try {
      await onResend();
      setResendCooldown(60);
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
      if (match) return `+${match[1]} ${match[2]} ${match[3]} ${match[4]}`;
      return value;
    }
    return value;
  };

  const footer = (
    <View style={styles.footer}>
      <TouchableOpacity
        style={styles.footerLinkWrap}
        onPress={() => navigation.goBack()}
      >
        <Text style={styles.footerLink}>Back</Text>
      </TouchableOpacity>
    </View>
  );

  const title = isSignup ? 'Verify your account' : 'Verify your identity';

  return (
    <AuthLayout
      showBack
      onBack={() => navigation.goBack()}
      title={title}
      footer={footer}
    >
      <KeyboardAvoidingView
        behavior={Platform.OS === 'ios' ? 'padding' : 'height'}
        style={styles.keyboardAvoiding}
        keyboardVerticalOffset={authTokens.spacing.headerHeight}
      >
        <ScrollView
          contentContainerStyle={styles.scrollContent}
          keyboardShouldPersistTaps="handled"
          showsVerticalScrollIndicator={false}
          testID="verify-scroll"
        >
          <View style={styles.formIntro}>
            <Text style={styles.subtitle}>
              We&apos;ve sent a 6-digit code to{' '}
              <Text style={styles.contactHighlight}>{formatContact(contactValue || '')}</Text>
              .
            </Text>
          </View>

          <View style={styles.form} testID="verify-form">
            <View style={styles.codeContainer}>
              {code.map((char, index) => (
                <AnimatedInput
                  key={index}
                  value={char}
                  onChangeText={(text: string) => handleCodeChange(index, text)}
                  keyboardType="number-pad"
                  autoComplete="one-time-code"
                  secureTextEntry={false}
                  placeholder="•"
                  style={styles.codeInput}
                  label={`Code ${index + 1}`}
                  error={index === 0 ? error : undefined}
                  maxLength={1}
                  textAlign="center"
                />
              ))}
            </View>

            {error && (
              <View style={styles.errorContainer}>
                <Ionicons name="alert-circle-outline" size={16} color={authTokens.colors.textError} />
                <Text style={styles.errorText}>{error}</Text>
              </View>
            )}

            {onResend && (
              <TouchableOpacity
                style={styles.resendButton}
                onPress={handleResend}
                disabled={resendCooldown > 0 || resendLoading}
                activeOpacity={0.75}
              >
                <Text style={styles.resendText}>
                  {resendCooldown > 0
                    ? `Resend code in ${resendCooldown}s`
                    : resendLoading
                      ? 'Sending…'
                      : "Didn't get the code? Resend"}
                </Text>
              </TouchableOpacity>
            )}
          </View>
        </ScrollView>
      </KeyboardAvoidingView>
    </AuthLayout>
  );
};

const styles = StyleSheet.create({
  keyboardAvoiding: { flex: 1 },
  scrollContent: {
    flexGrow: 1,
    paddingHorizontal: authTokens.spacing.screenPadding,
    paddingTop: authTokens.spacing.fieldGap,
  },
  formIntro: { marginBottom: 24 },
  subtitle: {
    color: authTokens.colors.textSecondary,
    fontSize: 13,
    lineHeight: 21,
    marginTop: 6,
    textAlign: 'center',
  },
  contactHighlight: {
    color: authTokens.colors.textPrimary,
    fontWeight: '600',
  },
  form: { gap: 16, alignItems: 'center' },
  codeContainer: {
    flexDirection: 'row',
    gap: 8,
    justifyContent: 'center',
    alignItems: 'center',
  },
  codeInput: {
    width: 48,
    height: 56,
  },
  errorContainer: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 6,
    marginTop: -4,
  },
  errorText: {
    color: authTokens.colors.textError,
    fontSize: 12,
    fontWeight: '500',
  },
  resendButton: {
    marginTop: 8,
    paddingVertical: 8,
  },
  resendText: {
    color: authTokens.colors.green,
    fontSize: 13,
    fontWeight: '600',
  },
  footer: {
    alignItems: 'center',
    justifyContent: 'center',
  },
  footerLinkWrap: { marginTop: 8 },
  footerLink: { color: authTokens.colors.green, fontSize: 13, fontWeight: '700' },
});

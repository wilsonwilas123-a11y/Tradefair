import React, { useCallback, useState } from 'react';
import { StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import type { NavigationProp, ParamListBase } from '@react-navigation/native';
import CountryPicker, {
  getEmojiFlag,
  type Country,
  type CountryCode,
} from 'react-native-country-picker-modal';
import { AnimatedInput } from '@components/common';
import { useAuthTokens, type AuthTokens } from '@theme/auth-tokens';
import { useResponsive } from '@utils/scaling';
import { AuthLayout } from './AuthLayout';
import { goBackSafe } from './authBack';
import { FormBanner } from './AuthShared';


interface ForgotPasswordScreenProps {
  navigation: NavigationProp<ParamListBase>;
  onForgotPassword: (identifier: string, identifierType: 'phone' | 'email', countryCode?: string) => Promise<void>;
  onConfirmReset: (
    identifier: string,
    identifierType: 'phone' | 'email',
    code: string,
    newPassword: string,
    countryCode?: string,
  ) => Promise<void>;
}

export const ForgotPasswordScreen: React.FC<ForgotPasswordScreenProps> = ({
  navigation,
  onForgotPassword,
  onConfirmReset,
}) => {
  const authTokens = useAuthTokens();
  const styles = makeStyles(authTokens);
  const { scaleFont } = useResponsive();
  const [mode, setMode] = useState<'phone' | 'email'>('phone');
  const [identifier, setIdentifier] = useState('');
  const [identifierError, setIdentifierError] = useState<string | undefined>(undefined);
  const [countryCode, setCountryCode] = useState<CountryCode>('NG');
  const [dialCode, setDialCode] = useState('234');
  const [countryPickerVisible, setCountryPickerVisible] = useState(false);
  const [loading, setLoading] = useState(false);
  // Set once a code has been requested; the screen then asks for the code and new password.
  const [sentTo, setSentTo] = useState<string | null>(null);
  const [code, setCode] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmError, setConfirmError] = useState<string | undefined>(undefined);
  const [sendError, setSendError] = useState<string | undefined>(undefined);
  const [resetDone, setResetDone] = useState(false);

  const handleModeChange = useCallback((nextMode: 'phone' | 'email') => {
    setMode(nextMode);
    setIdentifier('');
    setIdentifierError(undefined);
  }, []);

  const modeLabel = mode === 'phone' ? 'Phone Number' : 'Email Address';

  const identifierPlaceholder =
    mode === 'phone'
      ? countryCode === 'NG'
        ? '080 1234 5678'
        : 'Phone number'
      : 'name@business.ng';

  const buildPhoneNumber = useCallback((raw: string): string => {
    const compact = raw.replace(/[\s\-()]/g, '');
    const national = compact.replace(/^0+/, '');
    if (compact.startsWith('+')) {
      return compact;
    }
    if (national.startsWith(dialCode) && national.length > dialCode.length + 4) {
      return `+${national}`;
    }
    return `+${dialCode}${national}`;
  }, [dialCode]);

  const validateForgot = useCallback((): boolean => {
    const raw = identifier.trim();

    if (!raw) {
      setIdentifierError(`Enter your ${modeLabel.toLowerCase()}.`);
      return false;
    }

    if (mode === 'email' && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(raw)) {
      setIdentifierError('Enter a valid email address.');
      return false;
    }

    if (
      mode === 'phone' &&
      !/^\+?\d{7,15}$/.test(raw.replace(/[\s\-()]/g, ''))
    ) {
      setIdentifierError('Enter a valid phone number.');
      return false;
    }

    setIdentifierError(undefined);
    return true;
  }, [identifier, mode, modeLabel]);

  const handleSubmit = async () => {
    if (loading) {
      return;
    }
    if (!validateForgot()) {
      return;
    }

    const raw = identifier.trim();
    // Bug fix: phone numbers are now sent in full +<dial code> format, the same
    // way Login sends them. Before, the raw "0801..." text was sent as typed.
    const target = mode === 'phone' ? buildPhoneNumber(raw) : raw;

    setSendError(undefined);
    setLoading(true);
    try {
      await onForgotPassword(target, mode, countryCode);
      setSentTo(target);
    } catch (error: unknown) {
      const message = error instanceof Error ? error.message : 'Could not send the reset code. Please try again.';
      setSendError(message);
    } finally {
      setLoading(false);
    }
  };

  const handleConfirm = async () => {
    if (loading || !sentTo) {
      return;
    }
    if (code.trim().length < 8 || newPassword.length < 8) {
      setConfirmError('Enter the code from your message and a password of at least 8 characters.');
      return;
    }
    setConfirmError(undefined);
    setLoading(true);
    try {
      await onConfirmReset(sentTo, mode, code.trim(), newPassword, countryCode);
      setResetDone(true);
    } catch (error: unknown) {
      setConfirmError(error instanceof Error ? error.message : 'Could not reset the password.');
    } finally {
      setLoading(false);
    }
  };

  const footer = (
    <TouchableOpacity
      onPress={() => goBackSafe(navigation, 'Login')}
      accessibilityRole="link"
      hitSlop={{ top: 12, bottom: 12, left: 8, right: 8 }}
    >
      <Text style={styles.footerLink}>Back to sign in</Text>
    </TouchableOpacity>
  );

  return (
    <>
      <AuthLayout
        showBack
        onBack={() => goBackSafe(navigation, 'Login')}
        title="Reset password"
        subtitle="Enter your phone or email and we'll send you a code to reset your password."
        footer={footer}
      >
        {resetDone ? (
          <View style={styles.form} testID="reset-done">
            <FormBanner tone="success" title="Password updated" message="Sign in with your new password." />
            <TouchableOpacity
              style={styles.primaryButton}
              onPress={() => goBackSafe(navigation, 'Login')}
              accessibilityRole="button"
              activeOpacity={0.82}
              testID="back-to-login-button"
            >
              <Text style={styles.primaryButtonText}>Back to sign in</Text>
              <Ionicons name="arrow-forward" size={scaleFont(16)} color={authTokens.colors.buttonPrimaryText} />
            </TouchableOpacity>
          </View>
        ) : sentTo ? (
          <View style={styles.form} testID="confirm-form">
            <FormBanner tone="success" title="Code sent" message={`We sent a reset code to ${sentTo}.`} />
            <AnimatedInput
              label="Reset code"
              value={code}
              onChangeText={(text: string) => {
                setCode(text.toUpperCase());
                setConfirmError(undefined);
              }}
              placeholder="XXXX-XXXX-XXXX"
              autoCapitalize="characters"
              autoCorrect={false}
            />
            <AnimatedInput
              label="New password"
              value={newPassword}
              onChangeText={(text: string) => {
                setNewPassword(text);
                setConfirmError(undefined);
              }}
              secureTextEntry
              autoCapitalize="none"
              error={confirmError}
            />
            <TouchableOpacity
              style={[styles.primaryButton, loading && styles.disabled]}
              onPress={handleConfirm}
              disabled={loading}
              accessibilityRole="button"
              accessibilityState={{ disabled: loading, busy: loading }}
              activeOpacity={0.82}
              testID="confirm-reset-button"
            >
              <Text style={styles.primaryButtonText}>{loading ? 'Saving…' : 'Set new password'}</Text>
            </TouchableOpacity>
          </View>
        ) : (
        <View style={styles.form} testID="forgot-form">
          {sendError && <FormBanner tone="error" title="Couldn't send the code" message={sendError} />}
          <View style={styles.modeRow} accessibilityRole="tablist">
            {(['phone', 'email'] as const).map((option) => {
              const selected = mode === option;
              const label = option === 'phone' ? 'Phone' : 'Email';
              return (
                <TouchableOpacity
                  key={option}
                  style={[styles.modePill, selected && styles.modePillSelected]}
                  onPress={() => handleModeChange(option)}
                  activeOpacity={0.75}
                  accessibilityRole="tab"
                  accessibilityState={{ selected }}
                >
                  <Text
                    style={[styles.modeText, selected && styles.modeTextSelected]}
                    numberOfLines={1}
                  >
                    {label}
                  </Text>
                </TouchableOpacity>
              );
            })}
          </View>

          {/* AnimatedInput renders the error under the field by itself.
              The extra <Text> that used to follow it made the error show twice. */}
          <AnimatedInput
            label={modeLabel}
            value={identifier}
            error={identifierError}
            placeholder={identifierPlaceholder}
            onChangeText={(text: string) => {
              setIdentifier(text);
              setIdentifierError(undefined);
            }}
            keyboardType={mode === 'phone' ? 'phone-pad' : 'email-address'}
            autoCapitalize="none"
            autoCorrect={false}
            autoComplete={mode === 'phone' ? 'tel' : 'username'}
            isPhoneField={mode === 'phone'}
            countrySelector={
              mode === 'phone' ? (
                <TouchableOpacity
                  style={styles.countryAdornment}
                  onPress={() => setCountryPickerVisible(true)}
                  activeOpacity={0.7}
                  accessibilityRole="button"
                  accessibilityLabel="Select country code"
                >
                  <Text style={styles.countryFlag}>{getEmojiFlag(countryCode)}</Text>
                  <Text style={styles.countryDial}>+{dialCode}</Text>
                  <Ionicons name="chevron-down" size={14} color={authTokens.colors.icon} />
                </TouchableOpacity>
              ) : (
                <View style={styles.fieldIcon}>
                  <Ionicons name="mail-outline" size={19} color={authTokens.colors.icon} />
                </View>
              )
            }
          />

          {mode === 'phone' && countryCode !== 'NG' && (
            <View style={styles.regionNote}>
              <Ionicons
                name="information-circle-outline"
                size={16}
                color={authTokens.colors.textSecondary}
              />
              <Text style={styles.regionNoteText}>
                Full access is free for +234 numbers. Other numbers get limited features and
                can unlock everything with a subscription.
              </Text>
            </View>
          )}

          <TouchableOpacity
            style={[styles.primaryButton, loading && styles.disabled]}
            onPress={handleSubmit}
            disabled={loading}
            accessibilityRole="button"
            accessibilityState={{ disabled: loading, busy: loading }}
            activeOpacity={0.82}
            testID="reset-button"
          >
            <Text style={styles.primaryButtonText}>
              {loading ? 'Sending…' : 'Send Reset Code'}
            </Text>
            {!loading && (
              <Ionicons name="arrow-forward" size={scaleFont(16)} color={authTokens.colors.buttonPrimaryText} />
            )}
          </TouchableOpacity>
        </View>
        )}
      </AuthLayout>

      {/* Modal lives outside the form so it can't add an empty gap row */}
      <CountryPicker
        countryCode={countryCode}
        withFilter
        withFlag
        withCallingCode
        withEmoji
        withFlagButton={false}
        visible={countryPickerVisible}
        onSelect={(selected: Country) => {
          setCountryCode(selected.cca2);
          setDialCode(selected.callingCode[0] ?? '');
          setCountryPickerVisible(false);
        }}
        onClose={() => setCountryPickerVisible(false)}
        theme={{
          primaryColor: authTokens.colors.green,
          backgroundColor: authTokens.colors.surface,
          onBackgroundTextColor: authTokens.colors.textPrimary,
          fontSize: 17,
        }}
      />
    </>
  );
};

const makeStyles = (authTokens: AuthTokens) => StyleSheet.create({
  form: { gap: 20 },
  modeRow: {
    flexDirection: 'row',
    gap: 6,
    backgroundColor: authTokens.colors.surface,
    borderWidth: 1,
    borderColor: authTokens.colors.dividerLine,
    borderRadius: 14,
    padding: 4,
  },
  modePill: {
    flex: 1,
    minHeight: 48,
    borderRadius: 10,
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: 4,
  },
  modePillSelected: { backgroundColor: authTokens.colors.buttonPrimary },
  modeText: { color: authTokens.colors.textPrimary, fontSize: 16, fontWeight: '600' },
  modeTextSelected: { color: authTokens.colors.buttonPrimaryText, fontWeight: '700' },
  fieldIcon: { width: 44, alignItems: 'center', justifyContent: 'center' },
  countryAdornment: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 5,
    alignSelf: 'stretch',
    paddingHorizontal: 12,
    borderRightWidth: 1,
    borderRightColor: authTokens.colors.dividerLine,
  },
  countryFlag: { fontSize: 18, lineHeight: 22 },
  countryDial: {
    color: authTokens.colors.textPrimary,
    fontSize: 15,
    fontWeight: '600',
  },
  regionNote: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: 7,
  },
  regionNoteText: {
    flex: 1,
    minWidth: 0,
    color: authTokens.colors.textSecondary,
    fontSize: 13,
    lineHeight: 19,
  },
  primaryButton: {
    minHeight: 54,
    borderRadius: 12,
    backgroundColor: authTokens.colors.buttonPrimary,
    flexDirection: 'row',
    justifyContent: 'center',
    alignItems: 'center',
    gap: 9,
  },
  primaryButtonText: { color: authTokens.colors.buttonPrimaryText, fontSize: 16, fontWeight: '700' },
  disabled: { opacity: 0.65 },
  footerLink: { color: authTokens.colors.textPrimary, fontSize: 15, fontWeight: '700' },
});

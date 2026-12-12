import React, { useCallback, useState } from 'react';
import { Alert, ScrollView, StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import type { NavigationProp, ParamListBase } from '@react-navigation/native';
import CountryPicker, {
  getEmojiFlag,
  type Country,
  type CountryCode,
} from 'react-native-country-picker-modal';
import { AnimatedInput } from '@components/common';
import { authTokens } from '@theme/auth-tokens';
import { useResponsive, getMaxFontSizeMultiplier } from '@utils/scaling';
import { AuthLayout } from './AuthLayout';
import { GoogleLogo } from './AuthShared';

interface ForgotPasswordScreenProps {
  navigation: NavigationProp<ParamListBase>;
  onForgotPassword: (identifier: string, identifierType: 'phone' | 'email', countryCode?: string) => Promise<void>;
}

export const ForgotPasswordScreen: React.FC<ForgotPasswordScreenProps> = ({
  navigation,
  onForgotPassword,
}) => {
  const { scaleFont } = useResponsive();
  const [mode, setMode] = useState<'phone' | 'email'>('phone');
  const [identifier, setIdentifier] = useState('');
  const [identifierError, setIdentifierError] = useState<string | undefined>(undefined);
  const [countryCode, setCountryCode] = useState<CountryCode>('NG');
  const [dialCode, setDialCode] = useState('234');
  const [countryPickerVisible, setCountryPickerVisible] = useState(false);
  const [loading, setLoading] = useState(false);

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
    setIdentifierError(undefined);

    if (!validateForgot()) {
      return;
    }

    const raw = identifier.trim();

    setLoading(true);
    try {
      await onForgotPassword(raw, mode, countryCode);
      Alert.alert('Reset link sent', 'Check your phone or email for a password reset link.');
    } catch (error: unknown) {
      const message = error instanceof Error ? error.message : 'Could not send reset link. Please try again.';
      Alert.alert('Failed to send', message);
    } finally {
      setLoading(false);
    }
  };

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

  const footer = (
    <View style={styles.footer}>
      <TouchableOpacity
        style={styles.footerLinkWrap}
        onPress={() => navigation.navigate('Login')}
      >
        <Text style={styles.footerLink}>Back to sign in</Text>
      </TouchableOpacity>
    </View>
  );

  return (
    <AuthLayout
      showBack
      onBack={() => navigation.goBack()}
      title="Reset password"
      footer={footer}
    >
      <ScrollView
        contentContainerStyle={styles.scrollContent}
        keyboardShouldPersistTaps="handled"
        showsVerticalScrollIndicator={false}
        testID="forgot-scroll"
      >
        <View style={styles.formIntro}>
          <Text style={styles.subtitle}>
            Enter your phone or email and we&apos;ll send you a link to reset your password.
          </Text>
        </View>

        <View style={styles.form} testID="forgot-form">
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
                  accessibilityRole="button"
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

          <AnimatedInput
            label={modeLabel}
            value={identifier}
            error={identifierError}
            hint={identifierPlaceholder}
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

          {identifierError && <Text style={styles.fieldError}>{identifierError}</Text>}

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
              backgroundColor: '#FFFFFF',
              onBackgroundTextColor: authTokens.colors.textPrimary,
              fontSize: 17,
            }}
          />

          <TouchableOpacity
            style={[styles.primaryButton, loading && styles.disabled]}
            onPress={handleSubmit}
            disabled={loading}
            activeOpacity={0.82}
            testID="reset-button"
          >
            <Text style={styles.primaryButtonText}>
              {loading ? 'Sending…' : 'Send Reset Link'}
            </Text>
            {!loading && (
              <Ionicons name="arrow-forward" size={scaleFont(15)} color={authTokens.colors.buttonPrimaryText} />
            )}
          </TouchableOpacity>
        </View>
      </ScrollView>
    </AuthLayout>
  );
};

const styles = StyleSheet.create({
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
  },
  form: { gap: 18 },
  modeRow: {
    flexDirection: 'row',
    gap: 6,
    backgroundColor: authTokens.colors.surface,
    borderRadius: 12,
    padding: 4,
  },
  modePill: {
    flex: 1,
    minHeight: 44,
    borderRadius: 9,
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: 4,
  },
  modePillSelected: { backgroundColor: authTokens.colors.green },
  modeText: {
    color: authTokens.colors.textSecondary,
    fontSize: 10,
    fontWeight: '600',
  },
  modeTextSelected: { color: authTokens.colors.buttonPrimaryText },
  fieldIcon: { width: 44, alignItems: 'center', justifyContent: 'center' },
  fieldError: { marginTop: 4 },
  countryAdornment: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 5,
    alignSelf: 'stretch',
    paddingHorizontal: 12,
    borderRightWidth: 1,
    borderRightColor: '#E3E8E4',
  },
  countryFlag: { fontSize: 17, lineHeight: 21 },
  countryDial: {
    color: authTokens.colors.textPrimary,
    fontSize: 12,
    fontWeight: '600',
  },
  regionNote: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: 7,
    marginTop: -8,
  },
  regionNoteText: {
    flex: 1,
    minWidth: 0,
    color: authTokens.colors.textSecondary,
    fontSize: 13,
    lineHeight: 19,
  },
  primaryButton: {
    minHeight: 56,
    borderRadius: 12,
    backgroundColor: authTokens.colors.green,
    flexDirection: 'row',
    justifyContent: 'center',
    alignItems: 'center',
    gap: 9,
    marginTop: 2,
  },
  primaryButtonText: { color: authTokens.colors.buttonPrimaryText, fontSize: 15, fontWeight: '700' },
  disabled: { opacity: 0.65 },
  footer: {
    alignItems: 'center',
    justifyContent: 'center',
  },
  footerLinkWrap: { marginTop: 8 },
  footerLink: { color: authTokens.colors.green, fontSize: 13, fontWeight: '700' },
});

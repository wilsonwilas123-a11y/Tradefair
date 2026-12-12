import React, { useCallback, useState } from 'react';
import { Alert, Platform, ScrollView, StyleSheet, Text, TouchableOpacity, View } from 'react-native';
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
import type { LoginCredentials, LoginIdentifierType } from '@services/api';
import { AuthLayout } from './AuthLayout';
import { GoogleLogo } from './AuthShared';

interface LoginScreenProps {
  navigation: NavigationProp<ParamListBase>;
  onLogin: (credentials: LoginCredentials) => Promise<void>;
  onGoogleLogin?: () => Promise<void>;
  onAppleLogin?: () => Promise<void>;
  role?: 'business' | 'buyer';
}

const LOGIN_MODES: { id: LoginIdentifierType; label: string }[] = [
  { id: 'phone', label: 'Phone' },
  { id: 'email', label: 'Email' },
  { id: 'business_name', label: 'Business' },
];

export const LoginScreen: React.FC<LoginScreenProps> = ({
  navigation,
  onLogin,
  onGoogleLogin,
  onAppleLogin,
  role = 'business',
}) => {
  const { scale, scaleFont } = useResponsive();
  const isBuyer = role === 'buyer';
  const modes = isBuyer ? LOGIN_MODES.filter((m) => m.id !== 'business_name') : LOGIN_MODES;
  const [mode, setMode] = useState<LoginIdentifierType>('phone');
  const [identifier, setIdentifier] = useState('');
  const [password, setPassword] = useState('');
  const [identifierError, setIdentifierError] = useState<string | undefined>(undefined);
  const [passwordError, setPasswordError] = useState<string | undefined>(undefined);
  const [countryCode, setCountryCode] = useState<CountryCode>('NG');
  const [dialCode, setDialCode] = useState('234');
  const [countryPickerVisible, setCountryPickerVisible] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [oauthLoading, setOauthLoading] = useState<'google' | 'apple' | null>(null);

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

  const handleModeChange = useCallback((nextMode: LoginIdentifierType) => {
    setMode(nextMode);
    setIdentifier('');
    setIdentifierError(undefined);
    setPasswordError(undefined);
  }, []);

  const modeLabel =
    mode === 'phone' ? 'Phone Number' : mode === 'email' ? 'Email Address' : 'Business Name';

  const identifierPlaceholder =
    mode === 'phone'
      ? countryCode === 'NG'
        ? '080 1234 5678'
        : 'Phone number'
      : mode === 'email'
        ? 'name@business.ng'
        : 'e.g. Adaeze Cold Room';

  const validateLogin = useCallback((): boolean => {
    const raw = identifier.trim();
    let ok = true;

    if (!raw) {
      setIdentifierError(`Enter your ${modeLabel.toLowerCase()}.`);
      ok = false;
    } else if (mode === 'email' && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(raw)) {
      setIdentifierError('Enter a valid email address.');
      ok = false;
    } else if (
      mode === 'phone' &&
      !/^\+?\d{7,15}$/.test(raw.replace(/[\s\-()]/g, ''))
    ) {
      setIdentifierError('Enter a valid phone number.');
      ok = false;
    } else if (mode === 'business_name' && raw.length < 2) {
      setIdentifierError('Enter the name of your business.');
      ok = false;
    } else {
      setIdentifierError(undefined);
    }

    if (!password) {
      setPasswordError('Enter your password.');
      ok = false;
    } else {
      setPasswordError(undefined);
    }

    return ok;
  }, [identifier, password, mode, modeLabel]);

  const handleLogin = async () => {
    setIdentifierError(undefined);
    setPasswordError(undefined);

    if (!validateLogin()) {
      return;
    }

    const raw = identifier.trim();

    setLoading(true);
    try {
      await onLogin({
        identifier: mode === 'phone' ? buildPhoneNumber(raw) : raw,
        password,
        identifierType: mode,
        countryCode,
      });
    } catch (error: unknown) {
      const message = error instanceof Error ? error.message : 'Check your details and try again.';
      Alert.alert('Login failed', message);
    } finally {
      setLoading(false);
    }
  };

  const runOAuth = async (provider: 'google' | 'apple') => {
    const action = provider === 'google' ? onGoogleLogin : onAppleLogin;
    if (!action) {
      Alert.alert(
        'Coming soon',
        `${provider === 'google' ? 'Google' : 'Apple'} sign-in is not configured yet.`,
      );
      return;
    }
    setOauthLoading(provider);
    try {
      await action();
    } catch (error: unknown) {
      const message = error instanceof Error ? error.message : 'Please try again.';
      Alert.alert(`${provider === 'google' ? 'Google' : 'Apple'} sign-in failed`, message);
    } finally {
      setOauthLoading(null);
    }
  };

  const footer = (
    <View style={styles.footer}>
      <Text style={styles.footerText}>Don&apos;t have an account? </Text>
      <TouchableOpacity
        style={styles.footerLinkWrap}
        onPress={() => navigation.navigate(isBuyer ? 'BuyerSignup' : 'Signup')}
      >
        <Text style={styles.footerLink}>Sign up</Text>
      </TouchableOpacity>
    </View>
  );

  return (
    <AuthLayout
      showBack
      onBack={() => navigation.goBack()}
      title="Welcome back"
      footer={footer}
    >
      <ScrollView
        contentContainerStyle={styles.scrollContent}
        keyboardShouldPersistTaps="handled"
        showsVerticalScrollIndicator={false}
        testID="login-scroll"
      >
        <View style={styles.formIntro}>
          <Text style={styles.subtitle}>
            {isBuyer
              ? 'Sign in to continue shopping with TradeFair.'
              : 'Sign in to continue to your business account.'}
          </Text>
        </View>

        <View style={styles.form} testID="login-form">
          <View style={styles.modeRow} accessibilityRole="tablist">
            {modes.map((option) => {
              const selected = mode === option.id;
              return (
                <TouchableOpacity
                  key={option.id}
                  style={[styles.modePill, selected && styles.modePillSelected]}
                  onPress={() => handleModeChange(option.id)}
                  activeOpacity={0.75}
                  accessibilityRole="button"
                  accessibilityState={{ selected }}
                >
                  <Text
                    style={[styles.modeText, selected && styles.modeTextSelected]}
                    numberOfLines={1}
                  >
                    {option.label}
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
            keyboardType={
              mode === 'phone' ? 'phone-pad' : mode === 'email' ? 'email-address' : 'default'
            }
            autoCapitalize="none"
            autoCorrect={false}
            autoComplete={
              mode === 'phone' ? 'tel' : mode === 'email' ? 'username' : 'off'
            }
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
                  <Ionicons
                    name={mode === 'email' ? 'mail-outline' : 'storefront-outline'}
                    size={19}
                    color={authTokens.colors.icon}
                  />
                </View>
              )
            }
          />

          {identifierError && (
            <Text style={styles.fieldError}>{identifierError}</Text>
          )}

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

          {mode === 'business_name' && (
            <View style={styles.regionNote}>
              <Ionicons name="information-circle-outline" size={16} color={authTokens.colors.textSecondary} />
              <Text style={styles.regionNoteText}>
                Business names can repeat. Your password selects the right account.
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

          <AnimatedInput
            label="Password"
            value={password}
            error={passwordError}
            hint="Enter your password"
            onChangeText={(text: string) => {
              setPassword(text);
              setPasswordError(undefined);
            }}
            secureTextEntry={!showPassword}
            autoCapitalize="none"
            autoComplete="current-password"
            leftAdornment={
              <View style={styles.fieldIcon}>
                <Ionicons
                  name="lock-closed-outline"
                  size={scaleFont(16)}
                  color={authTokens.colors.icon}
                />
              </View>
            }
            rightAdornment={
              <TouchableOpacity
                accessibilityRole="button"
                accessibilityLabel={showPassword ? 'Hide password' : 'Show password'}
                onPress={() => setShowPassword((visible) => !visible)}
                style={styles.eyeButton}
                hitSlop={10}
              >
                <Ionicons
                  name={showPassword ? 'eye-off-outline' : 'eye-outline'}
                  size={scaleFont(17)}
                  color={authTokens.colors.icon}
                />
              </TouchableOpacity>
            }
          />

          {passwordError && (
            <Text style={styles.fieldError}>{passwordError}</Text>
          )}

          <TouchableOpacity
            style={styles.forgotPassword}
            onPress={() => navigation.navigate('ForgotPassword')}
          >
            <Text style={styles.forgotText}>Forgot password?</Text>
          </TouchableOpacity>

          <TouchableOpacity
            style={[styles.primaryButton, loading && styles.disabled]}
            onPress={handleLogin}
            disabled={loading}
            activeOpacity={0.82}
            testID="signin-button"
          >
            <Text style={styles.primaryButtonText}>
              {loading ? 'Signing in…' : 'Sign In'}
            </Text>
            {!loading && (
              <Ionicons name="arrow-forward" size={scaleFont(15)} color={authTokens.colors.buttonPrimaryText} />
            )}
          </TouchableOpacity>

          <View style={styles.divider}>
            <View style={styles.dividerRule} />
            <Text style={styles.dividerLabel}>or continue with</Text>
            <View style={styles.dividerRule} />
          </View>

          <View style={styles.socialRow}>
            <TouchableOpacity
              style={styles.socialButton}
              onPress={() => runOAuth('google')}
              disabled={oauthLoading !== null}
              activeOpacity={0.8}
            >
              <GoogleLogo size={scaleFont(17)} />
              <Text style={styles.socialText}>
                {oauthLoading === 'google' ? 'Connecting…' : 'Google'}
              </Text>
            </TouchableOpacity>
            <TouchableOpacity
              style={styles.socialButton}
              onPress={() => runOAuth('apple')}
              disabled={oauthLoading !== null}
              activeOpacity={0.8}
            >
              <Ionicons name="logo-apple" size={scaleFont(17)} color="#111814" />
              <Text style={styles.socialText}>
                {oauthLoading === 'apple' ? 'Connecting…' : 'Apple'}
              </Text>
            </TouchableOpacity>
          </View>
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
  eyeButton: {
    width: 48,
    alignSelf: 'stretch',
    justifyContent: 'center',
    alignItems: 'center',
  },
  forgotPassword: {
    alignSelf: 'flex-end',
    marginTop: -6,
    marginBottom: 2,
    paddingVertical: 2,
  },
  forgotText: { color: authTokens.colors.green, fontSize: 12, fontWeight: '600' },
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
  divider: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
    marginTop: 10,
    marginBottom: 2,
  },
  dividerRule: { flex: 1, height: 1, backgroundColor: authTokens.colors.dividerLine },
  dividerLabel: { color: authTokens.colors.textSecondary, fontSize: 14 },
  socialRow: { flexDirection: 'row', gap: 12 },
  socialButton: {
    flex: 1,
    minHeight: 56,
    borderWidth: 1,
    borderColor: authTokens.colors.dividerLine,
    borderRadius: 12,
    backgroundColor: authTokens.colors.surface,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 9,
  },
  socialText: { color: '#111814', fontSize: 13, fontWeight: '600' },
  footer: {
    alignItems: 'center',
    justifyContent: 'center',
  },
  footerText: { color: authTokens.colors.textSecondary, fontSize: 13 },
  footerLinkWrap: { marginLeft: 4 },
  footerLink: { color: authTokens.colors.green, fontSize: 13, fontWeight: '700' },
});

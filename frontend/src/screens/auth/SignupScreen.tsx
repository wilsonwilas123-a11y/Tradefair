import React, { useCallback, useEffect, useState } from 'react';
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
import type { SignupData } from '@services/api';
import { AuthLayout } from './AuthLayout';
import { GoogleLogo } from './AuthShared';

interface SignupScreenProps {
  navigation: NavigationProp<ParamListBase>;
  onSignup: (data: SignupData) => Promise<void>;
  onGoogleSignup?: () => Promise<void>;
  onAppleSignup?: () => Promise<void>;
  role?: 'business' | 'buyer';
}

export const SignupScreen: React.FC<SignupScreenProps> = ({
  navigation,
  onSignup,
  onGoogleSignup,
  onAppleSignup,
  role = 'business',
}) => {
  const { scaleFont } = useResponsive();
  const isBuyer = role === 'buyer';
  const [fullName, setFullName] = useState('');
  const [phone, setPhone] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [acceptedTerms, setAcceptedTerms] = useState(false);
  const [countryCode, setCountryCode] = useState<CountryCode>('NG');
  const [dialCode, setDialCode] = useState('234');
  const [countryPickerVisible, setCountryPickerVisible] = useState(false);
  const [loading, setLoading] = useState(false);
  const [oauthLoading, setOauthLoading] = useState<'google' | 'apple' | null>(null);
  const [nameError, setNameError] = useState<string | undefined>(undefined);
  const [phoneError, setPhoneError] = useState<string | undefined>(undefined);
  const [emailError, setEmailError] = useState<string | undefined>(undefined);
  const [passwordError, setPasswordError] = useState<string | undefined>(undefined);
  const [termsError, setTermsError] = useState<string | undefined>(undefined);

  useEffect(() => {
    setDialCode('234');
  }, [countryCode]);

  const validateSignup = useCallback((): boolean => {
    const normalizedName = fullName.trim();
    const normalizedPhone = phone.trim();
    const normalizedEmail = email.trim().toLowerCase();
    let ok = true;

    if (!normalizedName || normalizedName.length < 2) {
      setNameError('Enter your name.');
      ok = false;
    } else {
      setNameError(undefined);
    }

    if (!normalizedPhone) {
      setPhoneError('Enter your phone number.');
      ok = false;
    } else {
      setPhoneError(undefined);
    }

    if (!normalizedEmail) {
      setEmailError('Enter your email address.');
      ok = false;
    } else if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(normalizedEmail)) {
      setEmailError('Enter a valid email address.');
      ok = false;
    } else {
      setEmailError(undefined);
    }

    if (password.length < 6 || !/^[A-Za-z0-9]+$/.test(password)) {
      setPasswordError('Use at least 6 letters and numbers (no symbols).');
      ok = false;
    } else {
      setPasswordError(undefined);
    }

    if (!acceptedTerms) {
      setTermsError('Please agree to the Terms of Service and Privacy Policy.');
      ok = false;
    } else {
      setTermsError(undefined);
    }

    return ok;
  }, [fullName, phone, email, password, acceptedTerms]);

  const handleSignup = async () => {
    setNameError(undefined);
    setPhoneError(undefined);
    setEmailError(undefined);
    setPasswordError(undefined);
    setTermsError(undefined);

    if (!validateSignup()) {
      return;
    }

    const normalizedName = fullName.trim();
    const normalizedPhone = phone.trim();
    const normalizedEmail = email.trim().toLowerCase();

    const digits = normalizedPhone.replace(/[\s\-()]/g, '');
    const phoneToSend =
      digits && !digits.startsWith('+')
        ? `+${dialCode}${digits.startsWith('0') ? digits.slice(1) : digits}`
        : digits;

    setLoading(true);
    try {
      await onSignup({
        fullName: normalizedName,
        email: normalizedEmail,
        phone: phoneToSend,
        password,
        countryCode,
      });
    } catch (error: unknown) {
      const message = error instanceof Error ? error.message : 'Could not create your account.';
      Alert.alert('Signup failed', message);
    } finally {
      setLoading(false);
    }
  };

  const runOAuth = async (provider: 'google' | 'apple') => {
    const action = provider === 'google' ? onGoogleSignup : onAppleSignup;
    if (!action) {
      Alert.alert(
        'Coming soon',
        `${provider === 'google' ? 'Google' : 'Apple'} sign-up is not configured yet.`,
      );
      return;
    }
    setOauthLoading(provider);
    try {
      await action();
    } catch (error: unknown) {
      const message = error instanceof Error ? error.message : 'Please try again.';
      Alert.alert(`${provider === 'google' ? 'Google' : 'Apple'} sign-up failed`, message);
    } finally {
      setOauthLoading(null);
    }
  };

  const footer = (
    <View style={styles.footer}>
      <Text style={styles.footerText}>Already have an account? </Text>
      <TouchableOpacity
        style={styles.footerLinkWrap}
        onPress={() => navigation.navigate(isBuyer ? 'BuyerLogin' : 'Login')}
      >
        <Text style={styles.footerLink}>Sign in</Text>
      </TouchableOpacity>
    </View>
  );

  return (
    <AuthLayout
      showBack
      onBack={() => navigation.goBack()}
      title={isBuyer ? 'Create your buyer account' : 'Create your account'}
      footer={footer}
    >
      <ScrollView
        contentContainerStyle={styles.scrollContent}
        keyboardShouldPersistTaps="handled"
        showsVerticalScrollIndicator={false}
        testID="signup-scroll"
      >
        <View style={styles.formIntro}>
          <Text style={styles.subtitle}>
            {isBuyer
              ? 'Shop verified sellers and track every order in one place.'
              : 'Start managing your orders and daily settlements.'}
          </Text>
        </View>

        <View style={styles.form} testID="signup-form">
          <AnimatedInput
            label={isBuyer ? 'Full Name' : 'Business or Full Name'}
            value={fullName}
            error={nameError}
            hint={isBuyer ? 'Your full name' : 'Kano Textiles Ltd.'}
            onChangeText={(text: string) => {
              setFullName(text);
              setNameError(undefined);
            }}
            autoCapitalize="words"
            leftAdornment={
              <View style={styles.fieldIcon}>
                <Ionicons name="storefront-outline" size={scaleFont(16)} color={authTokens.colors.icon} />
              </View>
            }
          />

          <AnimatedInput
            label="Phone Number"
            value={phone}
            error={phoneError}
            hint={countryCode === 'NG' ? '080 1234 5678' : 'Phone number'}
            onChangeText={(text: string) => {
              setPhone(text);
              setPhoneError(undefined);
            }}
            keyboardType="phone-pad"
            autoComplete="tel"
            isPhoneField
            countrySelector={
              <TouchableOpacity
                style={styles.countryAdornment}
                onPress={() => setCountryPickerVisible(true)}
                activeOpacity={0.7}
                accessibilityRole="button"
                accessibilityLabel="Select country"
              >
                <Text style={styles.countryFlag}>{getEmojiFlag(countryCode)}</Text>
                <Text style={styles.countryDial}>+{dialCode}</Text>
                <Ionicons name="chevron-down" size={scaleFont(11)} color={authTokens.colors.icon} />
              </TouchableOpacity>
            }
          />

          {phoneError && <Text style={styles.fieldError}>{phoneError}</Text>}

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
            label="Email Address"
            value={email}
            error={emailError}
            hint="name@business.ng"
            onChangeText={(text: string) => {
              setEmail(text);
              setEmailError(undefined);
            }}
            keyboardType="email-address"
            autoCapitalize="none"
            autoComplete="email"
            leftAdornment={
              <View style={styles.fieldIcon}>
                <Ionicons name="mail-outline" size={scaleFont(19)} color={authTokens.colors.icon} />
              </View>
            }
          />

          {emailError && <Text style={styles.fieldError}>{emailError}</Text>}

          <AnimatedInput
            label="Password"
            value={password}
            error={passwordError}
            hint="Use at least 6 letters and numbers."
            onChangeText={(text: string) => {
              setPassword(text);
              setPasswordError(undefined);
            }}
            secureTextEntry={!showPassword}
            autoCapitalize="none"
            autoComplete="new-password"
            leftAdornment={
              <View style={styles.fieldIcon}>
                <Ionicons name="lock-closed-outline" size={scaleFont(19)} color={authTokens.colors.icon} />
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

          {passwordError && <Text style={styles.fieldError}>{passwordError}</Text>}

          <TouchableOpacity
            style={styles.termsRow}
            onPress={() => setAcceptedTerms((accepted) => !accepted)}
            activeOpacity={0.75}
            accessibilityRole="checkbox"
            accessibilityState={{ checked: acceptedTerms }}
          >
            <View style={[styles.checkbox, acceptedTerms && styles.checkboxChecked]}>
              {acceptedTerms && (
                <Ionicons name="checkmark" size={scaleFont(10)} color={authTokens.colors.buttonPrimaryText} />
              )}
            </View>
            <Text style={styles.termsText}>
              I agree to TradeFair&apos;s{' '}
              <Text style={styles.termsLink}>Terms of Service</Text> and{' '}
              <Text style={styles.termsLink}>Privacy Policy.</Text>
            </Text>
          </TouchableOpacity>

          {termsError && <Text style={styles.fieldError}>{termsError}</Text>}

          <TouchableOpacity
            style={[styles.primaryButton, loading && styles.disabled]}
            onPress={handleSignup}
            disabled={loading}
            activeOpacity={0.82}
            testID="signup-button"
          >
            <Text style={styles.primaryButtonText}>
              {loading ? 'Creating account…' : 'Create Account'}
            </Text>
            {!loading && (
              <Ionicons name="arrow-forward" size={scaleFont(18)} color={authTokens.colors.buttonPrimaryText} />
            )}
          </TouchableOpacity>

          <View style={styles.divider}>
            <View style={styles.dividerRule} />
            <Text style={styles.dividerLabel}>or sign up with</Text>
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
  form: { gap: 16 },
  fieldIcon: { width: 44, alignItems: 'center', justifyContent: 'center' },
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
  fieldError: { marginTop: 4 },
  eyeButton: {
    width: 48,
    alignSelf: 'stretch',
    justifyContent: 'center',
    alignItems: 'center',
  },
  termsRow: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: 10,
    marginTop: 2,
  },
  checkbox: {
    width: 44,
    height: 44,
    borderRadius: 4,
    borderWidth: 1.5,
    borderColor: authTokens.colors.dividerLine,
    marginTop: 1,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: authTokens.colors.surface,
  },
  checkboxChecked: {
    backgroundColor: authTokens.colors.green,
    borderColor: authTokens.colors.green,
  },
  termsText: { flex: 1, minWidth: 0, color: authTokens.colors.textPrimary, fontSize: 11, lineHeight: 17 },
  termsLink: { color: authTokens.colors.green, fontSize: 11, fontWeight: '600' },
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
    marginTop: 6,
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

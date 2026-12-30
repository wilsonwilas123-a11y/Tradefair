import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Alert, Animated, StyleSheet, Text, TouchableOpacity, View, Platform } from 'react-native';
import { isPowTimeoutFailure, showPowTimeoutAlert } from './powTimeoutAlert';
import { Ionicons } from '@expo/vector-icons';
import { StackActions } from '@react-navigation/native';
import type { NavigationProp, ParamListBase } from '@react-navigation/native';
import CountryPicker, {
  getEmojiFlag,
  type Country,
  type CountryCode,
} from 'react-native-country-picker-modal';
import { AnimatedInput } from '@components/common';
import { useAuthTokens, type AuthTokens } from '@theme/auth-tokens';
import { useResponsive } from '@utils/scaling';
import type { AgePolicyFields as AgePolicyPayload, SignupData } from '@services/api';
import { AuthLayout } from './AuthLayout';
import { goBackSafe } from './authBack';
import { GoogleLogo } from './AuthShared';
import { AgeAssuranceNotice } from './AgeAssuranceNotice';
import { POW_SLOW_MESSAGE, usePowSolveStatus } from '@utils/powStatus';
import {
  AgePolicyFields,
  isValidDateOfBirth,
  type AgePolicyFieldErrors,
  type PolicyDocument,
} from './AgePolicyFields';

const COMMON_PASSWORDS = new Set([
  'password', 'password1', 'password123', 'passw0rd', '12345678', '123456789',
  '1234567890', 'qwerty123', 'qwertyuiop', 'abc12345', 'abcd1234', 'letmein1',
  'welcome1', 'welcome123', 'administrator1', 'iloveyou1', 'sunshine1',
  'princess1', 'football1', 'nigeria123', 'naija123', 'lagos123', 'abuja123',
  'admin123', 'admin1234', 'root123', 'test1234', 'trade123', 'tradefair1',
  'tradefair123', 'money123', 'cash123', 'bank123', 'banking123', '11111111',
  '22222222', '33333333', '12341234', '10203040', 'qw123456', 'qazwsx123',
  'asdasd123', 'zxcvbnm123',
]);

interface PasswordRequirementRowProps {
  label: string;
  passed: boolean;
  showStatus: boolean;
  scaleFont: (size: number) => number;
}

const PasswordRequirementRow: React.FC<PasswordRequirementRowProps> = ({
  label,
  passed,
  showStatus,
  scaleFont,
}) => {
  const authTokens = useAuthTokens();
  const styles = makeStyles(authTokens);
  const markScale = useRef(new Animated.Value(1)).current;
  const hasRendered = useRef(false);

  useEffect(() => {
    if (hasRendered.current) {
      markScale.setValue(0.75);
      Animated.spring(markScale, {
        toValue: 1,
        speed: 24,
        bounciness: 7,
        useNativeDriver: true,
      }).start();
    }
    hasRendered.current = true;
  }, [markScale, passed]);

  const iconName = !showStatus
    ? 'ellipse-outline'
    : passed
      ? 'checkmark-circle'
      : 'close-circle';
  const iconColor = !showStatus
    ? authTokens.colors.textSecondary
    : passed
      ? authTokens.colors.green
      : authTokens.colors.textError;

  return (
    <View style={styles.passwordCheckRow}>
      <Animated.View style={{ transform: [{ scale: markScale }] }}>
        <Ionicons name={iconName} size={scaleFont(17)} color={iconColor} />
      </Animated.View>
      <Text
        style={[
          styles.passwordCheckText,
          !showStatus && styles.passwordCheckTextNeutral,
          showStatus && passed && styles.passwordCheckTextPassed,
          showStatus && !passed && styles.passwordCheckTextFailed,
        ]}
        maxFontSizeMultiplier={1.2}
      >
        {label}
      </Text>
    </View>
  );
};

interface SignupScreenProps {
  navigation: NavigationProp<ParamListBase>;
  onSignup: (data: SignupData) => Promise<void>;
  onGoogleSignup?: (fields: AgePolicyPayload) => Promise<void>;
  onAppleSignup?: (fields: AgePolicyPayload) => Promise<void>;
  role?: 'business' | 'buyer';
}

export const SignupScreen: React.FC<SignupScreenProps> = ({
  navigation,
  onSignup,
  onGoogleSignup,
  onAppleSignup,
  role = 'business',
}) => {
  const authTokens = useAuthTokens();
  const styles = makeStyles(authTokens);
  const powSlow = usePowSolveStatus() === 'slow';
  const { scaleFont } = useResponsive();
  const isBuyer = role === 'buyer';
  const [fullName, setFullName] = useState('');
  const [phone, setPhone] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [passwordFocused, setPasswordFocused] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [dateOfBirth, setDateOfBirth] = useState('');
  const [acceptedTerms, setAcceptedTerms] = useState(false);
  const [acceptedPrivacy, setAcceptedPrivacy] = useState(false);
  const [countryCode, setCountryCode] = useState<CountryCode>('NG');
  const [dialCode, setDialCode] = useState('234');
  const [countryPickerVisible, setCountryPickerVisible] = useState(false);
  const [loading, setLoading] = useState(false);
  const [oauthLoading, setOauthLoading] = useState<'google' | 'apple' | null>(null);
  const [nameError, setNameError] = useState<string | undefined>(undefined);
  const [phoneError, setPhoneError] = useState<string | undefined>(undefined);
  const [emailError, setEmailError] = useState<string | undefined>(undefined);
  const [passwordError, setPasswordError] = useState<string | undefined>(undefined);
  const [policyErrors, setPolicyErrors] = useState<AgePolicyFieldErrors>({});
  const passwordLength = Array.from(password).length;
  const passwordChecks = [
    { label: 'At least 8 characters', passed: passwordLength >= 8 },
    { label: 'At least one letter', passed: /[A-Za-z]/.test(password) },
    { label: 'At least one number', passed: /\d/.test(password) },
    { label: 'No spaces', passed: password.length > 0 && !password.includes(' ') },
    {
      label: 'Not a commonly used password',
      passed: password.length > 0 && !COMMON_PASSWORDS.has(password.toLowerCase()),
    },
    { label: 'No more than 128 characters', passed: passwordLength > 0 && passwordLength <= 128 },
  ];

  const validatePolicy = useCallback((): boolean => {
    const errors: AgePolicyFieldErrors = {};
    if (!isValidDateOfBirth(dateOfBirth)) {
      errors.dateOfBirth = 'Enter a valid date in YYYY-MM-DD format (not a future date).';
    }
    if (!acceptedTerms) errors.terms = 'Accept the Terms of Service to continue.';
    if (!acceptedPrivacy) errors.privacy = 'Accept the Privacy Policy to continue.';
    setPolicyErrors(errors);
    return Object.keys(errors).length === 0;
  }, [dateOfBirth, acceptedTerms, acceptedPrivacy]);

  const policyPayload = (): AgePolicyPayload => ({
    date_of_birth: dateOfBirth,
    terms_accepted: true,
    privacy_accepted: true,
  });

  const openPolicy = (document: PolicyDocument) =>
    navigation.navigate('Policy', { document });

  // NOTE: the old useEffect that reset dialCode to '234' on every country change
  // was removed. It overwrote the code the user had just picked.

  const validateSignup = useCallback((): boolean => {
    const normalizedName = fullName.trim();
    const normalizedPhone = phone.trim();
    const normalizedEmail = email.trim().toLowerCase();
    let ok = true;

    if (normalizedName.length < 2) {
      setNameError(isBuyer ? 'Enter your full name.' : 'Enter your business or full name.');
      ok = false;
    } else {
      setNameError(undefined);
    }

    if (!normalizedPhone) {
      setPhoneError('Enter your phone number.');
      ok = false;
    } else if (!/^\+?\d{7,15}$/.test(normalizedPhone.replace(/[\s\-()]/g, ''))) {
      setPhoneError('Enter a valid phone number.');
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

    if (passwordLength < 8) {
      setPasswordError('Password must be at least 8 characters long.');
      ok = false;
    } else if (passwordLength > 128) {
      setPasswordError('Password must be no more than 128 characters long.');
      ok = false;
    } else if (!/[A-Za-z]/.test(password)) {
      setPasswordError('Password must contain at least one letter.');
      ok = false;
    } else if (!/\d/.test(password)) {
      setPasswordError('Password must contain at least one number.');
      ok = false;
    } else if (password.includes(' ')) {
      setPasswordError('Password must not contain spaces.');
      ok = false;
    } else if (COMMON_PASSWORDS.has(password.toLowerCase())) {
      setPasswordError('This password is too common. Choose something less guessable.');
      ok = false;
    } else {
      setPasswordError(undefined);
    }

    if (!validatePolicy()) ok = false;

    return ok;
  }, [fullName, phone, email, password, passwordLength, validatePolicy, isBuyer]);

  const handleSignup = async () => {
    if (loading) {
      return;
    }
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
        ...policyPayload(),
      });
    } catch (error: unknown) {
      // API failures only. Field problems are shown inline under the field.
      if (isPowTimeoutFailure(error)) {
        showPowTimeoutAlert(() => { void handleSignup(); });
        return;
      }
      const message = error instanceof Error ? error.message : 'Could not create your account.';
      Alert.alert('Signup failed', message);
    } finally {
      setLoading(false);
    }
  };

  const runOAuth = async (provider: 'google' | 'apple') => {
    if (!validatePolicy()) return;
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
      await action(policyPayload());
    } catch (error: unknown) {
      const message = error instanceof Error ? error.message : 'Please try again.';
      Alert.alert(`${provider === 'google' ? 'Google' : 'Apple'} sign-up failed`, message);
    } finally {
      setOauthLoading(null);
    }
  };

  const footer = (
    <>
      <Text style={styles.footerText} maxFontSizeMultiplier={1.2}>Already have an account? </Text>
      <TouchableOpacity
        onPress={() =>
          navigation.dispatch(StackActions.replace(isBuyer ? 'BuyerLogin' : 'Login'))
        }
        hitSlop={{ top: 10, bottom: 10, left: 8, right: 8 }}
      >
        <Text style={styles.footerLink} maxFontSizeMultiplier={1.15}>Sign in</Text>
      </TouchableOpacity>
    </>
  );

  return (
    <>
      <AuthLayout
        signupSteps
        headerAction={{ label: 'Sign in', onPress: () => navigation.dispatch(StackActions.replace(isBuyer ? 'BuyerLogin' : 'Login')) }}
        showBack
        onBack={() => goBackSafe(navigation, 'RoleSelection')}
        title={isBuyer ? 'Create your buyer account' : 'Create your account'}
        subtitle={
          isBuyer
            ? 'Shop verified sellers and track every order in one place.'
            : 'Start managing your orders and daily settlements.'
        }
        footer={footer}
      >
        <View style={styles.form} testID="signup-form">
          {/* AnimatedInput renders its own error under the field.
              Do NOT add another <Text> for the same error or it shows twice. */}
          <AnimatedInput
            label={isBuyer ? 'Full Name' : 'Business or Full Name'}
            value={fullName}
            error={nameError}
            placeholder={isBuyer ? 'Your full name' : 'Kano Textiles Ltd.'}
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
            placeholder={countryCode === 'NG' ? '080 1234 5678' : 'Phone number'}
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
                <Text style={styles.countryFlag} maxFontSizeMultiplier={1.1}>{getEmojiFlag(countryCode)}</Text>
                <Text style={styles.countryDial} maxFontSizeMultiplier={1.15}>+{dialCode}</Text>
                <Ionicons name="chevron-down" size={scaleFont(12)} color={authTokens.colors.icon} />
              </TouchableOpacity>
            }
          />

          <AgeAssuranceNotice countryCode={countryCode} />

          <AnimatedInput
            label="Email Address"
            value={email}
            error={emailError}
            placeholder="name@business.ng"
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

          <AnimatedInput
            label="Password"
            value={password}
            error={passwordError}
            placeholder="Create a password"
            maxLength={128}
            onChangeText={(text: string) => {
              setPassword(text);
              setPasswordError(undefined);
            }}
            onFocus={() => setPasswordFocused(true)}
            onBlur={() => setPasswordFocused(false)}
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

          {(passwordFocused || password.length > 0) && (
            <Animated.View
              style={styles.passwordChecklist}
              accessibilityLabel="Password requirements"
            >
              <Text style={styles.passwordChecklistTitle} maxFontSizeMultiplier={1.15}>Password requirements</Text>
              {passwordChecks.map((check) => (
                <PasswordRequirementRow
                  key={check.label}
                  label={check.label}
                  passed={check.passed}
                  showStatus={password.length > 0}
                  scaleFont={scaleFont}
                />
              ))}
            </Animated.View>
          )}

          <AgePolicyFields
            dateOfBirth={dateOfBirth}
            onDateOfBirthChange={(value) => {
              setDateOfBirth(value);
              setPolicyErrors((current) => ({ ...current, dateOfBirth: undefined }));
            }}
            termsAccepted={acceptedTerms}
            onTermsAcceptedChange={(value) => {
              setAcceptedTerms(value);
              setPolicyErrors((current) => ({ ...current, terms: undefined }));
            }}
            privacyAccepted={acceptedPrivacy}
            onPrivacyAcceptedChange={(value) => {
              setAcceptedPrivacy(value);
              setPolicyErrors((current) => ({ ...current, privacy: undefined }));
            }}
            errors={policyErrors}
            onOpenPolicy={openPolicy}
          />

          <TouchableOpacity
            style={[styles.primaryButton, loading && styles.disabled]}
            onPress={handleSignup}
            disabled={loading}
            activeOpacity={0.82}
            testID="signup-button"
          >
            <Text style={styles.primaryButtonText} maxFontSizeMultiplier={1.15}>
              {loading ? 'Creating account…' : 'Create Account'}
            </Text>
            {!loading && (
              <Ionicons name="arrow-forward" size={scaleFont(18)} color={authTokens.colors.buttonPrimaryText} />
            )}
          </TouchableOpacity>
          {powSlow && (
            <Text testID="pow-slow-hint" style={styles.powSlowHint} accessibilityLiveRegion="polite">
              {POW_SLOW_MESSAGE}
            </Text>
          )}

          <View style={styles.divider}>
            <View style={styles.dividerRule} />
            <Text style={styles.dividerLabel} maxFontSizeMultiplier={1.2}>or sign up with</Text>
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
              <Text style={styles.socialText} maxFontSizeMultiplier={1.15}>
                {oauthLoading === 'google' ? 'Connecting…' : 'Google'}
              </Text>
            </TouchableOpacity>
            {Platform.OS === 'ios' ? (
              <TouchableOpacity
                style={styles.socialButton}
                onPress={() => runOAuth('apple')}
                disabled={oauthLoading !== null}
                activeOpacity={0.8}
              >
                <Ionicons name="logo-apple" size={scaleFont(17)} color={authTokens.colors.textPrimary} />
                <Text style={styles.socialText} maxFontSizeMultiplier={1.15}>
                  {oauthLoading === 'apple' ? 'Connecting…' : 'Apple'}
                </Text>
              </TouchableOpacity>
            ) : null}
          </View>
        </View>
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
  powSlowHint: { color: authTokens.colors.textSecondary, fontSize: 13, textAlign: 'center', marginTop: 10 },
  form: { gap: 20 },
  passwordChecklist: {
    gap: 8,
    marginTop: -12,
    padding: 12,
    borderRadius: 10,
    borderWidth: 1,
    borderColor: authTokens.colors.border,
    backgroundColor: authTokens.colors.background,
  },
  passwordChecklistTitle: {
    color: authTokens.colors.textPrimary,
    fontSize: 13,
    lineHeight: 18,
    fontWeight: '700',
    marginBottom: 2,
  },
  passwordCheckRow: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  passwordCheckText: {
    fontSize: 13,
    lineHeight: 18,
  },
  passwordCheckTextNeutral: { color: authTokens.colors.textSecondary },
  passwordCheckTextPassed: { color: authTokens.colors.green },
  passwordCheckTextFailed: { color: authTokens.colors.textError },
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
  eyeButton: {
    width: 48,
    alignSelf: 'stretch',
    justifyContent: 'center',
    alignItems: 'center',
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
  divider: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
  },
  dividerRule: { flex: 1, height: 1, backgroundColor: authTokens.colors.dividerLine },
  dividerLabel: { color: authTokens.colors.textSecondary, fontSize: 13 },
  socialRow: { flexDirection: 'row', gap: 12 },
  socialButton: {
    flex: 1,
    minHeight: 54,
    borderWidth: 1,
    borderColor: authTokens.colors.dividerLine,
    borderRadius: 12,
    backgroundColor: authTokens.colors.buttonSecondaryBg,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 9,
  },
  socialText: { color: authTokens.colors.textPrimary, fontSize: 16, fontWeight: '600' },
  footerText: { color: authTokens.colors.textSecondary, fontSize: 15 },
  footerLink: { color: authTokens.colors.textPrimary, fontSize: 15, fontWeight: '700' },
});

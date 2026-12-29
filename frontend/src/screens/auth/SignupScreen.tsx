import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  Alert,
  Animated,
  KeyboardAvoidingView,
  Modal,
  Platform,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
  type ViewStyle,
} from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { StackActions } from '@react-navigation/native';
import type { NavigationProp, ParamListBase } from '@react-navigation/native';
import CountryPicker, {
  getEmojiFlag,
  type Country,
  type CountryCode,
} from 'react-native-country-picker-modal';
import { GoogleLogo, mockupPalette } from './AuthShared';
import { fontFamily } from '@theme';
import { useAuthTokens } from '@theme/auth-tokens';
import { useResponsive } from '@utils/scaling';
import type { AgePolicyFields as AgePolicyPayload, SignupData } from '@services/api';
import { goBackSafe } from './authBack';
import {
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
    ? mockupPalette.onSurfaceVariant
    : passed
      ? mockupPalette.primaryContainer
      : mockupPalette.error;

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

/**
 * Sign-up screen — the "Create your buyer account" design.
 *
 * Step indicator + progress bar, icon-in-box fields (full name, phone, email,
 * password), an inline date-of-birth field, Terms/Privacy checkboxes, a bright
 * green Create Account CTA, a Sign-in footer, and a success bottom sheet. The
 * palette is scoped to `mockupPalette` so the global theme is untouched.
 */
export const SignupScreen: React.FC<SignupScreenProps> = ({
  navigation,
  onSignup,
  onGoogleSignup,
  onAppleSignup,
  role = 'business',
}) => {
  const authTokens = useAuthTokens();
  const { scaleFont } = useResponsive();
  const isBuyer = role === 'buyer';
  const m = mockupPalette;
  const insets = useSafeAreaInsets();

  const [fullName, setFullName] = useState('');
  const [phone, setPhone] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [dateOfBirth, setDateOfBirth] = useState('');
  const [dobDay, setDobDay] = useState('');
  const [dobMonth, setDobMonth] = useState('');
  const [dobYear, setDobYear] = useState('');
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
  const [focusedField, setFocusedField] = useState<string | null>(null);
  const [showSuccess, setShowSuccess] = useState(false);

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

  // --- Date of birth: three numeric segments (Day / Month / Year) -----------
  // A single "YYYY-MM-DD" text field is error-prone on a number pad (no dash
  // key, users forget the format). Splitting into Day / Month / Year lets users
  // enter each number naturally. Each box shows the raw digits the user types
  // (no leading-zero padding); the placeholder (DD / MM / YYYY) indicates the
  // expected width. Internally the segments are zero-padded only when assembling
  // the ISO "YYYY-MM-DD" string that isValidDateOfBirth expects.
  const pad2 = (s: string) => s.padStart(2, '0');
  const pad4 = (s: string) => s.padStart(4, '0');

  const dobSegments = { day: dobDay, month: dobMonth, year: dobYear };

  const setDobSegment = (which: 'day' | 'month' | 'year', raw: string) => {
    const digits = raw.replace(/\D/g, '');
    const next = { ...dobSegments };
    if (which === 'year') next.year = digits.slice(0, 4);
    else if (which === 'month') next.month = digits.slice(0, 2);
    else next.day = digits.slice(0, 2);

    if (which === 'day') setDobDay(next.day);
    else if (which === 'month') setDobMonth(next.month);
    else setDobYear(next.year);

    // Assemble the padded ISO string for validation/submit only.
    setDateOfBirth(`${pad4(next.year)}-${pad2(next.month)}-${pad2(next.day)}`);
    setPolicyErrors((c) => ({ ...c, dateOfBirth: undefined }));
  };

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
    // === SIGNUP DETECTOR: log every stage so the browser console (F12)
    // shows exactly where the flow reaches and where it stops. ===
    console.log('[SIGNUP] 1. Button pressed');

    if (loading) {
      console.log('[SIGNUP] 2. SKIPPED — already loading');
      return;
    }
    console.log('[SIGNUP] 2. Validation running');
    if (!validateSignup()) {
      // Policy errors (DOB / Terms / Privacy) render near the bottom of the
      // scroll area and can be missed, leaving the button looking unresponsive.
      // Surface exactly what's still required so the user gets clear feedback
      // instead of a silent no-op.
      const missing: string[] = [];
      if (!isValidDateOfBirth(dateOfBirth)) missing.push('a valid date of birth');
      if (!acceptedTerms) missing.push('Terms of Service acceptance');
      if (!acceptedPrivacy) missing.push('Privacy Policy acceptance');
      console.log('[SIGNUP] 3. VALIDATION FAILED — missing:', missing);
      if (missing.length > 0) {
        Alert.alert('Please complete the form', `Still needed: ${missing.join(', ')}.`);
      }
      return;
    }
    console.log('[SIGNUP] 3. Validation PASSED');

    const normalizedName = fullName.trim();
    const normalizedPhone = phone.trim();
    const normalizedEmail = email.trim().toLowerCase();

    const digits = normalizedPhone.replace(/[\s\-()]/g, '');
    const phoneToSend =
      digits && !digits.startsWith('+')
        ? `+${dialCode}${digits.startsWith('0') ? digits.slice(1) : digits}`
        : digits;

    const payload = {
      fullName: normalizedName,
      email: normalizedEmail,
      phone: phoneToSend,
      password,
      countryCode,
      ...policyPayload(),
    };
    console.log('[SIGNUP] 4. Sending to API — payload:', payload);

    setLoading(true);
    console.log('[SIGNUP] 5. API call started (loading=true)');
    try {
      const result = await onSignup(payload);
      console.log('[SIGNUP] 6. API call RESOLVED successfully', result);
      setShowSuccess(true);
      console.log('[SIGNUP] 7. Success sheet shown');
    } catch (error: unknown) {
      const message = error instanceof Error ? error.message : 'Could not create your account.';
      console.log('[SIGNUP] 6. API call REJECTED — error:', error, '| message:', message);
      Alert.alert('Signup failed', message);
    } finally {
      console.log('[SIGNUP] 8. Loading reset (loading=false)');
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

  // Field wrapper: rounded-16 box with a focus ring, matching the design.
  const inputBoxStyle = (field: string): ViewStyle => ({
    borderRadius: 16,
    backgroundColor: m.white,
    borderWidth: 1,
    borderColor: focusedField === field ? m.primaryContainer : m.gray200,
    paddingHorizontal: 16,
    paddingVertical: 12,
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
  });

  const inputStyle: object = {
    flex: 1,
    backgroundColor: 'transparent',
    padding: 0,
    margin: 0,
    fontSize: 15,
    lineHeight: 22,
    color: m.onSurface,
  };

  const signIn = () =>
    navigation.dispatch(StackActions.replace(isBuyer ? 'BuyerLogin' : 'Login'));

  const browseHome = () => setShowSuccess(false);

  return (
    <View style={styles.page}>
      <KeyboardAvoidingView
        style={styles.container}
        behavior={Platform.OS === 'ios' ? 'padding' : undefined}
      >
        {/* Header (fixed — does not scroll) */}
        <View style={[styles.header, { paddingTop: insets.top, paddingHorizontal: 12 }]}>
          <View style={styles.headerLeft}>
            <TouchableOpacity
              style={styles.backButton}
              onPress={() => goBackSafe(navigation, 'RoleSelection')}
              accessibilityRole="button"
              accessibilityLabel="Go back"
              hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}
            >
              <Ionicons name="arrow-back" size={18} color={m.onSurface} />
            </TouchableOpacity>
            <Text style={styles.stepLabel}>Step 2 of 3</Text>
          </View>
          <TouchableOpacity
            style={styles.signInHeaderButton}
            onPress={signIn}
            accessibilityRole="button"
            hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}
          >
            <Text style={styles.signInHeaderText}>Sign in</Text>
          </TouchableOpacity>
        </View>

        {/* Scrollable content */}
        <ScrollView
          style={styles.scroll}
          contentContainerStyle={styles.scrollContent}
          showsVerticalScrollIndicator={false}
          keyboardShouldPersistTaps="handled"
        >
          {/* 3-Segment Progress Bar */}
          <View style={styles.progressRow} accessibilityRole="progressbar">
            {[0, 1, 2].map((i) => (
              <View
                key={i}
                style={[styles.progressSegment, { backgroundColor: i < 1 ? m.primaryContainer : m.gray200 }]}
              />
            ))}
          </View>

          {/* Hero Heading */}
          <View style={styles.hero}>
            <Text style={styles.heroTitle}>{isBuyer ? 'Create your buyer account' : 'Create your account'}</Text>
            <Text style={styles.heroSubtitle}>
              {isBuyer
                ? 'Shop verified sellers and track every order in one place.'
                : 'Start managing your orders and daily settlements.'}
            </Text>
          </View>

        {/* Form */}
        <View style={styles.form} testID="signup-form">
          {/* Full Name */}
          <View style={styles.formGroup}>
            <Text style={styles.label}>{isBuyer ? 'Full Name' : 'Business or Full Name'}</Text>
            <View style={inputBoxStyle('fullName')}>
              <Ionicons name="person-outline" size={18} color={m.onSurfaceVariant} style={styles.fieldIcon} />
              <TextInput
                style={inputStyle}
                value={fullName}
                onChangeText={(text) => { setFullName(text); setNameError(undefined); }}
                onFocus={() => setFocusedField('fullName')}
                onBlur={() => setFocusedField(null)}
                placeholder={isBuyer ? 'Your full name' : 'Kano Textiles Ltd.'}
                placeholderTextColor={m.onSurfaceVariant}
                autoCapitalize="words"
                autoCorrect={false}
              />
            </View>
            {nameError ? <Text style={styles.errorText}>{nameError}</Text> : null}
          </View>

          {/* Phone Number */}
          <View style={styles.formGroup}>
            <Text style={styles.label}>Phone Number</Text>
            <View style={inputBoxStyle('phone')}>
              <TouchableOpacity
                style={styles.countrySelector}
                onPress={() => setCountryPickerVisible(true)}
                activeOpacity={0.7}
                accessibilityRole="button"
                accessibilityLabel="Select country"
              >
                <Text style={styles.countryText}>{getEmojiFlag(countryCode)} +{dialCode}</Text>
                <Ionicons name="chevron-down" size={14} color={m.onSurfaceVariant} />
              </TouchableOpacity>
              <View style={styles.countryDivider} />
              <TextInput
                style={[inputStyle, styles.tabular]}
                value={phone}
                onChangeText={(text) => { setPhone(text); setPhoneError(undefined); }}
                onFocus={() => setFocusedField('phone')}
                onBlur={() => setFocusedField(null)}
                placeholder="080 1234 5678"
                placeholderTextColor={m.onSurfaceVariant}
                keyboardType="phone-pad"
                autoComplete="tel"
              />
            </View>
            {phoneError ? <Text style={styles.errorText}>{phoneError}</Text> : null}
          </View>

          {/* Email Address */}
          <View style={styles.formGroup}>
            <Text style={styles.label}>Email Address</Text>
            <View style={inputBoxStyle('email')}>
              <Ionicons name="mail-outline" size={18} color={m.onSurfaceVariant} style={styles.fieldIcon} />
              <TextInput
                style={inputStyle}
                value={email}
                onChangeText={(text) => { setEmail(text); setEmailError(undefined); }}
                onFocus={() => setFocusedField('email')}
                onBlur={() => setFocusedField(null)}
                placeholder="name@business.ng"
                placeholderTextColor={m.onSurfaceVariant}
                keyboardType="email-address"
                autoCapitalize="none"
                autoCorrect={false}
                autoComplete="email"
                textContentType="emailAddress"
              />
            </View>
            {emailError ? <Text style={styles.errorText}>{emailError}</Text> : null}
          </View>

          {/* Password */}
          <View style={styles.formGroup}>
            <Text style={styles.label}>Password</Text>
            <View style={inputBoxStyle('password')}>
              <Ionicons name="lock-closed-outline" size={18} color={m.onSurfaceVariant} style={styles.fieldIcon} />
              <TextInput
                style={[inputStyle, { paddingRight: 20 }]}
                value={password}
                onChangeText={(text) => { setPassword(text); setPasswordError(undefined); }}
                onFocus={() => setFocusedField('password')}
                onBlur={() => setFocusedField(null)}
                placeholder="Create a password"
                placeholderTextColor={m.onSurfaceVariant}
                secureTextEntry={!showPassword}
                autoCapitalize="none"
                autoCorrect={false}
                autoComplete="new-password"
                maxLength={128}
                textContentType="newPassword"
              />
              <TouchableOpacity
                onPress={() => setShowPassword((v) => !v)}
                accessibilityRole="button"
                accessibilityLabel={showPassword ? 'Hide password' : 'Show password'}
                hitSlop={10}
              >
                <Ionicons
                  name={showPassword ? 'eye-off-outline' : 'eye-outline'}
                  size={18}
                  color={m.onSurfaceVariant}
                />
              </TouchableOpacity>
            </View>
            {passwordError ? <Text style={styles.errorText}>{passwordError}</Text> : null}
            {(focusedField === 'password' || password.length > 0) && (
              <View style={styles.passwordChecklist} accessibilityLabel="Password requirements">
                <Text style={styles.passwordChecklistTitle} maxFontSizeMultiplier={1.15}>
                  Password requirements
                </Text>
                {passwordChecks.map((check) => (
                  <PasswordRequirementRow
                    key={check.label}
                    label={check.label}
                    passed={check.passed}
                    showStatus={password.length > 0}
                    scaleFont={scaleFont}
                  />
                ))}
              </View>
            )}
          </View>

          {/* Date of Birth */}
          <View style={styles.formGroup}>
            <Text style={styles.dobTitle}>Your date of birth</Text>
            <Text style={styles.dobHint}>
              We use this to apply age-appropriate protections. Enter your date of birth below.
            </Text>
            <View style={inputBoxStyle('dob')}>
              <Ionicons name="calendar-outline" size={18} color={m.onSurfaceVariant} style={styles.fieldIcon} />
              <View style={styles.dobSegments}>
                <View style={styles.dobSegment}>
                  <Text style={styles.dobSegmentLabel}>Day</Text>
                  <TextInput
                    style={[inputStyle, styles.dobInput]}
                    value={dobSegments.day}
                    onChangeText={(text) => setDobSegment('day', text)}
                    onBlur={() => setFocusedField(null)}
                    onFocus={() => setFocusedField('dob')}
                    placeholder="DD"
                    placeholderTextColor={m.onSurfaceVariant}
                    keyboardType="number-pad"
                    maxLength={2}
                    autoCapitalize="none"
                    autoCorrect={false}
                    accessibilityLabel="Day of birth"
                  />
                </View>
                <View style={styles.dobSeparator} />
                <View style={styles.dobSegment}>
                  <Text style={styles.dobSegmentLabel}>Month</Text>
                  <TextInput
                    style={[inputStyle, styles.dobInput]}
                    value={dobSegments.month}
                    onChangeText={(text) => setDobSegment('month', text)}
                    onBlur={() => setFocusedField(null)}
                    onFocus={() => setFocusedField('dob')}
                    placeholder="MM"
                    placeholderTextColor={m.onSurfaceVariant}
                    keyboardType="number-pad"
                    maxLength={2}
                    autoCapitalize="none"
                    autoCorrect={false}
                    accessibilityLabel="Month of birth"
                  />
                </View>
                <View style={styles.dobSeparator} />
                <View style={styles.dobSegment}>
                  <Text style={styles.dobSegmentLabel}>Year</Text>
                  <TextInput
                    style={[inputStyle, styles.dobInput]}
                    value={dobSegments.year}
                    onChangeText={(text) => setDobSegment('year', text)}
                    onBlur={() => setFocusedField(null)}
                    onFocus={() => setFocusedField('dob')}
                    placeholder="YYYY"
                    placeholderTextColor={m.onSurfaceVariant}
                    keyboardType="number-pad"
                    maxLength={4}
                    autoCapitalize="none"
                    autoCorrect={false}
                    accessibilityLabel="Year of birth"
                  />
                </View>
              </View>
            </View>
            {policyErrors.dateOfBirth ? (
              <Text style={styles.errorText}>{policyErrors.dateOfBirth}</Text>
            ) : null}
            <Text style={styles.dobHint}>
              TradeFair applies extra protections for teens. Identity checks, if needed, are handled by
              an external provider; we do not ask you to upload identity documents here.
            </Text>
          </View>

          {/* Checkboxes */}
          <View style={styles.checkboxGroup}>
            <View style={styles.checkboxRow}>
              <TouchableOpacity
                onPress={() => {
                  const next = !acceptedTerms;
                  setAcceptedTerms(next);
                  setPolicyErrors((c) => ({ ...c, terms: undefined }));
                }}
                accessibilityRole="checkbox"
                accessibilityState={{ checked: acceptedTerms }}
                accessibilityLabel="Accept the Terms of Service"
              >
                <View style={[styles.checkbox, acceptedTerms && styles.checkboxOn]}>
                  {acceptedTerms ? (
                    <Ionicons name="checkmark" size={14} color={m.onPrimaryContainer} />
                  ) : null}
                </View>
              </TouchableOpacity>
              <Text style={styles.checkboxText}>
                I accept the{' '}
                <TouchableOpacity onPress={() => openPolicy('terms')}>
                  <Text style={styles.checkboxLink}>Terms of Service</Text>
                </TouchableOpacity>
                .
              </Text>
            </View>
            {policyErrors.terms ? <Text style={styles.errorText}>{policyErrors.terms}</Text> : null}

            <View style={styles.checkboxRow}>
              <TouchableOpacity
                onPress={() => {
                  const next = !acceptedPrivacy;
                  setAcceptedPrivacy(next);
                  setPolicyErrors((c) => ({ ...c, privacy: undefined }));
                }}
                accessibilityRole="checkbox"
                accessibilityState={{ checked: acceptedPrivacy }}
                accessibilityLabel="Acknowledge the Privacy Policy"
              >
                <View style={[styles.checkbox, acceptedPrivacy && styles.checkboxOn]}>
                  {acceptedPrivacy ? (
                    <Ionicons name="checkmark" size={14} color={m.onPrimaryContainer} />
                  ) : null}
                </View>
              </TouchableOpacity>
              <Text style={styles.checkboxText}>
                I acknowledge the{' '}
                <TouchableOpacity onPress={() => openPolicy('privacy')}>
                  <Text style={styles.checkboxLink}>Privacy Policy</Text>
                </TouchableOpacity>
                .
              </Text>
            </View>
            {policyErrors.privacy ? <Text style={styles.errorText}>{policyErrors.privacy}</Text> : null}
          </View>

          </View>

          {/* Create Account CTA — scrolls with the page content. */}
          <TouchableOpacity
            style={[styles.cta, loading && styles.disabled]}
            onPress={handleSignup}
            disabled={loading}
            activeOpacity={0.95}
            testID="signup-button"
          >
            <Text style={styles.ctaText}>{loading ? 'Creating account…' : 'Create Account'}</Text>
            {!loading && (
              <Ionicons name="arrow-forward" size={18} color={m.onPrimaryContainer} />
            )}
          </TouchableOpacity>

          {/* Social sign-up row */}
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
              <GoogleLogo size={16} />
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
              <Ionicons name="logo-apple" size={16} color={m.onSurface} />
              <Text style={styles.socialText}>
                {oauthLoading === 'apple' ? 'Connecting…' : 'Apple'}
              </Text>
            </TouchableOpacity>
          </View>

          {/* Footer */}
          <View style={styles.footer}>
            <Text style={styles.footerText}>Already have an account? </Text>
            <TouchableOpacity onPress={signIn} hitSlop={{ top: 10, bottom: 10, left: 8, right: 8 }}>
              <Text style={styles.footerLink}>Sign in</Text>
            </TouchableOpacity>
          </View>
        </ScrollView>
      </KeyboardAvoidingView>

      {/* Success Bottom Sheet */}
      <Modal visible={showSuccess} transparent animationType="slide" onRequestClose={browseHome}>
        <TouchableOpacity
          style={styles.overlay}
          activeOpacity={1}
          onPress={browseHome}
        >
          <TouchableOpacity
            style={styles.sheet}
            activeOpacity={1}
            onPress={(e) => e.stopPropagation()}
          >
            <View style={styles.sheetCircle}>
              <Ionicons name="checkmark" size={28} color={m.onPrimaryContainer} />
            </View>
            <Text style={styles.sheetTitle}>Successful!</Text>
            <Text style={styles.sheetText}>
              Your TradeFair account is created and ready for buying, selling, and services.
            </Text>
            <TouchableOpacity
              style={styles.sheetCta}
              onPress={browseHome}
              activeOpacity={0.95}
            >
              <Text style={styles.ctaText}>Browse Home</Text>
              <Ionicons name="arrow-forward" size={18} color={m.onPrimaryContainer} />
            </TouchableOpacity>
          </TouchableOpacity>
        </TouchableOpacity>
      </Modal>

      {/* Country Picker */}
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
    </View>
  );
};

const styles = StyleSheet.create({
  page: {
    flex: 1,
    backgroundColor: mockupPalette.pageBg,
  },
  container: {
    flex: 1,
    width: '100%',
    maxWidth: 448,
    alignSelf: 'center',
    backgroundColor: mockupPalette.white,
  },
  scroll: {
    flex: 1,
  },
  scrollContent: {
    flexGrow: 1,
    paddingHorizontal: 20,
    paddingTop: 20,
    paddingBottom: 32,
  },
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: 12,
  },
  headerLeft: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
  },
  backButton: {
    width: 44,
    height: 44,
    borderRadius: 16,
    backgroundColor: mockupPalette.white,
    borderWidth: 1,
    borderColor: mockupPalette.gray200,
    alignItems: 'center',
    justifyContent: 'center',
  },
  stepLabel: {
    fontFamily: 'monospace',
    fontSize: 12,
    lineHeight: 16,
    fontWeight: '500',
    color: mockupPalette.primary,
    fontVariant: ['tabular-nums'],
  },
  signInHeaderButton: {
    borderRadius: 9999,
    backgroundColor: mockupPalette.white,
    borderWidth: 1,
    borderColor: mockupPalette.gray200,
    paddingHorizontal: 16,
    paddingVertical: 6,
  },
  signInHeaderText: {
    fontSize: 13,
    lineHeight: 18,
    fontWeight: '600',
    color: mockupPalette.primary,
  },
  progressRow: {
    flexDirection: 'row',
    gap: 8,
    marginTop: 20,
  },
  progressSegment: {
    flex: 1,
    height: 4,
    borderRadius: 9999,
  },
  hero: {
    gap: 8,
    marginTop: 4,
    marginBottom: 20,
  },
  heroTitle: {
    fontFamily: fontFamily.headline,
    fontSize: 28,
    lineHeight: 34,
    fontWeight: '700',
    letterSpacing: -0.25,
    color: mockupPalette.onSurface,
  },
  heroSubtitle: {
    fontFamily: fontFamily.body,
    fontSize: 15,
    lineHeight: 22,
    color: mockupPalette.onSurfaceVariant,
  },
  form: {
    gap: 16,
  },
  formGroup: {
    gap: 6,
  },
  label: {
    fontSize: 13,
    lineHeight: 18,
    fontWeight: '600',
    color: mockupPalette.onSurface,
  },
  fieldIcon: {
    marginLeft: -4,
  },
  countrySelector: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 4,
    paddingVertical: 0,
    flexShrink: 0,
  },
  countryText: {
    fontSize: 13,
    fontWeight: '600',
    color: mockupPalette.onSurface,
    fontVariant: ['tabular-nums'],
  },
  countryDivider: {
    width: 1,
    height: 20,
    backgroundColor: mockupPalette.gray200,
    flexShrink: 0,
  },
  tabular: {
    fontVariant: ['tabular-nums'],
  },
  errorText: {
    fontSize: 12,
    lineHeight: 16,
    fontWeight: '600',
    color: mockupPalette.error,
    marginTop: 2,
  },
  passwordChecklist: {
    gap: 8,
    marginTop: 8,
    padding: 12,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: mockupPalette.gray200,
    backgroundColor: mockupPalette.gray50,
  },
  passwordChecklistTitle: {
    color: mockupPalette.onSurface,
    fontSize: 13,
    lineHeight: 18,
    fontWeight: '700',
    marginBottom: 2,
  },
  passwordCheckRow: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  passwordCheckText: { fontSize: 13, lineHeight: 18 },
  passwordCheckTextNeutral: { color: mockupPalette.onSurfaceVariant },
  passwordCheckTextPassed: { color: mockupPalette.primaryContainer },
  passwordCheckTextFailed: { color: mockupPalette.error },
  dobTitle: {
    fontFamily: fontFamily.headline,
    fontSize: 16,
    lineHeight: 22,
    fontWeight: '600',
    color: mockupPalette.onSurface,
  },
  dobHint: {
    marginTop: 0,
    fontSize: 13,
    lineHeight: 18,
    color: mockupPalette.onSurfaceVariant,
  },
  dobSegments: {
    flex: 1,
    flexDirection: 'row',
    alignItems: 'center',
  },
  dobSegment: {
    flex: 1,
    minWidth: 0,
    alignItems: 'center',
  },
  dobSegmentLabel: {
    fontSize: 10,
    lineHeight: 14,
    fontWeight: '600',
    color: mockupPalette.onSurfaceVariant,
    textTransform: 'uppercase',
    letterSpacing: 0.5,
    marginBottom: 2,
  },
  dobInput: {
    fontSize: 16,
    fontWeight: '600',
    textAlign: 'center',
    fontVariant: ['tabular-nums'],
  },
  dobSeparator: {
    width: 1,
    height: 28,
    backgroundColor: mockupPalette.gray200,
    flexShrink: 0,
  },
  checkboxGroup: {
    gap: 12,
    marginTop: 4,
  },
  checkboxRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
  },
  checkbox: {
    width: 20,
    height: 20,
    borderRadius: 4,
    borderWidth: 1.5,
    borderColor: mockupPalette.gray200,
    backgroundColor: mockupPalette.white,
    alignItems: 'center',
    justifyContent: 'center',
    flexShrink: 0,
  },
  checkboxOn: {
    backgroundColor: mockupPalette.primaryContainer,
    borderColor: mockupPalette.primaryContainer,
  },
  checkboxText: {
    flex: 1,
    fontSize: 13,
    lineHeight: 18,
    color: mockupPalette.onSurface,
  },
  checkboxLink: {
    fontSize: 13,
    fontWeight: '600',
    color: mockupPalette.primary,
    textDecorationLine: 'underline',
  },
  cta: {
    width: '100%',
    minHeight: 48,
    borderRadius: 16,
    backgroundColor: mockupPalette.primaryContainer,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 8,
    marginTop: 4,
  },
  ctaText: {
    color: mockupPalette.onPrimaryContainer,
    fontSize: 15,
    fontWeight: '600',
    lineHeight: 20,
  },
  disabled: { opacity: 0.6 },
  divider: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
    marginTop: 20,
  },
  dividerRule: { flex: 1, height: 1, backgroundColor: mockupPalette.gray200 },
  dividerLabel: { color: mockupPalette.onSurfaceVariant, fontSize: 13 },
  socialRow: { flexDirection: 'row', gap: 12 },
  socialButton: {
    flex: 1,
    minHeight: 48,
    borderWidth: 1,
    borderColor: mockupPalette.gray200,
    borderRadius: 9999,
    backgroundColor: mockupPalette.gray50,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 8,
  },
  socialText: { color: mockupPalette.onSurface, fontSize: 13, fontWeight: '600' },
  footer: {
    marginTop: 16,
    paddingVertical: 16,
    alignItems: 'center',
    justifyContent: 'center',
    flexDirection: 'row',
    borderTopWidth: 1,
    borderTopColor: mockupPalette.gray200,
  },
  footerText: { color: mockupPalette.onSurfaceVariant, fontSize: 13 },
  footerLink: { color: mockupPalette.onSurface, fontSize: 13, fontWeight: '600' },
  // Success bottom sheet
  overlay: {
    flex: 1,
    backgroundColor: 'rgba(17, 31, 20, 0.4)',
    justifyContent: 'flex-end',
  },
  sheet: {
    width: '100%',
    maxWidth: 448,
    alignSelf: 'center',
    borderTopLeftRadius: 24,
    borderTopRightRadius: 24,
    backgroundColor: mockupPalette.white,
    borderTopWidth: 1,
    borderTopColor: mockupPalette.gray200,
    paddingHorizontal: 24,
    paddingTop: 24,
    paddingBottom: 32,
    alignItems: 'center',
    gap: 16,
  },
  sheetCircle: {
    width: 64,
    height: 64,
    borderRadius: 9999,
    backgroundColor: mockupPalette.primaryContainer,
    alignItems: 'center',
    justifyContent: 'center',
  },
  sheetTitle: {
    fontFamily: fontFamily.headline,
    fontSize: 22,
    lineHeight: 28,
    fontWeight: '700',
    color: mockupPalette.onSurface,
    marginTop: 4,
  },
  sheetText: {
    fontSize: 13,
    lineHeight: 18,
    color: mockupPalette.onSurfaceVariant,
    maxWidth: 280,
    textAlign: 'center',
  },
  sheetCta: {
    width: '100%',
    minHeight: 48,
    borderRadius: 16,
    backgroundColor: mockupPalette.primaryContainer,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 8,
    marginTop: 4,
  },
});

export default SignupScreen;

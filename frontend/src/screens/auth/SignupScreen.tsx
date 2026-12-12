import React, { useState, useEffect } from 'react';
import {
  Alert,
  KeyboardAvoidingView,
  Platform,
  SafeAreaView,
  ScrollView,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import type { NavigationProp, ParamListBase } from '@react-navigation/native';
import CountryPicker, {
  getEmojiFlag,
  type Country,
  type CountryCode,
} from 'react-native-country-picker-modal';
import { Input } from '@components/common';
import { fontFamily, maxFontSizeMultipliers, typography, spacing } from '@theme';
import { useResponsive, getMaxFontSizeMultiplier } from '@utils/scaling';
import type { SignupData } from '@services/api';
import { AuthBrandHeader, authPalette, GoogleLogo } from './AuthShared';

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
  const { scale, verticalScale, scaleFont } = useResponsive();
  const styles = makeStyles();
  const isBuyer = role === 'buyer';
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
  const [fullName, setFullName] = useState('');
  const [nameError, setNameError] = useState<string | undefined>(undefined);
  const [phoneError, setPhoneError] = useState<string | undefined>(undefined);
  const [emailError, setEmailError] = useState<string | undefined>(undefined);
  const [passwordError, setPasswordError] = useState<string | undefined>(undefined);
  const [termsError, setTermsError] = useState<string | undefined>(undefined);

  // Pre-fill phone code based on role and Nigeria default
  useEffect(() => {
    setDialCode('234');
  }, [countryCode]);

  const validateSignup = (): boolean => {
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
  };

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

  return (
    <SafeAreaView style={styles.safeArea}>
      <KeyboardAvoidingView
        style={styles.flex}
        behavior={Platform.OS === 'ios' ? 'padding' : undefined}
      >
        <View style={styles.screen}>
          <AuthBrandHeader onLogoPress={() => navigation.goBack()} />

          <ScrollView
            contentContainerStyle={styles.signupContent}
            keyboardShouldPersistTaps="handled"
            showsVerticalScrollIndicator={false}
          >
            <View style={styles.formIntro}>
              <Text style={styles.title} maxFontSizeMultiplier={maxFontSizeMultipliers.headlineLg}>
                {isBuyer ? 'Create your buyer account' : 'Create your account'}
              </Text>
              <Text style={styles.subtitle} maxFontSizeMultiplier={maxFontSizeMultipliers.bodyMd}>
                {isBuyer
                  ? 'Shop verified sellers and track every order in one place.'
                  : 'Start managing your orders and daily settlements.'}
              </Text>
            </View>

            <View style={styles.form}>
              <Input
                label={isBuyer ? 'Full Name' : 'Business or Full Name'}
                value={fullName}
                error={nameError}
                onChangeText={(text) => {
                  setFullName(text);
                  setNameError(undefined);
                }}
                placeholder={isBuyer ? 'Your full name' : 'Kano Textiles Ltd.'}
                autoCapitalize="words"
                leftAdornment={
                  <View style={styles.fieldIcon}>
                    <Ionicons name="storefront-outline" size={scaleFont(16)} color={authPalette.icon} />
                  </View>
                }
              />
              <Input
                label="Phone Number"
                value={phone}
                error={phoneError}
                onChangeText={(text) => {
                  setPhone(text);
                  setPhoneError(undefined);
                }}
                placeholder={countryCode === 'NG' ? '080 1234 5678' : 'Phone number'}
                keyboardType="phone-pad"
                autoComplete="tel"
                leftAdornment={
                  <TouchableOpacity
                    style={styles.countryAdornment}
                    onPress={() => setCountryPickerVisible(true)}
                    activeOpacity={0.7}
                    accessibilityRole="button"
                    accessibilityLabel="Select country"
                  >
                    <Text style={styles.countryFlag}>{getEmojiFlag(countryCode)}</Text>
                    <Text style={styles.countryDial}>+{dialCode}</Text>
                    <Ionicons name="chevron-down" size={scaleFont(11)} color={authPalette.icon} />
                  </TouchableOpacity>
                }
              />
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
                  primaryColor: authPalette.green,
                  backgroundColor: '#FFFFFF',
                  onBackgroundTextColor: authPalette.ink,
                  fontSize: 17,
                }}
              />
              <Input
                label="Email Address"
                value={email}
                error={emailError}
                onChangeText={(text) => {
                  setEmail(text);
                  setEmailError(undefined);
                }}
                placeholder="name@business.ng"
                keyboardType="email-address"
                autoCapitalize="none"
                autoComplete="email"
                leftAdornment={
                  <View style={styles.fieldIcon}>
                    <Ionicons name="mail-outline" size={scaleFont(19)} color={authPalette.icon} />
                  </View>
                }
              />
              <View style={styles.passwordBlock}>
                <Input
                  label="Password"
                  value={password}
                  error={passwordError}
                  onChangeText={(text) => {
                    setPassword(text);
                    setPasswordError(undefined);
                  }}
                  placeholder="Create a password"
                  secureTextEntry={!showPassword}
                  autoCapitalize="none"
                  autoComplete="new-password"
                  leftAdornment={
                    <View style={styles.fieldIcon}>
                      <Ionicons name="lock-closed-outline" size={scaleFont(19)} color={authPalette.icon} />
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
                        color={authPalette.icon}
                      />
                    </TouchableOpacity>
                  }
                />
                <Text style={styles.passwordHint} maxFontSizeMultiplier={maxFontSizeMultipliers.bodyMd}>
                  Use at least 6 letters and numbers.
                </Text>
              </View>

              <TouchableOpacity
                style={styles.termsRow}
                onPress={() => setAcceptedTerms((accepted) => !accepted)}
                activeOpacity={0.75}
                accessibilityRole="checkbox"
                accessibilityState={{ checked: acceptedTerms }}
              >
                <View style={[styles.checkbox, acceptedTerms && styles.checkboxChecked]}>
                  {acceptedTerms && (
                    <Ionicons name="checkmark" size={scaleFont(10)} color={authPalette.white} />
                  )}
                </View>
                <Text style={styles.termsText} maxFontSizeMultiplier={maxFontSizeMultipliers.bodyMd}>
                  I agree to TradeFair&apos;s{' '}
                  <Text style={styles.termsLink} maxFontSizeMultiplier={maxFontSizeMultipliers.labelMd}>Terms of Service</Text> and{' '}
                  <Text style={styles.termsLink} maxFontSizeMultiplier={maxFontSizeMultipliers.labelMd}>Privacy Policy.</Text>
                </Text>
              </TouchableOpacity>

              {termsError && (
                <Text style={styles.fieldError} maxFontSizeMultiplier={getMaxFontSizeMultiplier('badge')}>
                  {termsError}
                </Text>
              )}

              <TouchableOpacity
                style={[styles.primaryButton, loading && styles.disabled]}
                onPress={handleSignup}
                disabled={loading}
                activeOpacity={0.82}
              >
                <Text style={styles.primaryButtonText} maxFontSizeMultiplier={maxFontSizeMultipliers.button}>
                  {loading ? 'Creating account…' : 'Create Account'}
                </Text>
                {!loading && (
                  <Ionicons name="arrow-forward" size={scaleFont(18)} color={authPalette.white} />
                )}
              </TouchableOpacity>

              <View style={styles.divider}>
                <View style={styles.dividerRule} />
                <Text style={styles.dividerLabel} maxFontSizeMultiplier={maxFontSizeMultipliers.bodyMd}>
                  or sign up with
                </Text>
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
                  <Text style={styles.socialText} maxFontSizeMultiplier={maxFontSizeMultipliers.labelMd}>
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
                  <Text style={styles.socialText} maxFontSizeMultiplier={maxFontSizeMultipliers.labelMd}>
                    {oauthLoading === 'apple' ? 'Connecting…' : 'Apple'}
                  </Text>
                </TouchableOpacity>
              </View>
            </View>
          </ScrollView>

          <View style={styles.footer}>
            <Text style={styles.footerText} maxFontSizeMultiplier={maxFontSizeMultipliers.bodyMd}>
              Already have an account? </Text>
            <TouchableOpacity onPress={() => navigation.navigate(isBuyer ? 'BuyerLogin' : 'Login')}>
              <Text style={styles.footerLink} maxFontSizeMultiplier={maxFontSizeMultipliers.labelMd}>
                Sign in
              </Text>
            </TouchableOpacity>
          </View>
        </View>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
};

function makeStyles() {
  const { scale, verticalScale, scaleFont } = useResponsive();
  return StyleSheet.create({
    flex: { flex: 1 },
    safeArea: { flex: 1, backgroundColor: authPalette.pale },
    screen: { flex: 1, backgroundColor: authPalette.pale },
    signupContent: {
      flexGrow: 1,
      paddingHorizontal: scale(24),
      paddingTop: verticalScale(28),
      paddingBottom: verticalScale(24),
      maxWidth: 440,
      alignSelf: 'center',
      width: '100%',
    },
    formIntro: { marginBottom: verticalScale(24) },
    title: {
      fontFamily: fontFamily.display,
      color: authPalette.ink,
      fontSize: scaleFont(31),
      lineHeight: scaleFont(39),
      fontWeight: '700',
      letterSpacing: -0.6,
    },
    subtitle: {
      fontFamily: fontFamily.body,
      color: authPalette.muted,
      fontSize: scaleFont(13),
      lineHeight: scaleFont(21),
      marginTop: verticalScale(6),
    },
    form: { gap: verticalScale(16) },
    fieldIcon: { width: scale(44), alignItems: 'center', justifyContent: 'center' },
    countryAdornment: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: scale(5),
      alignSelf: 'stretch',
      paddingHorizontal: scale(12),
      borderRightWidth: scale(1),
      borderRightColor: '#E3E8E4',
    },
    countryFlag: { fontSize: scaleFont(17), lineHeight: scaleFont(21) },
    countryDial: {
      fontFamily: fontFamily.label,
      color: authPalette.ink,
      fontSize: scaleFont(12),
      fontWeight: '600',
    },
    eyeButton: {
      width: scale(48),
      alignSelf: 'stretch',
      justifyContent: 'center',
      alignItems: 'center',
    },
    fieldError: { ...typography.labelSm, color: authPalette.error, marginTop: spacing.gutterXs },
    passwordBlock: { gap: verticalScale(5) },
    passwordHint: {
      fontFamily: fontFamily.body,
      color: authPalette.muted,
      fontSize: scaleFont(11),
      lineHeight: scaleFont(17),
      marginLeft: scale(2),
    },
    termsRow: {
      flexDirection: 'row',
      alignItems: 'flex-start',
      gap: scale(10),
      marginTop: verticalScale(2),
    },
    checkbox: {
      width: Math.max(44, verticalScale(44)),
      height: Math.max(44, verticalScale(44)),
      borderRadius: scale(4),
      borderWidth: scale(1.5),
      borderColor: authPalette.line,
      marginTop: verticalScale(1),
      alignItems: 'center',
      justifyContent: 'center',
      backgroundColor: authPalette.white,
    },
    checkboxChecked: {
      backgroundColor: authPalette.green,
      borderColor: authPalette.green,
    },
    termsText: { flex: 1, minWidth: 0, fontFamily: fontFamily.body, color: authPalette.ink, fontSize: scaleFont(11), lineHeight: scaleFont(17) },
    termsLink: { fontFamily: fontFamily.label, color: authPalette.green, fontSize: scaleFont(11), fontWeight: '600' },
    primaryButton: {
      minHeight: verticalScale(56),
      borderRadius: scale(12),
      backgroundColor: authPalette.green,
      flexDirection: 'row',
      justifyContent: 'center',
      alignItems: 'center',
      gap: scale(9),
      marginTop: verticalScale(2),
    },
    primaryButtonText: { fontFamily: fontFamily.headline, color: authPalette.white, fontSize: scaleFont(15), fontWeight: '700' },
    disabled: { opacity: 0.65 },
    divider: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: scale(12),
      marginTop: verticalScale(6),
      marginBottom: verticalScale(2),
    },
    dividerRule: { flex: 1, height: scale(1), backgroundColor: authPalette.line },
    dividerLabel: { fontFamily: fontFamily.body, color: authPalette.muted, fontSize: scaleFont(14) },
    socialRow: { flexDirection: 'row', gap: scale(12) },
    socialButton: {
      flex: 1,
      minHeight: verticalScale(56),
      borderWidth: scale(1),
      borderColor: authPalette.line,
      borderRadius: scale(12),
      backgroundColor: authPalette.white,
      flexDirection: 'row',
      alignItems: 'center',
      justifyContent: 'center',
      gap: scale(9),
    },
    socialText: { fontFamily: fontFamily.label, color: '#111814', fontSize: scaleFont(13), fontWeight: '600' },
    footer: {
      minHeight: verticalScale(66),
      borderTopWidth: scale(1),
      borderTopColor: authPalette.border,
      flexDirection: 'row',
      alignItems: 'center',
      justifyContent: 'center',
      backgroundColor: authPalette.footerBg,
    },
    footerText: { fontFamily: fontFamily.body, color: authPalette.muted, fontSize: scaleFont(13) },
    footerLink: { fontFamily: fontFamily.label, color: authPalette.green, fontSize: scaleFont(13), fontWeight: '700' },
  });
}
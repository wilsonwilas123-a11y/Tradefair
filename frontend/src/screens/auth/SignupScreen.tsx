import React, { useState } from 'react';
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
import { fontFamily } from '@theme';
import type { SignupData } from '@services/api';
import { AuthBrandHeader, authPalette, GoogleLogo } from './AuthShared';

interface SignupScreenProps {
  navigation: NavigationProp<ParamListBase>;
  onSignup: (data: SignupData) => Promise<void>;
  onGoogleSignup?: () => Promise<void>;
  onAppleSignup?: () => Promise<void>;
}

export const SignupScreen: React.FC<SignupScreenProps> = ({
  navigation,
  onSignup,
  onGoogleSignup,
  onAppleSignup,
}) => {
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

  const handleSignup = async () => {
    const normalizedName = fullName.trim();
    const normalizedPhone = phone.trim();
    const normalizedEmail = email.trim().toLowerCase();
    if (normalizedName.length < 2 || !normalizedPhone || !normalizedEmail) {
      Alert.alert(
        'Missing details',
        'Enter your name, phone number and email address.',
      );
      return;
    }
    if (normalizedEmail && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(normalizedEmail)) {
      Alert.alert('Invalid email', 'Enter a valid email address.');
      return;
    }
    if (password.length < 6 || !/^[A-Za-z0-9]+$/.test(password)) {
      Alert.alert('Weak password', 'Use at least 6 letters and numbers (no symbols).');
      return;
    }
    if (!acceptedTerms) {
      Alert.alert(
        'Terms required',
        'Please agree to the Terms of Service and Privacy Policy to continue.',
      );
      return;
    }

    const digits = normalizedPhone.replace(/[\s\-()]/g, '');
    const phoneToSend =
      digits && !digits.startsWith('+')
        ? `+${dialCode}${digits.startsWith('0') ? digits.slice(1) : digits}`
        : digits;

    setLoading(true);
    try {
      await onSignup({
        fullName: normalizedName,
        phone: phoneToSend,
        email: normalizedEmail,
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
              <Text style={styles.title}>Create your account</Text>
              <Text style={styles.subtitle}>Start managing your orders and daily settlements.</Text>
            </View>

            <View style={styles.form}>
              <Input
                label="Business or Full Name"
                value={fullName}
                onChangeText={setFullName}
                placeholder="Kano Textiles Ltd."
                autoCapitalize="words"
                leftAdornment={
                  <View style={styles.fieldIcon}>
                    <Ionicons name="storefront-outline" size={19} color={authPalette.icon} />
                  </View>
                }
              />
              <Input
                label="Phone Number"
                value={phone}
                onChangeText={setPhone}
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
                    <Ionicons name="chevron-down" size={14} color={authPalette.icon} />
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
                onChangeText={setEmail}
                placeholder="name@business.ng"
                keyboardType="email-address"
                autoCapitalize="none"
                autoComplete="email"
                leftAdornment={
                  <View style={styles.fieldIcon}>
                    <Ionicons name="mail-outline" size={19} color={authPalette.icon} />
                  </View>
                }
              />
              <View style={styles.passwordBlock}>
                <Input
                  label="Password"
                  value={password}
                  onChangeText={setPassword}
                  placeholder="Create a password"
                  secureTextEntry={!showPassword}
                  autoCapitalize="none"
                  autoComplete="new-password"
                  leftAdornment={
                    <View style={styles.fieldIcon}>
                      <Ionicons name="lock-closed-outline" size={19} color={authPalette.icon} />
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
                        size={20}
                        color={authPalette.icon}
                      />
                    </TouchableOpacity>
                  }
                />
                <Text style={styles.passwordHint}>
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
                    <Ionicons name="checkmark" size={14} color={authPalette.white} />
                  )}
                </View>
                <Text style={styles.termsText}>
                  I agree to TradeFair&apos;s{' '}
                  <Text style={styles.termsLink}>Terms of Service</Text> and{' '}
                  <Text style={styles.termsLink}>Privacy Policy.</Text>
                </Text>
              </TouchableOpacity>

              <TouchableOpacity
                style={[styles.primaryButton, loading && styles.disabled]}
                onPress={handleSignup}
                disabled={loading}
                activeOpacity={0.82}
              >
                <Text style={styles.primaryButtonText}>
                  {loading ? 'Creating account…' : 'Create Account'}
                </Text>
                {!loading && (
                  <Ionicons name="arrow-forward" size={18} color={authPalette.white} />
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
                  <GoogleLogo size={20} />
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
                  <Ionicons name="logo-apple" size={20} color="#111814" />
                  <Text style={styles.socialText}>
                    {oauthLoading === 'apple' ? 'Connecting…' : 'Apple'}
                  </Text>
                </TouchableOpacity>
              </View>
            </View>
          </ScrollView>

          <View style={styles.footer}>
            <Text style={styles.footerText}>Already have an account? </Text>
            <TouchableOpacity onPress={() => navigation.goBack()}>
              <Text style={styles.footerLink}>Sign in</Text>
            </TouchableOpacity>
          </View>
        </View>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
};

const styles = StyleSheet.create({
  flex: { flex: 1 },
  safeArea: { flex: 1, backgroundColor: authPalette.pale },
  screen: { flex: 1, backgroundColor: authPalette.pale },
  signupContent: {
    flexGrow: 1,
    paddingHorizontal: 24,
    paddingTop: 28,
    paddingBottom: 24,
  },
  formIntro: { marginBottom: 24 },
  title: {
    fontFamily: fontFamily.display,
    color: authPalette.ink,
    fontSize: 34,
    lineHeight: 42,
    fontWeight: '700',
    letterSpacing: -0.6,
  },
  subtitle: {
    fontFamily: fontFamily.body,
    color: authPalette.muted,
    fontSize: 16,
    lineHeight: 24,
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
  countryFlag: { fontSize: 20, lineHeight: 24 },
  countryDial: {
    fontFamily: fontFamily.label,
    color: authPalette.ink,
    fontSize: 15,
    fontWeight: '600',
  },
  eyeButton: {
    width: 48,
    alignSelf: 'stretch',
    justifyContent: 'center',
    alignItems: 'center',
  },
  passwordBlock: { gap: 5 },
  passwordHint: {
    fontFamily: fontFamily.body,
    color: authPalette.muted,
    fontSize: 14,
    lineHeight: 20,
    marginLeft: 2,
  },
  termsRow: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: 10,
    marginTop: 2,
  },
  checkbox: {
    width: 20,
    height: 20,
    borderRadius: 4,
    borderWidth: 1.5,
    borderColor: authPalette.line,
    marginTop: 1,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: authPalette.white,
  },
  checkboxChecked: {
    backgroundColor: authPalette.green,
    borderColor: authPalette.green,
  },
  termsText: { flex: 1, fontFamily: fontFamily.body, color: authPalette.ink, fontSize: 14, lineHeight: 20 },
  termsLink: { fontFamily: fontFamily.label, color: authPalette.green, fontWeight: '600' },
  primaryButton: {
    minHeight: 56,
    borderRadius: 12,
    backgroundColor: authPalette.green,
    flexDirection: 'row',
    justifyContent: 'center',
    alignItems: 'center',
    gap: 9,
    marginTop: 2,
  },
  primaryButtonText: { fontFamily: fontFamily.headline, color: authPalette.white, fontSize: 18, fontWeight: '700' },
  disabled: { opacity: 0.65 },
  divider: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
    marginTop: 6,
    marginBottom: 2,
  },
  dividerRule: { flex: 1, height: 1, backgroundColor: authPalette.line },
  dividerLabel: { fontFamily: fontFamily.body, color: authPalette.muted, fontSize: 14 },
  socialRow: { flexDirection: 'row', gap: 12 },
  socialButton: {
    flex: 1,
    minHeight: 56,
    borderWidth: 1,
    borderColor: authPalette.line,
    borderRadius: 12,
    backgroundColor: authPalette.white,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 9,
  },
  socialText: { fontFamily: fontFamily.label, color: '#111814', fontSize: 16, fontWeight: '600' },
  footer: {
    minHeight: 66,
    borderTopWidth: 1,
    borderTopColor: authPalette.border,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: authPalette.footerBg,
  },
  footerText: { fontFamily: fontFamily.body, color: authPalette.muted, fontSize: 16 },
  footerLink: { fontFamily: fontFamily.label, color: authPalette.green, fontSize: 16, fontWeight: '700' },
});
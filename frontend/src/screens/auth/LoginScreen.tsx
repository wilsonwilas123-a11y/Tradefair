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
import type { LoginCredentials, LoginIdentifierType } from '@services/api';
import { AuthBrandHeader, authPalette, GoogleLogo } from './AuthShared';

interface LoginScreenProps {
  navigation: NavigationProp<ParamListBase>;
  onLogin: (credentials: LoginCredentials) => Promise<void>;
  onGoogleLogin?: () => Promise<void>;
  onAppleLogin?: () => Promise<void>;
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
}) => {
  const [mode, setMode] = useState<LoginIdentifierType>('phone');
  const [identifier, setIdentifier] = useState('');
  const [password, setPassword] = useState('');
  const [countryCode, setCountryCode] = useState<CountryCode>('NG');
  const [dialCode, setDialCode] = useState('234');
  const [countryPickerVisible, setCountryPickerVisible] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [oauthLoading, setOauthLoading] = useState<'google' | 'apple' | null>(null);

  const buildPhoneNumber = (raw: string): string => {
    const compact = raw.replace(/[\s\-()]/g, '');
    const national = compact.replace(/^0+/, '');
    if (compact.startsWith('+')) {
      return compact;
    }
    if (national.startsWith(dialCode) && national.length > dialCode.length + 4) {
      return `+${national}`;
    }
    return `+${dialCode}${national}`;
  };

  const handleModeChange = (nextMode: LoginIdentifierType) => {
    setMode(nextMode);
    setIdentifier('');
  };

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

  const handleLogin = async () => {
    const raw = identifier.trim();
    if (!raw || !password) {
      Alert.alert('Missing details', `Enter your ${modeLabel.toLowerCase()} and password.`);
      return;
    }
    if (mode === 'email' && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(raw)) {
      Alert.alert('Invalid email', 'Enter a valid email address.');
      return;
    }
    if (mode === 'phone' && !/^\+?\d{7,15}$/.test(raw.replace(/[\s\-()]/g, ''))) {
      Alert.alert('Invalid phone number', 'Enter a valid phone number.');
      return;
    }
    if (mode === 'business_name' && raw.length < 2) {
      Alert.alert('Invalid business name', 'Enter the name of your business.');
      return;
    }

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

  return (
    <SafeAreaView style={styles.safeArea}>
      <KeyboardAvoidingView
        style={styles.flex}
        behavior={Platform.OS === 'ios' ? 'padding' : undefined}
      >
        <View style={styles.screen}>
          <AuthBrandHeader />

          <ScrollView
            contentContainerStyle={styles.loginContent}
            keyboardShouldPersistTaps="handled"
            showsVerticalScrollIndicator={false}
          >
            <View style={styles.formIntro}>
              <Text style={styles.title}>Welcome back</Text>
              <Text style={styles.subtitle}>Sign in to continue to your business account.</Text>
            </View>

            <View style={styles.form}>
              <View style={styles.modeRow} accessibilityRole="tablist">
                {LOGIN_MODES.map((option) => {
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

              <Input
                label={modeLabel}
                value={identifier}
                onChangeText={setIdentifier}
                placeholder={identifierPlaceholder}
                keyboardType={
                  mode === 'phone' ? 'phone-pad' : mode === 'email' ? 'email-address' : 'default'
                }
                autoCapitalize="none"
                autoCorrect={false}
                autoComplete={
                  mode === 'phone' ? 'tel' : mode === 'email' ? 'username' : 'off'
                }
                leftAdornment={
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
                      <Ionicons name="chevron-down" size={14} color={authPalette.icon} />
                    </TouchableOpacity>
                  ) : (
                    <View style={styles.fieldIcon}>
                      <Ionicons
                        name={mode === 'email' ? 'mail-outline' : 'storefront-outline'}
                        size={19}
                        color={authPalette.icon}
                      />
                    </View>
                  )
                }
              />

              {mode === 'phone' && countryCode !== 'NG' && (
                <View style={styles.regionNote}>
                  <Ionicons
                    name="information-circle-outline"
                    size={16}
                    color={authPalette.muted}
                  />
                  <Text style={styles.regionNoteText}>
                    Full access is free for +234 numbers. Other numbers get limited features and
                    can unlock everything with a subscription.
                  </Text>
                </View>
              )}

              {mode === 'business_name' && (
                <View style={styles.regionNote}>
                  <Ionicons name="information-circle-outline" size={16} color={authPalette.muted} />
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
                  primaryColor: authPalette.green,
                  backgroundColor: '#FFFFFF',
                  onBackgroundTextColor: authPalette.ink,
                  fontSize: 17,
                }}
              />

              <Input
                label="Password"
                value={password}
                onChangeText={setPassword}
                placeholder="Enter your password"
                secureTextEntry={!showPassword}
                autoCapitalize="none"
                autoComplete="current-password"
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

              <TouchableOpacity
                style={styles.forgotPassword}
                onPress={() => Alert.alert('Password reset', 'Password reset is not available yet.')}
              >
                <Text style={styles.forgotText}>Forgot password?</Text>
              </TouchableOpacity>

              <TouchableOpacity
                style={[styles.primaryButton, loading && styles.disabled]}
                onPress={handleLogin}
                disabled={loading}
                activeOpacity={0.82}
              >
                <Text style={styles.primaryButtonText}>
                  {loading ? 'Signing in…' : 'Sign In'}
                </Text>
                {!loading && (
                  <Ionicons name="arrow-forward" size={18} color={authPalette.white} />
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
            <Text style={styles.footerText}>Don&apos;t have an account? </Text>
            <TouchableOpacity onPress={() => navigation.navigate('Signup')}>
              <Text style={styles.footerLink}>Sign up</Text>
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
  loginContent: {
    flexGrow: 1,
    justifyContent: 'center',
    paddingHorizontal: 24,
    paddingVertical: 28,
  },
  formIntro: { marginBottom: 28 },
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
  form: { gap: 18 },
  modeRow: {
    flexDirection: 'row',
    gap: 6,
    backgroundColor: authPalette.headerBg,
    borderRadius: 12,
    padding: 4,
  },
  modePill: {
    flex: 1,
    minHeight: 40,
    borderRadius: 9,
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: 4,
  },
  modePillSelected: { backgroundColor: authPalette.green },
  modeText: {
    fontFamily: fontFamily.label,
    color: authPalette.muted,
    fontSize: 13,
    fontWeight: '600',
  },
  modeTextSelected: { color: authPalette.white },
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
  regionNote: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: 7,
    marginTop: -8,
  },
  regionNoteText: {
    flex: 1,
    fontFamily: fontFamily.body,
    color: authPalette.muted,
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
  forgotText: { fontFamily: fontFamily.label, color: authPalette.green, fontSize: 15, fontWeight: '600' },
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
    marginTop: 10,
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

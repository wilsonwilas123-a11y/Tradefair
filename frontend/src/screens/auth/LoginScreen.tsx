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
import { fontFamily, maxFontSizeMultipliers, typography, spacing } from '@theme';
import { useResponsive, getMaxFontSizeMultiplier } from '@utils/scaling';
import type { LoginCredentials, LoginIdentifierType } from '@services/api';
import { AuthBrandHeader, authPalette, GoogleLogo } from './AuthShared';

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
  const { scale, verticalScale, scaleFont } = useResponsive();
  const styles = makeStyles();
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
    setIdentifierError(undefined);
    setPasswordError(undefined);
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

  const validateLogin = (): boolean => {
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
  };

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
              <Text style={styles.title} maxFontSizeMultiplier={maxFontSizeMultipliers.headlineLg}>
                Welcome back
              </Text>
              <Text style={styles.subtitle} maxFontSizeMultiplier={maxFontSizeMultipliers.bodyMd}>
                {isBuyer
                  ? 'Sign in to continue shopping with TradeFair.'
                  : 'Sign in to continue to your business account.'}
              </Text>
            </View>

            <View style={styles.form}>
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
                        maxFontSizeMultiplier={maxFontSizeMultipliers.labelMd}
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
                error={identifierError}
                onChangeText={(text) => {
                  setIdentifier(text);
                  setIdentifierError(undefined);
                }}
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

              {identifierError && (
                <Text style={styles.fieldError} maxFontSizeMultiplier={getMaxFontSizeMultiplier('badge')}>
                  {identifierError}
                </Text>
              )}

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
                error={passwordError}
                onChangeText={(text) => {
                  setPassword(text);
                  setPasswordError(undefined);
                }}
                placeholder="Enter your password"
                secureTextEntry={!showPassword}
                autoCapitalize="none"
                autoComplete="current-password"
                leftAdornment={
                  <View style={styles.fieldIcon}>
                    <Ionicons name="lock-closed-outline" size={scaleFont(16)} color={authPalette.icon} />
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

              {passwordError && (
                <Text style={styles.fieldError} maxFontSizeMultiplier={getMaxFontSizeMultiplier('badge')}>
                  {passwordError}
                </Text>
              )}

              <TouchableOpacity
                style={styles.forgotPassword}
                onPress={() => Alert.alert('Password reset', 'Password reset is not available yet.')}
              >
                <Text style={styles.forgotText} maxFontSizeMultiplier={maxFontSizeMultipliers.labelMd}>
                  Forgot password?
                </Text>
              </TouchableOpacity>

              <TouchableOpacity
                style={[styles.primaryButton, loading && styles.disabled]}
                onPress={handleLogin}
                disabled={loading}
                activeOpacity={0.82}
              >
                <Text style={styles.primaryButtonText} maxFontSizeMultiplier={maxFontSizeMultipliers.button}>
                  {loading ? 'Signing in…' : 'Sign In'}
                </Text>
                {!loading && (
                  <Ionicons name="arrow-forward" size={scaleFont(15)} color={authPalette.white} />
                )}
              </TouchableOpacity>

              <View style={styles.divider}>
                <View style={styles.dividerRule} />
                <Text style={styles.dividerLabel} maxFontSizeMultiplier={maxFontSizeMultipliers.bodyMd}>
                  or continue with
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
              Don&apos;t have an account? </Text>
            <TouchableOpacity onPress={() => navigation.navigate(isBuyer ? 'BuyerSignup' : 'Signup')}>
              <Text style={styles.footerLink} maxFontSizeMultiplier={maxFontSizeMultipliers.labelMd}>
                Sign up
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
    loginContent: {
      flexGrow: 1,
      justifyContent: 'center',
      paddingHorizontal: scale(24),
      paddingVertical: verticalScale(28),
      maxWidth: 440,
      alignSelf: 'center',
      width: '100%',
    },
    formIntro: { marginBottom: verticalScale(28) },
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
    form: { gap: verticalScale(18) },
    modeRow: {
      flexDirection: 'row',
      gap: scale(6),
      backgroundColor: authPalette.headerBg,
      borderRadius: scale(12),
      padding: scale(4),
    },
    modePill: {
      flex: 1,
      minHeight: Math.max(44, verticalScale(44)),
      borderRadius: scale(9),
      alignItems: 'center',
      justifyContent: 'center',
      paddingHorizontal: scale(4),
    },
    modePillSelected: { backgroundColor: authPalette.green },
    modeText: {
      fontFamily: fontFamily.label,
      color: authPalette.muted,
      fontSize: scaleFont(10),
      fontWeight: '600',
    },
    modeTextSelected: { color: authPalette.white },
    fieldIcon: { width: scale(44), alignItems: 'center', justifyContent: 'center' },
    fieldError: { ...typography.labelSm, color: authPalette.error, marginTop: spacing.gutterXs },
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
    regionNote: {
      flexDirection: 'row',
      alignItems: 'flex-start',
      gap: scale(7),
      marginTop: verticalScale(-8),
    },
    regionNoteText: {
      flex: 1,
      minWidth: 0,
      fontFamily: fontFamily.body,
      color: authPalette.muted,
      fontSize: scaleFont(13),
      lineHeight: scaleFont(19),
    },
    eyeButton: {
      width: scale(48),
      alignSelf: 'stretch',
      justifyContent: 'center',
      alignItems: 'center',
    },
    forgotPassword: {
      alignSelf: 'flex-end',
      marginTop: verticalScale(-6),
      marginBottom: verticalScale(2),
      paddingVertical: verticalScale(2),
    },
    forgotText: { fontFamily: fontFamily.label, color: authPalette.green, fontSize: scaleFont(12), fontWeight: '600' },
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
      marginTop: verticalScale(10),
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

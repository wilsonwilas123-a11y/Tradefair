/**
 * TradeFair Link Phone Screen
 *
 * Interstitial for accounts that signed in without a phone number
 * (legacy email-only and OAuth users). The session is restricted until the
 * number is verified with a one-time code.
 */

import React, { useEffect, useState } from 'react';
import {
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
import CountryPicker, {
  getEmojiFlag,
  type Country,
  type CountryCode,
} from 'react-native-country-picker-modal';
import { Input } from '@components/common';
import { fontFamily } from '@theme';
import { apiService } from '@services/api';
import { AuthBrandHeader, authPalette } from './AuthShared';

interface LinkPhoneScreenProps {
  onLinked: () => void;
  onLogout: () => void;
}

type Step = 'phone' | 'otp';

export const LinkPhoneScreen: React.FC<LinkPhoneScreenProps> = ({ onLinked, onLogout }) => {
  const [step, setStep] = useState<Step>('phone');
  const [phone, setPhone] = useState('');
  const [normalizedPhone, setNormalizedPhone] = useState('');
  const [countryCode, setCountryCode] = useState<CountryCode>('NG');
  const [dialCode, setDialCode] = useState('234');
  const [countryPickerVisible, setCountryPickerVisible] = useState(false);
  const [otp, setOtp] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [resendIn, setResendIn] = useState(0);

  useEffect(() => {
    if (step !== 'otp' || resendIn <= 0) {
      return;
    }
    const timer = setTimeout(() => setResendIn((seconds) => seconds - 1), 1000);
    return () => clearTimeout(timer);
  }, [step, resendIn]);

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

  const handleSendCode = async (isResend = false) => {
    const normalized = isResend ? normalizedPhone : buildPhoneNumber(phone);
    if (!/^\+?\d{7,15}$/.test(normalized.replace('+', ''))) {
      setError('Enter a valid phone number.');
      return;
    }

    setLoading(true);
    setError(null);
    const response = await apiService.requestPhoneOtp(normalized, countryCode);
    setLoading(false);

    if (!response.success || !response.data) {
      setError(response.error || 'Could not send the code. Please try again.');
      return;
    }

    setNormalizedPhone(normalized);
    setStep('otp');
    setOtp('');
    setResendIn(response.data.resend_after);
  };

  const handleVerify = async () => {
    if (otp.length !== 6) {
      setError('Enter the 6-digit code.');
      return;
    }

    setLoading(true);
    setError(null);
    const response = await apiService.verifyPhoneOtp(normalizedPhone, otp, countryCode);
    setLoading(false);

    if (!response.success) {
      setError(response.error || 'That code did not work. Try again.');
      return;
    }

    onLinked();
  };

  const handleChangeNumber = () => {
    setStep('phone');
    setOtp('');
    setError(null);
    setResendIn(0);
  };

  const formatCountdown = (seconds: number): string => {
    const minutes = Math.floor(seconds / 60);
    const remainder = seconds % 60;
    return `${minutes}:${String(remainder).padStart(2, '0')}`;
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
            contentContainerStyle={styles.content}
            keyboardShouldPersistTaps="handled"
            showsVerticalScrollIndicator={false}
          >
            <View style={styles.intro}>
              <View style={styles.stepBadge}>
                <Ionicons name="shield-checkmark-outline" size={14} color={authPalette.green} />
                <Text style={styles.stepBadgeText}>
                  {step === 'phone' ? 'Secure your account' : 'Verify your number'}
                </Text>
              </View>
              <Text style={styles.title}>
                {step === 'phone' ? 'Link your phone number' : 'Enter the code'}
              </Text>
              <Text style={styles.subtitle}>
                {step === 'phone'
                  ? 'TradeFair needs a phone number to secure your account and unlock the full app.'
                  : `We sent a 6-digit code to ${normalizedPhone}.`}
              </Text>
            </View>

            {step === 'phone' ? (
              <View style={styles.form}>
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
                      accessibilityLabel="Select country code"
                    >
                      <Text style={styles.countryFlag}>{getEmojiFlag(countryCode)}</Text>
                      <Text style={styles.countryDial}>+{dialCode}</Text>
                      <Ionicons name="chevron-down" size={14} color={authPalette.icon} />
                    </TouchableOpacity>
                  }
                />

                {error && (
                  <View style={styles.errorBox}>
                    <Ionicons name="alert-circle-outline" size={16} color={authPalette.error} />
                    <Text style={styles.errorText}>{error}</Text>
                  </View>
                )}

                <TouchableOpacity
                  style={[styles.primaryButton, loading && styles.disabled]}
                  onPress={() => handleSendCode(false)}
                  disabled={loading}
                  activeOpacity={0.82}
                >
                  <Text style={styles.primaryButtonText}>
                    {loading ? 'Sending…' : 'Send Verification Code'}
                  </Text>
                  {!loading && (
                    <Ionicons name="arrow-forward" size={18} color={authPalette.white} />
                  )}
                </TouchableOpacity>
              </View>
            ) : (
              <View style={styles.form}>
                <Input
                  label="Verification Code"
                  value={otp}
                  onChangeText={(value) => setOtp(value.replace(/\D/g, '').slice(0, 6))}
                  placeholder="000000"
                  keyboardType="number-pad"
                  maxLength={6}
                  autoComplete="one-time-code"
                  style={styles.otpInput}
                />

                {error && (
                  <View style={styles.errorBox}>
                    <Ionicons name="alert-circle-outline" size={16} color={authPalette.error} />
                    <Text style={styles.errorText}>{error}</Text>
                  </View>
                )}

                <TouchableOpacity
                  style={[styles.primaryButton, loading && styles.disabled]}
                  onPress={handleVerify}
                  disabled={loading}
                  activeOpacity={0.82}
                >
                  <Text style={styles.primaryButtonText}>
                    {loading ? 'Verifying…' : 'Verify & Continue'}
                  </Text>
                  {!loading && (
                    <Ionicons name="checkmark" size={19} color={authPalette.white} />
                  )}
                </TouchableOpacity>

                <View style={styles.secondaryRow}>
                  <TouchableOpacity
                    onPress={() => handleSendCode(true)}
                    disabled={resendIn > 0 || loading}
                    hitSlop={8}
                    activeOpacity={0.6}
                  >
                    <Text style={[styles.linkText, (resendIn > 0 || loading) && styles.linkMuted]}>
                      {resendIn > 0 ? `Resend code in ${formatCountdown(resendIn)}` : 'Resend code'}
                    </Text>
                  </TouchableOpacity>
                  <TouchableOpacity onPress={handleChangeNumber} hitSlop={8} activeOpacity={0.6}>
                    <Text style={styles.linkText}>Change number</Text>
                  </TouchableOpacity>
                </View>
              </View>
            )}
          </ScrollView>

          <View style={styles.footer}>
            <Text style={styles.footerText}>Wrong account? </Text>
            <TouchableOpacity onPress={onLogout} activeOpacity={0.6}>
              <Text style={styles.footerLink}>Sign out</Text>
            </TouchableOpacity>
          </View>
        </View>
      </KeyboardAvoidingView>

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
    </SafeAreaView>
  );
};

const styles = StyleSheet.create({
  flex: { flex: 1 },
  safeArea: { flex: 1, backgroundColor: authPalette.pale },
  screen: { flex: 1, backgroundColor: authPalette.pale },
  content: {
    flexGrow: 1,
    justifyContent: 'center',
    paddingHorizontal: 24,
    paddingVertical: 28,
  },
  intro: { marginBottom: 28, gap: 8 },
  stepBadge: {
    flexDirection: 'row',
    alignItems: 'center',
    alignSelf: 'flex-start',
    gap: 6,
    backgroundColor: authPalette.badgeBg,
    borderRadius: 999,
    paddingHorizontal: 11,
    paddingVertical: 6,
    marginBottom: 4,
  },
  stepBadgeText: {
    fontFamily: fontFamily.label,
    color: authPalette.badgeText,
    fontSize: 12,
    fontWeight: '600',
  },
  title: {
    fontFamily: fontFamily.display,
    color: authPalette.ink,
    fontSize: 32,
    lineHeight: 40,
    fontWeight: '700',
    letterSpacing: -0.6,
  },
  subtitle: {
    fontFamily: fontFamily.body,
    color: authPalette.muted,
    fontSize: 16,
    lineHeight: 24,
  },
  form: { gap: 18 },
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
  otpInput: {
    fontSize: 24,
    letterSpacing: 10,
    textAlign: 'center',
    fontWeight: '700',
  },
  errorBox: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: 7,
    backgroundColor: '#FEE2E2',
    borderRadius: 10,
    paddingHorizontal: 12,
    paddingVertical: 10,
  },
  errorText: {
    flex: 1,
    fontFamily: fontFamily.body,
    color: authPalette.error,
    fontSize: 14,
    lineHeight: 20,
  },
  primaryButton: {
    minHeight: 56,
    borderRadius: 12,
    backgroundColor: authPalette.green,
    flexDirection: 'row',
    justifyContent: 'center',
    alignItems: 'center',
    gap: 9,
  },
  primaryButtonText: {
    fontFamily: fontFamily.headline,
    color: authPalette.white,
    fontSize: 18,
    fontWeight: '700',
  },
  disabled: { opacity: 0.65 },
  secondaryRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    gap: 12,
  },
  linkText: {
    fontFamily: fontFamily.label,
    color: authPalette.green,
    fontSize: 14,
    fontWeight: '600',
  },
  linkMuted: { color: authPalette.muted },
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
  footerLink: {
    fontFamily: fontFamily.label,
    color: authPalette.green,
    fontSize: 16,
    fontWeight: '700',
  },
});

/**
 * TradeFair Link Phone Screen
 *
 * Interstitial for accounts that signed in without a phone number
 * (legacy email-only and OAuth users). The session is restricted until the
 * number is verified with a one-time code.
 *
 * Now uses the same building blocks as the other auth screens
 * (AuthLayout, AnimatedInput, OtpInput) so it is pure white, has the same
 * error ring + shake, and shows each error exactly once.
 */

import React, { useEffect, useState } from 'react';
import { StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import CountryPicker, {
  getEmojiFlag,
  type Country,
  type CountryCode,
} from 'react-native-country-picker-modal';
import { AnimatedInput } from '@components/common';
import { useAuthTokens, type AuthTokens } from '@theme/auth-tokens';
import { useResponsive } from '@utils/scaling';
import { apiService } from '@services/api';
import { AuthLayout } from './AuthLayout';
import { OtpInput } from './OtpInput';

const OTP_LENGTH = 6;

interface LinkPhoneScreenProps {
  onLinked: () => void;
  onLogout: () => void;
}

type Step = 'phone' | 'otp';

export const LinkPhoneScreen: React.FC<LinkPhoneScreenProps> = ({ onLinked, onLogout }) => {
  const authTokens = useAuthTokens();
  const styles = makeStyles(authTokens);
  const { scaleFont } = useResponsive();
  const [step, setStep] = useState<Step>('phone');
  const [phone, setPhone] = useState('');
  const [normalizedPhone, setNormalizedPhone] = useState('');
  const [countryCode, setCountryCode] = useState<CountryCode>('NG');
  const [dialCode, setDialCode] = useState('234');
  const [countryPickerVisible, setCountryPickerVisible] = useState(false);
  const [otp, setOtp] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | undefined>(undefined);
  const [errorKey, setErrorKey] = useState(0);
  const [resendIn, setResendIn] = useState(0);

  useEffect(() => {
    if (step !== 'otp' || resendIn <= 0) {
      return;
    }
    const timer = setTimeout(() => setResendIn((seconds) => seconds - 1), 1000);
    return () => clearTimeout(timer);
  }, [step, resendIn]);

  const fail = (message: string) => {
    setError(message);
    setErrorKey((k) => k + 1);
  };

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
    if (loading) {
      return;
    }
    const normalized = isResend ? normalizedPhone : buildPhoneNumber(phone);
    if (!/^\+?\d{7,15}$/.test(normalized.replace('+', ''))) {
      setError('Enter a valid phone number.');
      return;
    }

    setLoading(true);
    setError(undefined);
    const response = await apiService.requestPhoneOtp(normalized, countryCode);
    setLoading(false);

    if (!response.success || !response.data) {
      const message = response.error || 'Could not send the code. Please try again.';
      if (step === 'otp') {
        fail(message);
      } else {
        setError(message);
      }
      return;
    }

    setNormalizedPhone(normalized);
    setStep('otp');
    setOtp('');
    setErrorKey(0);
    setResendIn(response.data.resend_after);
  };

  // Takes the code as an argument so auto-submit never uses stale state
  const handleVerify = async (value: string) => {
    if (loading || value.length !== OTP_LENGTH) {
      return;
    }

    setLoading(true);
    setError(undefined);
    const response = await apiService.verifyPhoneOtp(normalizedPhone, value, countryCode);
    setLoading(false);

    if (!response.success) {
      fail(response.error || 'That code is not right. Try again.');
      setOtp('');
      return;
    }

    onLinked();
  };

  const handleOtpChange = (digits: string) => {
    setOtp(digits);
    setError(undefined);
    if (digits.length === OTP_LENGTH) {
      handleVerify(digits);
    }
  };

  const handleChangeNumber = () => {
    setStep('phone');
    setOtp('');
    setError(undefined);
    setErrorKey(0);
    setResendIn(0);
  };

  const formatCountdown = (seconds: number): string => {
    const minutes = Math.floor(seconds / 60);
    const remainder = seconds % 60;
    return `${minutes}:${String(remainder).padStart(2, '0')}`;
  };

  const footer = (
    <>
      <Text style={styles.footerText}>Wrong account? </Text>
      <TouchableOpacity onPress={onLogout} activeOpacity={0.6} hitSlop={{ top: 10, bottom: 10, left: 8, right: 8 }}>
        <Text style={styles.footerLink}>Sign out</Text>
      </TouchableOpacity>
    </>
  );

  return (
    <>
      <AuthLayout
        // No back button on the phone step: this session is restricted until the
        // number is linked. On the code step, back returns to the phone step.
        showBack={step === 'otp'}
        onBack={handleChangeNumber}
        title={step === 'phone' ? 'Link your phone number' : 'Enter the code'}
        subtitle={
          step === 'phone'
            ? 'TradeFair needs a phone number to secure your account and unlock the full app.'
            : `We sent a 6-digit code to ${normalizedPhone}.`
        }
        footer={footer}
      >
        {step === 'phone' ? (
          <View style={styles.form}>
            {/* Error is shown by AnimatedInput, once, under the field */}
            <AnimatedInput
              label="Phone Number"
              value={phone}
              error={error}
              placeholder={countryCode === 'NG' ? '080 1234 5678' : 'Phone number'}
              onChangeText={(text: string) => {
                setPhone(text);
                setError(undefined);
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
                  accessibilityLabel="Select country code"
                >
                  <Text style={styles.countryFlag}>{getEmojiFlag(countryCode)}</Text>
                  <Text style={styles.countryDial}>+{dialCode}</Text>
                  <Ionicons name="chevron-down" size={scaleFont(14)} color={authTokens.colors.icon} />
                </TouchableOpacity>
              }
            />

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
                <Ionicons name="arrow-forward" size={scaleFont(16)} color={authTokens.colors.buttonPrimaryText} />
              )}
            </TouchableOpacity>
          </View>
        ) : (
          <View style={styles.form}>
            <OtpInput
              value={otp}
              onChangeText={handleOtpChange}
              error={error}
              errorKey={errorKey}
              editable={!loading}
            />

            <TouchableOpacity
              style={[styles.primaryButton, (otp.length !== OTP_LENGTH || loading) && styles.disabled]}
              onPress={() => handleVerify(otp)}
              disabled={otp.length !== OTP_LENGTH || loading}
              activeOpacity={0.82}
            >
              <Text style={styles.primaryButtonText}>
                {loading ? 'Verifying…' : 'Verify & Continue'}
              </Text>
              {!loading && (
                <Ionicons name="checkmark" size={scaleFont(18)} color={authTokens.colors.buttonPrimaryText} />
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
  form: { gap: 20 },
  countryAdornment: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 5,
    alignSelf: 'stretch',
    paddingHorizontal: 12,
    borderRightWidth: 1,
    borderRightColor: authTokens.colors.dividerLine,
  },
  countryFlag: { fontSize: 17, lineHeight: 21 },
  countryDial: {
    color: authTokens.colors.textPrimary,
    fontSize: 14,
    fontWeight: '600',
  },
  primaryButton: {
    minHeight: 56,
    borderRadius: 12,
    backgroundColor: authTokens.colors.buttonPrimary,
    flexDirection: 'row',
    justifyContent: 'center',
    alignItems: 'center',
    gap: 9,
  },
  primaryButtonText: { color: authTokens.colors.buttonPrimaryText, fontSize: 16, fontWeight: '700' },
  disabled: { opacity: 0.5 },
  secondaryRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    gap: 12,
  },
  linkText: { color: authTokens.colors.green, fontSize: 14, fontWeight: '600' },
  linkMuted: { color: authTokens.colors.textSecondary },
  footerText: { color: authTokens.colors.textSecondary, fontSize: 14 },
  footerLink: { color: authTokens.colors.textPrimary, fontSize: 15, fontWeight: '700' },
});
import React from 'react';
import { StyleSheet, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { useAuthTokens } from '@theme/auth-tokens';
import { useAppLocale } from '../../i18n';
import { formatIsoDateInput } from '@utils/input';

export type PolicyDocument = 'terms' | 'privacy';
export type AgePolicyFieldErrors = {
  dateOfBirth?: string;
  terms?: string;
  privacy?: string;
};

interface AgePolicyFieldsProps {
  dateOfBirth: string;
  onDateOfBirthChange: (value: string) => void;
  termsAccepted: boolean;
  onTermsAcceptedChange: (value: boolean) => void;
  privacyAccepted: boolean;
  onPrivacyAcceptedChange: (value: boolean) => void;
  errors: AgePolicyFieldErrors;
  onOpenPolicy: (document: PolicyDocument) => void;
}

/** Calendar validation is local UX only; the server remains the age authority. */
export function isValidDateOfBirth(value: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const [yearText, monthText, dayText] = value.split('-');
  const year = Number(yearText);
  const month = Number(monthText);
  const day = Number(dayText);
  const parsed = new Date(Date.UTC(year, month - 1, day));
  const today = new Date();
  const todayUtc = new Date(
    Date.UTC(today.getUTCFullYear(), today.getUTCMonth(), today.getUTCDate()),
  );
  return (
    parsed.getUTCFullYear() === year &&
    parsed.getUTCMonth() === month - 1 &&
    parsed.getUTCDate() === day &&
    parsed <= todayUtc
  );
}

export const AgePolicyFields: React.FC<AgePolicyFieldsProps> = ({
  dateOfBirth,
  onDateOfBirthChange,
  termsAccepted,
  onTermsAcceptedChange,
  privacyAccepted,
  onPrivacyAcceptedChange,
  errors,
  onOpenPolicy,
}) => {
  const tokens = useAuthTokens();
  const { t } = useAppLocale();
  const styles = makeStyles(tokens);

  const checkbox = (
    label: React.ReactNode,
    checked: boolean,
    onChange: (value: boolean) => void,
    error?: string,
    accessibilityLabel?: string,
  ) => (
    <View>
      <View style={styles.checkboxRow}>
        <TouchableOpacity
          style={styles.checkTarget}
          onPress={() => onChange(!checked)}
          activeOpacity={0.75}
          accessibilityRole="checkbox"
          accessibilityLabel={accessibilityLabel}
          accessibilityState={{ checked }}
        >
          <View style={[styles.checkbox, checked && styles.checkboxChecked, error ? styles.checkboxError : null]}>
            {checked ? <Ionicons name="checkmark" size={14} color={tokens.colors.buttonPrimaryText} /> : null}
          </View>
        </TouchableOpacity>
        <Text style={styles.checkboxText} maxFontSizeMultiplier={1.2}>{label}</Text>
      </View>
      {error ? <Text style={styles.errorText} maxFontSizeMultiplier={1.2}>{error}</Text> : null}
    </View>
  );

  return (
    <View style={styles.container}>
      <Text style={styles.sectionTitle} maxFontSizeMultiplier={1.15}>{t('ageDobTitle')}</Text>
      <Text style={styles.helpText} maxFontSizeMultiplier={1.2}>
        {t('ageDobHelp')}
      </Text>
      <TextInput
        value={dateOfBirth}
        onChangeText={(value) => onDateOfBirthChange(formatIsoDateInput(value))}
        placeholder="YYYY-MM-DD"
        placeholderTextColor={tokens.colors.textSecondary}
        keyboardType="numbers-and-punctuation"
        autoCapitalize="none"
        autoCorrect={false}
        maxLength={10}
        accessibilityLabel={t('ageDobA11y')}
        style={[styles.dateInput, errors.dateOfBirth ? styles.inputError : null]}
        maxFontSizeMultiplier={1.2}
      />
      {errors.dateOfBirth ? <Text style={styles.errorText} maxFontSizeMultiplier={1.2}>{errors.dateOfBirth}</Text> : null}

      <Text style={styles.helpText} maxFontSizeMultiplier={1.2}>
        {t('ageTeenProtectionNote')}
      </Text>

      {checkbox(
        <>
          {t('ageAcceptTermsPrefix')}
          <Text
            style={styles.policyLink}
            accessibilityRole="link"
            onPress={() => onOpenPolicy('terms')}
            maxFontSizeMultiplier={1.15}
          >
            {t('policyTermsTitle')}
          </Text>
          .
        </>,
        termsAccepted,
        onTermsAcceptedChange,
        errors.terms,
        t('ageAcceptTermsA11y'),
      )}
      {checkbox(
        <>
          {t('ageAckPrivacyPrefix')}
          <Text
            style={styles.policyLink}
            accessibilityRole="link"
            onPress={() => onOpenPolicy('privacy')}
            maxFontSizeMultiplier={1.15}
          >
            {t('policyPrivacyTitle')}
          </Text>
          .
        </>,
        privacyAccepted,
        onPrivacyAcceptedChange,
        errors.privacy,
        t('ageAcceptPrivacyA11y'),
      )}

    </View>
  );
};

const makeStyles = (tokens: ReturnType<typeof useAuthTokens>) =>
  StyleSheet.create({
    container: { gap: 12, minWidth: 0 },
    sectionTitle: {
      color: tokens.colors.textPrimary,
      fontSize: 15,
      fontWeight: '700',
    },
    helpText: {
      flexShrink: 1,
      minWidth: 0,
      color: tokens.colors.textSecondary,
      fontSize: 13,
      lineHeight: 19,
    },
    dateInput: {
      minHeight: 48,
      width: '100%',
      borderWidth: 1,
      borderColor: tokens.colors.dividerLine,
      borderRadius: 10,
      paddingHorizontal: 14,
      color: tokens.colors.textPrimary,
      backgroundColor: tokens.colors.surface,
      fontSize: 16,
    },
    inputError: { borderColor: tokens.colors.textError },
    checkboxRow: {
      minHeight: 44,
      flexDirection: 'row',
      alignItems: 'center',
      gap: 4,
    },
    checkTarget: {
      width: 44,
      minHeight: 44,
      alignItems: 'center',
      justifyContent: 'center',
    },
    checkbox: {
      width: 22,
      height: 22,
      marginTop: 1,
      borderRadius: 6,
      borderWidth: 1.5,
      borderColor: tokens.colors.textSecondary,
      backgroundColor: tokens.colors.buttonSecondaryBg,
      alignItems: 'center',
      justifyContent: 'center',
    },
    checkboxChecked: {
      backgroundColor: tokens.colors.buttonPrimary,
      borderColor: tokens.colors.buttonPrimary,
    },
    checkboxError: { borderColor: tokens.colors.textError },
    checkboxText: {
      flex: 1,
      flexShrink: 1,
      minWidth: 0,
      color: tokens.colors.textPrimary,
      fontSize: 14,
      lineHeight: 21,
    },
    policyLink: { color: tokens.colors.textLink, fontWeight: '700', textDecorationLine: 'underline' },
    errorText: {
      color: tokens.colors.textError,
      fontSize: 12,
      lineHeight: 17,
    },
  });

import React, { useEffect, useState } from 'react';
import { StyleSheet, Text, View } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { useAuthTokens } from '@theme/auth-tokens';
import { apiService, type AgeAssuranceStatus } from '@services/api';
import { useAppLocale } from '../../i18n';

interface AgeAssuranceNoticeProps {
  countryCode: string;
}

export const AgeAssuranceNotice: React.FC<AgeAssuranceNoticeProps> = ({ countryCode }) => {
  const tokens = useAuthTokens();
  const { t } = useAppLocale();
  const [status, setStatus] = useState<AgeAssuranceStatus | null>(null);

  useEffect(() => {
    let active = true;
    apiService.getAgeAssuranceStatus(countryCode).then((response) => {
      if (active) setStatus(response.success && response.data ? response.data : null);
    });
    return () => {
      active = false;
    };
  }, [countryCode]);

  if (!status) {
    return null;
  }
  if (!status.required) {
    return null;
  }

  return (
    <View style={[styles.notice, { borderColor: tokens.colors.dividerLine }]}>
      <Ionicons name="shield-checkmark-outline" size={18} color={tokens.colors.textLink} />
      <View style={styles.copy}>
        <Text style={[styles.title, { color: tokens.colors.textPrimary }]} maxFontSizeMultiplier={1.15}>
          {t('ageAssuranceTitle')}
        </Text>
        <Text style={[styles.body, { color: tokens.colors.textSecondary }]} maxFontSizeMultiplier={1.2}>
          {t('ageAssuranceBody')}
        </Text>
      </View>
    </View>
  );
};

const styles = StyleSheet.create({
  notice: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: 10,
    padding: 12,
    borderRadius: 12,
    borderWidth: 1,
  },
  copy: { flex: 1, gap: 4, minWidth: 0 },
  title: { fontSize: 14, fontWeight: '700' },
  body: { fontSize: 13, lineHeight: 19 },
});

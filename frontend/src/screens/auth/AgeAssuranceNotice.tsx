import React, { useEffect, useState } from 'react';
import { StyleSheet, Text, View } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { useAuthTokens } from '@theme/auth-tokens';
import { apiService, type AgeAssuranceStatus } from '@services/api';
import { useAppLocale } from '../../i18n';

interface AgeAssuranceNoticeProps {
  countryCode: string;
}

/**
 * Neutral age-assurance notice for strict-policy countries. It names the
 * verification routes the server offers (selfie age check with no ID
 * document, photo ID, or a parent verifying with their ID) without
 * singling anyone out, and it follows the server's honest mode: while no
 * provider keys are issued the copy says the check is not live yet instead
 * of implying protection that does not exist.
 */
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

  const body =
    status.mode === 'provider_ready' ? t('ageTeenProtectionNote') : t('ageAssuranceBody');
  const methods = status.methods ?? [];

  return (
    <View style={[styles.notice, { borderColor: tokens.colors.dividerLine }]}>
      <Ionicons name="shield-checkmark-outline" size={18} color={tokens.colors.textLink} />
      <View style={styles.copy}>
        <Text style={[styles.title, { color: tokens.colors.textPrimary }]} maxFontSizeMultiplier={1.15}>
          {t('ageAssuranceTitle')}
        </Text>
        <Text style={[styles.body, { color: tokens.colors.textSecondary }]} maxFontSizeMultiplier={1.2}>
          {body}
        </Text>
        {methods.length > 0 ? (
          <View style={styles.methods}>
            <Text
              style={[styles.methodsTitle, { color: tokens.colors.textPrimary }]}
              maxFontSizeMultiplier={1.15}
            >
              Ways to verify your age:
            </Text>
            {methods.map((method) => (
              <Text
                key={method.key}
                style={[styles.method, { color: tokens.colors.textSecondary }]}
                maxFontSizeMultiplier={1.2}
              >
                {'• '}
                {method.label}
                {method.key === 'photo_id' && method.documents && method.documents.length > 0
                  ? ` (${method.documents.join(', ')})`
                  : ''}
              </Text>
            ))}
          </View>
        ) : null}
        {status.mode === 'provider_not_configured' && status.description ? (
          <Text
            style={[styles.description, { color: tokens.colors.textSecondary }]}
            maxFontSizeMultiplier={1.2}
          >
            {status.description}
          </Text>
        ) : null}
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
  methods: { gap: 2, marginTop: 4 },
  methodsTitle: { fontSize: 13, fontWeight: '700' },
  method: { fontSize: 13, lineHeight: 19 },
  description: { fontSize: 12, lineHeight: 17, marginTop: 4 },
});

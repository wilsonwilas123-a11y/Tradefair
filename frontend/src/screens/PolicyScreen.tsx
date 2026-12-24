import React from 'react';
import { StyleSheet, Text, View } from 'react-native';
import type { NavigationProp, ParamListBase } from '@react-navigation/native';
import { useTradeFairColors } from '@theme';
import { AuthLayout } from './auth/AuthLayout';
import type { PolicyDocument } from './auth/AgePolicyFields';
import { useAppLocale } from '../i18n';

interface PolicyScreenProps {
  navigation: NavigationProp<ParamListBase>;
  route: { params?: { document?: PolicyDocument } };
}

export const PolicyScreen: React.FC<PolicyScreenProps> = ({ navigation, route }) => {
  const colors = useTradeFairColors();
  const { t } = useAppLocale();
  const document = route.params?.document ?? 'terms';
  const isTerms = document === 'terms';

  return (
    <AuthLayout
      showBack
      onBack={() => navigation.goBack()}
      title={isTerms ? t('policyTermsTitle') : t('policyPrivacyTitle')}
      subtitle={t('policySubtitle')}
    >
      <View style={styles.content}>
        <Text style={[styles.version, { color: colors.primary }]} maxFontSizeMultiplier={1.1}>
          {t('policyVersion')}
        </Text>
        {isTerms ? (
          <>
            <Text style={[styles.heading, { color: colors.onSurface }]} maxFontSizeMultiplier={1.15}>
              {t('policyTermsUseHeading')}
            </Text>
            <Text style={[styles.body, { color: colors.onSurfaceVariant }]} maxFontSizeMultiplier={1.2}>
              {t('policyTermsUseBody')}
            </Text>
            <Text style={[styles.heading, { color: colors.onSurface }]} maxFontSizeMultiplier={1.15}>
              {t('policyTermsTeenHeading')}
            </Text>
            <Text style={[styles.body, { color: colors.onSurfaceVariant }]} maxFontSizeMultiplier={1.2}>
              {t('policyTermsTeenBody')}
            </Text>
            <Text style={[styles.body, { color: colors.onSurfaceVariant }]} maxFontSizeMultiplier={1.2}>
              {t('policyTermsConductBody')}
            </Text>
          </>
        ) : (
          <>
            <Text style={[styles.heading, { color: colors.onSurface }]} maxFontSizeMultiplier={1.15}>
              {t('policyPrivacyInfoHeading')}
            </Text>
            <Text style={[styles.body, { color: colors.onSurfaceVariant }]} maxFontSizeMultiplier={1.2}>
              {t('policyPrivacyInfoBody')}
            </Text>
            <Text style={[styles.heading, { color: colors.onSurface }]} maxFontSizeMultiplier={1.15}>
              {t('policyPrivacyChoicesHeading')}
            </Text>
            <Text style={[styles.body, { color: colors.onSurfaceVariant }]} maxFontSizeMultiplier={1.2}>
              {t('policyPrivacyChoicesBody')}
            </Text>
            <Text style={[styles.body, { color: colors.onSurfaceVariant }]} maxFontSizeMultiplier={1.2}>
              {t('policyPrivacyContactBody')}
            </Text>
          </>
        )}
      </View>
    </AuthLayout>
  );
};

const styles = StyleSheet.create({
  content: { gap: 14, minWidth: 0 },
  version: { fontSize: 12, fontWeight: '700' },
  heading: { fontSize: 16, fontWeight: '700' },
  body: { flexShrink: 1, minWidth: 0, fontSize: 14, lineHeight: 21 },
});

export default PolicyScreen;

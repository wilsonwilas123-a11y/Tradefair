/**
 * TradeFair Business Setup Screen
 *
 * Onboarding screen for business profile setup (Step 2 of 4)
 * Platform-aware UI for Android and iOS
 */

import React, { useState } from 'react';
import {
  View,
  Text,
  StyleSheet,
  TouchableOpacity,
  SafeAreaView,
  StatusBar,
  Platform,
} from 'react-native';
import { KeyboardAwareScrollView } from 'react-native-keyboard-aware-scroll-view';
import {
  Button,
  Input,
  Chip,
  ProgressBar,
  SelectField,
  BusinessTypeSelector,
} from '@components/common';
import { colors, typography, spacing, borderRadius } from '@theme';
import { isIOS } from '@utils/platform';
import {
  businessCategories,
  businessTypes,
  countries,
  getStatesByCountry,
} from '@constants/business-data';
import type { BusinessSetupFormData } from '../types/design-system.types';

interface BusinessSetupScreenProps {
  onContinue: (data: BusinessSetupFormData) => void | Promise<void>;
  onSkip: () => void;
}

const PAGE_PADDING = 24;

export const BusinessSetupScreen: React.FC<BusinessSetupScreenProps> = ({
  onContinue,
  onSkip,
}) => {
  const [formData, setFormData] = useState<BusinessSetupFormData>({
    businessName: '',
    category: '',
    businessType: '',
    country: 'NG',
    state: 'Lagos',
  });

  const [loading, setLoading] = useState(false);
  const isIOSPlatform = isIOS();

  const availableStates = getStatesByCountry(formData.country);
  const countryOptions = countries.map((country) => ({
    label: country.name,
    value: country.code,
  }));
  const stateOptions = availableStates.map((state) => ({
    label: state.name,
    value: state.code,
  }));

  const isFormValid =
    formData.businessName.trim().length > 0 &&
    formData.category.length > 0 &&
    formData.businessType.length > 0;

  const handleContinue = async () => {
    if (!isFormValid || loading) {
      return;
    }
    setLoading(true);
    try {
      await onContinue({
        ...formData,
        businessName: formData.businessName.trim(),
        businessType: formData.businessType as 'retailer' | 'wholesaler' | 'both',
      });
    } finally {
      setLoading(false);
    }
  };

  const handleCountryChange = (value: string) => {
    const nextStates = getStatesByCountry(value);
    setFormData((current) => ({
      ...current,
      country: value,
      state: nextStates[0]?.code ?? '',
    }));
  };

  return (
    <SafeAreaView style={styles.safeArea}>
      <StatusBar barStyle="dark-content" />

      {/* Header */}
      <View style={[styles.header, isIOSPlatform && styles.headerIOS]}>
        <View style={styles.headerTop}>
          <Text style={styles.stepText}>Step 2 of 4</Text>
          <TouchableOpacity
            onPress={onSkip}
            hitSlop={{ top: 10, bottom: 10, left: 10, right: 10 }}
            activeOpacity={0.6}
          >
            <Text style={styles.skipText}>Skip for now</Text>
          </TouchableOpacity>
        </View>

        <ProgressBar currentStep={2} totalSteps={4} style={styles.progress} />
      </View>

      {/* Main Form */}
      <KeyboardAwareScrollView
        style={styles.scrollView}
        contentContainerStyle={styles.scrollContent}
        keyboardShouldPersistTaps="handled"
        showsVerticalScrollIndicator={false}
      >
        {/* Title */}
        <View style={styles.titleSection}>
          <Text style={styles.title}>
            {isIOSPlatform ? 'Tell us about your business' : 'Set up your business'}
          </Text>
          <Text style={styles.subtitle}>
            {isIOSPlatform
              ? "We'll set up your iPhone workspace, digital receipts, and TradeFair shop."
              : "We'll configure your Android workspace, receipts, and TradeFair storefront."}
          </Text>
        </View>

        {/* Business Name */}
        <View style={styles.fieldGroup}>
          <Input
            label="Business Name"
            value={formData.businessName}
            onChangeText={(text) =>
              setFormData((current) => ({ ...current, businessName: text }))
            }
            placeholder="e.g. Adaeze Cold Room"
            containerStyle={styles.inputContainer}
          />
          <Text style={styles.fieldHelper}>
            This is the name customers will see on receipts and your shop.
          </Text>
        </View>

        {/* Business Category */}
        <View style={styles.section}>
          <Text style={styles.sectionLabel}>Business Category</Text>
          <View style={styles.chipsContainer}>
            {businessCategories.map((category) => (
              <Chip
                key={category.id}
                label={category.label}
                selected={formData.category === category.id}
                onPress={() =>
                  setFormData((current) => ({ ...current, category: category.id }))
                }
                style={styles.chip}
              />
            ))}
          </View>
          {!formData.category && (
            <Text style={styles.fieldHelper}>
              Pick a category so we can set up the right tools for you.
            </Text>
          )}
        </View>

        {/* Business Type */}
        <View style={styles.section}>
          <Text style={styles.sectionLabel}>Business Type</Text>
          <BusinessTypeSelector
            options={businessTypes}
            value={formData.businessType}
            onValueChange={(value) =>
              setFormData((current) => ({
                ...current,
                businessType: value as 'retailer' | 'wholesaler' | 'both',
              }))
            }
          />
        </View>

        {/* Country & State */}
        <View style={styles.section}>
          <Text style={styles.sectionLabel}>Location</Text>
          {isIOSPlatform ? (
            <View style={styles.pickerGroupIOS}>
              <SelectField
                label="Country"
                value={formData.country}
                options={countryOptions}
                onValueChange={handleCountryChange}
                sheetTitle="Select Country"
                variant="row"
              />
              <View style={styles.pickerRowBorder} />
              <SelectField
                label="State"
                value={formData.state}
                options={stateOptions}
                onValueChange={(value) =>
                  setFormData((current) => ({ ...current, state: value }))
                }
                sheetTitle="Select State"
                variant="row"
              />
            </View>
          ) : (
            <View style={styles.pickerRowAndroid}>
              <SelectField
                label="Country"
                value={formData.country}
                options={countryOptions}
                onValueChange={handleCountryChange}
                sheetTitle="Select Country"
                style={styles.pickerAndroid}
              />
              <SelectField
                label="State"
                value={formData.state}
                options={stateOptions}
                onValueChange={(value) =>
                  setFormData((current) => ({ ...current, state: value }))
                }
                sheetTitle="Select State"
                style={styles.pickerAndroid}
              />
            </View>
          )}
        </View>

        {/* Bottom spacing for the sticky footer */}
        <View style={styles.bottomSpacer} />
      </KeyboardAwareScrollView>

      {/* Footer CTA */}
      <View style={[styles.footer, isIOSPlatform && styles.footerIOS]}>
        <Button
          title="Continue"
          onPress={handleContinue}
          loading={loading}
          disabled={!isFormValid}
          fullWidth
        />
        {isIOSPlatform && <View style={styles.homeIndicator} />}
      </View>
    </SafeAreaView>
  );
};

const styles = StyleSheet.create({
  safeArea: {
    flex: 1,
    backgroundColor: Platform.select({
      ios: colors.surfaceContainerLow,
      android: colors.surface,
    }),
  },
  header: {
    backgroundColor: colors.surface,
    paddingHorizontal: PAGE_PADDING,
    paddingTop: spacing.gutterLg,
    paddingBottom: spacing.gutterMd,
    gap: spacing.gutterMd,
  },
  headerIOS: {
    backgroundColor: colors.surface,
    borderBottomWidth: 1,
    borderBottomColor: colors.outlineVariant,
  },
  headerTop: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
  },
  stepText: {
    ...typography.labelMd,
    color: colors.onSurfaceVariant,
  },
  skipText: {
    ...typography.labelLg,
    color: colors.primary,
    fontSize: 15,
  },
  progress: {
    width: '100%',
  },
  scrollView: {
    flex: 1,
  },
  scrollContent: {
    paddingHorizontal: PAGE_PADDING,
    paddingVertical: Platform.select({
      ios: spacing.gutterLg,
      android: spacing.gutterSm,
    }),
    gap: 22,
  },
  titleSection: {
    gap: spacing.gutterXs,
  },
  title: {
    ...typography.displayLgMobile,
    color: colors.onSurface,
  },
  subtitle: {
    ...typography.bodyMd,
    color: colors.onSurfaceVariant,
  },
  fieldGroup: {
    gap: spacing.gutterXs,
  },
  inputContainer: {
    width: '100%',
  },
  fieldHelper: {
    ...typography.labelSm,
    fontWeight: '400',
    color: colors.onSurfaceVariant,
    lineHeight: 19,
  },
  section: {
    gap: spacing.gutterSm,
  },
  sectionLabel: {
    ...typography.labelLg,
    color: colors.onSurface,
  },
  chipsContainer: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: 10,
  },
  chip: {
    // Individual chip styling if needed
  },
  pickerRowAndroid: {
    flexDirection: 'row',
    gap: spacing.gutterMd,
  },
  pickerAndroid: {
    flex: 1,
  },
  pickerGroupIOS: {
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: colors.outlineVariant,
    borderRadius: borderRadius.lg,
    overflow: 'hidden',
  },
  pickerRowBorder: {
    height: 1,
    backgroundColor: colors.outlineVariant,
  },
  bottomSpacer: {
    height: 120,
  },
  footer: {
    position: 'absolute',
    bottom: 0,
    left: 0,
    right: 0,
    backgroundColor: colors.surface,
    borderTopWidth: 1,
    borderTopColor: colors.outlineVariant,
    paddingHorizontal: PAGE_PADDING,
    paddingVertical: spacing.gutterLg,
  },
  footerIOS: {
    paddingBottom: spacing.gutterSm,
    gap: spacing.gutterSm,
  },
  homeIndicator: {
    width: 128,
    height: 4,
    borderRadius: 9999,
    backgroundColor: colors.surfaceContainerHigh,
    alignSelf: 'center',
  },
});

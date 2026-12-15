/**
 * TradeFair Business Setup Screen
 *
 * Onboarding screen for business profile setup (Step 2 of 4)
 * Responsive UI for all phone sizes
 */

import React, { useState } from 'react';
import {
  View,
  Text,
  StyleSheet,
  TouchableOpacity,
  SafeAreaView,
  StatusBar,
  ScrollView,
  KeyboardAvoidingView,
  Platform,
} from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import {
  Button,
  Input,
  Chip,
  ProgressBar,
  SelectField,
  BusinessTypeSelector,
} from '@components/common';
import { fontFamily, maxFontSizeMultipliers } from '@theme';
import { useResponsive } from '@utils/scaling';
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

export const BusinessSetupScreen: React.FC<BusinessSetupScreenProps> = ({
  onContinue,
  onSkip,
}) => {
  const { scale, verticalScale, scaleFont } = useResponsive();
  const insets = useSafeAreaInsets();
  const styles = makeStyles();
  const [formData, setFormData] = useState<BusinessSetupFormData>({
    businessName: '',
    category: '',
    businessType: '',
    country: 'NG',
    state: 'Lagos',
  });

  const [loading, setLoading] = useState(false);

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
      <View style={[styles.header, { paddingTop: Math.max(insets.top, verticalScale(24)) }]}>
        <View style={styles.headerTop}>
          <Text style={styles.stepText} maxFontSizeMultiplier={maxFontSizeMultipliers.labelMd}>Step 2 of 4</Text>
          <TouchableOpacity
            onPress={onSkip}
            hitSlop={{ top: 10, bottom: 10, left: 10, right: 10 }}
            activeOpacity={0.6}
          >
            <Text style={styles.skipText} maxFontSizeMultiplier={maxFontSizeMultipliers.labelLg}>Skip for now</Text>
          </TouchableOpacity>
        </View>

        <ProgressBar currentStep={2} totalSteps={4} style={styles.progress} />
      </View>

      {/* Main Form */}
      <KeyboardAvoidingView
        style={styles.flex}
        behavior={Platform.OS === 'ios' ? 'padding' : undefined}
      >
        <ScrollView
          contentContainerStyle={styles.scrollContent}
          keyboardShouldPersistTaps="handled"
          showsVerticalScrollIndicator={false}
        >
          {/* Title */}
          <View style={styles.titleSection}>
            <Text style={styles.title} maxFontSizeMultiplier={maxFontSizeMultipliers.displayLgMobile}>
              Tell us about your business
            </Text>
            <Text style={styles.subtitle} maxFontSizeMultiplier={maxFontSizeMultipliers.bodyMd}>
              We'll set up your workspace, digital receipts, and TradeFair shop.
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
            <Text style={styles.fieldHelper} maxFontSizeMultiplier={maxFontSizeMultipliers.labelSm}>
              This is the name customers will see on receipts and your shop.
            </Text>
          </View>

          {/* Business Category */}
          <View style={styles.section}>
            <Text style={styles.sectionLabel} maxFontSizeMultiplier={maxFontSizeMultipliers.labelLg}>Business Category</Text>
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
              <Text style={styles.fieldHelper} maxFontSizeMultiplier={maxFontSizeMultipliers.labelSm}>
                Pick a category so we can set up the right tools for you.
              </Text>
            )}
          </View>

          {/* Business Type */}
          <View style={styles.section}>
            <Text style={styles.sectionLabel} maxFontSizeMultiplier={maxFontSizeMultipliers.labelLg}>Business Type</Text>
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
            <Text style={styles.sectionLabel} maxFontSizeMultiplier={maxFontSizeMultipliers.labelLg}>Location</Text>
            <View style={styles.pickerGroup}>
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
          </View>

          {/* Bottom spacing for the sticky footer */}
          <View style={styles.bottomSpacer} />
        </ScrollView>
      </KeyboardAvoidingView>

      {/* Footer CTA */}
      <View style={styles.footer}>
        <Button
          title="Continue"
          onPress={handleContinue}
          loading={loading}
          disabled={!isFormValid}
          fullWidth
        />
      </View>
    </SafeAreaView>
  );
};

function makeStyles() {
  const { scale, verticalScale, scaleFont } = useResponsive();
  return StyleSheet.create({
    safeArea: {
      flex: 1,
      backgroundColor: '#F6F8F4',
    },
    flex: { flex: 1 },
    header: {
      backgroundColor: '#FFFFFF',
      paddingHorizontal: scale(24),
      paddingTop: verticalScale(24),
      paddingBottom: verticalScale(16),
      gap: verticalScale(16),
    },
    headerTop: {
      flexDirection: 'row',
      justifyContent: 'space-between',
      alignItems: 'center',
    },
    stepText: {
      fontFamily: fontFamily.label,
      color: '#5D6E68',
      fontSize: scaleFont(14),
      lineHeight: scaleFont(18),
      fontWeight: '600',
    },
    skipText: {
      fontFamily: fontFamily.label,
      color: '#005641',
      fontSize: scaleFont(15),
      fontWeight: '600',
    },
    progress: {
      width: '100%',
    },
    scrollContent: {
      paddingHorizontal: scale(24),
      paddingVertical: verticalScale(24),
      gap: verticalScale(22),
    },
    titleSection: {
      gap: verticalScale(6),
    },
    title: {
      fontFamily: fontFamily.display,
      color: '#10221F',
      fontSize: scaleFont(34),
      lineHeight: scaleFont(42),
      fontWeight: '700',
      letterSpacing: -0.5,
    },
    subtitle: {
      fontFamily: fontFamily.body,
      color: '#5D6E68',
      fontSize: scaleFont(16),
      lineHeight: scaleFont(24),
    },
    fieldGroup: {
      gap: verticalScale(6),
    },
    inputContainer: {
      width: '100%',
    },
    fieldHelper: {
      fontFamily: fontFamily.label,
      fontWeight: '400',
      color: '#5D6E68',
      fontSize: scaleFont(13),
      lineHeight: scaleFont(19),
    },
    section: {
      gap: verticalScale(10),
    },
    sectionLabel: {
      fontFamily: fontFamily.label,
      color: '#10221F',
      fontSize: scaleFont(16),
      lineHeight: scaleFont(22),
      fontWeight: '600',
    },
    chipsContainer: {
      flexDirection: 'row',
      flexWrap: 'wrap',
      gap: scale(10),
    },
    chip: {
      // Individual chip styling if needed
    },
    pickerGroup: {
      backgroundColor: '#FFFFFF',
      borderWidth: scale(1),
      borderColor: '#E0E7DF',
      borderRadius: scale(12),
      overflow: 'hidden',
    },
    pickerRowBorder: {
      height: scale(1),
      backgroundColor: '#E0E7DF',
    },
    bottomSpacer: {
      height: verticalScale(120),
    },
    footer: {
      position: 'absolute',
      bottom: 0,
      left: 0,
      right: 0,
      backgroundColor: '#FFFFFF',
      borderTopWidth: scale(1),
      borderTopColor: '#E0E7DF',
      paddingHorizontal: scale(24),
      paddingVertical: verticalScale(24),
      paddingBottom: verticalScale(24) + (Platform.OS === 'ios' ? 20 : 0),
    },
  });
}
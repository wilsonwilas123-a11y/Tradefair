/**
 * TradeFair ProgressBar Component
 *
 * Platform-aware progress indicator
 * Android: Linear progress bar
 * iOS: Segmented dots
 */

import React from 'react';
import { View, Text, StyleSheet, ViewStyle } from 'react-native';
import { colors, typography, spacing } from '@theme';
import { isIOS } from '@utils/platform';

export interface ProgressBarProps {
  currentStep: number;
  totalSteps: number;
  style?: ViewStyle;
}

export const ProgressBar: React.FC<ProgressBarProps> = ({
  currentStep,
  totalSteps,
  style,
}) => {
  const isIOSPlatform = isIOS();

  if (isIOSPlatform) {
    // iOS: Segmented dots
    return (
      <View style={[styles.containerIOS, style]}>
        {Array.from({ length: totalSteps }).map((_, index) => (
          <View
            key={index}
            style={[
              styles.dotIOS,
              index < currentStep ? styles.dotActiveIOS : styles.dotInactiveIOS,
            ]}
          />
        ))}
      </View>
    );
  }

  // Android: Linear progress bar
  const progress = (currentStep / totalSteps) * 100;

  return (
    <View style={[styles.containerAndroid, style]}>
      <View style={styles.track}>
        <View style={[styles.fill, { width: `${progress}%` }]} />
      </View>
    </View>
  );
};

const styles = StyleSheet.create({
  // Android styles
  containerAndroid: {
    width: '100%',
  },
  track: {
    width: '100%',
    height: 6,
    borderRadius: 9999,
    backgroundColor: '#E0E7DF',
    overflow: 'hidden',
  },
  fill: {
    height: '100%',
    backgroundColor: colors.primary,
    borderRadius: 9999,
  },

  // iOS styles
  containerIOS: {
    flexDirection: 'row',
    gap: spacing.gutterXs,
  },
  dotIOS: {
    flex: 1,
    height: 4,
    borderRadius: 9999,
  },
  dotActiveIOS: {
    backgroundColor: colors.primary,
  },
  dotInactiveIOS: {
    backgroundColor: colors.surfaceContainerHigh,
  },
});

/**
 * TradeFair ProgressBar Component
 *
 * Platform-aware progress indicator
 * Android: Linear progress bar
 * iOS: Segmented dots
 *
 * Themed through `useTradeFairColors()` rather than the static `colors` export, for the reason recorded
 * in `SelectField.tsx`: `theme/colors.ts:53` is `colors = lightColors`, so a component that imports it
 * renders light-only chrome on the dark background. The track colour was also hardcoded (`#E0E7DF`),
 * which is a second way the same bug showed up — a pale stripe on a dark screen.
 */

import React, { useMemo } from 'react';
import { View, StyleSheet, ViewStyle } from 'react-native';
import { spacing, useTradeFairColors } from '@theme';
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
  const colors = useTradeFairColors();
  const styles = useMemo(() => makeStyles(colors), [colors]);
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

type Colors = ReturnType<typeof useTradeFairColors>;

function makeStyles(c: Colors) {
  return StyleSheet.create({
    // Android styles
    containerAndroid: {
      width: '100%',
    },
    track: {
      width: '100%',
      height: 6,
      borderRadius: 9999,
      backgroundColor: c.divider,
      overflow: 'hidden',
    },
    fill: {
      height: '100%',
      backgroundColor: c.primary,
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
      backgroundColor: c.primary,
    },
    dotInactiveIOS: {
      backgroundColor: c.surfaceContainerHigh,
    },
  });
}

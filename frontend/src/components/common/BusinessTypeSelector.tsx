/**
 * TradeFair Business Type Selector Component
 *
 * Platform-aware business type selector
 * Android: 3 card buttons with icons
 * iOS: Segmented control
 */

import React, { useMemo } from 'react';
import {
  View,
  Text,
  TouchableOpacity,
  StyleSheet,
  ViewStyle,
} from 'react-native';
import { typography, spacing, borderRadius, useTradeFairColors } from '@theme';
import { isIOS } from '@utils/platform';
import { MaterialIcons as Icon } from '@expo/vector-icons';

export interface BusinessTypeOption {
  id: 'retailer' | 'wholesaler' | 'both';
  label: string;
  /** Shorter label used where space is tight (iOS segmented control). */
  shortLabel?: string;
  icon: string;
}

export interface BusinessTypeSelectorProps {
  options: BusinessTypeOption[];
  value: string;
  onValueChange: (value: string) => void;
  style?: ViewStyle;
}

export const BusinessTypeSelector: React.FC<BusinessTypeSelectorProps> = ({
  options,
  value,
  onValueChange,
  style,
}) => {
  // `useTradeFairColors`, not the static `colors` export: see the note in `SelectField.tsx` — the
  // static alias is light-only, so this selector rendered white cards on the dark background.
  const colors = useTradeFairColors();
  const styles = useMemo(() => makeStyles(colors), [colors]);
  const isIOSPlatform = isIOS();

  if (isIOSPlatform) {
    // iOS: Segmented control
    return (
      <View style={[styles.containerIOS, style]}>
        {options.map((option, index) => {
          const isSelected = value === option.id;
          return (
            <TouchableOpacity
              key={option.id}
              style={[
                styles.segmentIOS,
                isSelected && styles.segmentSelectedIOS,
                index === 0 && styles.segmentFirstIOS,
                index === options.length - 1 && styles.segmentLastIOS,
              ]}
              onPress={() => onValueChange(option.id)}
              activeOpacity={0.7}
            >
              <Text
                style={[
                  styles.segmentTextIOS,
                  isSelected && styles.segmentTextSelectedIOS,
                ]}
              >
                {option.shortLabel ?? option.label}
              </Text>
            </TouchableOpacity>
          );
        })}
      </View>
    );
  }

  // Android: Card buttons with icons
  return (
    <View style={[styles.containerAndroid, style]}>
      {options.map((option) => {
        const isSelected = value === option.id;
        return (
          <TouchableOpacity
            key={option.id}
            style={[
              styles.cardAndroid,
              isSelected && styles.cardSelectedAndroid,
            ]}
            onPress={() => onValueChange(option.id)}
            activeOpacity={0.7}
          >
            <Icon
              name={option.icon as React.ComponentProps<typeof Icon>['name']}
              size={22}
              color={
                isSelected ? colors.onPrimaryContainer : colors.onSurfaceVariant
              }
            />
            <Text
              style={[
                styles.cardTextAndroid,
                isSelected && styles.cardTextSelectedAndroid,
              ]}
            >
              {option.label}
            </Text>
          </TouchableOpacity>
        );
      })}
    </View>
  );
};

type Colors = ReturnType<typeof useTradeFairColors>;

function makeStyles(c: Colors) {
  return StyleSheet.create({
    // Android styles
    containerAndroid: {
      flexDirection: 'row',
      gap: spacing.gutterSm,
    },
    cardAndroid: {
      flex: 1,
      minHeight: 80,
      backgroundColor: c.surface,
      borderWidth: 1,
      borderColor: c.outlineVariant,
      borderRadius: borderRadius.lg,
      padding: spacing.gutterMd,
      alignItems: 'center',
      justifyContent: 'center',
      gap: spacing.gutterXs,
    },
    cardSelectedAndroid: {
      backgroundColor: c.primaryContainer,
      borderWidth: 2,
      borderColor: c.primary,
    },
    cardTextAndroid: {
      ...typography.labelMd,
      color: c.onSurface,
      textAlign: 'center',
    },
    cardTextSelectedAndroid: {
      color: c.onPrimaryContainer,
    },

    // iOS styles
    containerIOS: {
      flexDirection: 'row',
      backgroundColor: c.surfaceContainer,
      borderRadius: borderRadius.md,
      padding: 1,
      gap: 1,
    },
    segmentIOS: {
      flex: 1,
      minHeight: 40,
      borderRadius: borderRadius.sm,
      paddingHorizontal: 8,
      paddingVertical: 6,
      alignItems: 'center',
      justifyContent: 'center',
    },
    segmentSelectedIOS: {
      backgroundColor: c.surface,
      shadowColor: '#000',
      shadowOffset: { width: 0, height: 1 },
      shadowOpacity: 0.1,
      shadowRadius: 2,
      elevation: 2,
    },
    segmentFirstIOS: {
      // Could add specific styling for first segment if needed
    },
    segmentLastIOS: {
      // Could add specific styling for last segment if needed
    },
    segmentTextIOS: {
      ...typography.labelMd,
      color: c.onSurface,
      textAlign: 'center',
    },
    segmentTextSelectedIOS: {
      color: c.onSurface,
      fontWeight: '600',
    },
  });
}


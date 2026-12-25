/**
 * TradeFair Chip Component
 *
 * Platform-aware chip with Material 3 (Android) and iOS styling
 */

import React, { useMemo } from 'react';
import {
  TouchableOpacity,
  Text,
  StyleSheet,
  ViewStyle,
} from 'react-native';
import { typography, spacing, borderRadius, useTradeFairColors, type TradeFairColors } from '@theme';
import { platformSelect } from '@utils/platform';

export interface ChipProps {
  label: string;
  selected?: boolean;
  onPress: () => void;
  style?: ViewStyle;
}

export const Chip: React.FC<ChipProps> = ({
  label,
  selected = false,
  onPress,
  style,
}) => {
  const colors = useTradeFairColors();
  const styles = useMemo(() => makeStyles(colors), [colors]);
  return (
    <TouchableOpacity
      style={[
        styles.base,
        selected ? styles.selected : styles.unselected,
        style,
      ]}
      onPress={onPress}
      activeOpacity={0.7}
      accessibilityRole="button"
      accessibilityState={{ selected }}
    >
      <Text style={selected ? styles.textSelected : styles.textUnselected}>
        {label}
      </Text>
    </TouchableOpacity>
  );
};

function makeStyles(colors: TradeFairColors) {
  return StyleSheet.create({
  base: {
    minHeight: 40,
    paddingHorizontal: platformSelect({
      android: spacing.gutterMd,
      ios: spacing.gutterLg,
    }),
    paddingVertical: spacing.gutterXs,
    borderRadius: borderRadius.full,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
  },
  selected: {
    backgroundColor: colors.primary,
    borderWidth: 1,
    borderColor: colors.primary,
  },
  unselected: {
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: '#D3DDD6',
  },
  textSelected: {
    ...typography.labelMd,
    color: colors.onPrimary,
  },
  textUnselected: {
    ...typography.labelMd,
    color: colors.onSurface,
  },
  });
}

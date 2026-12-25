/**
 * TradeFair Button Component
 *
 * Platform-aware button with Material 3 (Android) and iOS styling
 */

import React, { useMemo } from 'react';
import {
  TouchableOpacity,
  Text,
  StyleSheet,
  ViewStyle,
  TextStyle,
  ActivityIndicator,
} from 'react-native';
import { typography, spacing, borderRadius, useTradeFairColors, type TradeFairColors } from '@theme';
import { getMaxFontSizeMultiplier } from '@utils/scaling';

export interface ButtonProps {
  title: string;
  onPress: () => void;
  variant?: 'primary' | 'secondary' | 'outline';
  disabled?: boolean;
  loading?: boolean;
  style?: ViewStyle;
  textStyle?: TextStyle;
  fullWidth?: boolean;
}

export const Button: React.FC<ButtonProps> = ({
  title,
  onPress,
  variant = 'primary',
  disabled = false,
  loading = false,
  style,
  textStyle,
  fullWidth = false,
}) => {
  const colors = useTradeFairColors();
  const styles = useMemo(() => makeStyles(colors), [colors]);
  const buttonStyles = [
    styles.base,
    fullWidth && styles.fullWidth,
    variant === 'primary' && styles.primary,
    variant === 'secondary' && styles.secondary,
    variant === 'outline' && styles.outline,
    (disabled || loading) && styles.disabled,
    style,
  ];

  const textStyles = [
    styles.text,
    variant === 'primary' && styles.textPrimary,
    variant === 'secondary' && styles.textSecondary,
    variant === 'outline' && styles.textOutline,
    (disabled || loading) && styles.textDisabled,
    textStyle,
  ];

  return (
    <TouchableOpacity
      style={buttonStyles}
      onPress={onPress}
      disabled={disabled || loading}
      activeOpacity={0.7}
      accessibilityRole="button"
    >
      {loading ? (
        <ActivityIndicator
          color={variant === 'primary' ? colors.onPrimary : colors.primary}
        />
      ) : (
        <Text style={textStyles} maxFontSizeMultiplier={getMaxFontSizeMultiplier('button')}>
          {title}
        </Text>
      )}
    </TouchableOpacity>
  );
};

function makeStyles(colors: TradeFairColors) {
  return StyleSheet.create({
  base: {
    minHeight: 54,
    paddingHorizontal: spacing.gutterXl,
    paddingVertical: spacing.gutterMd,
    borderRadius: borderRadius.md,
    alignItems: 'center',
    justifyContent: 'center',
  },
  fullWidth: {
    width: '100%',
  },
  primary: {
    backgroundColor: colors.primary,
  },
  secondary: {
    backgroundColor: colors.primaryContainer,
  },
  outline: {
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: colors.outline,
  },
  disabled: {
    opacity: 0.4,
  },
  text: {
    ...typography.titleMd,
    fontWeight: '700',
  },
  textPrimary: {
    color: colors.onPrimary,
  },
  textSecondary: {
    color: colors.onPrimaryContainer,
  },
  textOutline: {
    color: colors.onSurface,
  },
  textDisabled: {
    opacity: 0.6,
  },
  });
}

/**
 * TradeFair TextInput Component
 *
 * Platform-aware input with Material 3 (Android) and iOS styling
 */

import React, { ReactNode, useMemo, useState } from 'react';
import {
  View,
  TextInput as RNTextInput,
  Text,
  StyleSheet,
  TextInputProps,
  ViewStyle,
} from 'react-native';
import { typography, spacing, useTradeFairColors, type TradeFairColors } from '@theme';
import { platformSelect, isIOS, isAndroid } from '@utils/platform';
import { getMaxFontSizeMultiplier } from '@utils/scaling';

export interface InputProps extends TextInputProps {
  label: string;
  error?: string;
  containerStyle?: ViewStyle;
  rightAdornment?: ReactNode;
  leftAdornment?: ReactNode;
}

export const Input: React.FC<InputProps> = ({
  label,
  error,
  containerStyle,
  rightAdornment,
  leftAdornment,
  style,
  onFocus,
  onBlur,
  ...props
}) => {
  const colors = useTradeFairColors();
  const styles = useMemo(() => makeStyles(colors), [colors]);
  const [isFocused, setIsFocused] = useState(false);
  const isIOSPlatform = isIOS();
  const hasAdornment = Boolean(rightAdornment || leftAdornment);
  const focusRingOnWrapper = isFocused && (isIOSPlatform || hasAdornment);
  const focusRingOnInput = isFocused && !hasAdornment && isAndroid();

  return (
    <View style={[styles.container, containerStyle]}>
      <Text
        style={[styles.label, hasAdornment && styles.adornedLabel]}
        maxFontSizeMultiplier={getMaxFontSizeMultiplier('body')}
      >
        {label}
      </Text>
      <View
        style={[
          styles.inputWrapper,
          isIOSPlatform && styles.inputWrapperIOS,
          hasAdornment && styles.adornedWrapper,
          hasAdornment && styles.inputRow,
          focusRingOnWrapper && styles.focusedWrapper,
        ]}
      >
        {leftAdornment}
        <RNTextInput
          style={[
            styles.input,
            isIOSPlatform && styles.inputIOS,
            error ? styles.inputError : null,
            style,
            hasAdornment && styles.inputWithAdornment,
            hasAdornment && styles.adornedInput,
            focusRingOnInput && styles.inputFocused,
          ]}
          placeholderTextColor={colors.onSurfaceVariant}
          onFocus={(event) => {
            setIsFocused(true);
            onFocus?.(event);
          }}
          onBlur={(event) => {
            setIsFocused(false);
            onBlur?.(event);
          }}
          maxFontSizeMultiplier={getMaxFontSizeMultiplier('input')}
          {...props}
        />
        {rightAdornment}
      </View>
      {error && (
        <Text style={styles.errorText} maxFontSizeMultiplier={getMaxFontSizeMultiplier('badge')}>
          {error}
        </Text>
      )}
    </View>
  );
};

function makeStyles(colors: TradeFairColors) {
  return StyleSheet.create({
  container: {
    width: '100%',
  },
  label: {
    ...typography.labelLg,
    color: colors.onSurface,
    marginBottom: spacing.gutterXs,
  },
  inputWrapper: {
    // Android: no wrapper styling
  },
  inputWrapperIOS: {
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: '#D3DDD6',
    borderRadius: 13,
    paddingHorizontal: spacing.gutterLg,
  },
  inputRow: {
    flexDirection: 'row',
    alignItems: 'center',
  },
  focusedWrapper: {
    borderWidth: 2,
    borderColor: colors.primary,
  },
  adornedWrapper: {
    minHeight: 54,
    borderWidth: 1,
    borderColor: '#D3DDD6',
    borderRadius: 13,
    backgroundColor: '#FFFFFF',
    overflow: 'hidden',
    paddingHorizontal: 0,
  },
  adornedLabel: {
    color: '#10221F',
    fontSize: 16,
    lineHeight: 22,
    fontWeight: '600',
    marginBottom: 8,
  },
  adornedInput: {
    minHeight: 54,
    borderWidth: 0,
    borderRadius: 0,
    backgroundColor: 'transparent',
    paddingHorizontal: 10,
    paddingVertical: 10,
    color: '#10221F',
    fontSize: 17,
    lineHeight: 24,
  },
  leftAdornment: {
    paddingLeft: spacing.gutterMd,
    justifyContent: 'center',
  },
  inputWithAdornment: {
    flex: 1,
  },
  input: {
    minHeight: 54,
    paddingHorizontal: platformSelect({
      android: spacing.gutterLg,
      ios: 0,
    }),
    paddingVertical: 10,
    borderRadius: 13,
    backgroundColor: platformSelect({
      android: colors.surface,
      ios: 'transparent',
    }),
    borderWidth: platformSelect({
      android: 1,
      ios: 0,
    }),
    borderColor: '#D3DDD6',
    color: colors.onSurface,
    ...typography.bodyLg,
  },
  inputIOS: {
    borderWidth: 0,
  },
  inputFocused: {
    borderWidth: 2,
    borderColor: colors.primary,
  },
  inputError: {
    borderColor: colors.error,
  },
  errorText: {
    ...typography.labelSm,
    color: colors.error,
    marginTop: spacing.gutterXs,
  },
  });
}

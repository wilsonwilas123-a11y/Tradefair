/**
 * TradeFair AnimatedInput Component
 *
 * Pulse ring + shake on error, hint/error cross-fade with no layout jump.
 * Phone field rings as one unit (selector + input share error ring).
 *
 * Uses React Native built-in Animated API (no external animation deps).
 */

import React, { ReactNode, useCallback, useEffect, useRef, useState } from 'react';
import {
  Animated,
  StyleSheet,
  Text,
  TextInput as RNTextInput,
  View,
  TextInputProps,
} from 'react-native';

const AnimatedText = Animated.createAnimatedComponent(Text);
import { Ionicons } from '@expo/vector-icons';
import { authTokens } from '@theme/auth-tokens';
import { useResponsive, getMaxFontSizeMultiplier } from '@utils/scaling';

export interface AnimatedInputProps extends Omit<TextInputProps, 'autoComplete'> {
  label: string;
  value: string;
  onChangeText: (text: string) => void;
  error?: string;
  hint?: string;
  placeholder?: string;
  keyboardType?: 'default' | 'email-address' | 'phone-pad' | 'number-pad';
  secureTextEntry?: boolean;
  autoComplete?: TextInputProps['autoComplete'];
  leftAdornment?: ReactNode;
  rightAdornment?: ReactNode;
  onFocus?: () => void;
  onBlur?: () => void;
  isPhoneField?: boolean;
  countrySelector?: ReactNode;
}

export const AnimatedInput: React.FC<AnimatedInputProps> = ({
  label,
  value,
  onChangeText,
  error,
  hint,
  placeholder,
  keyboardType,
  secureTextEntry,
  autoComplete,
  leftAdornment,
  rightAdornment,
  onFocus,
  onBlur,
  isPhoneField = false,
  countrySelector,
  style: inputStyle,
  ...props
}) => {
  const { scale, scaleFont } = useResponsive();
  const [isFocused, setIsFocused] = useState(false);

  const borderScale = useRef(new Animated.Value(1)).current;
  const shakeX = useRef(new Animated.Value(0)).current;
  const errorOpacity = useRef(new Animated.Value(error ? 1 : 0)).current;
  const errorTranslateY = useRef(new Animated.Value(error ? 0 : -8)).current;
  const hintOpacity = useRef(new Animated.Value(error ? 0 : 1)).current;

  const startErrorAnimation = useCallback(() => {
    Animated.parallel([
      Animated.sequence([
        Animated.timing(borderScale, {
          toValue: 1.02,
          duration: authTokens.motion.pulseDuration / 3,
          useNativeDriver: true,
        }),
        Animated.timing(borderScale, {
          toValue: 1,
          duration: authTokens.motion.pulseDuration / 3,
          useNativeDriver: true,
        }),
      ]),
      Animated.sequence([
        Animated.timing(shakeX, { toValue: -4, duration: authTokens.motion.shakeDuration / 3, useNativeDriver: true }),
        Animated.timing(shakeX, { toValue: 4, duration: authTokens.motion.shakeDuration / 3, useNativeDriver: true }),
        Animated.timing(shakeX, { toValue: -4, duration: authTokens.motion.shakeDuration / 3, useNativeDriver: true }),
        Animated.timing(shakeX, { toValue: 0, duration: authTokens.motion.shakeDuration / 3, useNativeDriver: true }),
      ]),
    ]).start();
  }, [borderScale, shakeX]);

  useEffect(() => {
    if (error) {
      errorOpacity.setValue(0);
      errorTranslateY.setValue(-8);
      hintOpacity.setValue(1);
      Animated.parallel([
        Animated.timing(errorOpacity, {
          toValue: 1,
          duration: authTokens.motion.fadeDuration,
          useNativeDriver: true,
        }),
        Animated.timing(errorTranslateY, {
          toValue: 0,
          duration: authTokens.motion.fadeDuration,
          useNativeDriver: true,
        }),
        Animated.timing(hintOpacity, {
          toValue: 0,
          duration: authTokens.motion.fadeDuration,
          useNativeDriver: true,
        }),
      ]).start(() => {
        startErrorAnimation();
      });
    } else {
      Animated.parallel([
        Animated.timing(errorOpacity, { toValue: 0, duration: authTokens.motion.fadeDuration, useNativeDriver: true }),
        Animated.timing(hintOpacity, { toValue: 1, duration: authTokens.motion.fadeDuration, useNativeDriver: true }),
      ]).start();
    }
  }, [error, startErrorAnimation, errorOpacity, errorTranslateY, hintOpacity]);

  const handleFocus = useCallback(() => {
    setIsFocused(true);
    onFocus?.();
  }, [onFocus]);

  const handleBlur = useCallback(() => {
    setIsFocused(false);
    onBlur?.();
  }, [onBlur]);

  const handleChangeText = useCallback(
    (text: string) => {
      onChangeText(text);
    },
    [onChangeText]
  );

  const isError = Boolean(error);
  const hasAdornment = Boolean(leftAdornment || rightAdornment);
  const borderColor = isError
    ? authTokens.colors.borderError
    : isFocused
      ? authTokens.colors.borderFocus
      : authTokens.colors.border;
  const borderWidth = isFocused ? scale(2) : scale(1);

  const baseBorderStyle = {
    borderColor,
    borderWidth,
    borderRadius: authTokens.radius.field,
    backgroundColor: authTokens.colors.surface,
    transform: [{ scale: borderScale }],
  };

  const errorTextStyle = [
    styles.errorText,
    {
      opacity: errorOpacity,
      transform: [{ translateY: errorTranslateY }],
    },
  ];

  const hintStyle = [styles.hintText, { opacity: hintOpacity }];

  return (
    <View style={styles.container}>
      <Text
        style={[styles.label, hasAdornment && styles.adornedLabel]}
        maxFontSizeMultiplier={getMaxFontSizeMultiplier('body')}
      >
        {label}
      </Text>

      <Animated.View style={[styles.fieldWrapper, baseBorderStyle]} testID="field-wrapper">
        {countrySelector && (
          <View style={styles.countrySelectorWrapper}>
            {countrySelector}
            <View style={styles.countrySelectorDivider} />
          </View>
        )}

        {leftAdornment && (
          <View style={styles.leftAdornmentWrapper}>
            {leftAdornment}
          </View>
        )}

        <RNTextInput
          style={[
            styles.input,
            hasAdornment && styles.inputWithAdornment,
            isPhoneField && styles.phoneInput,
            inputStyle,
          ]}
          placeholderTextColor={authTokens.colors.textSecondary}
          value={value}
          onChangeText={handleChangeText}
          onFocus={handleFocus}
          onBlur={handleBlur}
          keyboardType={keyboardType}
          secureTextEntry={secureTextEntry}
          autoComplete={autoComplete}
          placeholder={placeholder}
          maxFontSizeMultiplier={getMaxFontSizeMultiplier('input')}
          {...props}
        />

        {rightAdornment && (
          <View style={styles.rightAdornmentWrapper}>
            {rightAdornment}
          </View>
        )}
      </Animated.View>

      {isError && (
        <View style={styles.errorContainer}>
          <Ionicons name="alert-circle-outline" size={scaleFont(14)} color={authTokens.colors.textError} />
          <AnimatedText style={[errorTextStyle]} maxFontSizeMultiplier={getMaxFontSizeMultiplier('badge')}>
            {error}
          </AnimatedText>
        </View>
      )}

      {!isError && hint && (
        <AnimatedText style={hintStyle} maxFontSizeMultiplier={getMaxFontSizeMultiplier('body')}>
          {hint}
        </AnimatedText>
      )}
    </View>
  );
};

const styles = StyleSheet.create({
  container: { width: '100%' },
  label: {
    color: authTokens.colors.textPrimary,
    fontSize: authTokens.typography.label.fontSize,
    lineHeight: authTokens.typography.label.lineHeight,
    fontWeight: authTokens.typography.label.weight,
    marginBottom: 6,
  },
  adornedLabel: {
    marginBottom: 6,
    color: authTokens.colors.textPrimary,
  },
  fieldWrapper: {
    minHeight: authTokens.touchTarget,
    borderWidth: StyleSheet.hairlineWidth,
    borderRadius: authTokens.radius.field,
    backgroundColor: authTokens.colors.surface,
    flexDirection: 'row',
    alignItems: 'center',
    overflow: 'hidden',
    marginBottom: 4,
  },
  countrySelectorWrapper: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingHorizontal: 12,
    justifyContent: 'center',
  },
  countrySelectorDivider: {
    width: 1,
    backgroundColor: authTokens.colors.dividerLine,
    marginHorizontal: 8,
  },
  leftAdornmentWrapper: {
    paddingLeft: 12,
    justifyContent: 'center',
    alignItems: 'center',
  },
  rightAdornmentWrapper: {
    paddingRight: 12,
    justifyContent: 'center',
    alignItems: 'center',
  },
  inputWithAdornment: {
    flex: 1,
    minHeight: authTokens.touchTarget,
  },
  phoneInput: {
    flex: 1,
    minHeight: authTokens.touchTarget,
  },
  input: {
    flex: 1,
    minHeight: authTokens.touchTarget,
    paddingHorizontal: 12,
    paddingVertical: 10,
    color: authTokens.colors.textPrimary,
    fontSize: 17,
    lineHeight: 24,
    backgroundColor: 'transparent',
  },
  errorContainer: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    marginTop: 4,
    marginLeft: 2,
  },
  errorText: {
    color: authTokens.colors.textError,
    fontSize: authTokens.typography.labelSm.fontSize,
    lineHeight: authTokens.typography.labelSm.lineHeight,
    marginLeft: 4,
  },
  hintText: {
    color: authTokens.colors.textHint,
    fontSize: authTokens.typography.labelSm.fontSize,
    lineHeight: authTokens.typography.labelSm.lineHeight,
    marginLeft: 2,
  },
});

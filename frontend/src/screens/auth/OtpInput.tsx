/**
 * OtpInput
 *
 * One hidden TextInput drives N visual boxes. This fixes the old six-input
 * approach (stale state on auto-submit, no focus advance, no paste/backspace,
 * and the error rendering twice).
 *
 * The error message is rendered exactly once, under the boxes.
 * Bump `errorKey` every time a new error happens so the ring + shake replays,
 * even when the message text is identical.
 */

import React, { useEffect, useRef, useState } from 'react';
import { Animated, StyleSheet, Text, TextInput, View } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { useAuthTokens, type AuthTokens } from '@theme/auth-tokens';


interface OtpInputProps {
  value: string;
  onChangeText: (digits: string) => void;
  length?: number;
  error?: string;
  errorKey?: number;
  editable?: boolean;
  autoFocus?: boolean;
}

export const OtpInput: React.FC<OtpInputProps> = ({
  value,
  onChangeText,
  length = 6,
  error,
  errorKey = 0,
  editable = true,
  autoFocus = true,
}) => {
  const authTokens = useAuthTokens();
  const styles = makeStyles(authTokens);
  const inputRef = useRef<React.ElementRef<typeof TextInput>>(null);
  const [focused, setFocused] = useState(false);
  const shake = useRef(new Animated.Value(0)).current;
  const ring = useRef(new Animated.Value(0)).current;

  useEffect(() => {
    if (!errorKey) {
      return;
    }
    shake.setValue(0);
    ring.setValue(0);
    Animated.parallel([
      Animated.sequence([
        Animated.timing(shake, { toValue: 1, duration: 60, useNativeDriver: true }),
        Animated.timing(shake, { toValue: -1, duration: 90, useNativeDriver: true }),
        Animated.timing(shake, { toValue: 1, duration: 90, useNativeDriver: true }),
        Animated.timing(shake, { toValue: 0, duration: 60, useNativeDriver: true }),
      ]),
      Animated.timing(ring, { toValue: 1, duration: 520, useNativeDriver: true }),
    ]).start();
    inputRef.current?.focus();
  }, [errorKey, shake, ring]);

  const hasError = !!error;
  const activeIndex = Math.min(value.length, length - 1);

  return (
    <View style={styles.wrapper}>
      <Animated.View
        style={[
          styles.boxesWrap,
          { transform: [{ translateX: shake.interpolate({ inputRange: [-1, 1], outputRange: [-8, 8] }) }] },
        ]}
      >
        <Animated.View
          pointerEvents="none"
          style={[
            styles.ring,
            {
              opacity: ring.interpolate({ inputRange: [0, 0.2, 1], outputRange: [0, 0.7, 0] }),
              transform: [{ scale: ring.interpolate({ inputRange: [0, 1], outputRange: [0.98, 1.07] }) }],
            },
          ]}
        />

        <View style={styles.row}>
          {Array.from({ length }).map((_, index) => {
            const isActive = focused && !hasError && index === activeIndex;
            return (
              <View
                key={index}
                style={[styles.box, isActive && styles.boxActive, hasError && styles.boxError]}
              >
                <Text style={styles.boxText}>{value[index] ?? ''}</Text>
              </View>
            );
          })}
        </View>

        {/* Invisible input on top: tap focuses it, paste and SMS autofill work */}
        <TextInput
          ref={inputRef}
          value={value}
          onChangeText={(text) => onChangeText(text.replace(/\D/g, '').slice(0, length))}
          onFocus={() => setFocused(true)}
          onBlur={() => setFocused(false)}
          keyboardType="number-pad"
          textContentType="oneTimeCode"
          autoComplete="sms-otp"
          maxLength={length}
          editable={editable}
          autoFocus={autoFocus}
          caretHidden
          style={styles.hiddenInput}
          accessibilityLabel="Verification code"
          testID="otp-input"
        />
      </Animated.View>

      {hasError && (
        <View style={styles.errorRow} accessibilityLiveRegion="polite">
          <Ionicons name="alert-circle-outline" size={16} color={authTokens.colors.textError} />
          <Text style={styles.errorText}>{error}</Text>
        </View>
      )}
    </View>
  );
};

const makeStyles = (authTokens: AuthTokens) => StyleSheet.create({
  wrapper: { width: '100%' },
  boxesWrap: { width: '100%' },
  row: {
    flexDirection: 'row',
    gap: 8,
    justifyContent: 'center',
  },
  box: {
    flex: 1,
    maxWidth: 56,
    aspectRatio: 0.85,
    borderRadius: 12,
    borderWidth: 1.5,
    borderColor: authTokens.colors.dividerLine,
    backgroundColor: authTokens.colors.surface,
    alignItems: 'center',
    justifyContent: 'center',
  },
  boxActive: {
    borderColor: authTokens.colors.green,
  },
  boxError: {
    borderColor: authTokens.colors.textError,
  },
  boxText: {
    fontSize: 22,
    fontWeight: '700',
    color: authTokens.colors.textPrimary,
  },
  ring: {
    position: 'absolute',
    top: -6,
    left: -6,
    right: -6,
    bottom: -6,
    borderRadius: 16,
    borderWidth: 2,
    borderColor: authTokens.colors.textError,
  },
  hiddenInput: {
    position: 'absolute',
    top: 0,
    left: 0,
    right: 0,
    bottom: 0,
    opacity: 0,
  },
  errorRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 6,
    marginTop: 12,
  },
  errorText: {
    color: authTokens.colors.textError,
    fontSize: 13,
    fontWeight: '500',
    flexShrink: 1,
  },
});
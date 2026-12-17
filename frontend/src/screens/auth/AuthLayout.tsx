/**
 * TradeFair AuthLayout Component
 *
 * Header: round back button + centered TradeFair pill.
 * Content: big left-aligned title + muted subtitle, then the screen's form.
 * Sticky footer (hidden while the keyboard is open).
 *
 * AuthLayout owns the ONLY ScrollView and KeyboardAvoidingView.
 * Screens pass plain content as children (no ScrollView inside).
 */

import React, { ReactNode, useEffect, useRef, useState } from 'react';
import {
  Animated,
  Keyboard,
  KeyboardAvoidingView,
  Platform,
  ScrollView,
  StatusBar,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { Ionicons } from '@expo/vector-icons';
import { fontFamily } from '@theme';
import { authTokens } from '@theme/auth-tokens';
import { useResponsive } from '@utils/scaling';
import { TradeFairMark } from './AuthShared';

const WHITE = '#FFFFFF';
const HEADER_HEIGHT = 68;
const BACK_SIZE = 44;

export interface AuthLayoutProps {
  children: ReactNode;
  showBack?: boolean;
  onBack?: () => void;
  title?: string;
  subtitle?: ReactNode;
  footer?: ReactNode;
}

export const AuthLayout: React.FC<AuthLayoutProps> = ({
  children,
  showBack = false,
  onBack,
  title,
  subtitle,
  footer,
}) => {
  const { scaleFont } = useResponsive();
  const [keyboardVisible, setKeyboardVisible] = useState(false);

  const entranceAnim = useRef(new Animated.Value(0)).current;
  const fadeAnim = useRef(new Animated.Value(0)).current;

  useEffect(() => {
    Animated.parallel([
      Animated.timing(entranceAnim, {
        toValue: 1,
        duration: authTokens.motion.entranceStagger * 4,
        useNativeDriver: true,
      }),
      Animated.timing(fadeAnim, {
        toValue: 1,
        duration: authTokens.motion.fadeDuration,
        useNativeDriver: true,
      }),
    ]).start();
  }, [entranceAnim, fadeAnim]);

  // Hide the sticky footer while typing so it never squeezes the form
  useEffect(() => {
    const showEvent = Platform.OS === 'ios' ? 'keyboardWillShow' : 'keyboardDidShow';
    const hideEvent = Platform.OS === 'ios' ? 'keyboardWillHide' : 'keyboardDidHide';
    const showSub = Keyboard.addListener(showEvent, () => setKeyboardVisible(true));
    const hideSub = Keyboard.addListener(hideEvent, () => setKeyboardVisible(false));
    return () => {
      showSub.remove();
      hideSub.remove();
    };
  }, []);

  const animatedHeaderStyle = {
    opacity: fadeAnim,
    transform: [{ translateY: entranceAnim.interpolate({ inputRange: [0, 1], outputRange: [-12, 0] }) }],
  };

  const animatedContentStyle = {
    opacity: entranceAnim,
    transform: [{ translateY: entranceAnim.interpolate({ inputRange: [0, 1], outputRange: [16, 0] }) }],
  };

  const animatedFooterStyle = {
    opacity: fadeAnim,
    transform: [{ translateY: fadeAnim.interpolate({ inputRange: [0, 1], outputRange: [16, 0] }) }],
  };

  return (
    <SafeAreaView style={styles.container}>
      <StatusBar barStyle="dark-content" />

      {/* Header: [round back] [TradeFair pill] [balance slot] */}
      <Animated.View style={[styles.header, animatedHeaderStyle]} testID="auth-header">
        <View style={styles.headerSide}>
          {showBack && (
            <TouchableOpacity
              style={styles.backButton}
              onPress={() => onBack?.()}
              activeOpacity={0.7}
              accessibilityLabel="Go back"
              accessibilityRole="button"
              testID="back-button"
              hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}
            >
              <Ionicons name="arrow-back" size={scaleFont(20)} color={authTokens.colors.textPrimary} />
            </TouchableOpacity>
          )}
        </View>

        <View style={styles.brandWrap}>
          <View style={styles.brandPill}>
            <TradeFairMark size={20} />
            <Text style={styles.brandText} maxFontSizeMultiplier={1.15}>
              TradeFair
            </Text>
          </View>
        </View>

        <View style={styles.headerSide} />
      </Animated.View>

      <KeyboardAvoidingView
        behavior={Platform.OS === 'ios' ? 'padding' : undefined}
        style={styles.keyboardAvoiding}
        keyboardVerticalOffset={HEADER_HEIGHT}
      >
        <ScrollView
          style={styles.scrollView}
          contentContainerStyle={styles.scrollContent}
          showsVerticalScrollIndicator={false}
          keyboardShouldPersistTaps="handled"
          keyboardDismissMode="on-drag"
          testID="auth-scroll"
        >
          <Animated.View style={[styles.contentWrapper, animatedContentStyle]}>
            {(title || subtitle) && (
              <View style={styles.intro}>
                {title ? (
                  <Text
                    style={[
                      styles.title,
                      { fontSize: scaleFont(28), lineHeight: scaleFont(34) },
                    ]}
                    accessibilityRole="header"
                    maxFontSizeMultiplier={1.15}
                  >
                    {title}
                  </Text>
                ) : null}
                {subtitle ? (
                  <Text
                    style={[styles.subtitle, { fontSize: scaleFont(15), lineHeight: scaleFont(22) }]}
                    maxFontSizeMultiplier={1.2}
                  >
                    {subtitle}
                  </Text>
                ) : null}
              </View>
            )}
            {children}
          </Animated.View>
        </ScrollView>
      </KeyboardAvoidingView>

      {footer && !keyboardVisible && (
        <Animated.View style={[styles.footerWrapper, animatedFooterStyle]} testID="auth-footer">
          <View style={styles.footer}>{footer}</View>
        </Animated.View>
      )}
    </SafeAreaView>
  );
};

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: WHITE,
  },
  header: {
    height: HEADER_HEIGHT,
    flexDirection: 'row',
    alignItems: 'center',
    paddingHorizontal: authTokens.spacing.screenPadding,
    backgroundColor: WHITE,
  },
  headerSide: {
    width: BACK_SIZE,
    height: BACK_SIZE,
    justifyContent: 'center',
    alignItems: 'flex-start',
  },
  backButton: {
    width: BACK_SIZE,
    height: BACK_SIZE,
    borderRadius: BACK_SIZE / 2,
    borderWidth: 1,
    borderColor: authTokens.colors.dividerLine,
    backgroundColor: WHITE,
    alignItems: 'center',
    justifyContent: 'center',
  },
  brandWrap: {
    flex: 1,
    alignItems: 'center',
  },
  brandPill: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
    paddingVertical: 6,
    paddingHorizontal: 12,
    borderRadius: 999,
    borderWidth: 1,
    borderColor: authTokens.colors.dividerLine,
    backgroundColor: authTokens.colors.surface,
  },
  brandText: {
    fontFamily: fontFamily.headline,
    color: authTokens.colors.textPrimary,
    fontSize: 14,
    fontWeight: '600',
  },
  keyboardAvoiding: {
    flex: 1,
    backgroundColor: WHITE,
  },
  scrollView: {
    flex: 1,
    backgroundColor: WHITE,
  },
  scrollContent: {
    flexGrow: 1,
    paddingHorizontal: authTokens.spacing.screenPadding,
    paddingTop: 12,
    paddingBottom: 32,
  },
  contentWrapper: {
    flex: 1,
  },
  intro: {
    gap: 6,
    marginBottom: 24,
  },
  title: {
    fontFamily: fontFamily.display,
    color: authTokens.colors.textPrimary,
    fontWeight: '700',
    letterSpacing: -0.5,
  },
  subtitle: {
    fontFamily: fontFamily.body,
    color: authTokens.colors.textSecondary,
  },
  footerWrapper: {
    backgroundColor: WHITE,
    borderTopWidth: StyleSheet.hairlineWidth,
    borderTopColor: authTokens.colors.footerBorder,
    paddingHorizontal: authTokens.spacing.screenPadding,
    paddingVertical: 18,
  },
  footer: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    alignItems: 'center',
    justifyContent: 'center',
  },
});

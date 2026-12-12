/**
 * TradeFair AuthLayout Component
 *
 * Pure white background, staggered entrance animations, sticky footer,
 * keyboard-safe ScrollView + KeyboardAvoidingView, native back button.
 *
 * Uses React Native built-in Animated API (no external animation deps).
 */

import React, { ReactNode, useCallback, useEffect, useRef, useState } from 'react';
import {
  Animated,
  KeyboardAvoidingView,
  Platform,
  SafeAreaView,
  ScrollView,
  StatusBar,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { authTokens } from '@theme/auth-tokens';
import { useResponsive } from '@utils/scaling';

export interface AuthLayoutProps {
  children: ReactNode;
  showBack?: boolean;
  onBack?: () => void;
  title?: string;
  footer?: ReactNode;
}

export const AuthLayout: React.FC<AuthLayoutProps> = ({
  children,
  showBack = false,
  onBack,
  title,
  footer,
}) => {
  const { scale, scaleFont, widthFactor } = useResponsive();
  const [isMounted, setIsMounted] = useState(false);

  // Staggered entrance animation
  const entranceAnim = useRef(new Animated.Value(0)).current;
  const fadeAnim = useRef(new Animated.Value(0)).current;

  useEffect(() => {
    setIsMounted(true);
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

  const handleBackPress = useCallback(() => {
    onBack?.();
  }, [onBack]);

  const headerHeight = authTokens.spacing.headerHeight;

  const animatedHeaderStyle = {
    opacity: fadeAnim,
    transform: [{ translateY: entranceAnim.interpolate({ inputRange: [0, 1], outputRange: [-20, 0] }) }],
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

      {/* Header with optional back button */}
      <Animated.View style={[styles.header, animatedHeaderStyle]} testID="auth-header">
        {showBack && (
          <TouchableOpacity
            style={styles.backButton}
            onPress={handleBackPress}
            activeOpacity={0.7}
            accessibilityLabel="Go back"
            accessibilityRole="button"
            testID="back-button"
            hitSlop={{ top: 16, bottom: 16, left: 16, right: 16 }}
          >
            <Ionicons name="chevron-back" size={scaleFont(24)} color={authTokens.colors.textPrimary} />
          </TouchableOpacity>
        )}
        {title && (
          <Text
            style={[
              styles.headerTitle,
              { fontSize: scaleFont(authTokens.typography.headline.fontSize) },
            ]}
            maxFontSizeMultiplier={1.15}
          >
            {title}
          </Text>
        )}
      </Animated.View>

      {/* Keyboard-avoiding scrollable content */}
      <KeyboardAvoidingView
        behavior={Platform.OS === 'ios' ? 'padding' : 'height'}
        style={styles.keyboardAvoiding}
        keyboardVerticalOffset={headerHeight}
      >
        <ScrollView
          style={styles.scrollView}
          contentContainerStyle={[
            styles.scrollContent,
            { paddingBottom: authTokens.spacing.footerHeight },
          ]}
          showsVerticalScrollIndicator={false}
          keyboardShouldPersistTaps="handled"
          testID="auth-scroll"
        >
          <Animated.View style={[styles.contentWrapper, animatedContentStyle]}>
            {children}
          </Animated.View>
        </ScrollView>
      </KeyboardAvoidingView>

      {/* Sticky footer */}
      {footer && (
        <Animated.View style={[styles.footerWrapper, animatedFooterStyle]} testID="auth-footer">
          <View style={styles.footer}>
            {footer}
          </View>
        </Animated.View>
      )}
    </SafeAreaView>
  );
};

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: authTokens.colors.background,
  },
  header: {
    height: authTokens.spacing.headerHeight,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingHorizontal: authTokens.spacing.screenPadding,
    backgroundColor: authTokens.colors.background,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: authTokens.colors.dividerLine,
  },
  backButton: {
    width: 44,
    height: 44,
    justifyContent: 'center',
    alignItems: 'center',
  },
  headerTitle: {
    color: authTokens.colors.textPrimary,
    fontWeight: authTokens.typography.headline.weight,
    lineHeight: authTokens.typography.headline.lineHeight,
    flex: 1,
    textAlign: 'center',
    marginRight: 44, // Balance the back button width
  },
  keyboardAvoiding: {
    flex: 1,
  },
  scrollView: {
    flex: 1,
  },
  scrollContent: {
    flexGrow: 1,
    paddingHorizontal: authTokens.spacing.screenPadding,
    paddingTop: authTokens.spacing.fieldGap,
  },
  contentWrapper: {
    flex: 1,
  },
  footerWrapper: {
    backgroundColor: authTokens.colors.footerBg,
    borderTopWidth: StyleSheet.hairlineWidth,
    borderTopColor: authTokens.colors.footerBorder,
    paddingHorizontal: authTokens.spacing.screenPadding,
    paddingVertical: authTokens.spacing.fieldGap,
  },
  footer: {
    alignItems: 'center',
    justifyContent: 'center',
  },
});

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
import { darkColors, fontFamily, useTradeFairColors, type lightColors } from '@theme';
import { useAuthTokens, type AuthTokens } from '@theme/auth-tokens';
import { useResponsive } from '@utils/scaling';
import { TradeFairMark } from './AuthShared';

const HEADER_HEIGHT = 68;
const BACK_SIZE = 44;

export interface AuthLayoutProps {
  children: ReactNode;
  showBack?: boolean;
  onBack?: () => void;
  title?: string;
  subtitle?: ReactNode;
  footer?: ReactNode;
  headerAction?: { label: string; onPress: () => void };
  introBadge?: string;
  signupSteps?: boolean;
  /** Which of the three steps this screen is. Defaults to 2 (the signup form). */
  signupStep?: number;
}

export const AuthLayout: React.FC<AuthLayoutProps> = ({
  children,
  showBack = false,
  onBack,
  title,
  subtitle,
  footer,
  headerAction,
  introBadge,
  signupSteps = false,
  signupStep,
}) => {
  const c = useTradeFairColors();
  const authTokens = useAuthTokens();
  const styles = makeStyles(authTokens, c);
  const { scaleFont } = useResponsive();
  const stepNumber = signupStep ?? 2;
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
    // Mount-only on purpose: `authTokens.motion.*` is a theme constant, and
    // listing it as a dependency would replay the entrance animation every
    // time the colour scheme flips.
    // eslint-disable-next-line react-hooks/exhaustive-deps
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
      <StatusBar barStyle={c === darkColors ? "light-content" : "dark-content"} />

      <Animated.View style={[styles.header, animatedHeaderStyle]} testID="auth-header">
        <View style={styles.brandWrap}>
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
          {signupSteps ? <Text style={styles.stepLabel}>Step {stepNumber} of 3</Text> : <View style={styles.brandRow}>
            <TradeFairMark size={40} />
            <Text style={styles.brandText} maxFontSizeMultiplier={1.15}>
              TradeFair
            </Text>
          </View>}
        </View>
        {headerAction ? (
          <TouchableOpacity onPress={headerAction.onPress} accessibilityRole="button" style={styles.headerAction}>
            <Text style={styles.headerActionText}>{headerAction.label}</Text>
          </TouchableOpacity>
        ) : (
          <View style={styles.region}><Text style={styles.regionText}>Lagos &amp; Global</Text></View>
        )}
      </Animated.View>
      {signupSteps && <View style={styles.progressRow} accessibilityLabel={`Step ${stepNumber} of 3`}>
        {[0, 1, 2].map((i) => <View key={i} style={[styles.progressSegment, { backgroundColor: i < stepNumber ? c.primaryContainer : c.divider }]} />)}
      </View>}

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
                {introBadge && <View style={styles.introBadge}><Text style={styles.regionText}>{introBadge}</Text></View>}
                {title ? (
                  <Text
                    style={[
                      styles.title,
                      { fontSize: scaleFont(30), lineHeight: scaleFont(34) },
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

const makeStyles = (authTokens: AuthTokens, c: typeof lightColors) => StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: authTokens.colors.surface,
  },
  header: {
    width: '100%',
    maxWidth: 448,
    alignSelf: 'center',
    height: HEADER_HEIGHT,
    flexDirection: 'row',
    alignItems: 'center',
    paddingHorizontal: authTokens.spacing.screenPadding,
    backgroundColor: authTokens.colors.surface,
    justifyContent: 'space-between',
    borderBottomWidth: 0,
    gap: 8,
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
    backgroundColor: authTokens.colors.surface,
    alignItems: 'center',
    justifyContent: 'center',
  },
  brandWrap: {
    flex: 1,
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
  },
  brandRow: { flexDirection: 'row', alignItems: 'center', gap: 8, flexShrink: 1 },
  headerAction: { paddingVertical: 7, paddingHorizontal: 14, borderRadius: 999, backgroundColor: c.field, borderWidth: 1, borderColor: c.divider },
  headerActionText: { color: c.primary, fontFamily: fontFamily.label, fontSize: 13 },
  introBadge: { alignSelf: 'flex-start', backgroundColor: c.secondaryContainer, paddingHorizontal: 8, paddingVertical: 3, borderRadius: 8, marginBottom: 2 },
  stepLabel: { color: c.primary, fontFamily: fontFamily.mono, fontSize: 12 },
  progressRow: { flexDirection: 'row', gap: 8, paddingHorizontal: authTokens.spacing.screenPadding, paddingVertical: 12, backgroundColor: c.surface },
  progressSegment: { flex: 1, height: 6, borderRadius: 3 },
  region: { backgroundColor: c.secondaryContainer, borderRadius: 8, paddingHorizontal: 8, paddingVertical: 4 },
  regionText: { color: c.onSecondaryContainer, fontFamily: fontFamily.label, fontSize: 12 },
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
    fontSize: 18,
    fontWeight: '600',
  },
  keyboardAvoiding: {
    flex: 1,
    backgroundColor: authTokens.colors.surface,
  },
  scrollView: {
    flex: 1,
    width: '100%',
    maxWidth: 448,
    alignSelf: 'center',
    backgroundColor: authTokens.colors.surface,
  },
  scrollContent: {
    flexGrow: 1,
    paddingHorizontal: authTokens.spacing.screenPadding,
    paddingTop: 12,
    paddingBottom: 32,
  },
  contentWrapper: {
    flexGrow: 1,
    justifyContent: 'center',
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
    width: '100%',
    maxWidth: 448,
    alignSelf: 'center',
    backgroundColor: authTokens.colors.surface,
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

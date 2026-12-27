import React, { ReactNode } from 'react';
import {
  KeyboardAvoidingView,
  Platform,
  ScrollView,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { Ionicons } from '@expo/vector-icons';
import Svg, { Circle, Polygon, Path, Rect } from 'react-native-svg';
import { fontFamily, useTradeFairColors } from '@theme';
import { authTokens } from '@theme/auth-tokens';

/** Legacy palette — maps to authTokens for backward compatibility */
export const authPalette = {
  white: '#FFFFFF',
  pale: authTokens.colors.background,
  green: authTokens.colors.green,
  ink: authTokens.colors.textPrimary,
  muted: authTokens.colors.textSecondary,
  error: authTokens.colors.textError,
  border: authTokens.colors.dividerLine,
  line: authTokens.colors.dividerLine,
  icon: authTokens.colors.textSecondary,
  badgeBg: authTokens.colors.green + '20',
  badgeText: authTokens.colors.green,
  footerBg: authTokens.colors.background,
};

/**
 * Quick Unlock / Sign-In mockup palette — the "White" sign-in design.
 *
 * Exact values taken from the target `QuickUnlockWhite` design. Scoped to the
 * two auth screens this redesign covers and applied locally so the global theme
 * palette in `theme/colors.ts` is untouched — `primaryContainer`/`onPrimaryContainer`
 * are used by dozens of non-auth screens and must not shift.
 */
export const mockupPalette = {
  white: '#FFFFFF',
  pageBg: '#FFFFFF',
  onSurface: '#111F14',
  onSurfaceVariant: '#263428',
  fieldBg: '#F9FAFB',
  fieldBorder: '#E5E7EB',
  fieldBorderFocus: '#00D96F',
  brandCircle: '#00D96F',
  brandDark: '#00210B',
  brandYellow: '#FDE400',
  gray50: '#F9FAFB',
  gray200: '#E5E7EB',
  error: '#BA1A1A',
  primary: '#006D35',
  primaryContainer: '#00D96F',
  onPrimaryContainer: '#00210B',
  toggleOff: '#E5E7EB',
  google: '#4285F4',
  apple: '#111F14',
};

/**
 * TradeFair mark — the Stall.
 * A market stall roof over a counter, with a mint coin above: stock, counter, trade.
 */
export const TradeFairMark: React.FC<{ size?: number }> = ({ size = 46 }) => {
  const c = useTradeFairColors();
  return (
  <View
    style={[
      styles.brandMark,
      { width: size, height: size, borderRadius: (size * 11) / 48, backgroundColor: c.primaryContainer },
    ]}
  >
    <Svg width={size} height={size} viewBox="0 0 48 48" fill="none">
      <Circle cx={24} cy={8} r={2.7} fill={c.secondaryContainer} />
      <Path d="M10 22L24 11L38 22Z" fill={c.onPrimaryContainer} />
      <Rect x={13} y={25} width={22} height={2.6} rx={1.3} fill={c.onPrimaryContainer} />
      <Rect x={16} y={27.6} width={2.6} height={9} rx={1.3} fill={c.onPrimaryContainer} />
      <Rect x={29.4} y={27.6} width={2.6} height={9} rx={1.3} fill={c.onPrimaryContainer} />
    </Svg>
  </View>
  );
};

interface AuthBrandHeaderProps {
  onLogoPress?: () => void;
}

export const AuthBrandHeader: React.FC<AuthBrandHeaderProps> = ({ onLogoPress }) => {
  const insets = useSafeAreaInsets();
  const logoMark = <TradeFairMark />;

  return (
    <View style={[styles.brandHeader, { paddingTop: Math.max(insets.top, 16) }]}>
      <View style={styles.brandRow}>
        {onLogoPress ? (
          <TouchableOpacity
            accessibilityRole="button"
            accessibilityLabel="Go back"
            onPress={onLogoPress}
            activeOpacity={0.8}
          >
            {logoMark}
          </TouchableOpacity>
        ) : (
          logoMark
        )}
        <View style={styles.brandCopy}>
          <Text style={styles.brandName}>TradeFair</Text>
          <Text style={styles.brandTagline}>Business made simple</Text>
        </View>
      </View>
    </View>
  );
};

interface GoogleLogoProps {
  size?: number;
}

export const GoogleLogo: React.FC<GoogleLogoProps> = ({ size = 20 }) => (
  <Svg width={size} height={size} viewBox="0 0 24 24" fill="none">
    <Path
      d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z"
      fill="#4285F4"
    />
    <Path
      d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z"
      fill="#34A853"
    />
    <Path
      d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l2.85-2.22.81-.62z"
      fill="#FBBC05"
    />
    <Path
      d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z"
      fill="#EA4335"
    />
  </Svg>
);

/**
 * TradeFair logo mark for the sign-in design — the stall, drawn inside the
 * bright-green circle (#00D96F) with the yellow coin above and dark stall body.
 * Exact geometry from the target `QuickUnlockWhite` design.
 */
export const TradeFairLogoMark: React.FC<{ size?: number }> = ({ size = 16 }) => (
  <Svg width={size} height={size} viewBox="0 0 36 36" fill="none">
    <Circle cx={18} cy={7.5} r={2.2} fill={mockupPalette.brandYellow} />
    <Polygon points="18,11 7.5,17.5 28.5,17.5" fill={mockupPalette.brandDark} />
    <Rect x={8.5} y={19.5} width={19} height={2.4} rx={1} fill={mockupPalette.brandDark} />
    <Rect x={11} y={22.5} width={2.8} height={6.5} rx={0.8} fill={mockupPalette.brandDark} />
    <Rect x={22.2} y={22.5} width={2.8} height={6.5} rx={0.8} fill={mockupPalette.brandDark} />
  </Svg>
);

export interface WhiteAuthLayoutProps {
  title?: string;
  subtitle?: string;
  children: ReactNode;
  footer?: ReactNode;
  onBack?: () => void;
}

/**
 * Shared layout for the "White" sign-in / quick-unlock design.
 *
 * White page, max-width container, top bar with a round back button (left) and
 * the TradeFair brand pill (right), a centered welcome block, the screen's form
 * below it, and a sticky sign-up footer. Used by both LoginScreen (full form)
 * and QuickUnlockScreen (password-only) so the two screens stay visually identical.
 */
export const WhiteAuthLayout: React.FC<WhiteAuthLayoutProps> = ({
  title,
  subtitle,
  children,
  footer,
  onBack,
}) => {
  const m = mockupPalette;
  return (
    <SafeAreaView style={styles.page}>
      <View style={styles.container}>
        <View style={styles.header}>
          <TouchableOpacity
            style={styles.backButton}
            onPress={onBack}
            accessibilityRole="button"
            accessibilityLabel="Go back"
            hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}
          >
            <Ionicons name="arrow-back" size={20} color={m.onSurface} />
          </TouchableOpacity>
          <View style={styles.brandPill}>
            <View style={styles.brandCircle}>
              <TradeFairLogoMark size={16} />
            </View>
            <Text style={styles.brandText}>TradeFair</Text>
          </View>
        </View>

        <KeyboardAvoidingView
          behavior={Platform.OS === 'ios' ? 'padding' : undefined}
          style={styles.main}
        >
          <ScrollView
            style={styles.scroll}
            contentContainerStyle={styles.scrollContent}
            showsVerticalScrollIndicator={false}
            keyboardShouldPersistTaps="handled"
            keyboardDismissMode="on-drag"
          >
            {(title || subtitle) && (
              <View style={styles.welcome}>
                {title ? <Text style={styles.title}>{title}</Text> : null}
                {subtitle ? <Text style={styles.subtitle}>{subtitle}</Text> : null}
              </View>
            )}
            <View style={styles.formArea}>{children}</View>
          </ScrollView>
        </KeyboardAvoidingView>

        {footer ? <View style={styles.footer}>{footer}</View> : null}
      </View>
    </SafeAreaView>
  );
};

const styles = StyleSheet.create({
  brandHeader: {
    paddingHorizontal: authTokens.spacing.screenPadding,
    paddingVertical: 14,
    backgroundColor: authTokens.colors.background,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: authTokens.colors.dividerLine,
  },
  brandRow: {
    flexDirection: 'row',
    alignItems: 'center',
  },
  brandMark: {
    width: 46,
    height: 46,
    borderRadius: 12,
    backgroundColor: authTokens.colors.green,
    alignItems: 'center',
    justifyContent: 'center',
  },
  brandCopy: {
    marginLeft: 13,
  },
  brandName: {
    fontFamily: fontFamily.display,
    color: authTokens.colors.textPrimary,
    fontSize: 23,
    lineHeight: 27,
    fontWeight: '700',
    letterSpacing: -0.3,
  },
  brandTagline: {
    fontFamily: fontFamily.body,
    color: authTokens.colors.textSecondary,
    fontSize: 14,
    lineHeight: 18,
    marginTop: 2,
  },
  // --- White sign-in / quick-unlock layout ---
  page: {
    flex: 1,
    backgroundColor: mockupPalette.pageBg,
  },
  container: {
    flex: 1,
    width: '100%',
    maxWidth: 448,
    alignSelf: 'center',
    backgroundColor: mockupPalette.white,
    paddingHorizontal: 24,
    paddingTop: 8,
    paddingBottom: 28,
  },
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: 12,
  },
  backButton: {
    width: 40,
    height: 40,
    borderRadius: 9999,
    backgroundColor: mockupPalette.gray50,
    borderWidth: 1,
    borderColor: mockupPalette.gray200,
    alignItems: 'center',
    justifyContent: 'center',
  },
  brandPill: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
    borderRadius: 9999,
    backgroundColor: mockupPalette.gray50,
    borderWidth: 1,
    borderColor: mockupPalette.gray200,
    paddingHorizontal: 12,
    paddingVertical: 4,
  },
  brandCircle: {
    width: 28,
    height: 28,
    borderRadius: 9999,
    backgroundColor: mockupPalette.brandCircle,
    alignItems: 'center',
    justifyContent: 'center',
  },
  brandText: {
    fontFamily: fontFamily.label,
    color: mockupPalette.onSurface,
    fontSize: 13,
    fontWeight: '600',
    lineHeight: 18,
  },
  main: {
    flex: 1,
  },
  scroll: {
    flex: 1,
  },
  scrollContent: {
    flexGrow: 1,
    justifyContent: 'center',
    paddingVertical: 20,
  },
  welcome: {
    alignItems: 'center',
    textAlign: 'center',
    gap: 8,
    marginBottom: 24,
  },
  title: {
    fontFamily: fontFamily.headline,
    color: mockupPalette.onSurface,
    fontSize: 28,
    fontWeight: '700',
    lineHeight: 34,
    letterSpacing: -0.25,
  },
  subtitle: {
    fontFamily: fontFamily.body,
    color: mockupPalette.onSurfaceVariant,
    fontSize: 13,
    fontWeight: '400',
    lineHeight: 18,
    maxWidth: 320,
  },
  formArea: {
    gap: 24,
  },
  footer: {
    paddingTop: 8,
    alignItems: 'center',
    justifyContent: 'center',
    flexDirection: 'row',
  },
});

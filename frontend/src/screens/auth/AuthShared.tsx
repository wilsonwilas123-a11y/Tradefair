import React from 'react';
import { StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { Ionicons } from '@expo/vector-icons';
import Svg, { Circle, Path, Rect } from 'react-native-svg';
import { fontFamily, useTradeFairColors } from '@theme';
import { authTokens, useAuthTokens } from '@theme/auth-tokens';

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

interface FormBannerProps {
  tone: 'error' | 'success';
  title: string;
  message?: string;
}

/** Inline status message. Alert.alert is a no-op on web, so auth feedback must render in the form. */
export const FormBanner: React.FC<FormBannerProps> = ({ tone, title, message }) => {
  const tokens = useAuthTokens();
  const color = tone === 'error' ? tokens.colors.textError : tokens.colors.green;
  return (
    <View
      accessibilityRole="alert"
      accessibilityLiveRegion="polite"
      style={[styles.banner, { borderColor: color + '55', backgroundColor: color + '14' }]}
    >
      <Ionicons
        name={tone === 'error' ? 'alert-circle-outline' : 'checkmark-circle-outline'}
        size={18}
        color={color}
      />
      <View style={styles.bannerCopy}>
        <Text style={[styles.bannerTitle, { color }]}>{title}</Text>
        {message ? <Text style={[styles.bannerMessage, { color: tokens.colors.textPrimary }]}>{message}</Text> : null}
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

const styles = StyleSheet.create({
  banner: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: 10,
    borderWidth: 1,
    borderRadius: 12,
    paddingHorizontal: 14,
    paddingVertical: 12,
  },
  bannerCopy: { flex: 1, minWidth: 0, gap: 2 },
  bannerTitle: { fontFamily: fontFamily.body, fontSize: 14, lineHeight: 20, fontWeight: '700' },
  bannerMessage: { fontFamily: fontFamily.body, fontSize: 14, lineHeight: 20 },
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
});

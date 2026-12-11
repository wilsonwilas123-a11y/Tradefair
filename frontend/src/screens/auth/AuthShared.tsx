import React from 'react';
import { StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import Svg, { Circle, Path, Rect } from 'react-native-svg';
import { fontFamily } from '@theme';

export const authPalette = {
  ink: '#10221F',
  muted: '#5D6E68',
  green: '#005641',
  pale: '#F6F8F4',
  headerBg: '#F2F5F0',
  footerBg: '#F2F5F0',
  border: '#E0E7DF',
  line: '#D3DDD6',
  icon: '#5E706A',
  white: '#FFFFFF',
  badgeBg: '#D5EEE4',
  badgeText: '#2A6352',
  error: '#DC2626',
} as const;

/**
 * TradeFair mark — the Stall.
 * A market stall roof over a counter, with a mint coin above: stock, counter, trade.
 */
export const TradeFairMark: React.FC<{ size?: number }> = ({ size = 46 }) => (
  <View
    style={[
      styles.brandMark,
      { width: size, height: size, borderRadius: (size * 11) / 48 },
    ]}
  >
    <Svg width={size} height={size} viewBox="0 0 48 48" fill="none">
      <Circle cx={24} cy={8} r={2.7} fill="#A7F3D0" />
      <Path d="M10 22L24 11L38 22Z" fill="#FFFFFF" />
      <Rect x={13} y={25} width={22} height={2.6} rx={1.3} fill="#FFFFFF" />
      <Rect x={16} y={27.6} width={2.6} height={9} rx={1.3} fill="#FFFFFF" />
      <Rect x={29.4} y={27.6} width={2.6} height={9} rx={1.3} fill="#FFFFFF" />
    </Svg>
  </View>
);

interface AuthBrandHeaderProps {
  onLogoPress?: () => void;
}

export const AuthBrandHeader: React.FC<AuthBrandHeaderProps> = ({ onLogoPress }) => {
  const logoMark = <TradeFairMark />;

  return (
    <View style={styles.brandHeader}>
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
        <View style={styles.merchantBadge}>
          <Ionicons name="shield-checkmark" size={13} color={authPalette.green} />
          <Text style={styles.merchantText}>Merchant</Text>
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

const styles = StyleSheet.create({
  brandHeader: {
    minHeight: 82,
    paddingHorizontal: 24,
    paddingVertical: 14,
    justifyContent: 'center',
    backgroundColor: authPalette.headerBg,
    borderBottomWidth: 1,
    borderBottomColor: authPalette.border,
  },
  brandRow: {
    flexDirection: 'row',
    alignItems: 'center',
  },
  brandMark: {
    width: 46,
    height: 46,
    borderRadius: 12,
    backgroundColor: authPalette.green,
    alignItems: 'center',
    justifyContent: 'center',
  },
  brandCopy: {
    marginLeft: 13,
  },
  brandName: {
    fontFamily: fontFamily.display,
    color: authPalette.ink,
    fontSize: 23,
    lineHeight: 27,
    fontWeight: '700',
    letterSpacing: -0.3,
  },
  brandTagline: {
    fontFamily: fontFamily.body,
    color: authPalette.muted,
    fontSize: 14,
    lineHeight: 18,
    marginTop: 2,
  },
  merchantBadge: {
    marginLeft: 'auto',
    flexDirection: 'row',
    alignItems: 'center',
    gap: 5,
    backgroundColor: authPalette.badgeBg,
    borderRadius: 999,
    paddingHorizontal: 11,
    paddingVertical: 6,
  },
  merchantText: {
    fontFamily: fontFamily.label,
    color: authPalette.badgeText,
    fontSize: 12,
    fontWeight: '600',
  },
});

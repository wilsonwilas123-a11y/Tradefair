/**
 * TradeFair Typography Tokens
 *
 * Font family: Plus Jakarta Sans (Google Font via expo-font)
 * Weights: 400 Regular, 500 Medium, 600 SemiBold, 700 Bold
 *
 * Note: Load fonts via useFonts in App.tsx before rendering text.
 *
 * maxFontSizeMultiplier guidance (apply on Text components):
 * - Headers (display/headline): 1.15
 * - Titles: 1.15
 * - Body text: 1.2
 * - Labels/badges: 1.1
 * - Mono (tabular data): 1.15
 */

import { Platform, TextStyle } from 'react-native';

// Font families - Plus Jakarta Sans (loaded via expo-font)
export const fontFamily = {
  display: 'PlusJakartaSans_700Bold',
  headline: 'PlusJakartaSans_700Bold',
  title: 'PlusJakartaSans_600SemiBold',
  body: 'PlusJakartaSans_400Regular',
  label: 'PlusJakartaSans_600SemiBold',
  mono: Platform.select({
    ios: 'Courier',
    android: 'monospace',
    default: 'Courier',
  }),
} as const;

// Multiplier tokens for OS font scaling control (apply as Text prop)
export const maxFontSizeMultipliers = {
  displayLg: 1.15,
  displayLgMobile: 1.15,
  headlineLg: 1.15,
  headlineMd: 1.15,
  titleLg: 1.15,
  titleMd: 1.15,
  bodyLg: 1.2,
  bodyMd: 1.2,
  labelLg: 1.1,
  labelMd: 1.1,
  labelSm: 1.1,
  monoSm: 1.15,
  button: 1.15,
} as const;

// Typography styles (TextStyle objects for React Native)
// Sizes are base values - apply maxFontSizeMultiplier on Text components via prop
export const typography = {
  displayLg: {
    fontFamily: fontFamily.display,
    fontSize: 40,
    fontWeight: '700' as TextStyle['fontWeight'],
    lineHeight: 48,
    letterSpacing: -0.8,
  },
  displayLgMobile: {
    fontFamily: fontFamily.display,
    fontSize: 34,
    fontWeight: '700' as TextStyle['fontWeight'],
    lineHeight: 42,
    letterSpacing: -0.5,
  },
  headlineLg: {
    fontFamily: fontFamily.headline,
    fontSize: 32,
    fontWeight: '700' as TextStyle['fontWeight'],
    lineHeight: 40,
    letterSpacing: -0.6,
  },
  headlineMd: {
    fontFamily: fontFamily.headline,
    fontSize: 26,
    fontWeight: '700' as TextStyle['fontWeight'],
    lineHeight: 32,
    letterSpacing: -0.3,
  },
  titleLg: {
    fontFamily: fontFamily.title,
    fontSize: 20,
    fontWeight: '600' as TextStyle['fontWeight'],
    lineHeight: 28,
    letterSpacing: 0,
  },
  titleMd: {
    fontFamily: fontFamily.title,
    fontSize: 18,
    fontWeight: '600' as TextStyle['fontWeight'],
    lineHeight: 26,
    letterSpacing: 0,
  },
  bodyLg: {
    fontFamily: fontFamily.body,
    fontSize: 18,
    fontWeight: '400' as TextStyle['fontWeight'],
    lineHeight: 28,
    letterSpacing: 0,
  },
  bodyMd: {
    fontFamily: fontFamily.body,
    fontSize: 16,
    fontWeight: '400' as TextStyle['fontWeight'],
    lineHeight: 24,
    letterSpacing: 0,
  },
  labelLg: {
    fontFamily: fontFamily.label,
    fontSize: 16,
    fontWeight: '600' as TextStyle['fontWeight'],
    lineHeight: 22,
    letterSpacing: 0,
  },
  labelMd: {
    fontFamily: fontFamily.label,
    fontSize: 14,
    fontWeight: '600' as TextStyle['fontWeight'],
    lineHeight: 18,
    letterSpacing: 0,
  },
  labelSm: {
    fontFamily: fontFamily.label,
    fontSize: 13,
    fontWeight: '600' as TextStyle['fontWeight'],
    lineHeight: 16,
    letterSpacing: 0,
  },
  monoSm: {
    fontFamily: fontFamily.mono,
    fontSize: 14,
    fontWeight: '400' as TextStyle['fontWeight'],
    lineHeight: 20,
    letterSpacing: 0,
  },
} as const;

export type TypographyToken = keyof typeof typography;

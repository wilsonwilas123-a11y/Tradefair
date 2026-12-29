/**
 * Palettes aligned to the TradeFair Electric Green & Obsidian/White design system:
 * electric green primary (#00D96F / #43F688 / #006D35), deep forest obsidian dark
 * surfaces (#0E1511), crisp white light surfaces (#FFFFFF), citrus gold (#FDE400),
 * and coral-orange (#FC5B00) accents.
 */
const common = {
  brand: '#00D96F',
  gold: '#FDE400',
  coral: '#FC5B00',
  transparent: 'transparent',
  black: '#000000',
  white: '#FFFFFF',
};

export const lightColors = {
  ...common,
  primary: '#006D35',
  onPrimary: '#FFFFFF',
  primaryContainer: '#00D96F',
  onPrimaryContainer: '#00210B',
  secondary: '#6A5F00',
  onSecondary: '#FFFFFF',
  secondaryContainer: '#FDE400',
  onSecondaryContainer: '#201C00',
  tertiary: '#A73A00',
  onTertiary: '#FFFFFF',
  tertiaryContainer: '#FC5B00',
  onTertiaryContainer: '#370E00',
  background: '#FFFFFF',
  onBackground: '#111F14',
  surface: '#FFFFFF',
  surfaceDim: '#F3F4F6',
  surfaceBright: '#FFFFFF',
  field: '#FFFFFF',
  subtle: '#F9FAFB',
  divider: '#E5E7EB',
  surfaceContainerLowest: '#FFFFFF',
  surfaceContainerLow: '#F9FAFB',
  surfaceContainer: '#F3F4F6',
  surfaceContainerHigh: '#E5E7EB',
  surfaceContainerHighest: '#D1D5DB',
  onSurface: '#111F14',
  onSurfaceVariant: '#263428',
  outline: '#536254',
  outlineVariant: '#E5E7EB',
  inverseSurface: '#161D19',
  inverseOnSurface: '#EBF3EB',
  inversePrimary: '#43F688',
  success: '#00C564',
  onSuccess: '#00210B',
  warning: '#FDE400',
  onWarning: '#201C00',
  warningContainer: '#FEF3C7',
  onWarningContainer: '#78350F',
  error: '#BA1A1A',
  onError: '#FFFFFF',
  errorContainer: '#FFDAD6',
  onErrorContainer: '#93000A',
};

export const darkColors: typeof lightColors = {
  ...common,
  primary: '#43F688',
  onPrimary: '#003918',
  primaryContainer: '#00D96F',
  onPrimaryContainer: '#00210B',
  secondary: '#FDE400',
  onSecondary: '#201C00',
  secondaryContainer: '#FDE400',
  onSecondaryContainer: '#201C00',
  tertiary: '#FF8C5E',
  onTertiary: '#370E00',
  tertiaryContainer: '#FC5B00',
  onTertiaryContainer: '#370E00',
  background: '#0E1511',
  onBackground: '#EBF3EB',
  field: '#161D19',
  subtle: '#161D19',
  divider: '#3C4A3D',
  surface: '#0E1511',
  surfaceDim: '#09100C',
  surfaceBright: '#333B36',
  surfaceContainerLowest: '#09100C',
  surfaceContainerLow: '#161D19',
  surfaceContainer: '#1A211D',
  surfaceContainerHigh: '#242C27',
  surfaceContainerHighest: '#2F3632',
  onSurface: '#EBF3EB',
  onSurfaceVariant: '#BACBBA',
  outline: '#859585',
  outlineVariant: '#3C4A3D',
  inverseSurface: '#E5F5E3',
  inverseOnSurface: '#111F14',
  inversePrimary: '#006D35',
  success: '#00C564',
  onSuccess: '#00210B',
  warning: '#FDE400',
  onWarning: '#201C00',
  warningContainer: '#FEF3C7',
  onWarningContainer: '#78350F',
  error: '#FFB4AB',
  onError: '#690005',
  errorContainer: '#93000A',
  onErrorContainer: '#FFDAD6',
};

export type ColorToken = keyof typeof lightColors;
export type TradeFairColors = typeof lightColors;

export type ThemePreference = 'light' | 'dark' | 'system';
export const DEFAULT_THEME_PREFERENCE: ThemePreference = 'light';

export const colors = lightColors;

export function isThemePreference(value: unknown): value is ThemePreference {
  return value === 'light' || value === 'dark' || value === 'system';
}

export function resolveColors(
  preference: ThemePreference,
  systemIsDark: boolean,
): TradeFairColors {
  if (preference === 'dark') return darkColors;
  if (preference === 'system') return systemIsDark ? darkColors : lightColors;
  return lightColors;
}
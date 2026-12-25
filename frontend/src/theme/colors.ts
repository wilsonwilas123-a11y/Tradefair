const common = {
  brand: '#00D96F', gold: '#FDE400', coral: '#FC5B00',
  transparent: 'transparent', black: '#000000', white: '#FFFFFF',
};

export const lightColors = {
  ...common,
  primary: '#006D35', onPrimary: '#FFFFFF',
  primaryContainer: '#00D96F', onPrimaryContainer: '#00210B',
  secondary: '#6A5F00', onSecondary: '#FFFFFF',
  secondaryContainer: '#FDE400', onSecondaryContainer: '#201C00',
  tertiary: '#A73A00', onTertiary: '#FFFFFF',
  tertiaryContainer: '#FC5B00', onTertiaryContainer: '#370E00',
  background: '#FFFFFF', onBackground: '#111F14',
  surface: '#FFFFFF', surfaceDim: '#D6E7D5', surfaceBright: '#FFFFFF',
  field: '#F3F4F6', subtle: '#F9FAFB', divider: '#E5E7EB',
  surfaceContainerLowest: '#F5FFF2', surfaceContainerLow: '#D6E7D5',
  surfaceContainer: '#C4FFCC', surfaceContainerHigh: '#BACBBA',
  surfaceContainerHighest: '#9FAF9F', onSurface: '#111F14',
  onSurfaceVariant: '#263428', outline: '#536254', outlineVariant: '#9FAF9F',
  inverseSurface: '#161D19', inverseOnSurface: '#EBF3EB', inversePrimary: '#43F688',
  success: '#00C564', onSuccess: '#00210B',
  warning: '#6A5F00', onWarning: '#FFFFFF', warningContainer: '#FDE400',
  onWarningContainer: '#201C00', error: '#BA1A1A', onError: '#FFFFFF',
  errorContainer: '#FFDAD6', onErrorContainer: '#410002',
};

export const darkColors: typeof lightColors = {
  ...common,
  primary: '#43F688', onPrimary: '#003918',
  primaryContainer: '#00D96F', onPrimaryContainer: '#00210B',
  secondary: '#FDE400', onSecondary: '#201C00',
  secondaryContainer: '#FDE400', onSecondaryContainer: '#201C00',
  tertiary: '#FF8C5E', onTertiary: '#370E00',
  tertiaryContainer: '#FC5B00', onTertiaryContainer: '#370E00',
  background: '#0E1511', onBackground: '#EBF3EB',
  field: '#242C27', subtle: '#161D19', divider: '#3C4A3D',
  surface: '#0E1511', surfaceDim: '#09100C', surfaceBright: '#333B36',
  surfaceContainerLowest: '#09100C', surfaceContainerLow: '#161D19',
  surfaceContainer: '#1A211D', surfaceContainerHigh: '#242C27',
  surfaceContainerHighest: '#2F3632', onSurface: '#EBF3EB',
  onSurfaceVariant: '#BACBBA', outline: '#859585', outlineVariant: '#3C4A3D',
  inverseSurface: '#E5F5E3', inverseOnSurface: '#111F14', inversePrimary: '#006D35',
  success: '#00C564', onSuccess: '#00210B',
  warning: '#FDE400', onWarning: '#201C00', warningContainer: '#FDE400',
  onWarningContainer: '#201C00', error: '#FFB4AB', onError: '#690005',
  errorContainer: '#93000A', onErrorContainer: '#FFDAD6',
};

export type ColorToken = keyof typeof lightColors;
export type TradeFairColors = typeof lightColors;

/**
 * Which palette the app opens in. White (light) is the default — the Stitch
 * white-variant screens are the product's primary surface, and a phone set to
 * dark mode by its OS should not silently re-skin the whole marketplace. Dark
 * and System remain explicit choices the trader can make in Buyer Settings.
 */
export type ThemePreference = 'light' | 'dark' | 'system';
export const DEFAULT_THEME_PREFERENCE: ThemePreference = 'light';

/** The static alias stays the light palette: with white as the default, the
 *  screens that still import it render the default theme correctly. New code
 *  should use `useTradeFairColors()` so an explicit Dark/System choice applies. */
export const colors = lightColors;

export function isThemePreference(value: unknown): value is ThemePreference {
  return value === 'light' || value === 'dark' || value === 'system';
}

/** Pure resolution, split out so the default can be unit-tested without a device. */
export function resolveColors(
  preference: ThemePreference,
  systemIsDark: boolean,
): TradeFairColors {
  if (preference === 'dark') return darkColors;
  if (preference === 'system') return systemIsDark ? darkColors : lightColors;
  return lightColors;
}

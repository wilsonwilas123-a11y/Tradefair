/**
 * Palettes aligned to the Stitch design system export
 * (design/stitch_tradefair_platform_ui_ux_system_latest/.../tradefair_design_system.md):
 * deep emerald primary, deep charcoal text, warm amber accents, soft-mint
 * surfaces. Keys the app invented beyond the Stitch tokens (field, subtle,
 * divider, warning, brand/gold/coral aliases) map to the nearest Stitch
 * values. Typography still uses the installed fonts, not Stitch's
 * Wix Madefor Display / Instrument Sans — see docs notes in the beta PR.
 */
const common = {
  brand: '#005F37', gold: '#B45309', coral: '#8B363D',
  transparent: 'transparent', black: '#000000', white: '#FFFFFF',
};

export const lightColors = {
  ...common,
  primary: '#005F37', onPrimary: '#FFFFFF',
  primaryContainer: '#0F7A4A', onPrimaryContainer: '#FFFFFF',
  secondary: '#44664F', onSecondary: '#FFFFFF',
  secondaryContainer: '#E8F4E8', onSecondaryContainer: '#143521',
  tertiary: '#8B363D', onTertiary: '#FFFFFF',
  tertiaryContainer: '#FFE6E6', onTertiaryContainer: '#5F131E',
  background: '#FFFFFF', onBackground: '#181D19',
  surface: '#FFFFFF', surfaceDim: '#EDF2EB', surfaceBright: '#FFFFFF',
  field: '#FFFFFF', subtle: '#F2F8F4', divider: '#D5DDD6',
  surfaceContainerLowest: '#FFFFFF', surfaceContainerLow: '#F3F8F4',
  surfaceContainer: '#EAEFE8', surfaceContainerHigh: '#E2E8E1',
  surfaceContainerHighest: '#D8DFD7', onSurface: '#181D19',
  onSurfaceVariant: '#4B544D', outline: '#6F7A70', outlineVariant: '#D5DDD6',
  inverseSurface: '#181D19', inverseOnSurface: '#F3F8F4', inversePrimary: '#7CD9A0',
  success: '#0F7A4A', onSuccess: '#FFFFFF',
  warning: '#B45309', onWarning: '#FFFFFF', warningContainer: '#FEF3C7',
  onWarningContainer: '#78350F', error: '#BA1A1A', onError: '#FFFFFF',
  errorContainer: '#FFDAD6', onErrorContainer: '#93000A',
};

export const darkColors: typeof lightColors = {
  ...common,
  primary: '#7CD9A0', onPrimary: '#00391F',
  primaryContainer: '#0F7A4A', onPrimaryContainer: '#FFFFFF',
  secondary: '#AACFB4', onSecondary: '#153723',
  secondaryContainer: '#2C4E39', onSecondaryContainer: '#D4FADD',
  tertiary: '#FFB3B5', onTertiary: '#5F131E',
  tertiaryContainer: '#AA4D54', onTertiaryContainer: '#FFE6E6',
  background: '#101511', onBackground: '#DFE4DD',
  field: '#262B27', subtle: '#181D19', divider: '#3F4941',
  surface: '#101511', surfaceDim: '#0A0F0C', surfaceBright: '#262B27',
  surfaceContainerLowest: '#0A0F0C', surfaceContainerLow: '#181D19',
  surfaceContainer: '#1C211D', surfaceContainerHigh: '#262B27',
  surfaceContainerHighest: '#313632', onSurface: '#DFE4DD',
  onSurfaceVariant: '#BECABE', outline: '#88948A', outlineVariant: '#3F4941',
  inverseSurface: '#DFE4DD', inverseOnSurface: '#181D19', inversePrimary: '#005F37',
  success: '#7CD9A0', onSuccess: '#00391F',
  warning: '#F5B544', onWarning: '#3B2503', warningContainer: '#FEF3C7',
  onWarningContainer: '#78350F', error: '#FFB4AB', onError: '#690005',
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

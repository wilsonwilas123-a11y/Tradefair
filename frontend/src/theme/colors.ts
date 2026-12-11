/**
 * TradeFair Color Tokens
 *
 * Mobile-first fintech design system for Nigerian & African SME commerce.
 * Platform: React Native (Android & iOS)
 * Theme: Strict light mode only
 */

export const colors = {
  // Primary (Emerald Green)
  primary: '#005641',
  onPrimary: '#FFFFFF',
  primaryContainer: '#D5EEE4',
  onPrimaryContainer: '#005641',

  // Surface (Pure White & Soft Neutrals)
  surface: '#FFFFFF',
  onSurface: '#0F172A',
  surfaceContainerLow: '#F8FAFC',
  surfaceContainer: '#F1F5F9',
  surfaceContainerHigh: '#E2E8F0',
  onSurfaceVariant: '#64748B',

  // Outline
  outline: '#94A3B8',
  outlineVariant: '#E2E8F0',

  // Warning (Amber - for low stock, upcoming due dates)
  warning: '#D97706',
  onWarning: '#0F172A',
  warningContainer: '#FEF3C7',
  onWarningContainer: '#78350F',

  // Error (Red - for overdue debts)
  error: '#DC2626',
  onError: '#FFFFFF',
  errorContainer: '#FEE2E2',
  onErrorContainer: '#991B1B',

  // Transparent variants (for overlays, dividers)
  transparent: 'transparent',
  black: '#000000',
  white: '#FFFFFF',
} as const;

export type ColorToken = keyof typeof colors;

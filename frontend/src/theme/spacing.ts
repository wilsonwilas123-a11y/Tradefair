/**
 * TradeFair Spacing Tokens
 *
 * Consistent spacing scale for layouts, gutters, and padding
 */

export const spacing = {
  gutterXs: 4,
  gutterSm: 8,
  gutterMd: 16,
  gutterLg: 24,
  gutterXl: 32,
  section: 40,
  pageMargin: 16,
} as const;

// Touch target sizes (minimum 44pt for iOS, 48dp for Android)
export const touchTarget = {
  minHeight: 44,
  recommended: 48,
} as const;

export type SpacingToken = keyof typeof spacing;

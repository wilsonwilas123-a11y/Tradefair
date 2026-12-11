/**
 * TradeFair Border Radius Tokens
 *
 * Rounded corners for buttons, cards, chips, and containers
 */

export const borderRadius = {
  sm: 8,
  default: 12,
  md: 12,
  lg: 16,
  xl: 24,
  full: 9999,
} as const;

export type BorderRadiusToken = keyof typeof borderRadius;

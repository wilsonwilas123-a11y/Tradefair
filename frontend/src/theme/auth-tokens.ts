import { useMemo } from 'react';
import { lightColors } from './colors';
import { useTradeFairColors } from './ThemePreference';

function authColors(c: typeof lightColors) {
  return {
    background: c.background, surface: c.surface, field: c.field, border: c.divider,
    borderFocus: c.primary, borderError: c.error, textPrimary: c.onSurface,
    textSecondary: c.onSurfaceVariant, textHint: c.onSurfaceVariant, textError: c.error,
    textLink: c.primary, buttonPrimary: c.primaryContainer, buttonPrimaryText: c.onPrimaryContainer,
    buttonSecondaryBorder: c.divider, buttonSecondaryBg: c.surface,
    buttonSecondaryText: c.onSurface, checkboxBg: c.surface, checkboxBorder: c.outlineVariant,
    checkboxCheckedBg: c.primary, checkboxCheckedBorder: c.primary, checkboxIcon: c.onPrimary,
    dividerLine: c.divider, dividerText: c.onSurfaceVariant, footerBg: c.surface,
    footerBorder: c.divider, icon: c.onSurfaceVariant, errorBg: c.errorContainer, green: c.primary,
  };
}

/**
 * TradeFair Auth Design Tokens
 *
 * Single source of truth for auth screen design tokens.
 * Pure light mode, Nigerian fintech palette.
 *
 * Exact values per design spec:
 * docs/superpowers/specs/2026-12-12-auth-screens-overhaul-design.md
 */

export const authTokens = {
  colors: authColors(lightColors),
  spacing: {
    screenPadding: 20,
    fieldGap: 16,
    sectionGap: 24,
    footerHeight: 66,
    headerHeight: 56,
  },
  radius: {
    field: 12,
    button: 12,
    checkbox: 4,
    pill: 9,
  },
  typography: {
    display: { fontSize: 31, lineHeight: 39, weight: '700', letterSpacing: -0.6 },
    headline: { fontSize: 15, lineHeight: 22, weight: '700' },
    body: { fontSize: 13, lineHeight: 21, weight: '400' },
    label: { fontSize: 13, lineHeight: 18, weight: '600' },
    labelSm: { fontSize: 11, lineHeight: 17, weight: '400' },
  },
  motion: {
    entranceStagger: 60,
    shakeDuration: 300,
    pulseDuration: 400,
    fadeDuration: 200,
    pressScale: 0.98,
  },
  touchTarget: 48,
} as const;

export type AuthTokens = typeof authTokens;

export function useAuthTokens(): AuthTokens {
  const colors = useTradeFairColors();
  return useMemo(() => ({ ...authTokens, colors: authColors(colors) }), [colors]);
}

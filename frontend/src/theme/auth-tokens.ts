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
  colors: {
    background: '#FFFFFF',
    surface: '#FFFFFF',
    border: '#E0E7DF',
    borderFocus: '#005641',
    borderError: '#DC2626',
    textPrimary: '#10221F',
    textSecondary: '#5D6E68',
    textHint: '#5D6E68',
    textError: '#DC2626',
    textLink: '#005641',
    buttonPrimary: '#005641',
    buttonPrimaryText: '#FFFFFF',
    buttonSecondaryBorder: '#E0E7DF',
    buttonSecondaryBg: '#FFFFFF',
    buttonSecondaryText: '#111814',
    checkboxBg: '#FFFFFF',
    checkboxBorder: '#D3DDD6',
    checkboxCheckedBg: '#005641',
    checkboxCheckedBorder: '#005641',
    checkboxIcon: '#FFFFFF',
    dividerLine: '#D3DDD6',
    dividerText: '#5D6E68',
    footerBg: '#FFFFFF',
    footerBorder: '#E0E7DF',
    icon: '#5E706A',
    errorBg: '#FEF2F2',
    green: '#005641',
  },
  spacing: {
    screenPadding: 24,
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
    label: { fontSize: 12, lineHeight: 17, weight: '600' },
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
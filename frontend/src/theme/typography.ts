import { Platform, type TextStyle } from 'react-native';

// Stitch specifies Rubik for headings and Fira Code for numbers.
// Use the bundled Jakarta and native monospace faces until those fonts are installed.
export const stitchFontFamilies = { heading: 'Rubik', body: 'Plus Jakarta Sans', mono: 'Fira Code' } as const;
export const fontFamily = {
  display: 'PlusJakartaSans_700Bold', headline: 'PlusJakartaSans_700Bold',
  title: 'PlusJakartaSans_600SemiBold', body: 'PlusJakartaSans_400Regular',
  label: 'PlusJakartaSans_600SemiBold',
  mono: Platform.select({ ios: 'Courier', android: 'monospace', default: 'Courier' }),
} as const;

export const maxFontSizeMultipliers = {
  displayLg: 1.15, displayLgMobile: 1.15, headlineLg: 1.15, headlineMd: 1.15,
  titleLg: 1.15, titleMd: 1.15, bodyLg: 1.2, bodyMd: 1.2,
  labelLg: 1.1, labelMd: 1.1, labelSm: 1.1, monoSm: 1.15, button: 1.15,
} as const;

const text = (fontFamily: string | undefined, fontSize: number, lineHeight: number,
  fontWeight: TextStyle['fontWeight'], letterSpacing = 0): TextStyle => ({
  fontFamily, fontSize, lineHeight, fontWeight, letterSpacing,
});

export const typography = {
  displayLg: text(fontFamily.display, 38, 42, '700', -0.5),
  displayLgMobile: text(fontFamily.display, 30, 34, '700', -0.3),
  headlineLg: text(fontFamily.headline, 28, 34, '700', -0.25),
  headlineMd: text(fontFamily.headline, 22, 28, '700', -0.15),
  titleLg: text(fontFamily.headline, 19, 24, '600'),
  titleMd: text(fontFamily.title, 16, 22, '600'),
  bodyLg: text(fontFamily.body, 16, 24, '400'),
  bodyMd: text(fontFamily.body, 15, 22, '400'),
  bodySm: text(fontFamily.body, 13, 18, '400'),
  labelLg: text(fontFamily.label, 15, 20, '600'),
  labelMd: text(fontFamily.label, 13, 18, '600', 0.1),
  labelSm: text(fontFamily.label, 12, 16, '600', 0.2),
  monoSm: { ...text(fontFamily.mono, 12, 16, '500'), fontVariant: ['tabular-nums'] },
} satisfies Record<string, TextStyle>;

export type TypographyToken = keyof typeof typography;

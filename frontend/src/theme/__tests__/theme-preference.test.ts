import {
  DEFAULT_THEME_PREFERENCE,
  darkColors,
  isThemePreference,
  lightColors,
  resolveColors,
} from '../colors';

describe('theme preference resolution (Stitch: white is the product default)', () => {
  it('defaults to light, whatever the OS colour scheme is', () => {
    expect(DEFAULT_THEME_PREFERENCE).toBe('light');
    expect(resolveColors(DEFAULT_THEME_PREFERENCE, true)).toBe(lightColors);
    expect(resolveColors(DEFAULT_THEME_PREFERENCE, false)).toBe(lightColors);
  });

  it('honours an explicit dark choice', () => {
    expect(resolveColors('dark', false)).toBe(darkColors);
    expect(resolveColors('dark', true)).toBe(darkColors);
  });

  it('only follows the system scheme when the trader chose System', () => {
    expect(resolveColors('system', true)).toBe(darkColors);
    expect(resolveColors('system', false)).toBe(lightColors);
  });

  it('accepts only the three stored preference values', () => {
    expect(isThemePreference('light')).toBe(true);
    expect(isThemePreference('dark')).toBe(true);
    expect(isThemePreference('system')).toBe(true);
    expect(isThemePreference('neon')).toBe(false);
    expect(isThemePreference(null)).toBe(false);
    expect(isThemePreference(undefined)).toBe(false);
  });
});

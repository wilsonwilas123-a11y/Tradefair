import { authTokens } from '../auth-tokens';

test('authTokens exports all required token categories', () => {
  expect(authTokens).toHaveProperty('colors');
  expect(authTokens).toHaveProperty('spacing');
  expect(authTokens).toHaveProperty('radius');
  expect(authTokens).toHaveProperty('typography');
  expect(authTokens).toHaveProperty('motion');
  expect(authTokens).toHaveProperty('touchTarget');
});

test('colors.background is pure white', () => {
  expect(authTokens.colors.background).toBe('#FFFFFF');
  expect(authTokens.colors.surface).toBe('#FFFFFF');
  expect(authTokens.colors.footerBg).toBe('#FFFFFF');
});

test('spacing.touchTarget is at least 48', () => {
  expect(authTokens.touchTarget).toBeGreaterThanOrEqual(48);
});

test('motion values are positive numbers', () => {
  expect(authTokens.motion.entranceStagger).toBeGreaterThan(0);
  expect(authTokens.motion.shakeDuration).toBeGreaterThan(0);
  expect(authTokens.motion.pulseDuration).toBeGreaterThan(0);
  expect(authTokens.motion.fadeDuration).toBeGreaterThan(0);
  expect(authTokens.motion.pressScale).toBeLessThan(1);
  expect(authTokens.motion.pressScale).toBeGreaterThan(0);
});
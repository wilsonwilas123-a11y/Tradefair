/**
 * ESLint 8 config for the TradeFair React Native frontend.
 * The `lint` script (`eslint . --ext .js,.jsx,.ts,.tsx`) previously failed with
 * "ESLint couldn't find a configuration file" because no config was committed.
 */
module.exports = {
  root: true,
  extends: '@react-native',
  parser: '@typescript-eslint/parser',
  plugins: ['@typescript-eslint'],
  rules: {
    // Keep existing code compiling: warn rather than hard-fail on these.
    'react-native/no-inline-styles': 'warn',
    '@typescript-eslint/no-shadow': 'warn',
    '@typescript-eslint/no-unused-vars': 'warn',
  },
};

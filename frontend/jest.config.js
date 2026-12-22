/**
 * Jest previously discovered `src/theme/__tests__/jest-globals.d.ts` as a test
 * suite and failed with "Your test suite must contain at least one test".
 * Type-declaration files are now excluded from test discovery.
 */

/**
 * React Native 0.88 ships `index.js` as an ES module. Jest's default
 * `transformIgnorePatterns` skips everything under node_modules, so any test
 * that transitively imports react-native -- here, `src/theme/colors.ts` calling
 * `useColorScheme` -- failed before running a single assertion with
 * "Must use import to load ES Module". `babel.config.js` already runs
 * babel-preset-expo, so the fix is to let that transform reach the untranspiled
 * packages instead of excluding them.
 *
 * The `.*` inside the lookahead is deliberate: pnpm nests real paths as
 * `node_modules/.pnpm/react-native@0.88.2/node_modules/react-native/index.js`,
 * and a pattern anchored straight to the package name matches the outer
 * `node_modules/` first, silently leaving the file untransformed in CI while it
 * still passed on a flat npm tree. Testing the whole remainder of the path is
 * what keeps both layouts behaving the same.
 */
const UNTRANSPILED = [
  'react-native',
  '@react-native(-community)?',
  '@react-native-async-storage',
  '@react-native-community',
  'react-navigation',
  '@react-navigation',
  'expo(nent)?',
  '@expo(nent)?',
  '@expo-google-fonts',
  'babel-preset-expo',
  // `@noble/hashes` v2 is `type: module` with no CommonJS build (checked in
  // node_modules/@noble/hashes/package.json: "type": "module", no "main" CJS target). Metro bundles it
  // happily; Jest under CommonJS cannot `require` it at all — it failed the session-lock suite with
  // "Must use import to load ES Module" before running a single assertion. Same fix and same reasoning
  // as react-native above: let the existing babel transform reach it.
  '@noble',
].join('|');

module.exports = {
  testPathIgnorePatterns: ['/node_modules/', '\\.d\\.ts$'],
  setupFiles: ['<rootDir>/jest.setup.js'],
  transformIgnorePatterns: [`/node_modules/(?!.*(${UNTRANSPILED}))`],
};

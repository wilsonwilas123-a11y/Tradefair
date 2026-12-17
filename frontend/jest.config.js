/**
 * Jest previously discovered `src/theme/__tests__/jest-globals.d.ts` as a test
 * suite and failed with "Your test suite must contain at least one test".
 * Type-declaration files are now excluded from test discovery.
 */
module.exports = {
  testPathIgnorePatterns: ['/node_modules/', '\\.d\\.ts$'],
};

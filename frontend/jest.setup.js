/**
 * Globals React Native expects but the bare `jest-environment-node` does not
 * provide. Normally `jest-expo` injects these; that preset is not a dependency
 * of this project, and adding one just to run three assertions is not worth a
 * lockfile change, so the two RN needs are declared here instead.
 *
 * `__DEV__` is read at module scope by react-native/index.js, so without it the
 * whole react-native import throws ReferenceError and every suite that touches a
 * themed file fails to run rather than failing an assertion.
 */

global.__DEV__ = true;

// expo-constants (like react-native) needs native modules the node
// environment lacks; suites that import utils/deviceSignals (via
// services/api) would otherwise fail to load entirely. Mirrors the
// mock attestation.test.ts already declares locally.
jest.mock('expo-constants', () => ({
  __esModule: true,
  default: { deviceName: 'Test Phone' },
}));

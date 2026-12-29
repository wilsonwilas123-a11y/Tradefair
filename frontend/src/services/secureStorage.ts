import * as SecureStore from 'expo-secure-store';
import { Platform } from 'react-native';

/**
 * Secure storage with a web fallback.
 *
 * `expo-secure-store` is a native-only module (iOS Keychain / Android
 * Keystore). On web its native binding is an empty object, so every call
 * throws `TypeError: ... is not a function` — which would break every auth
 * request in a browser. Fall back to `localStorage` on web so the app is
 * testable there. On native devices tokens and signing keys still live only
 * in SecureStore, never in AsyncStorage.
 *
 * `Platform?.OS` (optional chaining) keeps the module loadable in the bare
 * node test environment, where `Platform` is undefined: it then resolves to
 * the native path, which the tests fake with an in-memory SecureStore.
 */
const IS_WEB = Platform?.OS === 'web';
const PREFIX = 'tf:';

export async function getItemAsync(key: string): Promise<string | null> {
  if (IS_WEB) {
    try {
      return localStorage.getItem(PREFIX + key);
    } catch {
      return null;
    }
  }
  return SecureStore.getItemAsync(key);
}

export async function setItemAsync(key: string, value: string): Promise<void> {
  if (IS_WEB) {
    try {
      localStorage.setItem(PREFIX + key, value);
    } catch {
      // Storage full or blocked — non-fatal for a dev/web session.
    }
    return;
  }
  return SecureStore.setItemAsync(key, value);
}

export async function deleteItemAsync(key: string): Promise<void> {
  if (IS_WEB) {
    try {
      localStorage.removeItem(PREFIX + key);
    } catch {
      // ignore
    }
    return;
  }
  return SecureStore.deleteItemAsync(key);
}

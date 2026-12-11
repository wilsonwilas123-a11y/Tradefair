/**
 * TradeFair Platform Detection & Utilities
 *
 * React Native platform-specific helpers
 */

import { Platform as RNPlatform } from 'react-native';
import type { Platform } from '../types/design-system.types';

/**
 * Get the current platform
 */
export function getPlatform(): Platform {
  return RNPlatform.OS as Platform;
}

/**
 * Check if running on Android
 */
export function isAndroid(): boolean {
  return RNPlatform.OS === 'android';
}

/**
 * Check if running on iOS
 */
export function isIOS(): boolean {
  return RNPlatform.OS === 'ios';
}

/**
 * Platform-specific value selector
 * @example
 * const borderRadius = platformSelect({
 *   android: 8,
 *   ios: 16,
 * });
 */
export function platformSelect<T>(values: { android: T; ios: T }): T {
  return RNPlatform.select(values) as T;
}

/**
 * Get platform-specific style value
 * More flexible than platformSelect
 * @example
 * const shadow = platformStyle(
 *   { shadowOffset: { width: 0, height: 2 } }, // iOS
 *   { elevation: 4 } // Android
 * );
 */
export function platformStyle<T>(iosStyle: T, androidStyle: T): T {
  return RNPlatform.select({
    ios: iosStyle,
    android: androidStyle,
  }) as T;
}

/**
 * Get Android API level (if available)
 */
export function getAndroidAPILevel(): number | null {
  if (isAndroid()) {
    const version = Number(RNPlatform.Version);
    return Number.isFinite(version) ? version : null;
  }
  return null;
}

/**
 * Check if Android version is at least specified level
 */
export function isAndroidVersionAtLeast(apiLevel: number): boolean {
  const currentLevel = getAndroidAPILevel();
  return currentLevel !== null && currentLevel >= apiLevel;
}

/**
 * Get iOS version (if available)
 */
export function getIOSVersion(): string | null {
  if (isIOS()) {
    return String(RNPlatform.Version || '') || null;
  }
  return null;
}

/**
 * Check if iOS version is at least specified version
 */
export function isIOSVersionAtLeast(majorVersion: number): boolean {
  const version = getIOSVersion();
  if (!version) return false;

  const major = typeof version === 'string' ? parseInt(version.split('.')[0], 10) : version;
  return major >= majorVersion;
}

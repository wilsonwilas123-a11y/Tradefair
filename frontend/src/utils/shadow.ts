/**
 * TradeFair Shadow Utilities
 *
 * Platform-specific shadow/elevation helpers for React Native
 * iOS uses shadow properties, Android uses elevation
 */

import { Platform, ViewStyle } from 'react-native';

export interface ShadowConfig {
  elevation: number;
  shadowColor?: string;
  shadowOffset?: { width: number; height: number };
  shadowOpacity?: number;
  shadowRadius?: number;
}

/**
 * Generate platform-specific shadow styles
 *
 * @example
 * const cardShadow = createShadow(2);
 * <View style={[styles.card, cardShadow]} />
 */
export function createShadow(
  elevation: number = 1,
  shadowColor: string = '#000000'
): ViewStyle {
  if (Platform.OS === 'android') {
    return {
      elevation,
    };
  }

  // iOS shadow based on elevation level
  const shadowConfig: Record<number, ShadowConfig> = {
    1: {
      elevation: 1,
      shadowColor,
      shadowOffset: { width: 0, height: 1 },
      shadowOpacity: 0.18,
      shadowRadius: 1.0,
    },
    2: {
      elevation: 2,
      shadowColor,
      shadowOffset: { width: 0, height: 1 },
      shadowOpacity: 0.2,
      shadowRadius: 1.41,
    },
    3: {
      elevation: 3,
      shadowColor,
      shadowOffset: { width: 0, height: 1 },
      shadowOpacity: 0.22,
      shadowRadius: 2.22,
    },
    4: {
      elevation: 4,
      shadowColor,
      shadowOffset: { width: 0, height: 2 },
      shadowOpacity: 0.23,
      shadowRadius: 2.62,
    },
    8: {
      elevation: 8,
      shadowColor,
      shadowOffset: { width: 0, height: 4 },
      shadowOpacity: 0.3,
      shadowRadius: 4.65,
    },
  };

  const config = shadowConfig[elevation] || shadowConfig[2];

  return {
    shadowColor: config.shadowColor,
    shadowOffset: config.shadowOffset,
    shadowOpacity: config.shadowOpacity,
    shadowRadius: config.shadowRadius,
  };
}

/**
 * Predefined shadow presets
 */
export const shadows = {
  none: {},
  sm: createShadow(1),
  md: createShadow(2),
  lg: createShadow(4),
  xl: createShadow(8),
} as const;

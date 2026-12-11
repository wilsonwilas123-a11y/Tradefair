/**
 * TradeFair Motion & Animation Tokens
 *
 * Duration values in milliseconds for React Native Animated API
 */

export const motion = {
  stateChange: {
    duration: 120,
    delay: 0,
    // Easing can be imported from react-native: Easing.out(Easing.ease)
  },
  surfaceEnter: {
    duration: 220,
    delay: 0,
    // Easing: Easing.bezier(0.2, 0, 0, 1)
  },
} as const;

export type MotionToken = keyof typeof motion;

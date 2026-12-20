/**
 * TradeFair Motion & Animation Tokens
 *
 * Duration values in milliseconds for React Native Animated API
 */

export const motion = {
  stateChange: {
    duration: 150,
    delay: 0,
    // Easing can be imported from react-native: Easing.out(Easing.ease)
  },
  surfaceEnter: {
    duration: 260,
    delay: 0,
    // Easing: Easing.bezier(0.2, 0, 0, 1)
  },
  surfaceExit: { duration: 180, delay: 0 },
} as const;

export type MotionToken = keyof typeof motion;

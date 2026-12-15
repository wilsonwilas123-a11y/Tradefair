/**
 * TradeFair Design System Theme
 *
 * Complete design system export for React Native
 */

import { colors } from './colors';
import { spacing, touchTarget } from './spacing';
import { typography, fontFamily, maxFontSizeMultipliers } from './typography';
import { borderRadius } from './radius';
import { motion } from './motion';

export const theme = {
  colors,
  spacing,
  touchTarget,
  typography,
  fontFamily,
  borderRadius,
  motion,
  maxFontSizeMultipliers,
} as const;

export { colors } from './colors';
export { spacing, touchTarget } from './spacing';
export { typography, fontFamily, maxFontSizeMultipliers } from './typography';
export { borderRadius } from './radius';
export { motion } from './motion';

export type Theme = typeof theme;

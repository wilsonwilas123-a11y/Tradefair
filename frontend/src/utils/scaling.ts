/**
 * TradeFair Responsive Scaling Hook
 *
 * Reactive scaling using useWindowDimensions() to handle rotation, split-screen,
 * and window updates. Anti-magnification: never inflate standard phones (>= 375dp)
 * beyond 1.0-1.05x. Scale down on compact phones (< 360dp).
 *
 * - Width drives horizontal metrics (gutters, columns, radius).
 * - Height drives vertical metrics and type, so short/landscape screens shrink
 *   text instead of enlarging it.
 */

import { useWindowDimensions, PixelRatio } from 'react-native';

const DESIGN_WIDTH = 375;
const DESIGN_HEIGHT = 812;

function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

/**
 * Responsive scaling hook using reactive window dimensions.
 * Returns scale functions that update on rotation, split-screen, and window changes.
 */
export function useResponsive() {
  const { width: windowWidth, height: windowHeight } = useWindowDimensions();

  // Anti-magnification: cap upward scaling at 1.05 for phones >= 375dp
  // Only scale down on compact phones (< 360dp)
  const widthFactor = clamp(windowWidth / DESIGN_WIDTH, 0.8, 1.05);
  const heightFactor = clamp(windowHeight / DESIGN_HEIGHT, 0.75, 1.05);

  /** Scale a horizontal size (gutters, columns, radius). */
  function scale(size: number): number {
    return Math.round(size * widthFactor);
  }

  /** Scale a vertical size (vertical spacing, min heights). */
  function verticalScale(size: number): number {
    return Math.round(size * heightFactor);
  }

  /**
   * Scale a font size with dampened OS fontScale.
   * Caps multiplier at 1.2 to prevent blowup on accessibility font settings.
   */
  function scaleFont(size: number): number {
    const osFontScale = PixelRatio.getFontScale();
    const dampedFontScale = clamp(osFontScale, 0.9, 1.2);
    const damped = 1 + (heightFactor - 1) * 0.6;
    return Math.round(size * damped * dampedFontScale);
  }

  /**
   * Scale factor for fixed-size artwork — only shrinks, never grows past 100%.
   * Prevents icons and illustrations from looking magnified on large phones.
   */
  function artworkScale(): number {
    return clamp(Math.min(widthFactor, heightFactor), 0.7, 1);
  }

  return {
    scale,
    verticalScale,
    scaleFont,
    artworkScale,
    widthFactor,
    heightFactor,
    windowWidth,
    windowHeight,
  };
}

/**
 * Get maxFontSizeMultiplier for Text/TextInput components.
 * Use this to cap OS font scaling on specific elements.
 */
export function getMaxFontSizeMultiplier(variant: 'body' | 'button' | 'header' | 'badge' | 'input'): number {
  switch (variant) {
    case 'body':
      return 1.2;
    case 'button':
      return 1.15;
    case 'header':
      return 1.15;
    case 'badge':
      return 1.1;
    case 'input':
      return 1.2;
    default:
      return 1.2;
  }
}

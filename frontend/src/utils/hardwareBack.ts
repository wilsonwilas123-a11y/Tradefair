/**
 * Decision logic for the Android hardware back button, kept pure so the
 * policy is unit-testable without a device.
 *
 * Policy:
 * - Somewhere to go back to → navigate back (the default app behaviour,
 *   handled here so root screens get the double-press treatment below).
 * - At the root screen → first press warns ("Press back again to exit"),
 *   a second press within the window exits the app. One accidental press
 *   never dumps the user out of TradeFair.
 *
 * Screen-level handlers (e.g. closing a preview) and Modal
 * `onRequestClose` still take precedence: React Native invokes
 * BackHandler listeners most-recently-added first, and components mount
 * after the App-level listener. iOS has no hardware button; the swipe
 * gesture (`gestureEnabled`) covers it there.
 */

export const DOUBLE_BACK_EXIT_WINDOW_MS = 2500;

export type BackAction = 'go_back' | 'confirm_exit' | 'exit';

export interface BackDecisionInput {
  canGoBack: boolean;
  now: number;
  lastRootPressAt: number | null;
  windowMs?: number;
}

export function resolveBackAction(input: BackDecisionInput): {
  action: BackAction;
  lastRootPressAt: number | null;
} {
  if (input.canGoBack) {
    return { action: 'go_back', lastRootPressAt: null };
  }
  const windowMs = input.windowMs ?? DOUBLE_BACK_EXIT_WINDOW_MS;
  if (input.lastRootPressAt !== null && input.now - input.lastRootPressAt <= windowMs) {
    return { action: 'exit', lastRootPressAt: input.now };
  }
  return { action: 'confirm_exit', lastRootPressAt: input.now };
}

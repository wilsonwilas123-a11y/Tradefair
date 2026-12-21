export type RootStage = 'signedOut' | 'verifying' | 'joining' | 'setup' | 'workspace';

export interface RootStageState {
  isAuthenticated: boolean;
  hasBusiness: boolean;
  joinIntent: boolean;
  phoneVerified: boolean;
}

/**
 * Which set of screens is registered. React Navigation moves to the first
 * registered screen when the current one disappears, so no imperative
 * navigation (and no `initialRouteName`, which is only read at mount) is needed.
 *
 * `phoneVerified` sits ahead of `setup` and `workspace` on purpose. The backend
 * issues a restricted session until the number is confirmed by OTP, so a person
 * who signs up and never verifies would otherwise build a storefront they cannot
 * use. Because this is derived from `/auth/me` rather than from a screen-local
 * flag, killing the app and reopening it lands on verification again.
 *
 * `joinIntent` is the exemption: a staff member arriving with an invitation code
 * is joining somebody else's business, and their access comes from the seat, not
 * from their own phone. Holding them at an SMS gate would make codes useless for
 * anyone without their handset to hand, which is the case the code channel
 * exists to serve.
 */
export function rootStage(state: RootStageState): RootStage {
  if (!state.isAuthenticated) return 'signedOut';
  if (!state.phoneVerified && !state.joinIntent) return 'verifying';
  if (state.hasBusiness) return 'workspace';
  return state.joinIntent ? 'joining' : 'setup';
}

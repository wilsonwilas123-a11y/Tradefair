export type RootStage = 'signedOut' | 'joining' | 'setup' | 'workspace';

/**
 * Which set of screens is registered. React Navigation moves to the first
 * registered screen when the current one disappears, so no imperative
 * navigation (and no `initialRouteName`, which is only read at mount) is needed.
 */
export function rootStage(state: {
  isAuthenticated: boolean;
  hasBusiness: boolean;
  joinIntent: boolean;
}): RootStage {
  if (!state.isAuthenticated) return 'signedOut';
  if (state.hasBusiness) return 'workspace';
  return state.joinIntent ? 'joining' : 'setup';
}

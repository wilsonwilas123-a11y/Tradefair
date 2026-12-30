/**
 * An API failure with its client code kept, so a screen can offer a specific action (for
 * example a retry after a proof-of-work timeout). Shared by App.tsx and the screen tests, so
 * the wiring the tests exercise is the wiring the app runs.
 */
export function responseError(response: { error?: string; code?: string }, fallback: string): Error {
  return Object.assign(new Error(response.error || fallback), { code: response.code });
}

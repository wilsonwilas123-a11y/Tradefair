/**
 * Connects the API layer to the maze check UI.
 *
 * Sign-in needs a check that a person solved in this session. The API layer asks for
 * one here; the MazeChallengeHost mounted at the app root shows it and answers. With no
 * host mounted (tests, background code), no challenge is available and sign-in is refused.
 */

export interface ChallengeResult {
  challenge_token: string;
  fingerprint_id: string;
}

export type ChallengeProvider = (apiBaseUrl: string) => Promise<ChallengeResult | null>;

let provider: ChallengeProvider | null = null;

export function registerChallengeProvider(next: ChallengeProvider | null): void {
  provider = next;
}

/** Resolves to the solved challenge, or null if the person cancelled or none is mounted. */
export async function requestChallenge(apiBaseUrl: string): Promise<ChallengeResult | null> {
  if (!provider) return null;
  return provider(apiBaseUrl);
}

/** Origin part of an API base URL (scheme, host, port), without relying on URL support in RN. */
export function originOf(apiBaseUrl: string): string {
  const match = apiBaseUrl.match(/^https?:\/\/[^/]+/i);
  return match ? match[0] : apiBaseUrl;
}

/** Reads the page's postMessage payload (object or JSON string) and returns a solved result. */
export function parseChallengeMessage(data: unknown): ChallengeResult | null {
  let msg: unknown = data;
  if (typeof data === 'string') {
    try {
      msg = JSON.parse(data);
    } catch {
      return null;
    }
  }
  if (!msg || typeof msg !== 'object') return null;
  const m = msg as Record<string, unknown>;
  if (m.type !== 'tradefair-challenge' || m.status !== 'ok') return null;
  if (typeof m.challenge_token !== 'string' || typeof m.fingerprint_id !== 'string') return null;
  return { challenge_token: m.challenge_token, fingerprint_id: m.fingerprint_id };
}

/**
 * Connects the API layer to the step-up code prompt.
 *
 * A sensitive route (admin, payouts) answers 403 with `X-Step-Up-Required` when the
 * session has not yet proven a second factor. The API layer asks for the code here;
 * the StepUpHost mounted at the app root shows it. With no host mounted, the prompt
 * is declined and the original 403 is surfaced unchanged.
 */

export type StepUpProvider = () => Promise<boolean>;

let provider: StepUpProvider | null = null;

export function registerStepUpProvider(next: StepUpProvider | null): void {
  provider = next;
}

/** Resolves true once the session is stepped up, false if cancelled or no host is mounted. */
export async function requestStepUp(): Promise<boolean> {
  if (!provider) return false;
  return provider();
}

export interface StepUpFailure {
  /** HTTP status, or null for a network failure. */
  status: number | null;
  /** Machine code from the server: wrong_code, expired, too_many_attempts, no_code, ... */
  code: string | null;
  /** Text safe to show the user. */
  message: string;
}

const FALLBACK_MESSAGE = 'Something went wrong. Please try again.';

/**
 * Turns a failed step-up call into what the user should read. The server sends either a
 * plain `detail` string (rate limits, SMS outage) or `{ code, message }` (verify failures).
 */
export function describeStepUpError(error: unknown): StepUpFailure {
  const response = (error as { response?: { status?: number; data?: unknown } } | null)?.response;
  if (!response) {
    return { status: null, code: null, message: 'No connection. Check your network and try again.' };
  }
  const status = typeof response.status === 'number' ? response.status : null;
  const detail = (response.data as { detail?: unknown } | undefined)?.detail;
  if (detail && typeof detail === 'object') {
    const { code, message } = detail as { code?: unknown; message?: unknown };
    return {
      status,
      code: typeof code === 'string' ? code : null,
      message: typeof message === 'string' ? message : FALLBACK_MESSAGE,
    };
  }
  if (typeof detail === 'string' && detail.trim()) {
    return { status, code: null, message: detail };
  }
  return { status, code: null, message: FALLBACK_MESSAGE };
}

/**
 * Solve-timeout events for the proof-of-work gate.
 *
 * Kept out of services/api.ts on purpose: the API layer carries no console output, so that
 * signatures and headers can never reach a device log. This module logs only the event
 * fields below (no nonce, claim, token or body).
 *
 * The line is tagged `[tradefair.pow]` so real timeout frequency can be pulled out of device
 * logs separately from other auth failures. The server side of the same event is logged by the
 * `tradefair.pow` logger (POST /auth/pow-client-event).
 */

export const POW_LOG_TAG = '[tradefair.pow]';

export interface PowTimeoutEvent {
  event: 'pow_solve_timeout';
  purpose: string;
  difficulty: number;
  budget_ms: number;
  elapsed_ms: number;
  platform: 'ios' | 'android' | 'web' | 'other';
}

export function logPowTimeout(event: PowTimeoutEvent): void {
  console.warn(`${POW_LOG_TAG} ${JSON.stringify(event)}`);
}

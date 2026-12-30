/**
 * Live status of the proof-of-work solve, for the sign-in and sign-up screens.
 *
 *  - idle:      no solve running
 *  - verifying: a solve is running
 *  - slow:      a solve has run past POW_SLOW_HINT_MS and is still going
 *
 * The status is cleared on every outcome (success, timeout, failure), so the interim message
 * can never outlive the solve it describes.
 */
import { useSyncExternalStore } from 'react';
import { POW_SLOW_HINT_MS } from './proofOfWork';

export type PowSolveStatus = 'idle' | 'verifying' | 'slow';

export const POW_SLOW_MESSAGE = 'Still verifying — this can take a bit longer on some devices.';

let current: PowSolveStatus = 'idle';
const listeners = new Set<() => void>();

function setStatus(next: PowSolveStatus): void {
  if (next === current) return;
  current = next;
  listeners.forEach((listener) => listener());
}

export function getPowSolveStatus(): PowSolveStatus {
  return current;
}

export function subscribePowSolveStatus(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** Run one solve with the status wired up. Whatever the outcome, the status goes back to idle. */
export async function trackPowSolve<T>(run: () => Promise<T>): Promise<T> {
  setStatus('verifying');
  const slowTimer = setTimeout(() => setStatus('slow'), POW_SLOW_HINT_MS);
  try {
    return await run();
  } finally {
    clearTimeout(slowTimer);
    setStatus('idle');
  }
}

/** The current solve status, re-rendering the caller when it changes. */
export function usePowSolveStatus(): PowSolveStatus {
  return useSyncExternalStore(subscribePowSolveStatus, getPowSolveStatus, getPowSolveStatus);
}

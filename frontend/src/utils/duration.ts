/** 75 -> "1:15". Used for voice note timers. */
export function formatDuration(totalSeconds: number): string {
  const s = Math.max(0, Math.floor(totalSeconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
}

/** Longest voice note, and the shortest worth sending (a stray tap is not a message). */
export const MAX_VOICE_SECONDS = 120;
export const MIN_VOICE_SECONDS = 1;

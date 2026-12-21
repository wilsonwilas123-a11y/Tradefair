import { formatDuration, MAX_VOICE_SECONDS } from '../duration';

test('formats minutes and padded seconds', () => {
  expect(formatDuration(0)).toBe('0:00');
  expect(formatDuration(75)).toBe('1:15');
  expect(formatDuration(MAX_VOICE_SECONDS)).toBe('2:00');
  expect(formatDuration(-3)).toBe('0:00');
});

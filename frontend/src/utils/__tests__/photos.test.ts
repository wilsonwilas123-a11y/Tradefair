import { cameraIdentityFromExif, captureTimeFromExif } from '../photos';

describe('captureTimeFromExif', () => {
  it('reads the camera DateTimeOriginal in EXIF format', () => {
    expect(captureTimeFromExif({ DateTimeOriginal: '2026:12:24 10:11:12' })).toBe(
      '2026-12-24T10:11:12Z',
    );
  });

  it('falls back to DateTimeDigitized, then DateTime', () => {
    expect(captureTimeFromExif({ DateTimeDigitized: '2026-01-02 03:04:05' })).toBe(
      '2026-01-02T03:04:05Z',
    );
    expect(captureTimeFromExif({ DateTime: '2026-01-02T03:04:05Z' })).toBe(
      '2026-01-02T03:04:05Z',
    );
    // An empty Original does not shadow a real DateTime: first parseable wins.
    expect(captureTimeFromExif({ DateTimeOriginal: '', DateTime: '2026-01-02 03:04:05' })).toBe(
      '2026-01-02T03:04:05Z',
    );
  });

  it('reads epoch seconds and milliseconds', () => {
    expect(captureTimeFromExif({ DateTimeOriginal: 1766576472 })).toBe(
      new Date(1766576472 * 1000).toISOString(),
    );
    expect(captureTimeFromExif({ DateTimeOriginal: 1766576472000 })).toBe(
      new Date(1766576472000).toISOString(),
    );
  });

  it('returns null for missing or garbage EXIF', () => {
    expect(captureTimeFromExif(null)).toBeNull();
    expect(captureTimeFromExif(undefined)).toBeNull();
    expect(captureTimeFromExif({})).toBeNull();
    expect(captureTimeFromExif({ DateTimeOriginal: 'not a date' })).toBeNull();
    expect(captureTimeFromExif({ DateTimeOriginal: 0 })).toBeNull();
    expect(captureTimeFromExif({ Make: 'CamPhone' })).toBeNull();
  });
});

describe('cameraIdentityFromExif', () => {
  it('reads Make/Model from picker EXIF', () => {
    expect(cameraIdentityFromExif({ Make: 'Samsung', Model: 'SM-S918B' }))
      .toEqual({ make: 'Samsung', model: 'SM-S918B' });
  });

  it('is null-safe and strips control characters', () => {
    expect(cameraIdentityFromExif(null)).toEqual({ make: null, model: null });
    expect(cameraIdentityFromExif({ Make: 42, Model: '  Pixel 8  ' }))
      .toEqual({ make: null, model: 'Pixel 8' });
  });
});

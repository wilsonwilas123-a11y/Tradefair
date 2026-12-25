import { Platform } from 'react-native';
import { mapLocationPermissionResult, requestLocationPermission } from '../permissions';

describe('mapLocationPermissionResult', () => {
  it('maps the Android RESULTS literals', () => {
    expect(mapLocationPermissionResult('granted')).toBe('granted');
    expect(mapLocationPermissionResult('denied')).toBe('denied');
    expect(mapLocationPermissionResult('never_ask_again')).toBe('blocked');
  });

  it('fails closed on anything unexpected', () => {
    expect(mapLocationPermissionResult('')).toBe('denied');
    expect(mapLocationPermissionResult('something-else')).toBe('denied');
  });
});

describe('requestLocationPermission', () => {
  it('never throws and defers to the WebView prompt off-Android', async () => {
    const outcome = await requestLocationPermission();
    if (Platform?.OS === 'android') {
      expect(['granted', 'denied', 'blocked', 'unavailable']).toContain(outcome);
    } else {
      // No native pre-prompt off-Android: WKWebView prompts itself.
      expect(outcome).toBe('unavailable');
    }
  });
});

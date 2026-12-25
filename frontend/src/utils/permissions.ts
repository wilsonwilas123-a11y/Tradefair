/**
 * Runtime permission requests for device capabilities, asked *before* the
 * service that needs them runs — never at launch, never in a batch.
 *
 * - Location: asked only when the user taps "Use my current location" in
 *   the address picker. Android goes through the system dialog
 *   (PermissionsAndroid, while-in-use only — no background location, which
 *   Play Store policy would make us justify with a declaration + video).
 *   iOS prompts from WKWebView itself once the page asks, backed by the
 *   NSLocationWhenInUseUsageDescription declared in app.json.
 * - Microphone: asked before every recording (voice notes, AI voice ask)
 *   via expo-audio, with an Open Settings shortcut when denied.
 *
 * Denied is a normal answer, not an error: every flow that calls these
 * helpers keeps working in its no-permission mode (manual pin drop,
 * typed text input — the service is never blocked behind a permission).
 */
import { Alert, Linking, PermissionsAndroid, Platform } from 'react-native';

export type LocationPermissionOutcome = 'granted' | 'denied' | 'blocked' | 'unavailable';

/**
 * Map an Android PermissionsAndroid result onto our outcome vocabulary.
 * The literals are the stable RESULTS values ('granted' | 'denied' |
 * 'never_ask_again'); kept as literals so the pure mapper is testable
 * without a native module. 'blocked' = the system will not ask again,
 * so the only way forward is the Settings shortcut.
 */
export function mapLocationPermissionResult(result: string): LocationPermissionOutcome {
  if (result === 'granted') return 'granted';
  if (result === 'never_ask_again') return 'blocked';
  return 'denied';
}

export async function requestLocationPermission(): Promise<LocationPermissionOutcome> {
  if (Platform?.OS !== 'android') {
    // iOS has no pre-prompt API for WebViews: the system dialog comes from
    // WKWebView's own geolocation prompt (usage text in app.json). Proceed
    // and let the page surface its own prompt/result.
    return 'unavailable';
  }
  try {
    const result = await PermissionsAndroid.request(
      PermissionsAndroid.PERMISSIONS.ACCESS_FINE_LOCATION,
      {
        title: 'Location permission',
        message:
          'TradeFair uses your location only to fill in your address pin when you tap “Use my current location”. It is never tracked in the background.',
        buttonPositive: 'Allow',
        buttonNegative: 'Not now',
      },
    );
    return mapLocationPermissionResult(result);
  } catch {
    return 'unavailable';
  }
}

export function openAppSettings(): void {
  Linking.openSettings().catch(() => undefined);
}

/** Denied-location guidance with the one useful action attached. */
export function showLocationDeniedAlert(outcome: LocationPermissionOutcome): void {
  Alert.alert(
    'Location needed',
    outcome === 'blocked'
      ? 'Location access is turned off for TradeFair. Turn it on in Settings, or drop the pin on the map manually.'
      : 'Allow location access so TradeFair can find you, or drop the pin on the map manually.',
    [
      { text: 'Not now', style: 'cancel' },
      { text: 'Open Settings', onPress: openAppSettings },
    ],
  );
}

/**
 * Microphone gate for recording flows. Returns true when recording may
 * start; on denial it shows the explanation (caller's copy, so localised
 * screens keep their strings) plus an Open Settings shortcut. expo-audio
 * is required lazily for the same reason as the ads module: the native
 * module does not exist in Expo Go's JS-only environments in the same
 * way, and this keeps the pure helpers above importable in tests.
 */
export async function ensureMicrophonePermission(copy: {
  title: string;
  message: string;
}): Promise<boolean> {
  const { requestRecordingPermissionsAsync } = require('expo-audio') as typeof import('expo-audio');
  const permission = await requestRecordingPermissionsAsync();
  if (permission.granted) return true;
  Alert.alert(copy.title, copy.message, [
    { text: 'Cancel', style: 'cancel' },
    { text: 'Open Settings', onPress: openAppSettings },
  ]);
  return false;
}

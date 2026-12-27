/**
 * Photo capture for the two image flows, under the anti-scam image policy
 * (docs/IMAGE_UPLOAD_POLICY.md):
 *
 * - Product photos: the camera ONLY, opened fresh on every tap. There is
 *   deliberately no gallery path — a seller must photograph the item in
 *   front of them, which is what stops copied supplier/competitor pictures.
 *   The server re-checks freshness (a capture time at most 7 days old) and
 *   stores a re-encoded copy with all EXIF/GPS stripped.
 * - Profile picture: the one place a gallery pick is allowed. The server
 *   still re-encodes it EXIF-free and serves it from our storage.
 *
 * Permissions are asked at the moment of use (the project rule), never at
 * launch, and a denial just cancels the flow — nothing else is blocked.
 * The picker module is required lazily, like expo-audio in permissions.ts,
 * so tests and unrelated screens never load the native module.
 */
import { Alert } from 'react-native';
import { openAppSettings } from './permissions';

export interface PickedPhoto {
  uri: string;
  fileName: string;
  mimeType: string;
  /** ISO capture time from the camera result, when the picker reported one. */
  capturedAt: string | null;
  /** Camera identity reported by the picker (EXIF Make/Model), when present.
   *  The server refuses placeholder/virtual-camera identities on the
   *  captured_at fallback path too — never fabricate these. */
  cameraMake?: string | null;
  cameraModel?: string | null;
}

/** Pull Make/Model out of picker EXIF data (tags 271/272 surface as Make/Model). */
export function cameraIdentityFromExif(exif: ExifRecord | null | undefined): { make: string | null; model: string | null } {
  if (!exif || typeof exif !== 'object') return { make: null, model: null };
  const clean = (value: unknown): string | null => {
    if (typeof value !== 'string') return null;
    // eslint-disable-next-line no-control-regex -- stripping EXIF control bytes is the point
    const text = value.replace(/[\x00-\x1f]/g, ' ').trim().slice(0, 80);
    return text || null;
  };
  return { make: clean(exif.Make), model: clean(exif.Model) };
}

type ExifRecord = Record<string, unknown>;

/**
 * Pull a capture time out of picker EXIF data. Phones report it as
 * "YYYY:MM:DD HH:MM:SS" (device-local, no zone), sometimes as epoch seconds,
 * sometimes already ISO-ish. Device-local is sent as UTC on purpose: the
 * 7-day freshness window absorbs any timezone offset, and the server treats
 * a naive value the same way.
 */
export function captureTimeFromExif(exif: ExifRecord | null | undefined): string | null {
  if (!exif || typeof exif !== 'object') return null;
  // First tag that actually parses wins; phones leave empty strings behind.
  for (const key of ['DateTimeOriginal', 'DateTimeDigitized', 'DateTime']) {
    const raw = exif[key];
    if (typeof raw === 'number' && Number.isFinite(raw) && raw > 0) {
      const ms = raw > 1e11 ? raw : raw * 1000;
      return new Date(ms).toISOString();
    }
    if (typeof raw !== 'string') continue;
    const text = raw.trim();
    if (!text) continue;
    const match = text.match(/^(\d{4})[:/-](\d{2})[:/-](\d{2})[ T](\d{2}):(\d{2}):(\d{2})/);
    if (match) {
      return `${match[1]}-${match[2]}-${match[3]}T${match[4]}:${match[5]}:${match[6]}Z`;
    }
    const parsed = Date.parse(text);
    if (!Number.isNaN(parsed)) return new Date(parsed).toISOString();
  }
  return null;
}

function imagePicker() {
  return require('expo-image-picker') as typeof import('expo-image-picker');
}

function permissionDeniedAlert(what: string, canAskAgain: boolean): void {
  if (canAskAgain === false) {
    Alert.alert(
      'Permission turned off',
      `${what} You can turn it on in Settings if you want to use this.`,
      [
        { text: 'Not now', style: 'cancel' },
        { text: 'Open Settings', onPress: openAppSettings },
      ],
    );
  } else {
    Alert.alert('Permission needed', `${what} Tap the button again and allow access to continue.`);
  }
}

async function ensureCamera(): Promise<boolean> {
  const picker = imagePicker();
  const permission = await picker.requestCameraPermissionsAsync();
  if (permission.granted) return true;
  permissionDeniedAlert(
    'TradeFair needs camera access to take a fresh photo.',
    permission.canAskAgain !== false,
  );
  return false;
}

async function ensureLibrary(): Promise<boolean> {
  const picker = imagePicker();
  const permission = await picker.requestMediaLibraryPermissionsAsync();
  if (permission.granted) return true;
  permissionDeniedAlert(
    'TradeFair needs photo library access to choose a profile picture.',
    permission.canAskAgain !== false,
  );
  return false;
}

function toPickedPhoto(asset: {
  uri: string;
  fileName?: string | null;
  mimeType?: string;
  exif?: Record<string, any> | null;
}): PickedPhoto {
  const fromUri = /\.([a-z0-9]+)(?:\?.*)?$/i.exec(asset.uri)?.[1]?.toLowerCase();
  const mimeType =
    asset.mimeType ??
    (fromUri === 'png' ? 'image/png' : fromUri === 'webp' ? 'image/webp' : 'image/jpeg');
  return {
    uri: asset.uri,
    fileName: asset.fileName ?? `photo.${mimeType === 'image/png' ? 'png' : mimeType === 'image/webp' ? 'webp' : 'jpg'}`,
    mimeType,
    capturedAt: captureTimeFromExif(asset.exif ?? null),
    ...cameraIdentityFromExif(asset.exif ?? null),
  };
}

/**
 * Open the camera for a fresh product photo. Returns null when the user
 * cancels or denies permission; the caller simply does nothing then.
 */
export async function takeFreshProductPhoto(): Promise<PickedPhoto | null> {
  if (!(await ensureCamera())) return null;
  const picker = imagePicker();
  const result = await picker.launchCameraAsync({
    mediaTypes: ['images'],
    quality: 0.8,
    exif: true,
    cameraType: picker.CameraType.back,
  });
  if (result.canceled || !result.assets?.length) return null;
  return toPickedPhoto(result.assets[0]);
}

/**
 * Choose a profile picture — camera or gallery. This is the one flow where
 * a gallery pick is allowed; the server re-encodes it either way.
 */
export async function pickAvatarPhoto(source: 'camera' | 'library'): Promise<PickedPhoto | null> {
  const picker = imagePicker();
  if (source === 'camera') {
    if (!(await ensureCamera())) return null;
    const result = await picker.launchCameraAsync({
      mediaTypes: ['images'],
      allowsEditing: true,
      aspect: [1, 1],
      quality: 0.75,
    });
    if (result.canceled || !result.assets?.length) return null;
    return toPickedPhoto(result.assets[0]);
  }
  if (!(await ensureLibrary())) return null;
  const result = await picker.launchImageLibraryAsync({
    mediaTypes: ['images'],
    allowsEditing: true,
    aspect: [1, 1],
    quality: 0.75,
  });
  if (result.canceled || !result.assets?.length) return null;
  return toPickedPhoto(result.assets[0]);
}

/**
 * Hand a report CSV to the phone's share sheet (WhatsApp, email, Drive…).
 *
 * The bytes come from the backend's `?format=csv` reports; the app only writes them to the cache
 * directory and shares that file — nothing is kept, uploaded anywhere else, or named by the user.
 * Returns false when sharing is unavailable on this device so callers can say so instead of failing
 * silently. A cancelled share sheet resolves normally: the trader simply changed their mind.
 */
import { EncodingType, Paths, writeAsStringAsync } from 'expo-file-system';
import * as Sharing from 'expo-sharing';

export async function shareCsvFile(filename: string, csv: string): Promise<boolean> {
  if (!(await Sharing.isAvailableAsync())) return false;
  const dir = Paths.cache.uri;
  const uri = `${dir.endsWith('/') ? dir : `${dir}/`}${filename}`;
  await writeAsStringAsync(uri, csv, { encoding: EncodingType.UTF8 });
  await Sharing.shareAsync(uri, {
    mimeType: 'text/csv',
    dialogTitle: filename,
    UTI: 'public.comma-separated-values-text',
  });
  return true;
}

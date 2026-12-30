/**
 * Stable per-install device id, kept in SecureStore. Used by the attestation proof and by
 * the proof-of-work challenge (the server climbs difficulty per device id). Lives in its own
 * module so services/api.ts can import it without a cycle through utils/attestation.ts.
 */
export async function stableDeviceId(): Promise<string> {
  const SecureStore = (await import('expo-secure-store')).default;
  const existing = await SecureStore.getItemAsync('tradefair_device_id');
  if (existing) return existing;
  const randomPart = `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 10)}`;
  const deviceId = `tf-${randomPart}`;
  await SecureStore.setItemAsync('tradefair_device_id', deviceId).catch(() => undefined);
  return deviceId;
}

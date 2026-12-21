/**
 * The persistence seam: everything offline is stored through here, so the queue does not care
 * whether the backing store is AsyncStorage today or a SQLite file tomorrow.
 *
 * Two deliberate choices:
 *  - One key per record plus a small index key, never one big JSON blob. A half-written blob from a
 *    killed app would destroy a day of sales; a half-written entry destroys one entry.
 *  - Every failure is reported rather than swallowed. A queue that silently fails to write tells a
 *    trader their sale is saved when it is not, which is the worst thing this app could do.
 */
import AsyncStorage from '@react-native-async-storage/async-storage';

export interface KeyValueStore {
  getItem(key: string): Promise<string | null>;
  setItem(key: string, value: string): Promise<void>;
  removeItem(key: string): Promise<void>;
  /**
   * Optional, and only used to recover: if the outbox index itself is unreadable, the entries are
   * still on the device and can be found by key prefix. AsyncStorage supports this, so the seam has
   * to be able to say so - a store that cannot list keys simply skips recovery.
   */
  listKeys?(): Promise<string[]>;
}

/**
 * AsyncStorage's own method is `getAllKeys`, not `listKeys`, so it does not satisfy the interface
 * directly. Assigning it unadapted would leave recovery silently disabled on every real device and
 * working in every test - the worst possible split, because the tests would be the only place the
 * queue ever recovered.
 */
const asyncStorage: KeyValueStore = {
  getItem: (key) => AsyncStorage.getItem(key),
  setItem: (key, value) => AsyncStorage.setItem(key, value),
  removeItem: (key) => AsyncStorage.removeItem(key),
  // getAllKeys is typed readonly; the interface hands out a plain array callers may sort or filter.
  listKeys: async () => [...(await AsyncStorage.getAllKeys())],
};

let store: KeyValueStore = asyncStorage;

/** Swap the backing store (tests, or a future SQLite implementation). */
export function setKeyValueStore(next: KeyValueStore): void {
  store = next;
}

/** The store in use right now. Recovery needs `listKeys`, which is not on every implementation. */
export function currentStore(): KeyValueStore {
  return store;
}

export async function readJson<T>(key: string, fallback: T): Promise<{ value: T; failed: boolean }> {
  try {
    const raw = await store.getItem(key);
    if (raw === null || raw === '') return { value: fallback, failed: false };
    return { value: JSON.parse(raw) as T, failed: false };
  } catch {
    // A corrupt entry must not take the whole queue down with it.
    return { value: fallback, failed: true };
  }
}

export async function writeJson(key: string, value: unknown): Promise<boolean> {
  try {
    await store.setItem(key, JSON.stringify(value));
    return true;
  } catch {
    return false;
  }
}

export async function removeKeys(keys: string[]): Promise<void> {
  for (const key of keys) {
    try {
      await store.removeItem(key);
    } catch {
      // A leftover entry is re-read and reconciled on the next replay; it cannot lose money.
    }
  }
}

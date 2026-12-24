import AsyncStorage from '@react-native-async-storage/async-storage';
import { apiService } from '../services/api';
import type { AppLocale } from './types';

const CACHE_PREFIX = 'tradefair_ui_translation_v2_';

export async function readCachedTranslations(
  locale: AppLocale,
): Promise<Record<string, string>> {
  try {
    const raw = await AsyncStorage.getItem(`${CACHE_PREFIX}${locale}`);
    if (!raw) return {};
    const parsed: unknown = JSON.parse(raw);
    if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
      return parsed as Record<string, string>;
    }
  } catch {
    // Storage may be unavailable in private windows or tests.
  }
  return {};
}

async function writeCachedTranslations(
  locale: AppLocale,
  entries: Record<string, string>,
): Promise<void> {
  try {
    await AsyncStorage.setItem(`${CACHE_PREFIX}${locale}`, JSON.stringify(entries));
  } catch {
    // Ignore cache write errors so UI never blocks.
  }
}

/**
 * Fetches app-owned UI catalog translations through the main backend and caches them locally.
 */
export async function fetchMissingTranslations(
  targetLocale: AppLocale,
  sourceTexts: Record<string, string>,
): Promise<Record<string, string>> {
  if (targetLocale === 'en') {
    return sourceTexts;
  }

  const cached = await readCachedTranslations(targetLocale);
  const missing: Record<string, string> = {};
  for (const [key, text] of Object.entries(sourceTexts)) {
    if (!cached[key] && text) {
      missing[key] = text;
    }
  }

  if (Object.keys(missing).length === 0) {
    return cached;
  }

  const merged = { ...cached };
  const entries = Object.entries(missing);
  for (let offset = 0; offset < entries.length; offset += 40) {
    const batch = Object.fromEntries(entries.slice(offset, offset + 40));
    const response = await apiService.translateUICatalog(targetLocale, batch);
    if (!response.success || !response.data?.translations) {
      break;
    }
    for (const [key, value] of Object.entries(response.data.translations)) {
      if (key in batch && typeof value === 'string' && value.trim()) {
        merged[key] = value;
      }
    }
    await writeCachedTranslations(targetLocale, merged);
  }

  return merged;
}

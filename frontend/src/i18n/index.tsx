import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { getLocales } from 'expo-localization';
import { getItemAsync as secureGetItem, setItemAsync as secureSetItem } from '../services/secureStorage';
import i18next from 'i18next';
import { initReactI18next } from 'react-i18next';
import { commonEn, commonTranslated, type CommonMessageKey } from './catalogs/common';
import { screensEn, type ScreenMessageKey } from './catalogs/screens';
import { fetchMissingTranslations, readCachedTranslations } from './translationClient';
import { supportedLocales, toIntlLocale, type AppLocale, type TranslationParams } from './types';

export { supportedLocales, toIntlLocale };
export type { AppLocale, TranslationParams };

type MessageKey = CommonMessageKey | ScreenMessageKey;

const en: Record<MessageKey, string> = {
  ...commonEn,
  ...screensEn,
};

const translated: Record<Exclude<AppLocale, 'en'>, Record<CommonMessageKey, string>> = {
  pcm: { ...commonTranslated.pcm },
  ha: { ...commonTranslated.ha },
  yo: { ...commonTranslated.yo },
  ig: { ...commonTranslated.ig },
  fr: { ...commonTranslated.fr },
  'zh-Hans': { ...commonTranslated['zh-Hans'] },
  'zh-Hant': { ...commonTranslated['zh-Hant'] },
  ar: { ...commonTranslated.ar },
  sw: { ...commonTranslated.sw },
  es: { ...commonTranslated.es },
  pt: { ...commonTranslated.pt },
  hi: { ...commonTranslated.hi },
};

const localeCodes = supportedLocales.map(({ code }) => code);
const STORAGE_KEY = 'tradefair_app_locale';

const i18nResources: Record<string, { translation: Record<string, string> }> = {
  en: { translation: en },
  ...Object.fromEntries(
    (Object.keys(translated) as Exclude<AppLocale, 'en'>[]).map((code) => [
      code,
      { translation: translated[code] },
    ]),
  ),
};

if (!i18next.isInitialized) {
  void i18next.use(initReactI18next).init({
    resources: i18nResources,
    lng: 'en',
    fallbackLng: 'en',
    interpolation: { escapeValue: false },
  });
}

function interpolate(template: string, params?: TranslationParams): string {
  if (!params) return template;
  return template.replace(/\{\{(\w+)\}\}/g, (match, token: string) => {
    const value = params[token];
    return value === undefined ? match : String(value);
  });
}

function fromDeviceLocale(): AppLocale {
  let deviceLocale = 'en';
  try {
    const deviceLocales = typeof getLocales === 'function' ? getLocales() : [];
    const primary = deviceLocales[0];
    if (primary?.languageTag) {
      deviceLocale = primary.languageTag;
    } else if (primary?.languageCode) {
      deviceLocale = primary.languageCode;
    } else {
      deviceLocale = Intl.DateTimeFormat().resolvedOptions().locale || 'en';
    }
  } catch {
    return 'en';
  }
  return normalizeSupportedLocale(deviceLocale);
}

interface LocaleContextValue {
  locale: AppLocale;
  isRTL: boolean;
  setLocale: (locale: AppLocale) => void;
  t: (key: MessageKey, params?: TranslationParams) => string;
}

const LocaleContext = createContext<LocaleContextValue | null>(null);

export function LocaleProvider({ children }: { children: React.ReactNode }): React.JSX.Element {
  const [locale, setLocaleState] = useState<AppLocale>(fromDeviceLocale);
  const [dynamicOverrides, setDynamicOverrides] = useState<Partial<Record<AppLocale, Record<string, string>>>>({});
  const userSelectedLocale = useRef(false);

  useEffect(() => {
    let active = true;
    secureGetItem(STORAGE_KEY).then((saved) => {
      if (active && !userSelectedLocale.current && saved && localeCodes.includes(saved as AppLocale)) {
        setLocaleState(saved as AppLocale);
      }
    }).catch(() => undefined);
    return () => { active = false; };
  }, []);

  useEffect(() => {
    let active = true;
    if (i18next.language !== locale) {
      void i18next.changeLanguage(locale);
    }
    if (locale === 'en') {
      return () => { active = false; };
    }

    readCachedTranslations(locale).then((cached) => {
      if (active && Object.keys(cached).length > 0) {
        i18next.addResourceBundle(locale, 'translation', cached, true, true);
        setDynamicOverrides((prev) => ({ ...prev, [locale]: { ...(prev[locale] ?? {}), ...cached } }));
      }
    }).catch(() => undefined);

    const missingCatalog = Object.fromEntries(
      Object.entries(en).filter(
        ([key]) => !(translated[locale] as Partial<Record<MessageKey, string>>)[key as MessageKey],
      ),
    );
    fetchMissingTranslations(locale, missingCatalog).then((fetched) => {
      if (active && Object.keys(fetched).length > 0) {
        i18next.addResourceBundle(locale, 'translation', fetched, true, true);
        setDynamicOverrides((prev) => ({ ...prev, [locale]: { ...(prev[locale] ?? {}), ...fetched } }));
      }
    }).catch(() => undefined);

    return () => { active = false; };
  }, [locale]);

  const setLocale = useCallback((next: AppLocale) => {
    userSelectedLocale.current = true;
    setLocaleState(next);
    void i18next.changeLanguage(next);
    secureSetItem(STORAGE_KEY, next).catch(() => undefined);
  }, []);

  const value = useMemo<LocaleContextValue>(() => ({
    locale,
    isRTL: locale === 'ar',
    setLocale,
    t: (key, params) => {
      const curated = locale === 'en'
        ? undefined
        : (translated[locale] as Partial<Record<MessageKey, string>>)[key];
      if (curated) return interpolate(curated, params);
      const override = dynamicOverrides[locale]?.[key];
      if (override) return interpolate(override, params);
      return getLocaleMessage(locale, key, params);
    },
  }), [locale, setLocale, dynamicOverrides]);

  return <LocaleContext.Provider value={value}>{children}</LocaleContext.Provider>;
}

export function useAppLocale(): LocaleContextValue {
  const value = useContext(LocaleContext);
  if (!value) throw new Error('useAppLocale must be used inside LocaleProvider');
  return value;
}

export function normalizeSupportedLocale(locale: string): AppLocale {
  const normalized = locale.toLowerCase();
  if (normalized.startsWith('zh-hant') || normalized.includes('tw') || normalized.includes('hk')) return 'zh-Hant';
  if (normalized.startsWith('zh')) return 'zh-Hans';
  const base = normalized.split(/[-_]/)[0];
  if (base === 'pcm') return 'pcm';
  return localeCodes.find((code) => code.toLowerCase() === base) ?? 'en';
}

export function getLocaleMessage(locale: AppLocale, key: MessageKey, params?: TranslationParams): string {
  const localized = locale === 'en' ? undefined : (translated[locale] as Partial<Record<MessageKey, string>>)[key];
  const raw = localized || en[key];
  return interpolate(raw, params);
}

export type { MessageKey };

export function getLocaleCatalogGaps(): { locale: AppLocale; missingKeys: CommonMessageKey[] }[] {
  const keys = Object.keys(commonEn) as CommonMessageKey[];
  return supportedLocales.flatMap(({ code }) => {
    const catalog = code === 'en' ? commonEn : translated[code];
    const missingKeys = keys.filter((key) => typeof catalog[key] !== 'string' || catalog[key].length === 0);
    return missingKeys.length ? [{ locale: code, missingKeys }] : [];
  });
}

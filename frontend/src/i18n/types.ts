export const supportedLocales = [
  { code: 'en', name: 'English' },
  { code: 'pcm', name: 'Naijá' },
  { code: 'ha', name: 'Hausa' },
  { code: 'yo', name: 'Yorùbá' },
  { code: 'ig', name: 'Asụsụ Igbo' },
  { code: 'fr', name: 'Français' },
  { code: 'zh-Hans', name: '简体中文' },
  { code: 'zh-Hant', name: '繁體中文' },
  { code: 'ar', name: 'العربية' },
  { code: 'sw', name: 'Kiswahili' },
  { code: 'es', name: 'Español' },
  { code: 'pt', name: 'Português' },
  { code: 'hi', name: 'हिन्दी' },
] as const;

export type AppLocale = (typeof supportedLocales)[number]['code'];
export type TranslationParams = Record<string, string | number | undefined>;

const INTL_LOCALE_MAP: Record<AppLocale, string> = {
  en: 'en-NG',
  pcm: 'en-NG',
  ha: 'ha-NG',
  yo: 'yo-NG',
  ig: 'ig-NG',
  fr: 'fr-FR',
  'zh-Hans': 'zh-Hans',
  'zh-Hant': 'zh-Hant',
  ar: 'ar-EG',
  sw: 'sw-KE',
  es: 'es-ES',
  pt: 'pt-PT',
  hi: 'hi-IN',
};

export function toIntlLocale(locale: AppLocale): string {
  return INTL_LOCALE_MAP[locale] ?? 'en-NG';
}


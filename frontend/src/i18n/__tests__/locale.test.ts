jest.mock('expo-secure-store', () => ({
  getItemAsync: async () => null,
  setItemAsync: async () => undefined,
}));

jest.mock('expo-localization', () => ({
  getLocales: () => [{ languageTag: 'en-NG', languageCode: 'en' }],
}));

jest.mock('@react-native-async-storage/async-storage', () => ({
  getItem: async () => null,
  setItem: async () => undefined,
}));

import { getLocaleCatalogGaps, getLocaleMessage, normalizeSupportedLocale, supportedLocales, toIntlLocale } from '../index';
import { formatDate, formatNumber } from '../../utils/format';

describe('supported app locales', () => {
  it('exposes the initial locale set with stable unique codes', () => {
    const codes = supportedLocales.map(({ code }) => code);
    expect(codes.length).toBe(13);
    expect(new Set(codes).size).toBe(codes.length);
  });

  it('resolves supported device locale tags including Chinese script variants', () => {
    expect(normalizeSupportedLocale('pcm-NG')).toBe('pcm');
    expect(normalizeSupportedLocale('fr-FR')).toBe('fr');
    expect(normalizeSupportedLocale('zh-TW')).toBe('zh-Hant');
    expect(normalizeSupportedLocale('zh-CN')).toBe('zh-Hans');
  });

  it('falls back to English for languages not translated in the current locale set', () => {
    expect(normalizeSupportedLocale('de-DE')).toBe('en');
  });

  it('has a non-empty translation for every current catalog key in every shipped locale', () => {
    expect(getLocaleCatalogGaps()).toEqual([]);
  });

  it('states the 25-questions-a-day assistant limit while short-term throttling may apply in every locale', () => {
    const notices = supportedLocales.map(({ code }) => getLocaleMessage(code, 'unlimitedAccess'));
    expect(notices).toEqual([
      'Up to 25 questions a day; short-term request throttling may apply.',
      'You fit ask up to 25 questions per day; short-time throttling fit apply.',
      'Har zuwa tambayoyi 25 a rana; ana iya rage yawan buƙatu na ɗan lokaci.',
      'Títí dé ìbéèrè 25 lójoojúmọ́; ìdínà ìbéèrè fún àkókò kúkúrú lè wà.',
      'Ajụjụ 25 kwa ụbọchị kachasị; enwere ike itinye mmachi arịrịọ nwa oge.',
      'Jusqu’à 25 questions par jour ; une limitation temporaire des demandes peut s’appliquer.',
      '每天最多 25 个问题；短时请求限流可能适用。',
      '每天最多 25 個問題；短時間請求限流可能適用。',
      'حتى 25 سؤالًا في اليوم؛ قد تُطبّق قيود مؤقتة على الطلبات.',
      'Maswali hadi 25 kwa siku; kikomo cha muda mfupi cha maombi kinaweza kutumika.',
      'Hasta 25 preguntas al día; puede aplicarse una limitación temporal de solicitudes.',
      'Até 25 perguntas por dia; pode haver limitação temporária de solicitações.',
      'प्रतिदिन अधिकतम 25 प्रश्न; कुछ समय के लिए अनुरोधों पर सीमा लागू हो सकती है।',
    ]);
  });

  it('interpolates template params safely and maps custom locales to BCP-47 tags', () => {
    expect(toIntlLocale('pcm')).toBe('en-NG');
    expect(toIntlLocale('zh-Hans')).toBe('zh-Hans');
    expect(getLocaleMessage('en', 'greetingWithName', { name: 'Ada' })).toBe('Hello, Ada');
    expect(getLocaleMessage('en', 'greetingWithName')).toBe('Hello, {{name}}');
    expect(typeof formatDate(new Date('2026-12-24T00:00:00Z'), 'long', 'pcm')).toBe('string');
    expect(formatNumber(1250, 'en')).toBe('1,250');
  });
});

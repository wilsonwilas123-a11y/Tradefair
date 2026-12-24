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

  it('states that there is no daily/monthly quota while short-term throttling may apply in every locale', () => {
    const notices = supportedLocales.map(({ code }) => getLocaleMessage(code, 'unlimitedAccess'));
    expect(notices).toEqual([
      'No daily or monthly quota; short-term request throttling may apply.',
      'No daily or monthly quota; short-time request throttling fit apply.',
      'Babu iyakar amfani ta yau da kullum ko ta wata; ana iya rage yawan buƙatu na ɗan lokaci.',
      'Kò sí ààlà lílò ojoojúmọ́ tàbí oṣooṣù; ìdínà ìbéèrè fún àkókò kúkúrú lè wà.',
      'Enweghị oke ojiji kwa ụbọchị ma ọ bụ kwa ọnwa; enwere ike itinye mmachi arịrịọ nwa oge.',
      'Aucun quota quotidien ou mensuel ; une limitation temporaire des demandes peut s’appliquer.',
      '没有每日或每月配额；短时请求限流可能适用。',
      '沒有每日或每月配額；短時間請求限流可能適用。',
      'لا توجد حصة يومية أو شهرية؛ قد تُطبّق قيود مؤقتة على الطلبات.',
      'Hakuna kiwango cha kila siku au kila mwezi; kikomo cha muda mfupi cha maombi kinaweza kutumika.',
      'No hay cuota diaria ni mensual; puede aplicarse una limitación temporal de solicitudes.',
      'Não há cota diária nem mensal; pode haver limitação temporária de solicitações.',
      'कोई दैनिक या मासिक कोटा नहीं है; कुछ समय के लिए अनुरोधों पर सीमा लागू हो सकती है।',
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

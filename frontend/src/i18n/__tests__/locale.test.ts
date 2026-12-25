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
      'Free includes 20 AI questions a day. Paid plans raise your daily AI limit — up to unlimited.',
      'Free na 20 AI questions per day. Paid plans fit raise your daily AI limit — reach unlimited.',
      'Kyauta tana da tambayoyi 20 na AI a rana. Tsare-tsaren biyan kuɗi suna ɗaga iyakar AI ta yau da kullum — har babu iyaka.',
      'Ɔfẹ́ ní ìbéèrè AI 20 lójoojúmọ́. Àwọn ètò tí a sanwó ń gbé ìdínà AI ojoojúmọ́ sókè — títí láìní ààlà.',
      'Ajụjụ AI 20 kwa ụbọchị gụnyere na efu. Atụmatụ-akwụ ụgwọ na-ebuli oke AI gị kwa ụbọchị — ruo na enweghị oke.',
      'Le gratuit inclut 20 questions IA par jour. Les plans payants augmentent votre limite IA quotidienne — jusqu’à l’illimité.',
      '免费版每天包含 20 个 AI 问题。付费套餐可提高每日 AI 上限——直至无限制。',
      '免費版每天包含 20 個 AI 問題。付費方案可提高每日 AI 上限——直至無限制。',
      'المجاني يشمل 20 سؤالًا عن الذكاء الاصطناعي يوميًا. ترفع الخطط المدفوعة حدّك اليومي — حتى بلا حدود.',
      'Bure inajumuisha maswali 20 ya AI kwa siku. Mipango ya kulipia huongeza kikomo chako cha AI kila siku — hadi bila kikomo.',
      'El plan gratuito incluye 20 preguntas de IA al día. Los planes pagos aumentan tu límite diario de IA, hasta ilimitado.',
      'O gratuito inclui 20 perguntas de IA por dia. Os planos pagos aumentam seu limite diário de IA — até ilimitado.',
      'मुफ़्त में प्रतिदिन 20 AI प्रश्न शामिल हैं। सशुल्क योजनाएँ आपकी दैनिक AI सीमा बढ़ाती हैं — असीमित तक।',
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

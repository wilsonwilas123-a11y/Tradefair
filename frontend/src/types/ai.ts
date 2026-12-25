import type { AppLocale } from '../i18n';

export interface AIAskRequest {
  question: string;
  business_id?: string;
  language?: AppLocale;
}

export interface AIConsentStatus {
  granted: boolean;
  version: string | null;
  decided_at: string | null;
}

export interface AISettings {
  enabled: boolean;
  assistant_name: string | null;
  language: AppLocale | null;
  setup_complete: boolean;
  consent: AIConsentStatus | null;
}

export interface AISettingsUpdate {
  assistant_name: string;
  language: AppLocale;
}

export interface AIAskResponse {
  answer: string;
  tool: string | null;
  source: string;
  confidence: number;
  ask_options: string[];
  unmatched: boolean;
  cached: boolean;
  language: string;
  requested_language: string;
  language_fallback: boolean;
  business: {
    id: string;
    name: string;
    role: string;
  };
  /** Voice answers only: what the recording was heard as, and how it was decoded. */
  transcript?: string;
  voice?: {
    seconds: number;
    duration: number;
    detected_language: string;
    model: string;
  };
  /** Error bodies carry a trader-readable `answer` plus this machine code. */
  code?: string;
}

/**
 * The marketplace assistant. `user_language` is the app's display name for the language
 * ("Pidgin", "Igbo"), which the backend maps to the provider list's idea of a language;
 * `region` is a city or state, so "rice near me" means this shopper's market.
 */
export interface AIChatRequest {
  message: string;
  user_language?: string;
  region?: string;
  client_reference?: string;
}

export interface AIChatResponse {
  answer: string;
  language: string;
  provider: string | null;
  model: string | null;
  /** Served from the 3-minute public cache instead of a provider call. */
  cached: boolean;
  /** True when the reply was built from this account's own orders or shop figures. */
  includes_private: boolean;
  latency_ms: number | null;
}

/** The 429 body. `message` is written for the trader and should be shown as-is. */
export interface AIChatRateLimit {
  error: 'RATE_LIMIT';
  message: string;
  retry_after_seconds: number;
}

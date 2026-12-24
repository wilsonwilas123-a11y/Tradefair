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
}

# Whole-App Localization Design

**Date:** 2026-12-24
**Scope:** Expand `frontend/src/i18n/` from 41 AI/tab keys to full-app localization across all 13 `supportedLocales` (`en`, `pcm`, `ha`, `yo`, `ig`, `fr`, `zh-Hans`, `zh-Hant`, `ar`, `sw`, `es`, `pt`, `hi`).

## Intent & Why
`LanguageSettingsScreen` exposes 13 languages, but only `AssistantScreen`, `AISettingsScreen`, `LanguageSettingsScreen`, and 5 bottom tabs use `t()`. All other ~39 screens and `format.ts` hardcode English.

## Goals & Non-Goals
- **Goals:**
  - Modular domain catalogs (`common`, `auth`, `workspace`, `market`) re-exported via `frontend/src/i18n/index.tsx` so `useAppLocale()` and `getLocaleCatalogGaps()` stay single-source and type-safe.
  - Template interpolation `t(key, params)` for dynamic strings (counts, names, dates, amounts).
  - Locale-aware date/number formatting in `frontend/src/utils/format.ts` while preserving `₦` (`NGN`) currency formatting.
  - Strict compile-time + unit-test parity (`locale.test.ts`) ensuring zero missing keys across all 13 locales.
  - Phased screen rollout so each flow is type-checked and tested cleanly.
- **Non-Goals:**
  - No new npm dependencies (`i18next` not needed; existing typed `LocaleProvider` is faster and zero-dependency).
  - No backend translation of user-generated marketplace listings or chat messages.
  - No forced `I18nManager.forceRTL` app reload on language tap in Phase 1 (keep `isRTL` exposed; handle RTL layout incrementally).

## Approaches Considered
1. **Modular Catalogs + Phased Rollout (Selected):** Split `frontend/src/i18n/index.tsx` into domain catalogs (`common`, `auth`, `workspace`, `market`), add `t(key, params)` interpolation, and localize screens in 3 passes:
   - **Pass 1:** Auth, Onboarding, RoleSelection, AgePolicyGate, Consent, Policy, and shared auth/common components (`AuthLayout`, `AuthShared`).
   - **Pass 2:** BusinessSetup, BusinessList, BuyerProfileSetup, HomeWorkspace, RecordSale, Calculator, TeamInvite, InvitationCode/Inbox.
   - **Pass 3:** MarketHome, Marketplace, MarketNavigation, MarketIntel, Insights, ListingDetail, MyListings, OrderScreens, Delivery, SellerPage, PerksAndPayout, ChatScreens.
2. **All ~39 Screens in One Pass:** Rejected due to massive diff size and high risk of text truncation/overflow in verbose locales (`fr`, `es`, `pcm`).
3. **6 Core Locales Only:** Rejected because `getLocaleCatalogGaps()` enforces all 13 `supportedLocales` at compile time.

## Constraints & Builder Notes
- Follow `CLAUDE.md` sections 4–6: no `any`, no `@ts-ignore`, `maxFontSizeMultiplier` preserved, `AnimatedInput` single-error rule untouched, `npm run type-check` and `locale.test.ts` must pass after each pass.
- Preserve existing 41 `MessageKey` names and meanings for `AssistantScreen`, `AISettingsScreen`, `LanguageSettingsScreen`, and tabs.

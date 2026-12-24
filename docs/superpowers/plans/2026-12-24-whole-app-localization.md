# Whole-App Localization Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Expand TradeFair's i18n system from 41 AI/tab keys to full-app localization across all 13 `supportedLocales`, wired into `format.ts` and all ~43 screens in 3 phased rollouts.

**Architecture:** Split `frontend/src/i18n/index.tsx` into modular domain catalogs (`common`, `auth`, `workspace`, `market`) with `t(key, params)` template interpolation, re-exported through `frontend/src/i18n/index.tsx` so `useAppLocale()` and `getLocaleCatalogGaps()` stay compile-time verified. Roll out screen localization in 3 passes: Auth/Onboarding/Policy, Workspace/Business/Sales, and Market/Orders/Chat.

**Tech Stack:** React Native `^0.88.2`, Expo `^58.1.2`, TypeScript `5.3`, Jest (`npm test`), `tsc --noEmit` (`npm run type-check`).

**Spec:** `docs/superpowers/specs/2026-12-24-whole-app-localization-design.md`

## Global Constraints

- Zero new npm dependencies (`package.json` unchanged).
- Strict TypeScript: never `any`, never `@ts-ignore`.
- Every shipped locale in `supportedLocales` (`en`, `pcm`, `ha`, `yo`, `ig`, `fr`, `zh-Hans`, `zh-Hant`, `ar`, `sw`, `es`, `pt`, `hi`) must define every `MessageKey` with a non-empty string (`getLocaleCatalogGaps()` returns `[]`).
- Preserve all 41 existing `MessageKey` names and meanings.
- Preserve `maxFontSizeMultiplier`, `AnimatedInput` single-error rendering, and `AuthLayout` structure on all touched screens.
- Currency remains `₦` (`NGN`); `format.ts` localizes date/number formatting without changing currency symbol.

## Review Focus

- Missing interpolation param at runtime (e.g. `params` omitted or undefined value) should leave `{{name}}` or empty-safe fallback without throwing or printing `undefined`.
- Long translated strings (`fr`, `es`, `pcm`) in buttons/tabs/chips must not clip or break `maxFontSizeMultiplier` or `minHeight >= 44` targets.
- Calling `formatDate(date, style, locale)` with a custom `AppLocale` (e.g. `'pcm'`, `'yo'`, `'ar'`) must map safely to a valid BCP-47 tag (e.g. `'en-NG'` for `'pcm'`) without throwing `RangeError`.
- Existing `AuthLayout` / `AnimatedInput` error props must still render errors exactly once under the field (no duplicate `<Text>`).
- `useAppLocale()` must still throw a clear error if called outside `LocaleProvider`, and `getLocaleMessage(locale, key)` must fall back to `en` if a runtime value is empty.

---

### Task 1: Modularize `frontend/src/i18n/` & Add Interpolation + Locale-Aware `format.ts`

**Files:**
- Create: `frontend/src/i18n/types.ts`
- Create: `frontend/src/i18n/catalogs/common.ts`
- Modify: `frontend/src/i18n/index.tsx`
- Modify: `frontend/src/utils/format.ts`
- Test: `frontend/src/i18n/__tests__/locale.test.ts`

**Interfaces:**
- Consumes: existing `supportedLocales`, `LocaleProvider`, `useAppLocale` from `frontend/src/i18n/index.tsx`.
- Produces:
  - `TranslationParams = Record<string, string | number>`
  - `t: (key: MessageKey, params?: TranslationParams) => string` on `LocaleContextValue`
  - `getLocaleMessage(locale: AppLocale, key: MessageKey, params?: TranslationParams): string`
  - `toIntlLocale(locale: AppLocale): string`
  - `formatDate(date: Date | string, style?: 'short' | 'medium' | 'long', locale?: AppLocale): string`
  - `formatNumber(value: number, locale?: AppLocale): string`

- [ ] **Step 1: Write failing tests for interpolation and `toIntlLocale` / `formatDate`**

Add tests to `frontend/src/i18n/__tests__/locale.test.ts` asserting:
- `getLocaleMessage('en', ...)` interpolates `{{param}}` placeholders and omits `undefined` crashes.
- `toIntlLocale('pcm')` returns `'en-NG'` and `formatDate(new Date('2026-12-24T00:00:00Z'), 'long', 'fr')` formats without throwing.

- [ ] **Step 2: Run Jest to verify failure**

Run: `cd frontend; npm test -- src/i18n/__tests__/locale.test.ts`
Expected: FAIL (`toIntlLocale` / interpolation params not supported yet).

- [ ] **Step 3: Create `frontend/src/i18n/types.ts` and `frontend/src/i18n/catalogs/common.ts`**

Move `supportedLocales`, `AppLocale`, `TranslationParams` into `types.ts`. Move the existing 41 `en` + 12 `translated` keys plus shared navigation/action keys (`save`, `cancel`, `continue`, `retry`, `loading`, `errorGeneric`, `close`, `done`, `search`, `optional`, `required`) into `catalogs/common.ts` with all 13 locales populated.

- [ ] **Step 4: Update `frontend/src/i18n/index.tsx` and `frontend/src/utils/format.ts`**

Update `index.tsx` to compose domain catalogs (`common` initially, ready for `auth`, `workspace`, `market`), implement `interpolate(template, params)`, and export `toIntlLocale(locale: AppLocale): string`. Update `formatDate` and `formatNumber` in `frontend/src/utils/format.ts` to accept optional `locale: AppLocale = 'en'` using `toIntlLocale(locale)`.

- [ ] **Step 5: Run tests and type-check**

Run: `cd frontend; npm test -- src/i18n/__tests__/locale.test.ts`
Run: `cd frontend; npm run type-check`
Expected: PASS, 0 TypeScript errors.

---

### Task 2: Pass 1 — Auth, Onboarding, RoleSelection, Policy & Age Gate

**Files:**
- Create: `frontend/src/i18n/catalogs/auth.ts`
- Modify: `frontend/src/i18n/index.tsx`
- Modify: `frontend/src/screens/AppLaunchIntroScreen.tsx`
- Modify: `frontend/src/screens/RoleSelectionScreen.tsx`
- Modify: `frontend/src/screens/ConsentScreen.tsx`
- Modify: `frontend/src/screens/PolicyScreen.tsx`
- Modify: `frontend/src/screens/AgePolicyGateScreen.tsx`
- Modify: `frontend/src/screens/auth/AuthLayout.tsx`
- Modify: `frontend/src/screens/auth/AuthShared.tsx`
- Modify: `frontend/src/screens/auth/AgePolicyFields.tsx`
- Modify: `frontend/src/screens/auth/AgeAssuranceNotice.tsx`
- Modify: `frontend/src/screens/auth/LoginScreen.tsx`
- Modify: `frontend/src/screens/auth/SignupScreen.tsx`
- Modify: `frontend/src/screens/auth/ForgotPasswordScreen.tsx`
- Modify: `frontend/src/screens/auth/LinkPhoneScreen.tsx`
- Modify: `frontend/src/screens/auth/QuickUnlockScreen.tsx`
- Test: `frontend/src/i18n/__tests__/locale.test.ts`

**Interfaces:**
- Consumes: `useAppLocale` from `frontend/src/i18n/index.tsx`.
- Produces: `authEn` and `authTranslated` in `frontend/src/i18n/catalogs/auth.ts` merged into `MessageKey` and `getLocaleCatalogGaps()`.

- [ ] **Step 1: Audit and extract all user-facing strings in Auth + Onboarding + Policy screens**

Read each Pass 1 screen and component to list every label, placeholder, button, validation error, modal title, and accessibility label.

- [ ] **Step 2: Create `frontend/src/i18n/catalogs/auth.ts` with all 13 locales and merge into `frontend/src/i18n/index.tsx`**

Define `AuthMessageKey` and complete `en` + 12 `translated` packs; merge into `en` and `translated` in `frontend/src/i18n/index.tsx`.

- [ ] **Step 3: Wire `useAppLocale()` (`t`) into all Pass 1 screens and auth components**

Replace hardcoded English strings with `t(...)`. Keep `AnimatedInput` `error=` single-render rule and `maxFontSizeMultiplier` intact.

- [ ] **Step 4: Run tests, type-check, and duplicate-error grep**

Run: `cd frontend; npm test -- src/i18n/__tests__/locale.test.ts`
Run: `cd frontend; npm run type-check`
Expected: PASS, 0 TypeScript errors, `getLocaleCatalogGaps()` returns `[]`.

---

### Task 3: Pass 2 — Business Setup, Home Workspace, Record Sale, Calculator & Team Invites

**Files:**
- Create: `frontend/src/i18n/catalogs/workspace.ts`
- Modify: `frontend/src/i18n/index.tsx`
- Modify: `frontend/src/screens/BusinessSetupScreen.tsx`
- Modify: `frontend/src/screens/BusinessListScreen.tsx`
- Modify: `frontend/src/screens/BuyerProfileSetupScreen.tsx`
- Modify: `frontend/src/screens/HomeWorkspaceScreen.tsx`
- Modify: `frontend/src/screens/RecordSaleScreen.tsx`
- Modify: `frontend/src/screens/CalculatorScreen.tsx`
- Modify: `frontend/src/screens/TeamInviteScreen.tsx`
- Modify: `frontend/src/screens/InvitationCodeScreen.tsx`
- Modify: `frontend/src/screens/InvitationInboxScreen.tsx`
- Test: `frontend/src/i18n/__tests__/locale.test.ts`

**Interfaces:**
- Consumes: `useAppLocale`, `formatDate`, `formatNumber` from `frontend/src/i18n/index.tsx` and `frontend/src/utils/format.ts`.
- Produces: `workspaceEn` and `workspaceTranslated` in `frontend/src/i18n/catalogs/workspace.ts` merged into `MessageKey`.

- [ ] **Step 1: Read Pass 2 screens and list all hardcoded strings + date/number calls**

Inspect the 9 Pass 2 screens for labels, headers, empty states, KPI titles, and `formatDate`/`formatNumber` calls.

- [ ] **Step 2: Create `frontend/src/i18n/catalogs/workspace.ts` with all 13 locales and merge into `frontend/src/i18n/index.tsx`**

Define `WorkspaceMessageKey` and complete `en` + 12 `translated` packs.

- [ ] **Step 3: Wire `t(...)` and `locale` into Pass 2 screens**

Replace hardcoded English strings with `t(...)` and pass `locale` to `formatDate`/`formatNumber` where dates/counts are formatted.

- [ ] **Step 4: Run tests and type-check**

Run: `cd frontend; npm test -- src/i18n/__tests__/locale.test.ts`
Run: `cd frontend; npm run type-check`
Expected: PASS, 0 TypeScript errors.

---

### Task 4: Pass 3 — Market, Marketplace, Orders, Delivery, Insights, Perks & Chat

**Files:**
- Create: `frontend/src/i18n/catalogs/market.ts`
- Modify: `frontend/src/i18n/index.tsx`
- Modify: `frontend/src/screens/MarketNavigation.tsx`
- Modify: `frontend/src/screens/MarketplaceScreen.tsx`
- Modify: `frontend/src/screens/MarketplaceProductPreview.tsx`
- Modify: `frontend/src/screens/StorefrontScreen.tsx`
- Modify: `frontend/src/screens/StorefrontPreview.tsx`
- Modify: `frontend/src/screens/ChatScreens.tsx`
- Modify: `frontend/src/screens/market/common.tsx`
- Modify: `frontend/src/screens/market/MarketHomeScreen.tsx`
- Modify: `frontend/src/screens/market/MarketIntelScreen.tsx`
- Modify: `frontend/src/screens/market/InsightsScreen.tsx`
- Modify: `frontend/src/screens/market/ListingDetailScreen.tsx`
- Modify: `frontend/src/screens/market/MyListingsScreen.tsx`
- Modify: `frontend/src/screens/market/OrderScreens.tsx`
- Modify: `frontend/src/screens/market/DeliveryScreen.tsx`
- Modify: `frontend/src/screens/market/SellerPageScreen.tsx`
- Modify: `frontend/src/screens/market/PerksAndPayoutScreens.tsx`
- Test: `frontend/src/i18n/__tests__/locale.test.ts`

**Interfaces:**
- Consumes: `useAppLocale`, `formatDate`, `formatNumber`.
- Produces: `marketEn` and `marketTranslated` in `frontend/src/i18n/catalogs/market.ts` merged into `MessageKey`.

- [ ] **Step 1: Read Pass 3 screens and list all hardcoded UI strings**

Inspect the market, storefront, order, delivery, insights, perks, and chat screens for user-facing strings.

- [ ] **Step 2: Create `frontend/src/i18n/catalogs/market.ts` with all 13 locales and merge into `frontend/src/i18n/index.tsx`**

Define `MarketMessageKey` and complete `en` + 12 `translated` packs.

- [ ] **Step 3: Wire `t(...)` and `locale` into Pass 3 screens**

Replace hardcoded English strings with `t(...)` and pass `locale` to `formatDate`/`formatNumber`.

- [ ] **Step 4: Run full frontend test suite and type-check**

Run: `cd frontend; npm test`
Run: `cd frontend; npm run type-check`
Expected: PASS, 0 TypeScript errors, all locale and navigation tests green.

---

### Self-Review

1. **Spec coverage:** Modular catalogs (`common`, `auth`, `workspace`, `market`), interpolation `t(key, params)`, locale-aware `format.ts`, all 13 locales verified by `getLocaleCatalogGaps()`, 3-pass screen rollout — all covered across Tasks 1–4.
2. **Step scan:** Every step names exact files, commands, and expected outputs.
3. **Type consistency:** `MessageKey`, `AppLocale`, `TranslationParams`, `toIntlLocale`, `formatDate`, `formatNumber`, `getLocaleMessage` match across Tasks 1–4.
4. **Review Focus:** Interpolation edge cases, long-string layout safety, BCP-47 `toIntlLocale` mapping, single-error `AnimatedInput` rule, and `LocaleProvider` boundary are all captured.
5. **Proportion:** Concise plan proportional to the spec.

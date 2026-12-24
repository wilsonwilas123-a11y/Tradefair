# Phase 1 — Age gate, teen rules, consents, and policy screens

## Scope

Extend the existing auth, consent, AdMob, and policy surfaces. Do not implement phases 2–5.

## Backend

- Add an optional date of birth to `User`.
- Derive `is_under_18` on the server for account responses and protected behavior.
- Require a birth date and the applicable policy/parental-consent choices during registration and OAuth account creation.
- Extend the existing append-only `user_consents` model instead of creating another consent system.
- Keep KYC as an external-provider integration placeholder only; do not store ID photos or create escrow/wallet behavior.
- Add migration `20261223_15_age_gate_consents`.
- Add focused tests for under-18, adult, invalid dates, consent recording, and no KYC-document storage.

## Frontend

- Add a birth-date step before account creation and before social account creation.
- Add teen-safe policy copy and a policy screen using existing navigation and auth patterns.
- Record terms, privacy, and under-18/parental-consent choices through the existing consent API.
- Configure AdMob for under-18 users with non-personalized ads in every country.
- Keep the existing AdMob `AdBox` and feed integration.
- No Google Play Billing, Paystack entitlement, wallet, escrow, or AI implementation in this phase.

## Verification

- Backend: focused pytest, then relevant auth/perks suite.
- Frontend: `npm run type-check`.
- QA: duplicate consent/error rendering, navigation/back flow, and teen-ad request configuration.

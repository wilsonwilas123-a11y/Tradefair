# Auth Font Sizes, Inline Errors, and Check Mark Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Reduce auth-screen fonts ~3px to medium scale, replace Alert popups with inline red errors on invalid/incomplete input for business and buyer login and signup, and shrink the terms check mark.

**Architecture:** Edit LoginScreen, SignupScreen (business & buyer roles), and LinkPhoneScreen. Add inline error state per field, render red error Text under each Input, validate inline instead of only via Alert, shrink terms check mark from scaleFont(14) to ~10, and reduce scaleFont sizes by ~3 across titles, buttons, inputs, labels.

**Tech Stack:** React Native 0.73 + Expo 58 + TypeScript 5.3; existing `authPalette.error` (#DC2626), `Input.error` prop, `getMaxFontSizeMultiplier`.

**Spec:** Inline design agreed in this session (fonts −3, red inline errors, check mark ~10).

## Global Constraints

- Fonts on `>=375dp` phones stay at ~1.0×; scale down only on `<360dp` (anti-magnification rule).
- Use `useWindowDimensions()` via `useResponsive()`, never static `Dimensions.get('window')`.
- Cap fonts with `maxFontSizeMultiplier`; error text uses `getMaxFontSizeMultiplier('badge')` (1.1).
- Error color `#DC2626` (`authPalette.error`); never `float`/placeholder logic.
- Strict TypeScript, no `any`/`@ts-ignore`.
- Touch targets `minHeight >= 44px`; keep primary CTAs at `minHeight: 56`.

## Review Focus

- Empty fields submitted → inline red error under each empty field, no Alert.
- Invalid email format → inline red error under email field.
- Short/weak password → inline red error under password field.
- Terms unchecked on signup → inline red error under terms row.
- Check mark size ~10 (not 14) and still legible/tappable at 44px touch target.

## Tasks

### Task 1: LoginScreen — inline field errors, smaller fonts, smaller icons

**Files:**
- Modify: `frontend/src/screens/auth/LoginScreen.tsx`

**Interfaces:**
- Consumes: existing `handleLogin`, `mode`, `identifier`, `password` state.
- Produces: `identifierError`, `passwordError` state; `validateLogin()` returns boolean; renders red `error` Text under identifier and password Inputs.

- [ ] **Step 1:** Add `identifierError`/`passwordError` state and `validateLogin()` that sets them and returns false on empty/invalid input; clear errors on input change.
- [ ] **Step 2:** Reduce `scaleFont` sizes by ~3: title 34→31, subtitle 16→13, modeText 13→10, fieldIcon 19→16, eye 20→17, arrow 18→15, countryDial 15→12, countryFlag 20→17, forgotText 15→12, buttonText 18→15, socialText 16→13, GoogleLogo 20→17, apple icon 20→17, footerText/link 16→13.
- [ ] **Step 3:** Pass `error={identifierError}` to identifier Input and `error={passwordError}` to password Input; render red error Text under each when set.
- [ ] **Step 4:** `handleLogin` calls `validateLogin()` first; only `Alert.alert` on network/API failure, not validation.
- [ ] **Step 5:** Run `cd frontend && npx tsc --noEmit`; verify zero errors. Commit.

### Task 2: SignupScreen — inline field errors, smaller fonts, smaller check mark

**Files:**
- Modify: `frontend/src/screens/auth/SignupScreen.tsx`

**Interfaces:**
- Consumes: existing `handleSignup`, `fullName`/`phone`/`email`/`password`/`acceptedTerms` state.
- Produces: per-field error states (`nameError`, `phoneError`, `emailError`, `passwordError`, `termsError`); `validateSignup()` returns boolean; red error Text under each Input and under terms row.

- [ ] **Step 1:** Add per-field error states and `validateSignup()` covering name length ≥2, phone non-empty, email format, password ≥6 alphanumeric, terms checked; clear errors on input change.
- [ ] **Step 2:** Reduce `scaleFont` sizes by ~3 across title, subtitle, fieldIcon 19→16, eye 20→17, arrow 18→15, countryDial 15→12, countryFlag 20→17, passwordHint 14→11, termsText/link 14→11, buttonText 18→15, socialText 16→13, footerText/link 16→13, checkbox text 14→11.
- [ ] **Step 3:** Pass `error` prop to each Input; render red error Text under each field and under terms row when set.
- [ ] **Step 4:** Change terms check mark `scaleFont(14)` → `scaleFont(10)`; keep checkbox touch target `Math.max(44, ...)`.
- [ ] **Step 5:** `handleSignup` calls `validateSignup()` first; only `Alert.alert` on API failure.
- [ ] **Step 6:** Run `cd frontend && npx tsc --noEmit`; verify zero errors. Commit.

### Task 3: LinkPhoneScreen — inline field errors, smaller fonts

**Files:**
- Modify: `frontend/src/screens/auth/LinkPhoneScreen.tsx`

**Interfaces:**
- Consumes: existing `handleSendCode`, `handleVerify`, `phone`/`otp` state, `error` state.
- Produces: inline red error Text under phone Input and OTP Input; keep existing `error` state rendered inline.

- [ ] **Step 1:** Render existing `error` as inline red Text under the phone Input (phone step) and under OTP Input (otp step) instead of/in addition to current placement; keep `errorBox` styling.
- [ ] **Step 2:** Reduce `scaleFont` sizes by ~3: title 32→29, subtitle 16→13, stepBadgeText 12→9, countryDial 15→12, countryFlag 20→17, otpInput 24→21, errorText 14→11, buttonText 18→15, arrow 18→15, linkText 14→11, footerText/link 16→13, shield icon 14→11.
- [ ] **Step 3:** Run `cd frontend && npx tsc --noEmit`; verify zero errors. Commit.

### Task 4: Verification

**Files:**
- None (verification only).

- [ ] **Step 1:** Run `cd frontend && npx tsc --noEmit`; confirm zero TypeScript errors across all three screens.
- [ ] **Step 2:** Audit the four device profiles (320×568, 375×812, 412×915/430×932, fontScale 1.3) for no horizontal overflow and no clipped CTAs.
- [ ] **Step 3:** Commit any remaining changes. Done.

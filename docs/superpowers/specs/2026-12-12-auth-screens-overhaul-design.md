# Auth Screens Overhaul — Design Specification

## Intent & Why
Transform TradeFair's authentication screens (Login, Signup, Forgot Password, Verification) into a polished, consistent, and delightful experience that:
- Feels native and responsive on any phone (320px–430dp+)
- Provides clear, animated error feedback without layout jumps
- Uses shared design tokens for consistency
- Supports hardware back button and swipe-back gestures

---

## Goals
- [ ] Pure white backgrounds (#FFFFFF) everywhere — status bar, page, footer
- [ ] Sticky footer never covers content; forms scroll properly
- [ ] Remove floating gear button from auth screens
- [ ] Native navigation with back arrow + slide transitions
- [ ] Single `AnimatedInput` component: pulse ring + shake on error
- [ ] Phone field (selector + number) rings as one unit
- [ ] Red error text with icon under field only, animated, no layout jump
- [ ] Error replaces hint (password rule) instead of stacking
- [ ] No duplicate errors (no banner/toast + inline)
- [ ] Staggered entrance animations, button press feedback, loading state
- [ ] Keyboard-safe layout everywhere

---

## Non-Goals
- Dark mode (light only per spec)
- Biometric auth (out of scope)
- Social login implementation (UI only, logic is "Coming soon")

---

## Approaches Considered

### 1. Full rewrite with new `AnimatedInput` + new screens (Recommended)
- Build one reusable `AnimatedInput` with Framer Motion/Reanimated animations
- Create new screen components from scratch using shared tokens
- Pros: Clean, maintainable, consistent, follows all requirements
- Cons: More initial work

### 2. Incremental patching of existing screens
- Modify existing `Input` and screens incrementally
- Pros: Less code churn
- Cons: Hard to get animations right, inconsistent patterns, tech debt remains

### 3. Hybrid: New `AnimatedInput`, refactor screens in place
- Build `AnimatedInput` as new component
- Refactor Login/Signup to use it, add Forgot/Verification screens
- Pros: Balanced approach

**Decision: Approach 1** — Full rewrite ensures consistency, proper animations, and clean architecture.

---

## Design Tokens (Single Source: `frontend/src/theme/auth-tokens.ts`)

```typescript
export const authTokens = {
  colors: {
    background: '#FFFFFF',
    surface: '#FFFFFF',
    border: '#E0E7DF',
    borderFocus: '#005641',
    borderError: '#DC2626',
    textPrimary: '#10221F',
    textSecondary: '#5D6E68',
    textHint: '#5D6E68',
    textError: '#DC2626',
    textLink: '#005641',
    buttonPrimary: '#005641',
    buttonPrimaryText: '#FFFFFF',
    buttonSecondaryBorder: '#E0E7DF',
    buttonSecondaryBg: '#FFFFFF',
    buttonSecondaryText: '#111814',
    checkboxBg: '#FFFFFF',
    checkboxBorder: '#D3DDD6',
    checkboxCheckedBg: '#005641',
    checkboxCheckedBorder: '#005641',
    checkboxIcon: '#FFFFFF',
    dividerLine: '#D3DDD6',
    dividerText: '#5D6E68',
    footerBg: '#FFFFFF',
    footerBorder: '#E0E7DF',
    icon: '#5E706A',
    errorBg: '#FEF2F2',
    green: '#005641',
  },
  spacing: {
    screenPadding: 24,
    fieldGap: 16,
    sectionGap: 24,
    footerHeight: 66,
    headerHeight: 56,
  },
  radius: {
    field: 12,
    button: 12,
    checkbox: 4,
    pill: 9,
  },
  typography: {
    display: { fontSize: 31, lineHeight: 39, weight: '700', letterSpacing: -0.6 },
    headline: { fontSize: 15, lineHeight: 22, weight: '700' },
    body: { fontSize: 13, lineHeight: 21, weight: '400' },
    label: { fontSize: 12, lineHeight: 17, weight: '600' },
    labelSm: { fontSize: 11, lineHeight: 17, weight: '400' },
  },
  motion: {
    entranceStagger: 60,
    shakeDuration: 300,
    pulseDuration: 400,
    fadeDuration: 200,
    pressScale: 0.98,
  },
  touchTarget: 48,
} as const;
```

---

## Component Architecture

### 1. `AnimatedInput` (`frontend/src/components/common/AnimatedInput.tsx`)
**Props:**
```typescript
interface AnimatedInputProps {
  label: string;
  value: string;
  onChangeText: (text: string) => void;
  error?: string;
  hint?: string;
  placeholder?: string;
  keyboardType?: 'default' | 'email-address' | 'phone-pad' | 'number-pad';
  secureTextEntry?: boolean;
  autoComplete?: string;
  leftAdornment?: ReactNode;
  rightAdornment?: ReactNode;
  onFocus?: () => void;
  onBlur?: () => void;
  // Phone field: selector + number as one unit
  isPhoneField?: boolean;
  countrySelector?: ReactNode;
}
```

**Behavior:**
- Default state: thin border (`border`), label above
- Focus: border thickens to 2px, color `borderFocus`
- Error: border becomes `borderError` (red), **pulse ring animation** (scale 1→1.02→1, opacity fade) + **shake animation** (translateX: -4, 4, -4, 0)
- Error text appears below with small icon (⚠), fade+slide-down (no layout jump — reserve space)
- When `hint` exists and `error` appears: hint **cross-fades** to error (no stacking)
- Phone field: wraps selector + input in single container; error ring encompasses both

### 2. `AuthLayout` (`frontend/src/screens/auth/AuthLayout.tsx`)
Wrapper providing:
- Pure white `SafeAreaView` background
- `KeyboardAvoidingView` + `ScrollView` (content scrolls, footer sticky)
- Staggered entrance animation for children
- Custom header with back arrow (when `showBack=true`)
- Footer slot (sign in/up link) — never covers content

### 3. Screens (all in `frontend/src/screens/auth/`)
- `LoginScreen.tsx` — Phone/Email/Business tabs, password, forgot link, social
- `SignupScreen.tsx` — Name, phone (with selector), email, password+hint, terms, social
- `ForgotPasswordScreen.tsx` — Email/phone input, send link button, back to login
- `VerificationScreen.tsx` — 6-digit code inputs (auto-advance), resend timer, change number link

---

## Navigation & Transitions
- Use `createNativeStackNavigator` with `presentation: 'card'` (default slide)
- Custom header: back arrow left, title center, smooth cross-fade on push/pop
- Hardware back button handled by React Navigation automatically
- Swipe-back enabled by default on iOS; Android uses back gesture

---

## Error Handling Rules
1. **Single render**: Error state lives in screen component; `AnimatedInput` receives `error` prop
2. **Clear on change**: `onChangeText` clears error for that field immediately
3. **No duplicates**: Never show same error in Alert/banner/toast + inline
4. **Specific messages**:
   - Phone: "Enter a valid Nigerian phone number"
   - Email: "Enter a valid email address"
   - Password: "Use at least 6 letters and numbers"
   - Name: "Enter your name"
   - Terms: "Please agree to the Terms of Service and Privacy Policy"
   - Code: "Enter the 6-digit code"

---

## Responsive Rules (Anti-Magnification)
- Use `useResponsive()` hook (already exists) for all sizing
- Width factor: clamp 0.8–1.05 (never inflate ≥375dp)
- Height factor: clamp 0.75–1.05
- Font scale: cap at 1.2 via `maxFontSizeMultiplier`
- Touch targets: min 48px (use `touchTarget` from spacing)
- Test viewports: 320×568, 375×812, 412×915, 430×932, fontScale 1.3

---

## File Structure Changes

### New Files
```
frontend/src/theme/auth-tokens.ts           # Shared design tokens
frontend/src/components/common/AnimatedInput.tsx  # Core animated input
frontend/src/screens/auth/AuthLayout.tsx    # Layout wrapper
frontend/src/screens/auth/ForgotPasswordScreen.tsx
frontend/src/screens/auth/VerificationScreen.tsx
```

### Modified Files
```
frontend/src/screens/auth/LoginScreen.tsx       # Use AnimatedInput, AuthLayout
frontend/src/screens/auth/SignupScreen.tsx      # Use AnimatedInput, AuthLayout
frontend/src/screens/auth/AuthShared.tsx        # Remove gear, update palette
frontend/src/App.tsx                            # Add new routes
```

### Deleted/Unused
- Floating gear button logic (remove from AuthShared)

---

## Implementation Order
1. Create `auth-tokens.ts` (single source of truth)
2. Build `AnimatedInput` with Reanimated 3 (pulse + shake + error animation)
3. Build `AuthLayout` with staggered entrance + sticky footer
4. Refactor `LoginScreen` → use new components
5. Refactor `SignupScreen` → use new components
6. Build `ForgotPasswordScreen`
7. Build `VerificationScreen`
8. Update `App.tsx` routes + navigation options
9. Update `AuthShared.tsx` (remove gear, pure white header)
10. Type-check + test on 4 viewports

---

## Verification Checklist
- [ ] `npm run type-check` passes
- [ ] Backgrounds pure white (#FFFFFF) on all screens
- [ ] Footer never covers checkbox/fields (scroll works)
- [ ] No floating gear button
- [ ] Back arrow appears, swipe-back works
- [ ] AnimatedInput: pulse ring + shake on error
- [ ] Phone field rings as unit
- [ ] Error text with icon, fade+slide, no layout jump
- [ ] Error replaces hint (cross-fade)
- [ ] No duplicate errors
- [ ] Staggered entrance (title → fields → button → footer)
- [ ] Button press scale feedback (0.98)
- [ ] Loading spinner on submit
- [ ] Keyboard avoids input, footer stays visible
- [ ] Tested: 320×568, 375×812, 412×915, 430×932, fontScale 1.3
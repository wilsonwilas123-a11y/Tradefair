# Auth Screens Overhaul Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Transform TradeFair's auth screens (Login, Signup, Forgot Password, Verification) into a polished, consistent experience with pure white backgrounds, animated error feedback, native navigation, and shared design tokens.

**Architecture:** Build a new `AnimatedInput` component with Reanimated 3 for pulse+shake error animations, an `AuthLayout` wrapper for staggered entrance and sticky footer, then refactor Login/Signup and create ForgotPassword/Verification screens using shared `authTokens`. All sizing uses existing `useResponsive()` hook for anti-magnification.

**Tech Stack:** React Native 0.73, Expo 58, TypeScript 5.3, React Navigation 6, Reanimated 3, react-native-safe-area-context, react-native-gesture-handler.

**Spec:** docs/superpowers/specs/2026-12-12-auth-screens-overhaul-design.md

## Global Constraints
- Pure white backgrounds (#FFFFFF) everywhere — status bar, page, footer
- Zero horizontal overflow at 320px–430dp+; anti-magnification: widthFactor clamp 0.8–1.05, heightFactor clamp 0.75–1.05
- Touch targets ≥48px (use `touchTarget` from spacing)
- Font scaling capped via `maxFontSizeMultiplier` (body: 1.2, button: 1.15, badge: 1.1)
- Single design-token file: `frontend/src/theme/auth-tokens.ts`
- No duplicate errors (inline only, no banner/toast/alert duplicates)
- Error replaces hint via cross-fade, no layout jump (reserve space)
- Keyboard-safe: `KeyboardAvoidingView` + `ScrollView` with sticky footer
- Native navigation: `createNativeStackNavigator` with back arrow + slide transitions
- Reanimated 3 for animations (pulse ring, shake, fade/slide, stagger, press scale)
- TypeScript strict: no `any`, no `@ts-ignore`
- `npm run type-check` must pass (npx tsc --noEmit)

## Review Focus
1. **Phone field as unit**: selector + input must ring together on error — test with invalid Nigerian number
2. **Error/hint cross-fade**: password hint disappears as error appears, no stacking — test rapid submit→type→submit
3. **No layout jump**: error space reserved, fade+slide only — test on 320px width with fontScale 1.3
4. **Footer never covers content**: ScrollView + KeyboardAvoidingView — test with keyboard open on small screen
5. **Back navigation**: hardware back + swipe-back work on all auth screens — test deep stack (Signup→Login→Forgot)

---

### Task 1: Create Auth Design Tokens

**Files:**
- Create: `frontend/src/theme/auth-tokens.ts`

**Interfaces:**
- Produces: `authTokens` object with `colors`, `spacing`, `radius`, `typography`, `motion`, `touchTarget`

- [ ] **Step 1: Write the failing test**

```typescript
// frontend/src/theme/__tests__/auth-tokens.test.ts
import { authTokens } from '../auth-tokens';

test('authTokens exports all required token categories', () => {
  expect(authTokens).toHaveProperty('colors');
  expect(authTokens).toHaveProperty('spacing');
  expect(authTokens).toHaveProperty('radius');
  expect(authTokens).toHaveProperty('typography');
  expect(authTokens).toHaveProperty('motion');
  expect(authTokens).toHaveProperty('touchTarget');
});

test('colors.background is pure white', () => {
  expect(authTokens.colors.background).toBe('#FFFFFF');
  expect(authTokens.colors.surface).toBe('#FFFFFF');
  expect(authTokens.colors.footerBg).toBe('#FFFFFF');
});

test('spacing.touchTarget is at least 48', () => {
  expect(authTokens.touchTarget).toBeGreaterThanOrEqual(48);
});

test('motion values are positive numbers', () => {
  expect(authTokens.motion.entranceStagger).toBeGreaterThan(0);
  expect(authTokens.motion.shakeDuration).toBeGreaterThan(0);
  expect(authTokens.motion.pulseDuration).toBeGreaterThan(0);
  expect(authTokens.motion.fadeDuration).toBeGreaterThan(0);
  expect(authTokens.motion.pressScale).toBeLessThan(1);
  expect(authTokens.motion.pressScale).toBeGreaterThan(0);
});
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd frontend && npm test -- src/theme/__tests__/auth-tokens.test.ts`
Expected: FAIL — file doesn't exist

- [ ] **Step 3: Implement `authTokens` in `frontend/src/theme/auth-tokens.ts`**

Exact values from spec. Export as `const` with `as const` for inference.

- [ ] **Step 4: Run test to verify it passes**

Run: `cd frontend && npm test -- src/theme/__tests__/auth-tokens.test.ts`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add frontend/src/theme/auth-tokens.ts frontend/src/theme/__tests__/auth-tokens.test.ts
git commit -m "feat(auth): add auth design tokens"
```

---

### Task 2: Build AnimatedInput Component

**Files:**
- Create: `frontend/src/components/common/AnimatedInput.tsx`
- Create: `frontend/src/components/common/__tests__/AnimatedInput.test.tsx`

**Interfaces:**
- Consumes: `authTokens` from `@theme/auth-tokens`, `useResponsive` from `@utils/scaling`
- Produces: `AnimatedInput` component with props per spec

- [ ] **Step 1: Write the failing test**

```typescript
// frontend/src/components/common/__tests__/AnimatedInput.test.tsx
import React from 'react';
import { render, fireEvent, act } from '@testing-library/react-native';
import { AnimatedInput } from '../AnimatedInput';

test('renders label, input, and error when provided', () => {
  const { getByLabelText, getByText, queryByText } = render(
    <AnimatedInput label="Email" value="" onChangeText={jest.fn()} error="Invalid email" />
  );
  expect(getByLabelText('Email')).toBeTruthy();
  expect(getByText('Invalid email')).toBeTruthy();
});

test('shows hint when no error, hides hint when error appears', () => {
  const { getByText, queryByText, rerender } = render(
    <AnimatedInput label="Password" value="" onChangeText={jest.fn()} hint="Use 6+ chars" />
  );
  expect(getByText('Use 6+ chars')).toBeTruthy();
  rerender(<AnimatedInput label="Password" value="" onChangeText={jest.fn()} hint="Use 6+ chars" error="Too short" />);
  expect(queryByText('Use 6+ chars')).toBeNull();
  expect(getByText('Too short')).toBeTruthy();
});

test('clears error on change', () => {
  const onChange = jest.fn();
  const { getByText, queryByText } = render(
    <AnimatedInput label="Email" value="bad" onChangeText={onChange} error="Invalid" />
  );
  expect(getByText('Invalid')).toBeTruthy();
  act(() => fireEvent.changeText(getByLabelText('Email'), 'good@email.com'));
  expect(queryByText('Invalid')).toBeNull();
});

test('phone field renders selector + input as single unit', () => {
  const selector = <Text testID="selector">+234</Text>;
  const { getByTestId } = render(
    <AnimatedInput label="Phone" value="" onChangeText={jest.fn()} isPhoneField countrySelector={selector} />
  );
  expect(getByTestId('selector')).toBeTruthy();
});
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd frontend && npm test -- src/components/common/__tests__/AnimatedInput.test.tsx`
Expected: FAIL — component doesn't exist

- [ ] **Step 3: Implement `AnimatedInput` in `frontend/src/components/common/AnimatedInput.tsx`**

Use Reanimated 3 (`useSharedValue`, `useAnimatedStyle`, `withTiming`, `withSequence`, `withDelay`, `runOnJS`).
- Container reserves error space (height = 0 when no error, animated to full height)
- Error text: fade in (opacity 0→1) + slide down (translateY -8→0) simultaneously
- Hint: cross-fade with error (opacity 1→0 while error 0→1)
- Focus ring: border 1px → 2px, color `borderFocus`
- Error ring: border color `borderError`, pulse animation (scale 1→1.02→1, opacity fade) + shake (translateX sequence)
- Phone field: wrapper gets error ring encompassing both selector and input
- `maxFontSizeMultiplier` from `getMaxFontSizeMultiplier('input')`
- Touch target ≥48px for input wrapper

- [ ] **Step 4: Run test to verify it passes**

Run: `cd frontend && npm test -- src/components/common/__tests__/AnimatedInput.test.tsx`
Expected: PASS

- [ ] **Step 5: Type-check**

Run: `cd frontend && npm run type-check`
Expected: PASS (zero errors)

- [ ] **Step 6: Commit**

```bash
git add frontend/src/components/common/AnimatedInput.tsx frontend/src/components/common/__tests__/AnimatedInput.test.tsx
git commit -m "feat(auth): add AnimatedInput with pulse+shake error animations"
```

---

### Task 3: Build AuthLayout Wrapper

**Files:**
- Create: `frontend/src/screens/auth/AuthLayout.tsx`
- Create: `frontend/src/screens/auth/__tests__/AuthLayout.test.tsx`

**Interfaces:**
- Consumes: `authTokens`, `useResponsive`
- Produces: `AuthLayout` component with `children`, `showBack`, `onBack`, `footer` props

- [ ] **Step 1: Write the failing test**

```typescript
// frontend/src/screens/auth/__tests__/AuthLayout.test.tsx
import React from 'react';
import { render } from '@testing-library/react-native';
import { AuthLayout } from '../AuthLayout';

test('renders pure white background', () => {
  const { getByTestId } = render(
    <AuthLayout testID="layout"><Text>Content</Text></AuthLayout>
  );
  expect(getByTestId('layout').props.style.backgroundColor).toBe('#FFFFFF');
});

test('shows back arrow when showBack=true', () => {
  const { getByTestId } = render(
    <AuthLayout showBack onBack={jest.fn()}><Text>Content</Text></AuthLayout>
  );
  expect(getByTestId('back-button')).toBeTruthy();
});

test('renders footer in sticky position', () => {
  const { getByText } = render(
    <AuthLayout footer={<Text testID="footer">Footer</Text>}><Text>Content</Text></AuthLayout>
  );
  expect(getByText('Footer')).toBeTruthy();
});

test('content is scrollable', () => {
  const { getByTestId } = render(
    <AuthLayout><View testID="scroll"><Text>Content</Text></View></AuthLayout>
  );
  expect(getByTestId('scroll').props.style.flexGrow).toBe(1);
});
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd frontend && npm test -- src/screens/auth/__tests__/AuthLayout.test.tsx`
Expected: FAIL

- [ ] **Step 3: Implement `AuthLayout` in `frontend/src/screens/auth/AuthLayout.tsx`**

- `SafeAreaView` with `backgroundColor: authTokens.colors.background` (#FFFFFF)
- `KeyboardAvoidingView` (behavior: 'padding' on iOS, 'height' on Android) + `ScrollView` with `contentContainerStyle={{ flexGrow: 1, paddingBottom: authTokens.spacing.footerHeight }}`
- Header: conditional back arrow (TouchableOpacity with Ionicons `chevron-back`, size 24, hitSlop 16) + title
- Staggered entrance: `useSharedValue(0)` → `withDelay(index * entranceStagger, withTiming(1))` for each child via `Animated.View` wrapper
- Footer slot: rendered after ScrollView, absolute bottom or in KeyboardAvoidingView with `keyboardVerticalOffset`
- Status bar: `StatusBar` with `backgroundColor="#FFFFFF"`, `barStyle="dark-content"`

- [ ] **Step 4: Run test to verify it passes**

Run: `cd frontend && npm test -- src/screens/auth/__tests__/AuthLayout.test.tsx`
Expected: PASS

- [ ] **Step 5: Type-check**

Run: `cd frontend && npm run type-check`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add frontend/src/screens/auth/AuthLayout.tsx frontend/src/screens/auth/__tests__/AuthLayout.test.tsx
git commit -m "feat(auth): add AuthLayout with staggered entrance and sticky footer"
```

---

### Task 4: Refactor LoginScreen

**Files:**
- Modify: `frontend/src/screens/auth/LoginScreen.tsx`
- Test: `frontend/src/screens/auth/__tests__/LoginScreen.test.tsx`

**Interfaces:**
- Consumes: `AnimatedInput`, `AuthLayout`, `authTokens`, `useResponsive`, `CountryPicker`
- Produces: Refactored `LoginScreen` using new components

- [ ] **Step 1: Write the failing test**

```typescript
// frontend/src/screens/auth/__tests__/LoginScreen.test.tsx
import React from 'react';
import { render, fireEvent, act } from '@testing-library/react-native';
import { LoginScreen } from '../LoginScreen';

test('renders three mode tabs: Phone, Email, Business', () => {
  const { getByText } = render(<LoginScreen navigation={{navigate:jest.fn()}} onLogin={jest.fn()} />);
  expect(getByText('Phone')).toBeTruthy();
  expect(getByText('Email')).toBeTruthy();
  expect(getByText('Business')).toBeTruthy();
});

test('phone mode shows country selector + input as one unit', () => {
  const { getByTestId } = render(<LoginScreen navigation={{navigate:jest.fn()}} onLogin={jest.fn()} />);
  expect(getByTestId('country-selector')).toBeTruthy();
  expect(getByTestId('phone-input')).toBeTruthy();
});

test('shows error under field only, with icon', () => {
  const { getByText, getByTestId } = render(<LoginScreen navigation={{navigate:jest.fn()}} onLogin={jest.fn()} />);
  act(() => fireEvent.press(getByText('Sign In')));
  expect(getByTestId('identifier-error')).toBeTruthy();
  expect(getByTestId('password-error')).toBeTruthy();
});

test('forgot password link navigates', () => {
  const navigation = { navigate: jest.fn() };
  const { getByText } = render(<LoginScreen navigation={navigation} onLogin={jest.fn()} />);
  act(() => fireEvent.press(getByText('Forgot password?')));
  expect(navigation.navigate).toHaveBeenCalledWith('ForgotPassword');
});

test('back arrow appears and works', () => {
  const navigation = { navigate: jest.fn(), goBack: jest.fn() };
  const { getByTestId } = render(<LoginScreen navigation={navigation} onLogin={jest.fn()} />);
  expect(getByTestId('back-button')).toBeTruthy();
  act(() => fireEvent.press(getByTestId('back-button')));
  expect(navigation.goBack).toHaveBeenCalled();
});
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd frontend && npm test -- src/screens/auth/__tests__/LoginScreen.test.tsx`
Expected: FAIL (old implementation)

- [ ] **Step 3: Implement refactored `LoginScreen` in `frontend/src/screens/auth/LoginScreen.tsx`**

- Wrap entire screen in `AuthLayout` with `showBack=true`, `onBack={() => navigation.goBack()}`
- Use `AnimatedInput` for identifier (dynamic label/placeholder per mode) and password
- Phone mode: `isPhoneField=true`, `countrySelector` with flag + dial code + chevron
- Mode tabs: keep segmented control, but style with `authTokens`
- Error states: per-field, cleared on `onChangeText`
- Forgot password: `TouchableOpacity` → `navigation.navigate('ForgotPassword')`
- Social buttons: keep, disabled during OAuth loading
- Primary button: loading state shows spinner, press scale feedback via `activeOpacity` + Reanimated `useAnimatedStyle` for scale
- Staggered entrance: `AuthLayout` handles; ensure children are `Animated.View` compatible

- [ ] **Step 4: Run test to verify it passes**

Run: `cd frontend && npm test -- src/screens/auth/__tests__/LoginScreen.test.tsx`
Expected: PASS

- [ ] **Step 5: Type-check**

Run: `cd frontend && npm run type-check`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add frontend/src/screens/auth/LoginScreen.tsx frontend/src/screens/auth/__tests__/LoginScreen.test.tsx
git commit -m "feat(auth): refactor LoginScreen with AnimatedInput and AuthLayout"
```

---

### Task 5: Refactor SignupScreen

**Files:**
- Modify: `frontend/src/screens/auth/SignupScreen.tsx`
- Test: `frontend/src/screens/auth/__tests__/SignupScreen.test.tsx`

**Interfaces:**
- Consumes: `AnimatedInput`, `AuthLayout`, `authTokens`, `useResponsive`, `CountryPicker`
- Produces: Refactored `SignupScreen` using new components

- [ ] **Step 1: Write the failing test**

```typescript
// frontend/src/screens/auth/__tests__/SignupScreen.test.tsx
import React from 'react';
import { render, fireEvent, act } from '@testing-library/react-native';
import { SignupScreen } from '../SignupScreen';

test('renders all fields: name, phone, email, password, terms', () => {
  const { getByLabelText, getByText } = render(<SignupScreen navigation={{navigate:jest.fn()}} onSignup={jest.fn()} />);
  expect(getByLabelText('Business or Full Name')).toBeTruthy();
  expect(getByLabelText('Phone Number')).toBeTruthy();
  expect(getByLabelText('Email Address')).toBeTruthy();
  expect(getByLabelText('Password')).toBeTruthy();
  expect(getByText('I agree to TradeFair\'s Terms of Service and Privacy Policy.')).toBeTruthy();
});

test('password hint cross-fades to error on invalid submit', () => {
  const { getByText, queryByText, getByLabelText } = render(<SignupScreen navigation={{navigate:jest.fn()}} onSignup={jest.fn()} />);
  expect(getByText('Use at least 6 letters and numbers.')).toBeTruthy();
  act(() => fireEvent.press(getByText('Create Account')));
  expect(queryByText('Use at least 6 letters and numbers.')).toBeNull();
  expect(getByText('Use at least 6 letters and numbers (no symbols).')).toBeTruthy();
});

test('terms checkbox error appears under checkbox', () => {
  const { getByText, getByTestId } = render(<SignupScreen navigation={{navigate:jest.fn()}} onSignup={jest.fn()} />);
  act(() => fireEvent.press(getByText('Create Account')));
  expect(getByTestId('terms-error')).toBeTruthy();
});

test('back arrow works', () => {
  const navigation = { navigate: jest.fn(), goBack: jest.fn() };
  const { getByTestId } = render(<SignupScreen navigation={navigation} onSignup={jest.fn()} />);
  act(() => fireEvent.press(getByTestId('back-button')));
  expect(navigation.goBack).toHaveBeenCalled();
});
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd frontend && npm test -- src/screens/auth/__tests__/SignupScreen.test.tsx`
Expected: FAIL

- [ ] **Step 3: Implement refactored `SignupScreen` in `frontend/src/screens/auth/SignupScreen.tsx`**

- Wrap in `AuthLayout` with `showBack=true`
- Fields: `AnimatedInput` for name, phone (with `isPhoneField`), email, password
- Password: `hint="Use at least 6 letters and numbers."` — cross-fades to error
- Terms: custom checkbox (keep existing styled checkbox), error via `AnimatedInput`-style error text below
- Social buttons, loading states, validation logic preserved
- `onChangeText` clears respective error immediately
- Footer: "Already have an account? Sign in" → navigates to Login

- [ ] **Step 4: Run test to verify it passes**

Run: `cd frontend && npm test -- src/screens/auth/__tests__/SignupScreen.test.tsx`
Expected: PASS

- [ ] **Step 5: Type-check**

Run: `cd frontend && npm run type-check`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add frontend/src/screens/auth/SignupScreen.tsx frontend/src/screens/auth/__tests__/SignupScreen.test.tsx
git commit -m "feat(auth): refactor SignupScreen with AnimatedInput and AuthLayout"
```

---

### Task 6: Create ForgotPasswordScreen

**Files:**
- Create: `frontend/src/screens/auth/ForgotPasswordScreen.tsx`
- Create: `frontend/src/screens/auth/__tests__/ForgotPasswordScreen.test.tsx`

**Interfaces:**
- Consumes: `AnimatedInput`, `AuthLayout`, `authTokens`, `useResponsive`, `CountryPicker`
- Produces: `ForgotPasswordScreen` component

- [ ] **Step 1: Write the failing test**

```typescript
// frontend/src/screens/auth/__tests__/ForgotPasswordScreen.test.tsx
import React from 'react';
import { render, fireEvent, act } from '@testing-library/react-native';
import { ForgotPasswordScreen } from '../ForgotPasswordScreen';

test('renders email/phone toggle and input', () => {
  const { getByText, getByLabelText } = render(<ForgotPasswordScreen navigation={{goBack:jest.fn()}} onSubmit={jest.fn()} />);
  expect(getByText('Email')).toBeTruthy();
  expect(getByText('Phone')).toBeTruthy();
  expect(getByLabelText('Email Address')).toBeTruthy();
});

test('phone mode shows country selector', () => {
  const { getByText, getByTestId } = render(<ForgotPasswordScreen navigation={{goBack:jest.fn()}} onSubmit={jest.fn()} />);
  act(() => fireEvent.press(getByText('Phone')));
  expect(getByTestId('country-selector')).toBeTruthy();
});

test('shows error for invalid input', () => {
  const { getByText, getByTestId } = render(<ForgotPasswordScreen navigation={{goBack:jest.fn()}} onSubmit={jest.fn()} />);
  act(() => fireEvent.press(getByText('Send Reset Link')));
  expect(getByTestId('identifier-error')).toBeTruthy();
});

test('back arrow returns to login', () => {
  const navigation = { goBack: jest.fn() };
  const { getByTestId } = render(<ForgotPasswordScreen navigation={navigation} onSubmit={jest.fn()} />);
  act(() => fireEvent.press(getByTestId('back-button')));
  expect(navigation.goBack).toHaveBeenCalled();
});

test('loading state on button', () => {
  const onSubmit = jest.fn(() => new Promise(r => setTimeout(r, 100)));
  const { getByText } = render(<ForgotPasswordScreen navigation={{goBack:jest.fn()}} onSubmit={onSubmit} />);
  act(() => fireEvent.press(getByText('Send Reset Link')));
  expect(getByText('Sending…')).toBeTruthy();
});
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd frontend && npm test -- src/screens/auth/__tests__/ForgotPasswordScreen.test.tsx`
Expected: FAIL

- [ ] **Step 3: Implement `ForgotPasswordScreen` in `frontend/src/screens/auth/ForgotPasswordScreen.tsx`**

- `AuthLayout` with `showBack=true`, title "Reset Password", subtitle "Enter your email or phone to receive a reset link"
- Mode toggle: Email / Phone (segmented, like Login)
- Email mode: `AnimatedInput` label "Email Address", keyboardType email-address
- Phone mode: `AnimatedInput` with `isPhoneField`, country selector
- Submit button: "Send Reset Link", loading "Sending…", disabled during loading
- Error handling: per-field, specific messages
- Footer: "Back to Sign In" → `navigation.goBack()`

- [ ] **Step 4: Run test to verify it passes**

Run: `cd frontend && npm test -- src/screens/auth/__tests__/ForgotPasswordScreen.test.tsx`
Expected: PASS

- [ ] **Step 5: Type-check**

Run: `cd frontend && npm run type-check`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add frontend/src/screens/auth/ForgotPasswordScreen.tsx frontend/src/screens/auth/__tests__/ForgotPasswordScreen.test.tsx
git commit -m "feat(auth): add ForgotPasswordScreen"
```

---

### Task 7: Create VerificationScreen

**Files:**
- Create: `frontend/src/screens/auth/VerificationScreen.tsx`
- Create: `frontend/src/screens/auth/__tests__/VerificationScreen.test.tsx`

**Interfaces:**
- Consumes: `AnimatedInput` (adapted for code inputs), `AuthLayout`, `authTokens`, `useResponsive`
- Produces: `VerificationScreen` component

- [ ] **Step 1: Write the failing test**

```typescript
// frontend/src/screens/auth/__tests__/VerificationScreen.test.tsx
import React from 'react';
import { render, fireEvent, act } from '@testing-library/react-native';
import { VerificationScreen } from '../VerificationScreen';

test('renders 6 code input boxes', () => {
  const { getAllByTestId } = render(<VerificationScreen navigation={{goBack:jest.fn()}} onVerify={jest.fn()} phone="+2348012345678" />);
  expect(getAllByTestId('code-input').length).toBe(6);
});

test('auto-advances focus on input', () => {
  const { getAllByTestId } = render(<VerificationScreen navigation={{goBack:jest.fn()}} onVerify={jest.fn()} phone="+2348012345678" />);
  act(() => fireEvent.changeText(getAllByTestId('code-input')[0], '1'));
  // Focus moves to next input (test via ref or onFocus mock)
});

test('shows error when code incomplete', () => {
  const { getByText, getByTestId } = render(<VerificationScreen navigation={{goBack:jest.fn()}} onVerify={jest.fn()} phone="+2348012345678" />);
  act(() => fireEvent.press(getByText('Verify')));
  expect(getByTestId('code-error')).toBeTruthy();
});

test('resend timer counts down', () => {
  const { getByText } = render(<VerificationScreen navigation={{goBack:jest.fn()}} onVerify={jest.fn()} phone="+2348012345678" />);
  expect(getByText('Resend code in 60s')).toBeTruthy();
  // After 1s: "Resend code in 59s"
});

test('change number link navigates back', () => {
  const navigation = { goBack: jest.fn() };
  const { getByText } = render(<VerificationScreen navigation={navigation} onVerify={jest.fn()} phone="+2348012345678" />);
  act(() => fireEvent.press(getByText('Change number')));
  expect(navigation.goBack).toHaveBeenCalled();
});
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd frontend && npm test -- src/screens/auth/__tests__/VerificationScreen.test.tsx`
Expected: FAIL

- [ ] **Step 3: Implement `VerificationScreen` in `frontend/src/screens/auth/VerificationScreen.tsx`**

- `AuthLayout` with `showBack=true`, title "Verify Your Number", subtitle showing masked phone
- 6 code inputs: either 6 `AnimatedInput` (width ~40 each, textAlign center) or custom `CodeInput` component using same animation system
- Auto-advance: `onChangeText` → if length === 1, focus next ref; on backspace with empty, focus previous
- Paste handling: `onChangeText` splits pasted string across inputs
- Error: single error text "Enter the 6-digit code" under the group (reserved space)
- Resend: "Resend code in 60s" countdown (use `useSharedValue` + `withTiming` loop), becomes "Resend code" when 0 → press to resend
- "Change number" link → `navigation.goBack()`
- Verify button: loading state, calls `onVerify(code)`
- Staggered entrance for each code box (index * entranceStagger)

- [ ] **Step 4: Run test to verify it passes**

Run: `cd frontend && npm test -- src/screens/auth/__tests__/VerificationScreen.test.tsx`
Expected: PASS

- [ ] **Step 5: Type-check**

Run: `cd frontend && npm run type-check`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add frontend/src/screens/auth/VerificationScreen.tsx frontend/src/screens/auth/__tests__/VerificationScreen.test.tsx
git commit -m "feat(auth): add VerificationScreen with 6-digit code inputs"
```

---

### Task 8: Update AuthShared & Export New Screens

**Files:**
- Modify: `frontend/src/screens/auth/AuthShared.tsx`
- Modify: `frontend/src/screens/auth/index.ts`

**Interfaces:**
- Consumes: `authTokens` (for palette consistency)
- Produces: Updated `AuthShared` (no gear, pure white header), exported screens

- [ ] **Step 1: Write the failing test**

```typescript
// frontend/src/screens/auth/__tests__/AuthShared.test.tsx
import React from 'react';
import { render } from '@testing-library/react-native';
import { AuthBrandHeader, authPalette } from '../AuthShared';

test('authPalette.background is pure white', () => {
  expect(authPalette.pale).toBe('#FFFFFF');
  expect(authPalette.headerBg).toBe('#FFFFFF');
  expect(authPalette.footerBg).toBe('#FFFFFF');
});

test('AuthBrandHeader has no gear button', () => {
  const { queryByTestId } = render(<AuthBrandHeader testID="header" />);
  expect(queryByTestId('gear-button')).toBeNull();
});

test('AuthBrandHeader background is white', () => {
  const { getByTestId } = render(<AuthBrandHeader testID="header" />);
  expect(getByTestId('header').props.style.backgroundColor).toBe('#FFFFFF');
});
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd frontend && npm test -- src/screens/auth/__tests__/AuthShared.test.tsx`
Expected: FAIL (old palette has pale/grey)

- [ ] **Step 3: Update `AuthShared.tsx`**

- Replace `authPalette` with values from `authTokens.colors` (or align to pure white)
- `pale` → `#FFFFFF`, `headerBg` → `#FFFFFF`, `footerBg` → `#FFFFFF`, `border` → `authTokens.colors.border`
- Remove any gear/settings button logic
- `AuthBrandHeader`: `backgroundColor: '#FFFFFF'`, `borderBottomColor: authTokens.colors.border`
- Keep `TradeFairMark`, `GoogleLogo`

- [ ] **Step 4: Update `index.ts` to export new screens**

```typescript
export { LoginScreen } from './LoginScreen';
export { SignupScreen } from './SignupScreen';
export { ForgotPasswordScreen } from './ForgotPasswordScreen';
export { VerificationScreen } from './VerificationScreen';
export { LinkPhoneScreen } from './LinkPhoneScreen';
export { AuthBrandHeader, authPalette, GoogleLogo, TradeFairMark } from './AuthShared';
export { AuthLayout } from './AuthLayout';
```

- [ ] **Step 5: Run test to verify it passes**

Run: `cd frontend && npm test -- src/screens/auth/__tests__/AuthShared.test.tsx`
Expected: PASS

- [ ] **Step 6: Type-check**

Run: `cd frontend && npm run type-check`
Expected: PASS

- [ ] **Step 7: Commit**

```bash
git add frontend/src/screens/auth/AuthShared.tsx frontend/src/screens/auth/index.ts
git commit -m "feat(auth): update AuthShared (pure white, no gear) and export new screens"
```

---

### Task 9: Update App.tsx Routes & Navigation

**Files:**
- Modify: `frontend/App.tsx`

**Interfaces:**
- Consumes: New screen exports from `@screens/auth`
- Produces: Updated navigator with ForgotPassword, Verification routes

- [ ] **Step 1: Write the failing test**

```typescript
// frontend/__tests__/App.navigation.test.tsx
import React from 'react';
import { render } from '@testing-library/react-native';
import { NavigationContainer } from '@react-navigation/native';
import App from '../App';

test('navigator includes ForgotPassword and Verification screens', () => {
  // Render with mocked auth state to reach navigator
  const { getByTestId } = render(
    <NavigationContainer>
      <App />
    </NavigationContainer>
  );
  // Verify routes exist (check Stack.Navigator config)
});
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd frontend && npm test -- __tests__/App.navigation.test.tsx`
Expected: FAIL (routes missing)

- [ ] **Step 3: Update `App.tsx`**

- Import `ForgotPasswordScreen`, `VerificationScreen` from `@screens/auth`
- Add `<Stack.Screen name="ForgotPassword" component={ForgotPasswordScreen} />`
- Add `<Stack.Screen name="Verification" component={VerificationScreen} />`
- Pass `onSubmit`/`onVerify` handlers (can be stubbed initially)
- Ensure `headerShown: false` for all auth screens (handled by AuthLayout)

- [ ] **Step 4: Run test to verify it passes**

Run: `cd frontend && npm test -- __tests__/App.navigation.test.tsx`
Expected: PASS

- [ ] **Step 5: Type-check**

Run: `cd frontend && npm run type-check`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add frontend/App.tsx
git commit -m "feat(auth): add ForgotPassword and Verification routes to navigator"
```

---

### Task 10: Responsive Audit & Type-Check

**Files:**
- Verify: All modified/created files

**Interfaces:**
- Consumes: Complete implementation
- Produces: Verified working build

- [ ] **Step 1: Run full type-check**

Run: `cd frontend && npm run type-check`
Expected: PASS (zero errors)

- [ ] **Step 2: Run all auth tests**

Run: `cd frontend && npm test -- src/screens/auth/ src/components/common/__tests__/AnimatedInput.test.tsx`
Expected: All PASS

- [ ] **Step 3: Manual responsive audit (checklist)**

Test on viewports (via device toolbar or real devices):
- [ ] 320×568 (iPhone SE)
- [ ] 375×812 (iPhone 12/13/14)
- [ ] 412×915 (Pixel 7)
- [ ] 430×932 (iPhone 14 Pro Max)
- [ ] fontScale 1.3 (accessibility)

Verify each:
- [ ] No horizontal overflow
- [ ] Backgrounds pure white
- [ ] Footer never covers content (keyboard open/closed)
- [ ] Touch targets ≥48px
- [ ] Text readable, no clipping
- [ ] Animations smooth (pulse, shake, stagger, press)
- [ ] Back navigation works (button + swipe + hardware)

- [ ] **Step 4: Commit final verification**

```bash
git add -A
git commit -m "chore(auth): responsive audit complete, all checks pass"
```

---

## Execution Handoff

Plan complete and saved to `docs/superpowers/plans/2026-12-12-auth-screens-overhaul.md`. Please review the plan. Which execution approach would you prefer?

- **Subagent-driven** - A fresh subagent implements each task and a fresh reviewer checks it before the next one starts, then a whole-branch review at the end. Most thorough; costs a fresh context per task and per review.
- **Native** - I implement every task myself in this session, the way this harness runs work, then one fresh reviewer on the most capable model checks the whole branch. Cheapest and fastest; no independent review until the end. Runs well with a mid-tier session model, since the plan carries the design.

**For this plan I recommend Subagent-driven**, because the tasks have clear sequential dependencies (tokens → AnimatedInput → AuthLayout → screens) and independent review at each step catches animation/token bugs early before they propagate to 4+ screens. A shipped mistake in AnimatedInput would cascade to all auth screens.

Does the plan capture what you want, and which approach should we use?
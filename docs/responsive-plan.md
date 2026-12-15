# TradeFair Responsive UI Audit & Fix Plan

## Scope
Audit all `frontend/src/screens/**` + common components against CLAUDE.md responsive standards:
- 320×568, 375×812, 412×915/430×932, fontScale 1.3
- SafeAreaView + KeyboardAvoidingView (forms) + ScrollView
- `useWindowDimensions()` (no static `Dimensions.get('window')`)
- `maxFontSizeMultiplier` on all Text; no `scaleFont` + uncapped `allowFontScaling` double-multiply
- Touch targets `minHeight >= 44` (48 preferred for primary CTAs)
- Fluid widths + maxWidth; flex-wrap safety on rows; artwork capped with `Math.min(1, ...)`

## Files audited

| File | Status | Key findings |
|------|--------|--------------|
| `frontend/src/theme/typography.ts` | ✅ compliant | `maxFontSizeMultipliers` tokens defined |
| `frontend/src/theme/spacing.ts` | ✅ compliant | `touchTarget.minHeight: 44` |
| `frontend/src/theme/index.ts` | ✅ compliant | exports OK |
| `frontend/src/theme/colors.ts`, `radius.ts`, `motion.ts` | ✅ compliant | static tokens, no scaling issues |
| `frontend/src/utils/scaling.ts` | ✅ compliant | `useResponsive()` caps at 1.05 up / scales down to 0.8 down; `getMaxFontSizeMultiplier` |
| `frontend/src/screens/OnboardingScreen.tsx` | ✅ Fixed | Added `useSafeAreaInsets()` for status bar clearance; logo size now `scaleFont(36)`; topBar padding `Math.max(verticalScale(40), insets.top + verticalScale(16))`; maxFontSizeMultiplier on all Text |
| `frontend/src/screens/auth/LoginScreen.tsx` | ✅ Phase 3 | Fixed: modePill minHeight 40→44 (Math.max(44, verticalScale)), uses useResponsive, maxFontSizeMultiplier on all Text, maxWidth 440 on form |
| `frontend/src/screens/auth/SignupScreen.tsx` | ✅ Phase 3 | Fixed: checkbox minHeight 44, uses useResponsive, maxFontSizeMultiplier on all Text, maxWidth 440 on form |
| `frontend/src/screens/auth/LinkPhoneScreen.tsx` | ✅ Phase 2 | Converted to `useResponsive()` + `maxFontSizeMultiplier` on all Text; responsive spacing/scaling; minHeight 56 touch targets |
| `frontend/src/screens/auth/AuthShared.tsx` | ⬜ not yet read | pending |
| `frontend/src/screens/RoleSelectionScreen.tsx` | ✅ Fixed | Added `useSafeAreaInsets()` for status bar clearance; contentContainer paddingTop `Math.max(verticalScale(24), insets.top + verticalScale(16))`; already used useResponsive, maxFontSizeMultiplier, 44px touch targets, maxWidth 440 |
| `frontend/src/screens/BusinessSetupScreen.tsx` | ✅ Phase 3 | Converted: useResponsive + maxFontSizeMultiplier on all Text, ScrollView+KeyboardAvoidingView, maxWidth on form container, removed platform branching |
| `frontend/src/screens/HomeWorkspaceScreen.tsx` | ⚠️ Phase 3 | Static StyleSheet with theme tokens; no `useResponsive`, no `maxFontSizeMultiplier`; uses `ScrollView` + `RefreshControl`; no `KeyboardAvoidingView` (no form) |
| `frontend/src/screens/RecordSaleScreen.tsx` | ⚠️ Phase 3 | Static StyleSheet with theme tokens; no `useResponsive`, no `maxFontSizeMultiplier`; `KeyboardAwareScrollView`; footer `position: absolute` |
| `frontend/src/components/common/Button.tsx` | ⬜ not yet read | pending (maxFontSizeMultiplier seen ✓ at line 72) |
| `frontend/src/components/common/Input.tsx` | ⬜ not yet read | pending (maxFontSizeMultiplier seen ✓ at lines 49/82/88) |
| `frontend/src/components/common/SelectField.tsx` | ⬜ not yet read | pending |
| `frontend/src/components/common/Chip.tsx`, `Picker.tsx`, `ProgressBar.tsx`, `BusinessTypeSelector.tsx` | ⬜ pending |
| `frontend/App.tsx` | ⬜ not yet read | SafeAreaProvider present; navigation check needed |
| `frontend/src/screens/onboarding/OnboardingIllustrations.tsx` | ⬜ pending | width: '55%' seen at line 514 |

## Patterns found by grep
- `Dimensions.get`: **none** found ✅
- `maxWidth`: present on Onboarding, Login, Signup, RoleSelection ✅; absent on BusinessSetup, HomeWorkspace, RecordSale ⚠️
- `useResponsive`/`scaleFont`/`artworkScale` usage: Onboarding, Login, Signup, RoleSelection, LinkPhone ✅
- `maxFontSizeMultiplier`: Onboarding, Login, Signup, RoleSelection, LinkPhone ✅; absent on BusinessSetup, HomeWorkspace, RecordSale ⚠️
- `minHeight` touch targets: modePill 40 (<44) flagged; RoleSelection radio 44✓; LinkPhone 56✓

## Prioritized fix order
1. ✅ `RoleSelectionScreen.tsx` — Fixed: added `useSafeAreaInsets()` for status bar clearance (Phase 1)
2. ✅ `LinkPhoneScreen.tsx` — converted to `useResponsive()` + `maxFontSizeMultiplier` (Phase 2)
3. ✅ `LoginScreen.tsx` / `SignupScreen.tsx` — modePill minHeight 40→44, checkbox minHeight 44, add maxWidth to form, uses useResponsive + maxFontSizeMultiplier (Phase 3)
4. ✅ `BusinessSetupScreen.tsx` — converted to `useResponsive` + `maxFontSizeMultiplier`, replaced `KeyboardAwareScrollView` with `ScrollView` + `KeyboardAvoidingView`, removed platform branching, added maxWidth (Phase 3)
5. ✅ `OnboardingScreen.tsx` — Fixed: added `useSafeAreaInsets()` for status bar clearance, logo now `scaleFont(36)`, responsive top padding (Phase 3)
6. `HomeWorkspaceScreen.tsx` — convert to `useResponsive` + `maxFontSizeMultiplier`, add `maxWidth`
7. `RecordSaleScreen.tsx` — convert to `useResponsive` + `maxFontSizeMultiplier`, fix absolute footer
8. Common components touch targets & maxWidth

## Verification
- `cd frontend && npm run type-check` (zero errors)
- Manual profile checks: 320×568, 375×812, 412×915/430×932, fontScale 1.3

---
name: tradefair-responsive-ui
description: "Ensures TradeFair React Native screens and components adapt cleanly to any phone size without looking magnified or zoomed-in on real devices. Use whenever building, styling, auditing, or fixing any React Native screen, component, typography, or scaling utility in TradeFair."
---

# TradeFair Responsive Mobile UI (Anti-Magnification Standard)

Real phones vary widely in physical width (320dp compact phones, 375dp baseline, 390–430dp modern phones) and OS accessibility font scale (`1.0x` to `1.5x+`). Scaling a 375×812 design upward linearly—or multiplying by uncapped OS `fontScale`—makes TradeFair look **magnified and cramped** on real phones.

## 1. Anti-Magnification Scaling Rules
- **Never inflate standard phones:** On phones `>= 375dp` wide, base typography, padding, and card heights must stay at **1.0×** (or at most `1.05×` for wide containers), not `1.25×`. Only **scale down** (`0.82`–`0.95`) on compact phones (`< 360dp`) so content fits without overflowing.
- **Use reactive dimensions, not static snapshots:** Replace module-level `Dimensions.get('window')` calls with `useWindowDimensions()` inside components/hooks so rotation, split-screen, and window updates recalculate immediately.
- **Control OS font scaling:** Respect accessibility without breaking layouts:
  - Set `maxFontSizeMultiplier` (e.g., `1.2` for body/inputs, `1.15` for buttons/headers/badges) on `Text` and `TextInput`, or damp `PixelRatio.getFontScale()` in the scaling hook.
  - Never combine a large `scaleFont()` multiplier with uncapped `allowFontScaling`, which double-multiplies text size on real devices.
- **Cap artwork & illustrations:** Icons, hero SVGs, and logos must use `Math.min(1, ...)` scaling and `maxWidth`/`maxHeight` bounds so they never grow oversized on 412–430dp phones.

## 2. Layout & Overflow Rules for Every Screen
- **Safe areas & scrolling:** Wrap every full screen in `SafeAreaView` (or `useSafeAreaInsets()`) + `KeyboardAvoidingView` (for form screens) + `ScrollView` (`keyboardShouldPersistTaps="handled"`, `contentContainerStyle={{ flexGrow: 1 }}`) so small phones (`320×568`) and landscape views never clip buttons or inputs.
- **Fluid widths over fixed pixels:** Use `width: '100%'` with `maxWidth` (e.g., `440` for auth cards/forms) and horizontal padding (`16`–`24dp`) instead of hard-coded pixel widths.
- **Flex safety:** On rows containing text + icons/badges, give text containers `flex: 1`, `flexShrink: 1`, and `minWidth: 0` so long labels wrap instead of pushing siblings off-screen.
- **Touch targets:** Keep interactive buttons and list rows at `minHeight: 44` (`48` preferred for primary CTAs) without inflating padding disproportionately.

## 3. Audit Checklist (Required Before Handoff)
Check every modified or new screen against these 4 device profiles:
1. **Compact phone (`320×568`, `fontScale: 1.0`):** No clipped CTAs, no horizontal overflow, all form fields reachable via scroll.
2. **Baseline phone (`375×812`, `fontScale: 1.0`):** Matches design proportions at `1.0×` without excess whitespace or cramped text.
3. **Large/modern real phone (`412×915` / `430×932`, `fontScale: 1.0`):** Text and spacing stay crisp at `~1.0×` (not `1.2×–1.25×` magnified); forms stay centered with comfortable margins.
4. **Accessibility font scale (`375×812`, `fontScale: 1.3`):** `maxFontSizeMultiplier` prevents header/button/badge blowup while body text remains legible and wraps cleanly.

# TradeFair — Project Rules & Architecture

## 0. Read This First (Every Session)
1. **Versions come from `frontend/package.json` and `backend/requirements.txt`, not from this file.** Read them before writing code. Types and APIs differ between React Native / React Navigation / Expo versions. Never write code from memory of an older version.
2. **Read before you edit.** Open every shared component, token file and neighbouring screen the change touches. Do not guess how a component behaves.
3. **Say what you did not see.** If you assumed behaviour of a file you did not read, say so in the final report. Never hide assumptions to stay short.
4. **Verify before claiming done** (see section 6). A passing type-check alone is not "done" for UI work.

---

## 1. Session Workflow
1. **Superpowers workflow (mandatory for features, design, behaviour or code changes):**
   `superpowers:brainstorming` → `superpowers:writing-plans` → implement → `superpowers:verification-before-completion`.
   - Brainstorm before any change. Write the plan after approval, before editing code.
   - Never claim completion before verification passes with fresh command output.
   - Simple questions with no edits may be answered directly.
2. **Orchestration:** route multi-step or cross-stack work via `.claude/skills/tradefair-dev/SKILL.md`.
   - Specialist → QA: `backend-engineer` / `mobile-ui-engineer` → `tradefair-qa`.
   - Focused screen or layout work: use `.claude/skills/tradefair-responsive-ui/SKILL.md` directly.
3. **Responses:** answer first, no greetings, no filler. Keep code, paths and commands verbatim. Concise is required; **omitting assumptions, unread files or failed checks is not allowed**.

---

## 2. Tech Stack
- **Backend:** Python + FastAPI + SQLAlchemy 2.0 + Alembic + Argon2 + PyJWT (`backend/.venv`)
- **Frontend:** React Native + Expo + TypeScript + React Navigation (native-stack). Exact versions: see `frontend/package.json`.
- **Currency & locale:** Nigerian Naira (`NGN` / `₦`), stored as integer kobo or `NUMERIC(14,2)`, never `float`. Display timezone `Africa/Lagos`, storage UTC. Phones normalized to `+234XXXXXXXXXX`.
- **Database:** PostgreSQL (prod) / SQLite `aiosqlite` (dev and tests).

---

## 3. Project Structure
```text
TradeFair/
├── backend/
│   ├── app/
│   │   ├── main.py                  # FastAPI app factory + middleware
│   │   ├── core/                    # config, deps, security, security_middleware, time
│   │   ├── db/                      # base.py, session.py
│   │   └── modules/
│   │       ├── auth/                # models, schemas, router, service (register, login, OAuth, PIN, OTP)
│   │       └── businesses/          # models, schemas, router, service (multi-tenant, TF-XXXXXXXX)
│   ├── alembic/
│   ├── tests/
│   └── requirements.txt
├── frontend/
│   ├── App.tsx                      # Root navigator + auth flow
│   └── src/
│       ├── screens/
│       │   ├── auth/                # AuthLayout, AuthShared, authBack, OtpInput,
│       │   │                        # Login, Signup, ForgotPassword, Verification, LinkPhone, index.ts
│       │   └── ...                  # RoleSelection, Onboarding, BusinessSetup, HomeWorkspace, RecordSale
│       ├── services/api.ts          # API client + methods
│       ├── components/common/       # AnimatedInput, Input, Button, Chip, Picker, ...
│       ├── theme/                   # colors, typography, spacing, auth-tokens
│       ├── types/                   # shared TypeScript interfaces
│       ├── constants/               # business categories, Nigerian states
│       └── utils/                   # scaling (useResponsive), formatters, platform, shadows
└── CLAUDE.md
```

---

## 4. Anti-Slop & No-Duplication Rules (CRITICAL)
1. **Search before writing.** `Grep`/`Glob` before creating any file, function, component or route. Reuse or extend. Never duplicate.
2. **Minimal diffs.** Change only what the task needs. Do not rewrite whole files for targeted edits. No unrequested features or abstractions.
3. **Zero placeholders.** No `// TODO`, `# TODO`, `pass` or fake mock logic. Every touched function is complete.
4. **Strict typing.**
   - TypeScript: never `any`, never `@ts-ignore`. Shared interfaces live in `frontend/src/types/`.
   - Python: strict type hints and Pydantic models on all functions and endpoints.
5. **No new dependencies** (`npm install`, `pip install`) without explicit approval.
6. **Fix the cause, not the symptom.** One bug seen on one screen usually exists on its siblings. Search for the same pattern in the other auth screens before reporting done.

---

## 5. Frontend Rules

### 5.1 Auth screens (`frontend/src/screens/auth`)
- Every auth screen renders inside `AuthLayout`. **`AuthLayout` owns `SafeAreaView`, `KeyboardAvoidingView` and the only `ScrollView`.** Screens pass plain content as children. Never nest another `ScrollView` or `KeyboardAvoidingView`.
- Fields use `AnimatedInput` from `@components/common`. **`AnimatedInput` renders its own error under the field. Never render a second `<Text>` for the same error.** Each error appears exactly once, under its own field.
- Errors: specific message, red, icon, animated in. No summary banner, no list, no toast, no `Alert` for field validation. `Alert` is only for API failures.
- Wrong-field feedback: red ring pulse + short shake on that field only. Errors clear as soon as the user edits the field.
- OTP entry uses `OtpInput` (one hidden input, N boxes). Never use one input per digit.
- Backgrounds are pure `#FFFFFF`, including header, footer, cards, pills and buttons. Separate elements with spacing and thin borders (`authTokens.colors.dividerLine`), never tinted backgrounds.
- `CountryPicker` is a modal. Render it outside the form container so it never adds a gap row.
- Phone numbers are normalized once with the same `buildPhoneNumber` logic before any API call (Login, Forgot Password, Link Phone all send `+<dial><number>`).

### 5.2 Navigation
- Back buttons use `goBackSafe(navigation, '<fallbackRoute>')` from `screens/auth/authBack.ts`. Never call `navigation.goBack()` directly on an auth screen. Fallback is `RoleSelection` unless stated otherwise.
- Switching between sibling auth screens (Login ↔ Signup) uses `StackActions.replace`, never `navigate`, so the stack does not grow.
- Never use `reset` or `replace` to open the first screen of a flow if the user should be able to go back from it.
- Stack screens use `headerShown: false`. `AuthLayout` draws the header.
- `App.tsx`: `SafeAreaProvider` wraps everything that renders safe-area components, including screens shown before `NavigationContainer` (Onboarding, LinkPhone).

### 5.3 Spacing, type and layout
- Use values from `authTokens` / `theme` for colors, spacing and radius. No new hardcoded colors.
- **No negative margins.** If a layout needs one, fix the parent's `gap` or `padding`. Use `gap` for spacing between siblings, not mixed margins.
- Font sizes: minimum 12. Body 14. Inputs and buttons 16. Headline from tokens. Cap with `maxFontSizeMultiplier`.
- Touch targets: `minHeight >= 44` (48 preferred for primary buttons). Small visuals get `hitSlop`, not a bigger visual box (a checkbox is 22px with `hitSlop`, not 44px).
- Footers with several inline items (`Text` + link) must be `flexDirection: 'row'`.

### 5.4 Responsive standards (all UI edits)
Follow `.claude/skills/tradefair-responsive-ui/SKILL.md`.
- Target widths `320`–`430px+`; zero horizontal overflow.
- Scale: `>=375dp` stays `1.0x` (max `1.05x` on wide containers); `<360dp` scales down only.
- Use `useWindowDimensions()`, never a static `Dimensions.get('window')` snapshot.
- Cap artwork with `Math.min(1, ...)` plus `maxWidth` / `maxHeight`.
- Audit sizes: `320x568`, `375x812`, `412x915`, `430x932`, and `fontScale 1.3`.

### 5.5 React Native typing pitfalls (current project versions)
- Do not use `StyleSheet.absoluteFillObject`. Use explicit `position: 'absolute', top: 0, left: 0, right: 0, bottom: 0`.
- Do not pass `backgroundColor` to `StatusBar` (not in the types). Let the white `SafeAreaView` provide the color.
- Type `TextInput` refs as `useRef<React.ElementRef<typeof TextInput>>(null)`.
- File names and import names match exactly, including case (`OtpInput.tsx` ↔ `'./OtpInput'`). After renaming a file, restart Metro with `npx expo start -c`.
- Hooks: never call a hook (`useResponsive`) inside a non-component helper such as `makeStyles()`. Use `useMemo` inside the component.

---
## 5.6 Liquid Motion & Stitch UI (iOS / React Native)

• Check frontend/package.json first: Use animation libraries already installed (react-native-reanimated, expo-blur, expo-linear-gradient, or core Animated with useNativeDriver: true). Never install new animation/UI packages without explicit approval (see section 4.5).
• Stitch workflow (stitch::generate-design / stitch::react-native): Use Stitch to explore screen layouts and generate DESIGN.md, then adapt output strictly to theme/ tokens, useResponsive(), and section 5.3–5.5 rules (replace StyleSheet.absoluteFillObject with explicit top: 0, left: 0, right: 0, bottom: 0).
• iOS 60/120fps Liquid Physics: Use spring physics (damping: 18–24, stiffness: 220–280) for pill indicators, bottom sheets, press feedback, and card transitions. Animate only GPU-composited properties (transform, opacity) with useNativeDriver: true (or Reanimated worklets)—never animate width, height, margin, or padding.
• Surface Discipline: Keep screens/auth pure #FFFFFF (section 5.1). Apply translucent/liquid glass layers (expo-blur BlurView with subtle 1px border) only to non-auth workspace overlays, floating docks, and modals, always providing a solid fallback background for Android performance.
5.6 Liquid Motion & Stitch UI (iOS / React Native)

• Installed Stack Only (No Unapproved Installs): react-native-reanimated, expo-blur, and expo-linear-gradient are not installed in frontend/package.json. Build all liquid motion and visual depth using React Native's built-in Animated.spring / Animated.timing with useNativeDriver: true, react-native-gesture-handler, and react-native-svg (LinearGradient, organic SVG waves/blobs). Ask explicit permission before running npx expo install for any new package (section 4.5).
• Stitch Workflow (stitch::generate-design / stitch::react-native): Use Stitch to explore screen layouts and generate DESIGN.md, then adapt output strictly to theme/ tokens, useResponsive(), and section 5.3–5.5 rules (replace StyleSheet.absoluteFillObject with explicit top: 0, left: 0, right: 0, bottom: 0).
• iOS 60/120fps Liquid Physics: Use spring physics (damping: 18–24, stiffness: 220–280, useNativeDriver: true) for pill indicators, press feedback, bottom sheets, and card transitions. Animate only GPU-composited properties (transform, opacity)—never animate width, height, margin, or padding.
• Surface Discipline: Keep screens/auth pure #FFFFFF (section 5.1). Apply layered translucent surfaces (semi-transparent rgba fills + 1px specular borders + subtle iOS shadows via utils/shadows) only to non-auth workspace overlays, floating docks, and modals.

## 6. Verification Workflow (After Every Change)
1. **Backend:** `backend\.venv\Scripts\python -m py_compile <modified_files>` and `backend\.venv\Scripts\pytest` when tests exist.
2. **Frontend types:** `cd frontend; npm run type-check` (`npx tsc --noEmit`). Zero errors.
3. **Duplicate-error check (auth/forms):** grep each modified screen for `Error &&` renders next to an `AnimatedInput` with `error=`. There must be none.
4. **Back-flow check (navigation):** list the route that opens each changed screen and confirm back has somewhere to go.
5. **Visual check (UI work):** ask the user for a screenshot of each changed screen at one small and one normal width, or state plainly: "Not visually verified."
6. **Report:** what changed, what passed, what was not verified, which files were assumed but not read. Then stop.

---
## 7. Token, Context & Subagent Efficiency
7. Token, Context & Subagent Efficiency

1. READ & EXPLORE -> Subagent (subagent-fast) + context-mode: Delegate broad multi-file searches, codebase exploration, and large log inspection to Explore / subagents. Inside subagents (or for large single files), use context-mode tools (ctx_execute, ctx_execute_file, ctx_search, ctx_index) instead of dumping raw output into the main context window.
2. AUDIT, QA & VERIFY -> Subagent (subagent-fast): Delegate code reviews, security/bug audits, duplicate-error greps (section 6.3), git diff checks, and noisy test/typecheck runs (pytest, tsc --noEmit) to subagents / tradefair-qa, returning only concise summaries with exact file:line references.
3. EDIT & ARCHITECT -> Main Agent (wilsoncombo): Keep all planning, code edits, file writes, and multi-file refactoring in the main session after receiving subagent findings.
4. Targeted Reads: Read targeted ranges (offset / limit) for large files, or read a file fully right before editing it in the main session.
5. Quiet Commands: Keep shell commands quiet. Avoid -vvv and --debug unless troubleshooting a specific failure.

---

## 8. Quick Commands (Windows PowerShell)
- Backend dev: `backend\.venv\Scripts\uvicorn app.main:app --reload` (`http://localhost:8000/docs`)
- Backend tests: `backend\.venv\Scripts\pytest`
- Frontend types: `cd frontend; npm run type-check`
- Frontend run, clean cache: `cd frontend; npx expo start -c`
- Mobile API URLs: Android emulator `http://10.0.2.2:8000/api/v1` | iOS simulator `http://localhost:8000/api/v1`

---

## 9. Current Phase: Phase 1 — Foundation
- **Done:** FastAPI + security middleware, JWT/session auth, Argon2 password/PIN hashing, `+234` phone normalization, Google/Apple OAuth, Business model (`TF-XXXXXXXX`) + RBAC, `/api/v1/businesses/setup`, auth screens on shared `AuthLayout` / `AnimatedInput` / `OtpInput`.
- **Pending:**
  - [ ] Install backend deps (`backend\.venv\Scripts\pip install -r backend\requirements.txt`)
  - [ ] Run `pytest` on backend tests
  - [ ] Generate initial Alembic migration
  - [ ] Token persistence in the mobile app
  - [ ] Verification screen: pass the real phone/email into `handleVerifyCode` / `handleResendCode` in `App.tsx` (currently a hardcoded number)

---

## 10. Harness: TradeFair
**Goal:** coordinate full-stack TradeFair development (FastAPI backend, React Native/Expo frontend, multi-phone responsive UI, automated QA).

**Invocation:** use `tradefair-dev` for multi-step, cross-stack or full-app responsive fixes. Use `tradefair-responsive-ui` directly for focused screen/layout work. Simple questions can be answered directly.

**Changelog:**
| Date | Change | Target | Reason |
| --- | --- | --- | --- |
| 2026-12-12 | Initial Harness v2 setup | `backend-engineer`, `mobile-ui-engineer`, `tradefair-qa`, `tradefair-dev`, `tradefair-backend-standards` | Multi-agent development and QA workflow |
| 2026-12-12 | Anti-magnification and multi-phone responsiveness rules | `tradefair-responsive-ui`, `mobile-ui-engineer`, `tradefair-qa`, `tradefair-dev` | App looked magnified on real phones |
| 2026-12-12 | Rewrote CLAUDE.md: auth-screen rules, navigation rules, spacing rules, RN typing pitfalls, visual verification, assumption reporting | `CLAUDE.md` | Repeated duplicate errors, nested scrolling, broken back handling, inconsistent spacing |
---
name: tradefair-dev
description: "Orchestrates TradeFair full-stack development, responsive mobile UI fixes, and QA verification across backend-engineer, mobile-ui-engineer, and tradefair-qa. Use when implementing TradeFair features, fixing cross-stack bugs, making screens responsive on real phones, or re-running/updating/refining previous harness outputs."
---

# TradeFair Development Orchestrator

## Execution Mode: Mixed (Subagent Delegation + Persistent Collaboration)

- **Single-layer tasks** (backend-only or UI-only): Use **Subagent Delegation** (`Agent` tool) to invoke the specialist (`backend-engineer` or `mobile-ui-engineer`), followed by `tradefair-qa`.
- **Cross-stack tasks** (new feature touching API + mobile screen, or iterative UI responsiveness fixes): Use **Persistent Agent Collaboration** (`Agent(name: ...)` + `TaskCreate` + `SendMessage`) so `backend-engineer`, `mobile-ui-engineer`, and `tradefair-qa` share context and iterate until QA passes.

## Agent Roster

| Name / `subagent_type` | Role | Primary Skills | Model Rationale |
| --- | --- | --- | --- |
| `backend-engineer` | FastAPI, SQLAlchemy 2.0, Alembic, auth, multi-tenant logic | `tradefair-backend-standards` | `opus` — complex domain/financial & security reasoning |
| `mobile-ui-engineer` | React Native / Expo / TypeScript screens & responsive layout | `tradefair-responsive-ui` | `opus` — UI architecture & multi-device layout math |
| `tradefair-qa` | `py_compile`, `pytest`, `tsc --noEmit`, contract & UI audit | `tradefair-responsive-ui`, `tradefair-backend-standards` | `sonnet` — fast, consistent procedural verification |

## Workflow Procedure

### Phase 0: Check Existing Workspace (Follow-up & Partial Re-runs)
1. Check if `_workspace/` exists in the project root:
   - **Does not exist:** Fresh run — create `_workspace/` for intermediate plans and QA reports.
   - **Exists & follow-up/partial fix requested:** Read prior `_workspace/` notes and pass the relevant artifact paths to the targeted agent so it updates only what changed.
   - **Exists & brand-new task:** Move old `_workspace/` to `_workspace_<timestamp>/` and start fresh.

### Phase 1: Scope & Mode Selection (Main Agent)
1. Inspect the request and identify touched layers (`backend/`, `frontend/`, or both).
2. Check existing files (`Grep`/`Glob`) before delegating so agents extend existing code instead of duplicating it.
3. Choose execution mode:
   - Single-layer → Subagent Delegation (`specialist` → `tradefair-qa`).
   - Cross-stack or multi-round UI polish → Persistent Collaboration (`Agent(name: ...)` in parallel + `TaskCreate` with dependencies).

### Phase 2: Implementation & Verification
1. **Backend work:** Delegate to `backend-engineer` with `tradefair-backend-standards`. Require `py_compile` + `pytest` output.
2. **Frontend / Responsive UI work:** Delegate to `mobile-ui-engineer` with `tradefair-responsive-ui`. Require `npm run type-check` output and a 4-profile responsiveness summary (`320dp`, `375dp`, `412–430dp`, `fontScale 1.3`).
3. **Contract & QA Gate:** Run `tradefair-qa` after every implementation step (do not wait until the very end of a multi-feature batch). Save QA report to `_workspace/02_tradefair-qa_report.md`.
4. **Fix loop:** If `tradefair-qa` reports failures, send the exact `file:line` findings back to the responsible engineer (up to 3 iterations).

### Phase 3: Final Report
1. Summarize changed files, verification command results (`pytest`, `tsc --noEmit`), and any remaining manual device checks.
2. Keep `_workspace/` for traceability and future `harness:evolve` retrospectives.

## Data Passing Rules
- Store intermediate handoff notes and QA reports in `_workspace/{phase}_{agent}_{artifact}.md`.
- In persistent collaboration, freeze each stage's handoff contract via `SendMessage` before `tradefair-qa` runs final verification.

## Error Handling

| Failure | Action |
| --- | --- |
| Specialist fails or hits a blocker | Retry once with narrowed scope/context. If still blocked, report the exact failing command/file to the user without fabricating fixes. |
| Quota limit, auth expiry, or permission denial | Do **not** retry automatically. Inspect `_workspace/` and modified files directly, record what completed vs. what remains, and report to the user. |
| QA finds `pytest` async tests skipped | Treat as a **failure** (misconfigured `pytest-asyncio`), not a pass. Route to `backend-engineer` to fix. |
| API schema / frontend type mismatch | Block completion and notify both `backend-engineer` and `mobile-ui-engineer` with exact field diffs. |

## Test Scenarios

### Happy Path: Make Auth Screens Responsive Across All Phones
1. User invokes: *"Fix LoginScreen and SignupScreen so they don't look magnified on a real phone."*
2. Phase 0 creates `_workspace/`. Phase 1 selects Subagent Delegation (`mobile-ui-engineer` → `tradefair-qa`).
3. `mobile-ui-engineer` updates `frontend/src/utils/scaling.ts` to use `useWindowDimensions()`, caps upward scaling at `1.0`–`1.05`, adds `maxFontSizeMultiplier`, and verifies `SafeAreaView` + `ScrollView` + `KeyboardAvoidingView` on `LoginScreen` and `SignupScreen`.
4. `tradefair-qa` runs `npm run type-check` (0 errors) and audits the 4 viewport profiles, writing `_workspace/02_tradefair-qa_report.md` with PASS.

### Error Path: Skipped Backend Tests & Type Mismatch
1. User asks to add a new endpoint and wire it to `HomeWorkspaceScreen`.
2. `backend-engineer` adds the endpoint, `mobile-ui-engineer` updates `api.ts`.
3. `tradefair-qa` catches `21 skipped` in `pytest` and a field name mismatch (`business_code` vs `businessCode`) in `api.ts`.
4. Orchestrator routes the findings back to both engineers, they fix the async test config and type mismatch, and `tradefair-qa` re-runs and passes.

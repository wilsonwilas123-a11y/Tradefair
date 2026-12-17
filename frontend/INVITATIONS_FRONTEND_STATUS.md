# Frontend — invitation + storefront pass (VERIFICATION PENDING)

Written this pass. **Not run, and only partly type-checked.** `tsc --noEmit` was attempted four
times; one attempt completed against a usable module tree, and only that one says anything about the
code:

| attempt | outcome |
|---|---|
| `node_modules/typescript/bin/tsc --noEmit` | killed by a 300 s `timeout` wrapper — the `EXIT: 0` printed was `head`'s status, not tsc's |
| background run, 1500 s budget (`/tmp/tsc_out.txt`) | `TSC_EXIT=124` — timeout, zero diagnostics emitted |
| **background run, 1700 s budget (`/tmp/tsc2.txt`)** | **`TSC_EXIT=2`, completed with 5 errors. This is the one run where module resolution worked (it reports react-native's `autoComplete` union by name, and does not complain about `@expo/vector-icons`), so it is the only run that says anything about my code.** All 5: 1 mine, 4 not — see below. |
| after `pkill -f "npm install"`, 1700 s budget (`/tmp/tsc3.txt`) | 295 lines of `Cannot find module 'react'` / `'@expo/vector-icons'` / `'@react-navigation/native'`. The kill left `node_modules` half-written, so this run is environmental noise and proves nothing either way. |
| repair run (`npm install` then `tsc`, `/tmp/tsc4.txt`) | queued; the result of this file is only trustworthy once it lands |

### The 5 errors from the one clean run

```
App.tsx(18,8)                            Cannot find module '@expo-google-fonts/plus-jakarta-sans'
src/screens/AppLaunchIntroScreen.tsx(166,15)  Spread types may only be created from object types
src/screens/auth/LoginScreen.tsx(299,13)  Type '"current-password"' is not assignable to ...
src/screens/auth/SignupScreen.tsx(269,13) Type '"new-password"' is not assignable to ...
src/services/api.ts(675,16)              Property 'fromEntries' does not exist on type 'ObjectConstructor'
```

Four are not mine: `AppLaunchIntroScreen`, `LoginScreen` and `SignupScreen` are untouched by this
pass (`git status --porcelain frontend` lists only App.tsx, HomeWorkspaceScreen, RoleSelectionScreen,
screens/index.ts, services/api.ts and three new files), and `plus-jakarta-sans` is in
`package.json` but was missing from the incomplete install.

One is mine — `Object.fromEntries` under this project's `"lib": ["es2017"]` — and it is fixed:
`updateStorefront` now filters with a `for` loop over `Object.keys(patch)`.

Notably absent from that run: **any error in `InvitationInboxScreen.tsx`, `StorefrontScreen.tsx`,
`TeamInviteScreen.tsx` or `RoleSelectionScreen.tsx`**, which `tsconfig.json` includes via
`src/**/*`. Those four files type-checked against real `react-native` and `@expo/vector-icons`
declarations. That is the strongest frontend evidence available right now, and it is still not the
same as a green `npm run type-check` after a clean install.

`node_modules` was populated by an install that had to be killed part-way
(`react-native`, `expo`, `typescript`, `@types/react` were present; the tree was never confirmed
complete), so a clean `npm ci` is advisable before trusting any result.

## What to run to close this out

```bash
cd /home/user/Tradefair/frontend
npm ci                    # or: npm install --no-audit --no-fund
npm run type-check        # tsc --noEmit
npm test                  # jest
```

Then the manual checks no compiler can make: the role selector's "Work at a business" path lands on
the inbox after auth, accepting a second time does not create a second seat, and a manager hitting
the storefront form gets the 403 message rather than a spinner.

## Files

- `src/services/api.ts` — types copied field-for-field from `/openapi.json` of the running app:
  `Invitation`, `CreatedInvitation`, `InviteeInvitation`, `AcceptResult`, `PublicInvitation`,
  `Storefront`, `StorefrontUpdate`, `ProfileUpdate`, `BusinessRole`. Methods: `getStorefront`,
  `updateStorefront`, `updateProfile`, `createInvitation`, `listInvitations`, `revokeInvitation`,
  `getMyInvitations`, `acceptInvitation`, `declineInvitation`, `resolveInviteToken`, `listRoles`.
- `src/screens/InvitationInboxScreen.tsx` — accept/decline, with the 409/403/`already_member`
  distinction spelled out in comments.
- `src/screens/TeamInviteScreen.tsx` — owner invites by email **or** phone, role chips, the
  shown-once token, `delivered=false` handled as "share it yourself" rather than a failure.
- `src/screens/StorefrontScreen.tsx` — owner-only identity fields; sends only changed keys, `null`
  to clear.
- `src/screens/RoleSelectionScreen.tsx` — third option (`employee`), plus the spec's join message
  verbatim (`JOIN_NOTE`).
- `App.tsx` — `joinIntent` landing, three screens registered, a `navRef` because
  `initialRouteName` is read once at mount and a state change does not switch routes.
- `src/screens/index.ts`, `src/screens/HomeWorkspaceScreen.tsx` — exports and four quick actions.

## Bugs found in the existing frontend while doing this

1. `apiService.getBusinessProfile()` called `GET /business/{id}`. The backend has never served that
   path — the only business read is `/businesses/{business_id}` (`create_app().openapi()` counted 70
   paths, none singular). Every caller was getting a 404.
2. `apiService.updateBusinessProfile()` sent `PUT /business/{id}` with `business_name`,
   `business_type`, `country`. Wrong verb (the route is PATCH), wrong path, and none of those field
   names exist in `BusinessUpdate`. Both are fixed to `PATCH /businesses/{id}` with the fields the
   schema actually accepts.
3. `HomeWorkspaceScreen` quick actions "Inventory", "Debt Book" and "Marketplace" are `onPress: () => {}`
   stubs. Left alone — wiring them is a different task — but they are why the new actions were added
   rather than replacing them.
4. The workspace was only reachable with `currentBusiness` set, so an invited employee who signs up
   to join a team is pushed into "create a business". The `joinIntent` landing is the fix; it needs
   the runtime check above to be believed.

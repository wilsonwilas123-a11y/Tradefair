# Frontend — invitation + storefront pass (TYPE-CHECKED, NOT RUN)

Written this pass. `npm run type-check` equivalent (`tsc --noEmit`) is **green — zero errors** after
the install finished. The app has still never been executed, and jest could not be started here, so
nothing in the UI is proven to behave as written.

`tsc --noEmit` was attempted five times; the first four were wasted on a half-written `node_modules`,
which is the story of this table:

| attempt | outcome |
|---|---|
| `node_modules/typescript/bin/tsc --noEmit` | killed by a 300 s `timeout` wrapper — the `EXIT: 0` printed was `head`'s status, not tsc's |
| background run, 1500 s budget (`/tmp/tsc_out.txt`) | `TSC_EXIT=124` — timeout, zero diagnostics emitted |
| background run, 1700 s budget (`/tmp/tsc2.txt`) | `TSC_EXIT=2`, completed with 5 errors — 1 mine, 4 from the partial tree. Listed below. |
| after `pkill -f "npm install"`, 1700 s budget (`/tmp/tsc3.txt`) | 295 lines of `Cannot find module 'react'` / `'@expo/vector-icons'` / `'@react-navigation/native'`. The kill left `node_modules` half-written, so this run is noise: it proves nothing in either direction, and reading it as a regression would be wrong. |
| **repair run: full `npm install` (`NPM_EXIT=0`, 506 packages added) then `tsc --noEmit` (`/tmp/tsc4.txt`)** | **`TSC_EXIT=0`, no output. The frontend type-checks clean.** This is the result that stands; the two rows above it were taken on a broken tree. |

### The 5 errors from the run on the partial tree

All five are gone in the green run. Four of them were the incomplete `node_modules` talking, which
the repair confirms rather than my judgement at the time:

```
App.tsx(18,8)                            Cannot find module '@expo-google-fonts/plus-jakarta-sans'
src/screens/AppLaunchIntroScreen.tsx(166,15)  Spread types may only be created from object types
src/screens/auth/LoginScreen.tsx(299,13)  Type '"current-password"' is not assignable to ...
src/screens/auth/SignupScreen.tsx(269,13) Type '"new-password"' is not assignable to ...
src/services/api.ts(675,16)              Property 'fromEntries' does not exist on type 'ObjectConstructor'
```

Four were environment: `AppLaunchIntroScreen`, `LoginScreen` and `SignupScreen` are untouched by this
pass (`git status --porcelain frontend` listed only App.tsx, HomeWorkspaceScreen,
RoleSelectionScreen, screens/index.ts, services/api.ts and three new files), `plus-jakarta-sans` is a
declared dependency that the killed install had not written, and the `autoComplete` complaints were
react-native's own `TextInput` props type resolving to a stale/partial copy. In the green run every
one of them was gone without any change to those files — so this file was wrong to describe them as
merely "not mine"; they were not defects at all.

One was real and is fixed: `Object.fromEntries` under this project's `"lib": ["es2017"]`.
`updateStorefront` now filters with a `for` loop over `Object.keys(patch)`. That is the only
frontend code change the type-check demanded, and it is why the green run is worth more than the
three runs before it.

### What "type-checks clean" does not cover

- **No runtime execution.** No screen has been rendered, no button pressed, no API response parsed.
  The `navRef` handoff in `App.tsx` (necessary because `initialRouteName` is read once at mount, so
  setting `currentBusiness` does not switch routes) is the specific piece I would look at first in a
  real device run: it is the kind of thing that type-checks and still lands you on the wrong screen.
- **Jest never ran.** `npx jest --watchman=false` dies on `Cannot find module 'anymatch'`, a
  transitive dependency `jest-haste-map` requires that this hoisted tree (`node-linker=hoisted` in
  `.npmrc`) did not place. The only existing test file is `src/theme/__tests__/auth-tokens.test.ts`,
  which covers design tokens rather than anything in this pass — so the missing run costs little for
  this change, but it means the project's own `npm test` is unverified in this sandbox, and the
  attempt to install `anymatch` was interrupted. Nothing in this file should be read as claiming
  otherwise.
- **The types were transcribed from `/openapi.json` of the running app**, so they match the backend
  that this session shipped — but that is a reading of one moment in time, and nothing regenerates
  them automatically.

## What is still worth running

```bash
cd /home/user/Tradefair/frontend
npm ci                    # clean tree; this sandbox's node_modules was assembled in three pieces
npm run type-check        # already green here (TSC_EXIT=0), re-confirm on a clean install
npm test                  # blocked in this sandbox: jest cannot require 'anymatch'
```

Then the manual checks no compiler can make: the role selector's "Work at a business" path lands on
the inbox after auth, accepting twice does not create a second seat, the token shown once after an
invite really is gone on reload, and a manager hitting the storefront form gets the 403 message
rather than a spinner.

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

# TradeFair Stitch Platform UI/UX System — 2026-12-24 export

Found and imported from the push you made on 2026-12-24. This is the newer of the two
Stitch snapshots in `design/`; the earlier one
(`../stitch_tradefair_platform_ui_ux_system_latest/`) is untouched.

**Start here:** open [`index.html`](index.html) — a gallery of all 33 screens with
dark/white links. Every `code.html` also works on its own (it needs internet for the
Tailwind CDN and Google Fonts; everything else is local).

## ⚠️ What your push actually did to `main`

Please read this one — it is the reason this folder is over here and not at the repo root:

* The push (`1e5e9ce`, "initial commit", 2026-12-24 23:59 UTC) **force-replaced `main`**
  with *only* this Stitch export. The app code (`backend/`, `frontend/`, `ai_service/`,
  …) is no longer on `main` at all.
* The full app still exists: this session's branch is based on the previous `main`
  (`906d836`, "adjusted ai"), and `origin/fix/frontend-bugs` holds an older divergent
  app snapshot. Nothing is lost, but `main` today is design-only.
* To put things back the way you probably meant: restore the app onto `main` from
  `906d836` and keep this export under `design/` (as here). Do **not** merge this
  session branch straight into the current `main` without checking — git sees two
  unrelated histories and will present the entire app as a 500+ file add/delete diff.

## Contents

| | |
|---|---|
| Screens | **33**, numbered `1.`–`33.`, each in a **dark** and a **white** variant = **66 folders**, each with a `code.html` |
| Design system | `tradefair_design_system.md` — "TradeFair Mobile — Electric Green & Obsidian" (252 lines) |
| Images | 70 PNGs in the raw export, deduplicated here to the **8 unique images** in `images/` |
| Raw export size | 137 files / 115 MB → here 45 MB (see dedupe note below) |

Screens 1–6 keep Stitch's bare names for the dark variant
(`1._tradefair_splash_intro`, `2._marketplace_home_feed`, … `6._tradefair_chat`);
from 7 onward the dark variant carries an explicit `_dark` suffix. Content-wise
every screen is paired correctly — verified: 66 folders → 33 dark/white pairs, no
missing titles, no broken local references.

### Screen inventory → closest React Native screen

| # | Stitch screen | Dark | White | Closest RN screen today |
|---|---|---|---|---|
| 1 | Launch Intro | `1._tradefair_splash_intro/` | `1._tradefair_splash_intro_white/` | `AppLaunchIntroScreen.tsx` |
| 2 | Marketplace Home | `2._marketplace_home_feed/` | `2._marketplace_home_feed_white/` | `MarketplaceScreen.tsx`, `market/MarketHomeScreen.tsx` |
| 3 | Discover & Suppliers | `3._discover_suppliers/` | `3._discover_suppliers_white/` | `MarketplaceScreen.tsx` (discover), `market/MarketIntelScreen.tsx` |
| 4 | Product Details | `4._product_details/` | `4._product_details_white/` | `market/ListingDetailScreen.tsx` |
| 5 | Business Dashboard | `5._business_dashboard/` | `5._business_dashboard_white/` | `HomeWorkspaceScreen.tsx` |
| 6 | TradeFair Chat | `6._tradefair_chat/` | `6._tradefair_chat_white/` | `ChatScreens.tsx` |
| 7 | Sign In | `7._sign_in_dark/` | `7._sign_in_white/` | `auth/LoginScreen.tsx` |
| 8 | Choose Account Type | `8._choose_account_type_dark/` | `8._choose_account_type_white/` | `RoleSelectionScreen.tsx` |
| 9 | Profile & Location Setup | `9._profile_location_setup_dark/` | `9._profile_location_setup_white/` | `BuyerProfileSetupScreen.tsx` |
| 10 | You're All Set | `10._you_re_all_set_dark/` | `10._you_re_all_set_white/` | Onboarding-complete state — no dedicated screen |
| 11 | Business Setup | `11._business_setup_dark/` | `11._business_setup_white/` | `BusinessSetupScreen.tsx` |
| 12 | Inventory & Stock | `12._inventory_stock_dark/` | `12._inventory_stock_white/` | No dedicated RN screen yet (backend trade catalogue exists) |
| 13 | Sales & Invoices POS | `13._sales_invoices_pos_dark/` | `13._sales_invoices_pos_white/` | `RecordSaleScreen.tsx` |
| 14 | Ask AI Business Hub | `14._ask_ai_business_hub_dark/` | `14._ask_ai_business_hub_white/` | `AssistantScreen.tsx` |
| 15 | Employee Join via Code | `15._employee_join_via_code_dark/` | `15._employee_join_via_code_white/` | `InvitationCodeScreen.tsx` |
| 16 | Buyer Profile | `16._buyer_profile_dark/` | `16._buyer_profile_white/` | No dedicated RN screen yet (setup only) |
| 17 | Buyer Settings | `17._buyer_settings_dark/` | `17._buyer_settings_white/` | No dedicated RN screen yet (`AISettingsScreen` / `LanguageSettingsScreen` cover parts) |
| 18 | Public Business Storefront | `18._public_business_storefront_dark/` | `18._public_business_storefront_white/` | `StorefrontScreen.tsx` |
| 19 | Team Access & Staff | `19._team_access_staff_dark/` | `19._team_access_staff_white/` | `TeamInviteScreen.tsx` |
| 20 | Order Checkout & Payment | `20._order_checkout_payment_dark/` | `20._order_checkout_payment_white/` | `market/OrderScreens.tsx` |
| 21 | Order Tracking & Delivery | `21._order_tracking_delivery_dark/` | `21._order_tracking_delivery_white/` | `market/DeliveryScreen.tsx` |
| 22 | Seller Orders & Dispatch | `22._seller_orders_dispatch_dark/` | `22._seller_orders_dispatch_white/` | `market/OrderScreens.tsx` (seller side) |
| 23 | Escrow Wallet & Payouts | `23._escrow_wallet_payouts_dark/` | `23._escrow_wallet_payouts_white/` | `market/PerksAndPayoutScreens.tsx` (payouts; escrow conceptual) |
| 24 | Add Product & Wholesale Tiers | `24._add_product_wholesale_tiers_dark/` | `24._add_product_wholesale_tiers_white/` | `market/MyListingsScreen.tsx` |
| 25 | Notifications & Price Alerts | `25._notifications_price_alerts_dark/` | `25._notifications_price_alerts_white/` | No dedicated RN screen yet |
| 26 | Saved & Price Watchlist | `26._saved_price_watchlist_dark/` | `26._saved_price_watchlist_white/` | No dedicated RN screen yet (logic in `utils/market-intel.ts`) |
| 27 | Customer & Debt Ledger | `27._customer_debt_ledger_dark/` | `27._customer_debt_ledger_white/` | No dedicated RN screen yet (backend ledger exists) |
| 28 | Suppliers & Wholesale Quotes | `28._supplier_directory_wholesale_quotes_dark/` | `28._supplier_directory_wholesale_quotes_white/` | Conceptual — overlaps Discover Suppliers (#3) |
| 29 | Branch & Storefront Analytics | `29._branch_storefront_analytics_dark/` | `29._branch_storefront_analytics_white/` | `market/InsightsScreen.tsx` |
| 30 | Business Verification & KYC | `30._business_verification_kyc_dark/` | `30._business_verification_kyc_white/` | Conceptual — no KYC screen yet |
| 31 | Wholesale Promo & Flash Deal | `31._wholesale_promo_flash_deal_dark/` | `31._wholesale_promo_flash_deal_white/` | Conceptual — no dedicated promo screen yet |
| 32 | Logistics & Dispatch Rider Tracking | `32._logistics_dispatch_rider_tracking_dark/` | `32._logistics_dispatch_rider_tracking_white/` | `market/DeliveryScreen.tsx` |
| 33 | Wholesale Returns & Dispute Resolution | `33._wholesale_returns_dispute_resolution_dark/` | `33._wholesale_returns_dispute_resolution_white/` | Conceptual — no returns/disputes screen yet |

7 screens have no real RN counterpart yet (#12, #16, #17, #25, #26, #27 partially,
#30–31, #33). Those are net-new screens if we build them — the Stitch files above
are the only spec for them.

## Dedupe note (the only change made to the export)

In the raw push, every screen folder carries its own `images/image_1.png…n.png`,
and the same 8 photos are copied **70 times** (80.5 MB of PNGs that are really
9.5 MB). Here they live once in `images/<sha256-prefix>.png` and each `code.html`
points at `../images/<hash>.png`. Nothing else in any HTML file was touched —
verified line-by-line against commit `1e5e9ce`: ignoring `images/` lines, all 66
files are byte-identical to the push, and all 80 image references resolve.

| Shared file | Copies in raw export |
|---|---|
| `images/a5b9f84f4812.png` | 6 |
| `images/769d37cfcef9.png` | 10 |
| `images/1a2f4540f774.png` | 14 |
| `images/664441a5f4c5.png` | 8 |
| `images/94928af0694b.png` | 10 |
| `images/02a73685cb67.png` | 13 |
| `images/1ee6af02f4c6.png` | 7 |
| `images/7afbc9a6fe2d.png` | 2 |

## Design tokens vs the app (`frontend/src/theme/`)

The RN theme already implements **this** system — not the older Emerald/White one
in `../stitch_tradefair_platform_ui_ux_system_latest/`:

* **Colours match exactly** for the brand and dark tokens: dark `primary #43F688`,
  `primaryContainer #00D96F`, `secondary #FDE400`, `tertiary #FC5B00`,
  backgrounds `#0E1511`→`#2F3632`, success `#00C564`, error `#FFB4AB`
  (`theme/colors.ts`).
* **Typography matches** the YAML scale (Rubik display/headlines 38/42…22/28,
  Plus Jakarta Sans body/labels, mono 12/16) in `theme/typography.ts` — with the
  already-documented substitution: Jakarta faces are the ones actually bundled,
  and Fira Code is declared (`stitchFontFamilies.mono`) but the runtime falls back
  to the platform monospace.
* **Spacing / radius / motion match** the YAML too (4px grid, 16px page margin;
  8/12/16/20/24/9999 radii; 150/260/180ms with Stitch's exact bezier curves in
  the comments).
* **Known, deliberate deviations** (don't "fix" without reading the tests):
  * Light `background`/`surface` are `#FFFFFF` in RN vs `#E5F5E3` in the YAML —
    the white-variant HTML itself renders `bg-white`, and
    `theme/__tests__/auth-tokens.test.ts` asserts pure white. The YAML's tinted
    light surfaces are not what the white screens display.
  * Light `warning` is the readable `#6A5F00` in RN; `#FDE400` survives as
    `warningContainer`, which is how the YAML uses it on dark surfaces.

## Gaps in this export

* **No `components/` sticker sheets.** `tradefair_design_system.md` §Components
  points at `components/badge.html`, `button.html`, `card.html`,
  `input-field.html` — none of them are in the push. The screen HTML shows the
  components in situ, but the canonical component specs are missing.
* **CDN-dependent.** Every screen loads `cdn.tailwindcss.com` and Google Fonts
  (Rubik, Plus Jakarta Sans, Fira Code). Fine as a design reference; not shippable
  as-is, and they render unstyled offline.
* **Dark is canonical, white is derived.** White variants differ from dark only
  by class/token swaps (same layout, same images). The design system says
  "dark-first … Surfaces never use plain white backgrounds", while the white
  variants are literally `bg-white` — worth deciding which is the product truth
  before implementing more light screens. The RN theme currently ships both
  (`useTradeFairColors()` follows the OS colour scheme).
* Screens are **static mockups**: amounts, names and statuses in them are sample
  data. Several reference features with no backend yet (escrow #23, KYC #30,
  flash-deal promos #31, returns/disputes #33, rider tracking #32) — treat them
  as product aspirations, not specs the backend already satisfies.

## Provenance

* Source commit: `1e5e9ce` ("initial commit") on `origin/main`, pushed
  2026-12-24T23:59:52Z; re-imported here 2026-12-24.
* `.gitignore` ignores `design/` and `stitch_tradefair_platform_ui_ux_system/`
  (the same reason this push landed as a standalone root commit), so this copy
  was force-added, matching how the `_latest` snapshot is tracked.

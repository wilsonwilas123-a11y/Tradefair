# Google Stitch Prompts — TradeFair

Paste the **Shared design system** block first in the same Stitch project, then the screen prompt.
Everything below is matched to the code in `frontend/src` (auth palette, Plus Jakarta Sans, 13px input radius, 12px CTA radius).

---

## Shared design system (paste with every prompt)

```
Design a mobile app called TradeFair — a business management and marketplace app for Nigerian
small business owners. Tagline: "Business made simple". Light mode only.

PLATFORM
Design for a 390 × 844 iPhone frame and a 360 × 800 Android frame. Follow Material 3 on Android
and native iOS patterns on iOS. Show both variants side by side when the layout differs.

COLOR TOKENS (use exactly these, no other hues)
- Ink / primary text: #10221F
- Brand green (primary actions, selected states): #005641
- Muted text: #5D6E68
- Screen background: #F6F8F4
- Header and footer bars: #F2F5F0
- Card / input background: #FFFFFF
- Border: #E0E7DF
- Divider / input stroke: #D3DDD6
- Badge background: #D5EEE4, badge text: #2A6352
- Success accent: #A7F3D0
- Warning: #D97706, Error: #DC2626
Do not use gradients, purple, blue-tinted grays, dark mode, or glassmorphism.

TYPOGRAPHY
- Font: Plus Jakarta Sans everywhere.
- Display / screen title: 34px Bold, line-height 42, letter-spacing −0.6.
- Section title: 19–20px SemiBold.
- Body: 16px Regular, line-height 24.
- Labels: 16px SemiBold.
- Caption / helper: 13px Regular, line-height 19.
- Buttons: 18px Bold.

SHAPE, SPACING, MOTION
- Screen horizontal padding: 24px.
- Text inputs: 54px tall, 13px radius, 1px #D3DDD6 border, white fill, 16px label above.
- Primary buttons: 56px tall, 12px radius, #005641 fill, white 18px bold label.
- Secondary buttons: 56px tall, 12px radius, white fill, 1px #D3DDD6 border.
- Chips: 40px tall, fully rounded pill, 1px #D3DDD6 border; selected = #005641 fill, white text.
- Cards: 16px radius, 1px #E0E7DF border, no heavy shadows; soft 8% black shadow only on iOS.
- Icons: 2px-stroke outline icons (Ionicons style), 20–24px.
- Animations: 120ms and 220ms ease-out; no bounce.

CONTENT RULES
- Currency is Nigerian Naira, written ₦12,500. Never $ or €.
- Phone numbers are Nigerian: 080 1234 5678, or +234 801 234 5678 internationally.
- Business names and example data must sound Nigerian (e.g. "Adaeze Cold Room", "Emeka Provisions").
- Use sentence case. No lorem ipsum. No placeholder Greeking — use the exact copy provided.
- Keep the TradeFair logo mark in the top-left: a 46×46 rounded square (#005641) containing a
  market stall in white — a triangular roof, a counter bar, and two legs — with a mint (#A7F3D0)
  coin above the roof. Next to it: "TradeFair" in 23px bold, and the tagline "Business made simple"
  in 14px muted.
```

---

## Prompt 1 — Onboarding (pre-auth boarding screens)

```
Using the TradeFair design system above, design a 3-screen first-launch onboarding carousel that
appears BEFORE login. The same carousel runs on Android and iOS; only the bottom bar differs
(iOS shows the home indicator, Android does not).

SHARED LAYOUT FOR ALL 3 SLIDES
- Background: #F6F8F4.
- Top bar: TradeFair logo mark + wordmark on the left (small, 36px mark), and a text button
  "Skip" on the right in #5D6E68, 15px SemiBold. No back arrow on slide 1.
- Middle: a large illustration occupying roughly 45% of the screen height, centered.
- Below it: title (34px Bold, #10221F, max 2 lines, centered), then body copy
  (16px Regular, #5D6E68, line-height 24, centered, max 3 lines, 32px side padding).
- Bottom: a full-width primary button (56px, 12px radius, #005641) with white 18px bold label.
- Above the button: 3 pagination dots, 8px, 8px gap; active dot is a 24×8 rounded pill in #005641,
  inactive dots are 8px circles in #D3DDD6.
- On slides 1 and 2 the button label is "Next"; on slide 3 it is "Get started".
- On slides 2 and 3 show a small text button "Back" on the left of the dots row, #5D6E68.
- Under the button on slide 3, add one line of helper text in 13px #5D6E68:
  "Free full access for Nigerian (+234) numbers. Other numbers can unlock everything with a subscription."

ILLUSTRATION STYLE
Flat vector, geometric, no photographs, no 3D renders, no people photos. Build scenes from simple
rounded rectangles, circles and line icons using #005641, #A7F3D0, #D5EEE4, #FFFFFF and #D3DDD6,
with one warm accent (#FEF3C7) maximum. Subtle grain is allowed; gradients are not.

SLIDE 1
- Illustration: a phone mockup showing a "Record Sale" card with a product row, a big ₦ amount
  (₦12,500), and a green "Sale recorded" confirmation; a receipt icon and a cash/transfer toggle
  float beside it.
- Title: "Sell in seconds"
- Body: "Record a sale, split cash from transfer, and send a receipt before your customer leaves the counter."

SLIDE 2
- Illustration: a small dashboard card showing today's sales bar, a "Low stock" amber chip, and a
  debt book row ("Mama Ngozi — ₦8,000 due Friday").
- Title: "Know your money"
- Body: "Track stock, debts and daily profit in one place — no notebook, no guessing at closing time."

SLIDE 3
- Illustration: a storefront card with a verified badge, a product grid of three items, and a chat
  bubble from a buyer; a small "Order received" chip in mint.
- Title: "Grow on TradeFair"
- Body: "Open your shop to verified buyers, take orders, and get paid — all from the same app you use to sell."

STATES
Show slide 1 as the default frame, then slides 2 and 3. Also show the pressed state of the primary
button (10% darker fill) and the "Skip" pressed state (opacity 0.6).
```

---

## Prompt 2 — Business onboarding (Step 2 of 4)

```
Using the TradeFair design system above, design the business setup screen that appears AFTER signup
and login, before the home dashboard. This is step 2 of a 4-step business onboarding flow.
Produce an iOS frame and an Android frame that share content but differ in the controls described.

TOP BAR
- Left: "Step 2 of 4" in 14px SemiBold, #5D6E68.
- Right: "Skip for now" text button in 15px SemiBold, #005641.
- Below the top bar: a 6px-tall progress bar, full width minus 24px padding, track #E0E7DF,
  fill 50% in #005641, rounded ends. On iOS, replace the bar with 4 segmented dots (2 filled,
  2 empty) as the app uses segmented progress on iOS.

TITLE BLOCK (24px below progress)
- Android title: "Set up your business"  (34px Bold, #10221F)
- iOS title: "Tell us about your business"
- Android subtitle: "We'll configure your Android workspace, receipts, and TradeFair storefront."
- iOS subtitle: "We'll set up your iPhone workspace, digital receipts, and TradeFair shop."
- Subtitle 16px Regular #5D6E68, line-height 24, max 2 lines.

FORM (vertical stack, 18–20px gaps, 24px side padding)
1. BUSINESS NAME
   - Label "Business Name" (16px SemiBold, #10221F).
   - Text input, 54px tall, 13px radius, white, 1px #D3DDD6 border, placeholder
     "e.g. Adaeze Cold Room" in #64748B.
   - Show the focused state with a 2px #005641 border and a 16px helper line below:
     "This is the name customers will see on receipts and your shop."

2. BUSINESS CATEGORY
   - Section label "Business Category".
   - A wrapping grid of 8 selectable chips, 2–3 per row, 10px gaps:
     Frozen Food · Provisions/Grocery · Fashion · Electronics · Cosmetics · Car Dealership ·
     Building Materials · Services/Salon.
   - Unselected: white fill, 1px #D3DDD6 border, #10221F 15px SemiBold.
   - Selected: #005641 fill, white text, and a 14px checkmark before the label on Android.
     On iOS, selected chips are solid #005641 pills without a checkmark.
   - Show "Fashion" selected in the main frame.

3. BUSINESS TYPE
   - Section label "Business Type".
   - Android: three equal cards in a row — Retailer, Wholesaler / Supplier, Both. Each card is
     88px tall, 14px radius, white, 1px #D3DDD6 border, with an outline icon above a 14px SemiBold
     label. Selected card: #D5EEE4 fill, 2px #005641 border, icon and label in #005641.
     Show "Retailer" selected.
   - iOS: a 3-segment control in a single rounded #F1F5F9 track, white selected segment with a soft
     shadow. Labels: Retailer · Wholesaler · Both.

4. LOCATION
   - Section label "Location".
   - Android: two dropdowns side by side, 50/50 width — "Country" (Nigeria) and "State" (Lagos).
     Each is 48px tall, 8px radius, white, 1px #94A3B8 border, with a chevron-down on the right.
   - iOS: a single inset-grouped white card with two rows separated by a 1px divider — "Country"
     with value "Nigeria" and chevron, and "State" with value "Lagos" and chevron.

STICKY FOOTER
- Fixed at the bottom, white or #F2F5F0, 1px top border #E0E7DF, 16px vertical padding.
- Full-width primary button "Continue" (56px, 12px radius, #005641, white 18px Bold).
- On iOS add the home indicator bar below the button; on Android do not.
- Show the button's loading state as a spinner with the label hidden.

STATES TO SHOW
- Default frame with Fashion + Retailer + Nigeria/Lagos selected.
- One empty state with no category and no type selected: the Continue button is disabled
  (40% opacity) and a 13px helper appears under the category label:
  "Pick a category so we can set up the right tools for you."
- The open state of the State dropdown (Android) as a bottom sheet listing Lagos, Abuja, Kano,
  Rivers, Oyo, Kaduna, Ogun, Anambra, Delta, Edo, with Lagos checked.

DO NOT
- Add extra fields (no CAC number, no logo upload, no bank details — those come later).
- Use dark mode, gradients, stock photography, or English text other than the copy above.
- Show a bottom tab bar on this screen.
```

---

## Notes

- The app currently uses `#005641` for auth and setup screens and `#15803D` as the theme primary in
  `src/theme/colors.ts`. The prompts above use `#005641` because that is what the built screens
  render. If the design system is consolidated later, update this file and `colors.ts` together.
- The +234 subscription rule is product logic, not a visual asset: the login screen already shows a
  helper note when a non-Nigerian dial code is selected.

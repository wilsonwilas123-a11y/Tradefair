# TradeFair — Role Selector Screen Design Prompt

Paste everything below the line into Google Stitch.

---

Design a mobile app role-selection screen for **TradeFair**, a Nigerian marketplace app for market traders and small businesses.

**Screen purpose:** The first screen after onboarding where a new user picks their account type before signup. Only two roles are offered.

**Overall look & feel:** Clean, warm, trustworthy, modern fintech-style. Mobile portrait, ~390×844. Generous spacing, rounded cards, soft shadows.

**Brand colors:**
- Primary green: `#005641`
- Screen background: `#FDFBF7` (warm off-white)
- Card background: `#FFFFFF`
- Card border: `#E5E7EB`
- Selected card border: `#005641`, selected card tint: `#F0FDF4`
- Dark text: `#1F2937`, muted text: `#6B7280`
- Buyer accent yellow: `#FCD116`

**Layout (top to bottom):**

1. **Header** (margin-top ~40): title **"Choose your role"** (bold, 28px, `#1F2937`) with subtitle **"Select what brings you to TradeFair"** (regular, 16px, `#6B7280`).

2. **Two large stacked cards** (height ~200, border-radius 20, 2px border `#E5E7EB`, soft shadow), 16px gap between them:
   - **Business** — icon in a rounded 80×80 container, green `#005641`, with 🏪 storefront icon (48px); title **"Business"** bold; description **"Sell products from your shop or stall"** (14px muted).
   - **Buyer** — icon in a rounded 80×80 container, yellow `#FCD116`, with 🛒 cart icon (48px); title **"Buyer"** bold; description **"Shop from verified sellers"** (14px muted).

3. **Selected state:** the chosen card gets a green `#005641` border, a light-green `#F0FDF4` background tint, and a small green circular badge with a white ✓ in the top-right corner.

4. **Continue button** at the bottom: full-width, green `#005641`, border-radius 16, ~56px tall, white bold 16px text. Disabled state: gray `#D1D5DB` background with `#9CA3AF` text until a role is chosen.

**States to include:** default (both unselected, Continue disabled); Business selected (Continue enabled); Buyer selected (Continue enabled).

Make it look like a polished production app UI in the style of a premium Nigerian fintech app — no clutter, clear hierarchy, mobile-first.

---

## Exact current style values (for reference)

| Element | Value |
|---|---|
| Screen background | `#FDFBF7` |
| Content padding | 24px, bottom 40px |
| Header margin | top 40, bottom 32 |
| Header title | 28px / 700 / `#1F2937` |
| Header subtitle | 16px / 400 / `#6B7280` |
| Card height | 200px |
| Card radius | 20px |
| Card padding | 24px |
| Card border | 2px `#E5E7EB` |
| Card shadow | `#000` 2y, opacity 0.08, radius 8 |
| Selected border | 2px `#005641` |
| Selected tint | `#F0FDF4` |
| Icon container | 80×80, radius 20 |
| Icon size | 48px |
| Card title | 22px / 700 |
| Card description | 14px / `#6B7280`, line-height 20 |
| Check badge | 32×32, radius 16, `#005641`, top-right 16px |
| Check glyph | white ✓, 18px / 700 |
| Continue button | `#005641`, radius 16, ~56px tall |
| Continue text | white, 16px / 600 |
| Disabled button | `#D1D5DB` |
| Disabled text | `#9CA3AF` |
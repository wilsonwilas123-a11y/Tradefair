---
name: "TradeFair Design System"
description: "An international social-commerce and business operations design system built on crisp emerald green, dominant white surfaces, and tabular precision."
---

## Overview

TradeFair bridges two worlds that rarely feel cohesive together: an inspiring social-commerce discovery marketplace and a dependable, international B2B business management platform. The visual language is clean, spacious, and grounded—designed to feel like an authoritative global technology product while remaining approachable for merchants and buyers who may not be technical specialists.

The aesthetic is **Modern Editorial & Operational Minimalism**: dominant white canvases, very light green tonal highlights for active states and subtle callouts, dark charcoal typography for effortless reading, and crisp neutral-grey borders that structure dense commerce and financial data without visual clutter. No glassmorphism, no decorative gradients, and no generic card-soup layouts.

## Colors

TradeFair uses a deep, trustworthy **Emerald Green** (`#005F37`) as its primary brand anchor, paired with a **Pure White** (`#FFFFFF`) dominant canvas and **Soft Mint** (`#F2F8F4`) subtle highlights. Dark charcoal (`#181D19`) handles primary copy, while neutral slate-grey (`#5A605B` and `#D5DDD6`) structures secondary metadata and hairline dividers.

- **Primary & Primary Container:** Deep emerald green (`#005F37` / `#0F7A4A`) reserved for primary CTAs, active navigation indicators, verified badges, and key brand moments.
- **Secondary Brand Accents (Deep Charcoal & Warm Amber):** Deep charcoal (`#181D19` / `inverse-surface`) anchors editorial greeting banners, active filter pills, and secondary Follow actions, while warm amber (`#FEF3C7` / `#78350F` / `#B45309`) highlights live Lagos drops, trending badges, and featured product tags.
- **White & Very Light Green Surfaces:** `#FFFFFF` is the dominant page and card background; `#F2F8F4` (`surface-container-low`) and `#E8F4E8` (`secondary-container`) provide gentle green-tinted separation for selected rows, banners, and AI insight callouts.
- **Charcoal & Neutral Grey:** `#181D19` (`on-surface`) for primary text and figures, `#4B544D` (`on-surface-variant`) for secondary labels, and `#D5DDD6` (`outline-variant`) for crisp 1px borders.
- **Semantic Status:** Reserved strictly for operational meaning—stock availability, payment status, debt alerts, and financial trends.

```yaml
colors:
  success: "#0F7A4A"
  on-success: "#FFFFFF"
  success-container: "#E4F5EB"
  on-success-container: "#00391F"
  warning: "#B45309"
  on-warning: "#FFFFFF"
  warning-container: "#FEF3C7"
  on-warning-container: "#78350F"
  info: "#0369A1"
  on-info: "#FFFFFF"
  info-container: "#E0F2FE"
  on-info-container: "#0C4A6E"
  light:
    primary: "#005F37"
    on-primary: "#FFFFFF"
    primary-container: "#0F7A4A"
    on-primary-container: "#FFFFFF"
    secondary: "#44664F"
    on-secondary: "#FFFFFF"
    secondary-container: "#E8F4E8"
    on-secondary-container: "#143521"
    tertiary: "#8B363D"
    on-tertiary: "#FFFFFF"
    tertiary-container: "#FFE6E6"
    on-tertiary-container: "#5F131E"
    error: "#BA1A1A"
    on-error: "#FFFFFF"
    error-container: "#FFDAD6"
    on-error-container: "#93000A"
    background: "#FFFFFF"
    on-background: "#181D19"
    surface: "#FFFFFF"
    surface-dim: "#EDF2EB"
    surface-bright: "#FFFFFF"
    surface-container-lowest: "#FFFFFF"
    surface-container-low: "#F3F8F4"
    surface-container: "#EAEFE8"
    surface-container-high: "#E2E8E1"
    surface-container-highest: "#D8DFD7"
    on-surface: "#181D19"
    surface-variant: "#E8F4E8"
    on-surface-variant: "#4B544D"
    outline: "#6F7A70"
    outline-variant: "#D5DDD6"
    inverse-surface: "#181D19"
    inverse-on-surface: "#F3F8F4"
    inverse-primary: "#7CD9A0"
    shadow: "#000000"
    scrim: "#000000"
  dark:
    primary: "#7CD9A0"
    on-primary: "#00391F"
    primary-container: "#0F7A4A"
    on-primary-container: "#FFFFFF"
    secondary: "#AACFB4"
    on-secondary: "#153723"
    secondary-container: "#2C4E39"
    on-secondary-container: "#D4FADD"
    tertiary: "#FFB3B5"
    on-tertiary: "#5F131E"
    tertiary-container: "#AA4D54"
    on-tertiary-container: "#FFE6E6"
    error: "#FFB4AB"
    on-error: "#690005"
    error-container: "#93000A"
    on-error-container: "#FFDAD6"
    background: "#101511"
    on-background: "#DFE4DD"
    surface: "#101511"
    surface-dim: "#0A0F0C"
    surface-bright: "#262B27"
    surface-container-lowest: "#0A0F0C"
    surface-container-low: "#181D19"
    surface-container: "#1C211D"
    surface-container-high: "#262B27"
    surface-container-highest: "#313632"
    on-surface: "#DFE4DD"
    surface-variant: "#2C352E"
    on-surface-variant: "#BECABE"
    outline: "#88948A"
    outline-variant: "#3F4941"
    inverse-surface: "#DFE4DD"
    inverse-on-surface: "#181D19"
    inverse-primary: "#005F37"
    shadow: "#000000"
    scrim: "#000000"
```

## Typography

TradeFair pairs **Wix Madefor Display** for confident, geometric headlines and KPI figures with **Instrument Sans** for clean, legible UI labels and body copy across both marketplace browsing and dense operational tables. **Source Code Pro** handles SKU codes, invoice IDs, and reference numbers. All currency, metrics, and table figures use `tabular-nums`.

```yaml
typography:
  display-lg:
    fontFamily: "Wix Madefor Display"
    fontSize: 40px
    fontWeight: 700
    lineHeight: 48px
    letterSpacing: -0.5px
  display-lg-mobile:
    fontFamily: "Wix Madefor Display"
    fontSize: 28px
    fontWeight: 700
    lineHeight: 34px
    letterSpacing: -0.25px
  headline-lg:
    fontFamily: "Wix Madefor Display"
    fontSize: 28px
    fontWeight: 700
    lineHeight: 34px
    letterSpacing: -0.25px
  headline-md:
    fontFamily: "Wix Madefor Display"
    fontSize: 22px
    fontWeight: 600
    lineHeight: 28px
    letterSpacing: -0.15px
  headline-sm:
    fontFamily: "Wix Madefor Display"
    fontSize: 18px
    fontWeight: 600
    lineHeight: 24px
    letterSpacing: 0px
  title-md:
    fontFamily: "Instrument Sans"
    fontSize: 16px
    fontWeight: 600
    lineHeight: 22px
    letterSpacing: 0px
  body-lg:
    fontFamily: "Instrument Sans"
    fontSize: 16px
    fontWeight: 400
    lineHeight: 24px
    letterSpacing: 0px
  body-md:
    fontFamily: "Instrument Sans"
    fontSize: 14px
    fontWeight: 400
    lineHeight: 20px
    letterSpacing: 0px
  body-sm:
    fontFamily: "Instrument Sans"
    fontSize: 13px
    fontWeight: 400
    lineHeight: 18px
    letterSpacing: 0px
  label-lg:
    fontFamily: "Instrument Sans"
    fontSize: 14px
    fontWeight: 600
    lineHeight: 20px
    letterSpacing: 0px
  label-md:
    fontFamily: "Instrument Sans"
    fontSize: 12px
    fontWeight: 600
    lineHeight: 16px
    letterSpacing: 0.2px
  label-sm:
    fontFamily: "Instrument Sans"
    fontSize: 11px
    fontWeight: 500
    lineHeight: 14px
    letterSpacing: 0.25px
  mono-sm:
    fontFamily: "Source Code Pro"
    fontSize: 12px
    fontWeight: 500
    lineHeight: 16px
    letterSpacing: 0px
```

## Layout & Spacing

TradeFair adapts its layout model by product mode:
- **Marketplace & Storefronts (Desktop 1280px+):** A centered max-width container (`1360px`) with a sticky top navigation bar, horizontal category strip, and asymmetric editorial grids (featured banners, multi-column social-commerce masonry/cards, and seller discovery rails) separated by generous whitespace.
- **Business Dashboard (Desktop 1280px+):** A persistent `240px` left navigation sidebar paired with a fluid main workspace (`px-8 py-6`), KPI summary strips, and structured two-column analytical/operational splits.
- **Mobile (<768px):** Single-column fluid layout with `16px` horizontal gutters and a clean bottom navigation bar for core destinations.

```yaml
spacing:
  gutter-xs: 4px
  gutter-sm: 8px
  gutter-md: 16px
  gutter-lg: 24px
  gutter-xl: 32px
  section: 40px
  page-margin: 24px
```

## Elevation & Depth

TradeFair relies on **Low-Contrast Outlines and Tonal Surface Separation** rather than heavy drop shadows or glassmorphism.
- Cards and tables sit on `#FFFFFF` (`surface`) framed by a crisp `1px` border in `outline-variant` (`#D5DDD6`), or on `surface-container-low` (`#F3F8F4`) without borders to group secondary summaries.
- Interactive overlays (dropdowns, modals, popovers) use a subtle, neutral ambient shadow paired with a crisp `1px` border.
- Never use `backdrop-blur`, glassmorphic translucency, or `border-l-4` accent stripes.

## Shapes

Restrained, architectural corner radii keep the interface crisp and modern without looking overly bubbly or toy-like. Buttons and inputs use `8px` (`DEFAULT`), standard cards and tables use `12px` (`md`), large hero banners and modals use `16px` (`lg`), and pills/avatars use `9999px` (`full`).

```yaml
rounded:
  sm: 4px
  DEFAULT: 8px
  md: 12px
  lg: 16px
  full: 9999px
```

## Motion & Micro-interaction

Motion is crisp, purposeful, and understated. Interactive hover and press states respond immediately (`100ms`), while drawers and modals decelerate smoothly (`220ms`). Nothing loops or bounces.

```yaml
motion:
  state-change:
    duration: 120ms
    delay: 0ms
    timingFunction: ease-out
  surface-enter:
    duration: 220ms
    delay: 0ms
    timingFunction: cubic-bezier(0.2, 0, 0, 1)
  surface-exit:
    duration: 150ms
    delay: 0ms
    timingFunction: cubic-bezier(0.3, 0, 1, 1)
```

## Voice & Content Strategy

- **Tone of voice:** Direct, capable, and internationally clear. Avoid regional slang or overly casual hype. Sound like a trusted trade partner: "42 units in stock", "Arrange pickup via TradeFair Chat", "Restock recommended in 4 days".
- **Capitalisation:** Sentence case for headings, labels, buttons, and table headers ("Record sale", "Total expenses", "Verified supplier").
- **Terminology:** Use "Business" or "Seller" consistently (distinguishing **Retailer**, **Supplier**, or **Both**), "TradeFair Chat" for messaging, and "Storefront" for public business profiles.
- **Button labels:** Action-verb phrases ("Record sale", "Contact seller", "Add product", "Export report"), never generic "Submit" or "OK".
- **Numbers & currency:** Always use `tabular-nums` with explicit currency symbols and ISO/standard formatting (e.g., `$1,240.00`, `£485.00`, `€920.50`, `₦185,000`).

## Components

Component implementations live as individual HTML sticker sheet files in
`components/`. Each file contains the canonical, styled HTML components with
`<!-- COMPONENT: name -->` comment markers. Read each file before use.

- **Badge** → `@components/badge.html` — `badge-numeric`, `badge-dot`
- **Button** → `@components/button.html` — `button-primary`, `button-icon`, `button-with-icon`
- **Card** → `@components/card.html` — `card-elevated`, `card-action`, `card-interactive`, `card-interactive-2`
- **Input Field** → `@components/input-field.html` — `input-field-text`, `input-field-icon`
- **Table** → `@components/table.html` — `table-standard`, `table-interactive`, `table-selectable`

## Do's and Don'ts

- **Do** use dominant white backgrounds with very light green (`bg-light-surface-container-low` / `bg-light-secondary-container`) reserved for subtle highlights, active states, and AI insight callouts.
- **Do** keep Marketplace screens visually engaging with varied post sizes and social actions (like, save, share, follow), while keeping the Business Dashboard structured, calm, and data-first.
- **Don't** use gradients, `backdrop-blur` glassmorphism, `border-l-4` accent stripes, or generic Tailwind colors (`bg-green-600`, `text-gray-500`).
- **Don't** invent placeholder names or "Lorem ipsum"—use realistic international businesses, products, SKUs, and figures.

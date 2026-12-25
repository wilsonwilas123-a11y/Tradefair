---
name: "TradeFair Mobile — Electric Green & Obsidian"
description: "Vibrant, high-contrast mobile-first design system for TradeFair, built around electric emerald green, deep forest obsidian surfaces, citrus gold highlights, and confident geometric typography."
---

## Overview

TradeFair is a flagship Nigerian and international social-commerce and business management mobile application. The visual identity combines the bold, unmistakable green confidence of Cash App, the immersive dark-canvas media richness of Spotify, the content-first polish of Instagram, and the expressive energy of Duolingo.

The interface is **dark-first** (`dark-background` / `dark-surface` in deep forest obsidian) punctuated by **full-bleed electric green (`dark-primary-container`) brand moments**, crisp photography, and electric citrus gold (`dark-secondary-container`) and coral-orange (`dark-tertiary-container`) highlights. Surfaces never use creamy beige, warm ivory, washed-out pastels, or plain white backgrounds.

## Colors

- **Signature Brand Color (`primary` / `primary-container`):** Vivid Electric Green (`#43F688` / `#00D96F`) — dominates hero moments, primary CTAs, active navigation states, and verified merchant badges.
- **Secondary Brand Color (`secondary` / `secondary-container`):** Electric Citrus Gold (`#FDE400`) — used for live drops, top picks, streak/milestone badges, and high-energy highlights.
- **Tertiary Accent (`tertiary-container`):** Vibrant Coral-Orange (`#FC5B00`) — used for urgent stock alerts, flash deals, and unread notification counters.
- **Surfaces (`dark-background`, `dark-surface`, `dark-surface-container-*`):** Deep Forest Obsidian (`#0E1511` to `#2F3632`) — rich, saturated dark greens that make product photography and electric green controls pop without pure black halation.

```yaml
colors:
  success: "#00C564"
  on-success: "#00210B"
  warning: "#FDE400"
  on-warning: "#201C00"
  error: "#FF5449"
  on-error: "#410002"
  light:
    primary: "#006D35"
    on-primary: "#FFFFFF"
    primary-container: "#00D96F"
    on-primary-container: "#00210B"
    secondary: "#6A5F00"
    on-secondary: "#FFFFFF"
    secondary-container: "#FDE400"
    on-secondary-container: "#201C00"
    tertiary: "#A73A00"
    on-tertiary: "#FFFFFF"
    tertiary-container: "#FC5B00"
    on-tertiary-container: "#370E00"
    error: "#BA1A1A"
    on-error: "#FFFFFF"
    background: "#E5F5E3"
    on-background: "#111F14"
    surface: "#E5F5E3"
    surface-dim: "#D6E7D5"
    surface-bright: "#F5FFF2"
    surface-container-lowest: "#F5FFF2"
    surface-container-low: "#D6E7D5"
    surface-container: "#C4FFCC"
    surface-container-high: "#BACBBA"
    surface-container-highest: "#9FAF9F"
    on-surface: "#111F14"
    on-surface-variant: "#263428"
    outline: "#536254"
    outline-variant: "#9FAF9F"
    inverse-surface: "#161D19"
    inverse-on-surface: "#EBF3EB"
    inverse-primary: "#43F688"
  dark:
    primary: "#43F688"
    on-primary: "#003918"
    primary-container: "#00D96F"
    on-primary-container: "#00210B"
    secondary: "#FDE400"
    on-secondary: "#201C00"
    secondary-container: "#FDE400"
    on-secondary-container: "#201C00"
    tertiary: "#FF8C5E"
    on-tertiary: "#370E00"
    tertiary-container: "#FC5B00"
    on-tertiary-container: "#370E00"
    error: "#FFB4AB"
    on-error: "#690005"
    background: "#0E1511"
    on-background: "#EBF3EB"
    surface: "#0E1511"
    surface-dim: "#09100C"
    surface-bright: "#333B36"
    surface-container-lowest: "#09100C"
    surface-container-low: "#161D19"
    surface-container: "#1A211D"
    surface-container-high: "#242C27"
    surface-container-highest: "#2F3632"
    on-surface: "#EBF3EB"
    on-surface-variant: "#BACBBA"
    outline: "#859585"
    outline-variant: "#3C4A3D"
    inverse-surface: "#E5F5E3"
    inverse-on-surface: "#111F14"
    inverse-primary: "#006D35"
```

## Typography

TradeFair pairs **Rubik** for bold, confident, approachable headings with **Plus Jakarta Sans** for crisp, legible mobile body copy and **Fira Code** for Naira (`₦`) prices, SKUs, and metric figures (`tabular-nums`).

```yaml
typography:
  display-lg:
    fontFamily: "Rubik"
    fontSize: 38px
    fontWeight: 700
    lineHeight: 42px
    letterSpacing: -0.5px
  display-lg-mobile:
    fontFamily: "Rubik"
    fontSize: 30px
    fontWeight: 700
    lineHeight: 34px
    letterSpacing: -0.3px
  headline-lg:
    fontFamily: "Rubik"
    fontSize: 28px
    fontWeight: 700
    lineHeight: 34px
    letterSpacing: -0.25px
  headline-md:
    fontFamily: "Rubik"
    fontSize: 22px
    fontWeight: 700
    lineHeight: 28px
    letterSpacing: -0.15px
  headline-sm:
    fontFamily: "Rubik"
    fontSize: 19px
    fontWeight: 600
    lineHeight: 24px
    letterSpacing: 0px
  title-md:
    fontFamily: "Rubik"
    fontSize: 16px
    fontWeight: 600
    lineHeight: 22px
    letterSpacing: 0px
  body-lg:
    fontFamily: "Plus Jakarta Sans"
    fontSize: 16px
    fontWeight: 400
    lineHeight: 24px
    letterSpacing: 0px
  body-md:
    fontFamily: "Plus Jakarta Sans"
    fontSize: 15px
    fontWeight: 400
    lineHeight: 22px
    letterSpacing: 0px
  body-sm:
    fontFamily: "Plus Jakarta Sans"
    fontSize: 13px
    fontWeight: 400
    lineHeight: 18px
    letterSpacing: 0px
  label-lg:
    fontFamily: "Plus Jakarta Sans"
    fontSize: 15px
    fontWeight: 600
    lineHeight: 20px
    letterSpacing: 0px
  label-md:
    fontFamily: "Plus Jakarta Sans"
    fontSize: 13px
    fontWeight: 600
    lineHeight: 18px
    letterSpacing: 0.1px
  label-sm:
    fontFamily: "Plus Jakarta Sans"
    fontSize: 12px
    fontWeight: 600
    lineHeight: 16px
    letterSpacing: 0.2px
  mono-sm:
    fontFamily: "Fira Code"
    fontSize: 12px
    fontWeight: 500
    lineHeight: 16px
    letterSpacing: 0px
```

## Layout & Spacing

Designed exclusively for native mobile viewports (`390px` primary width, responsive up to `md:max-w-md md:mx-auto` on wider viewports). Uses a `4px` base grid (`4px`, `8px`, `12px`, `16px`, `20px`, `24px`, `32px`, `40px`) with `16px` horizontal screen padding and edge-to-edge full-bleed color bands and media carousels.

```yaml
spacing:
  gutter-xs: 4px
  gutter-sm: 8px
  gutter-md: 16px
  gutter-lg: 24px
  gutter-xl: 32px
  section: 40px
  page-margin: 16px
```

## Elevation & Depth

Hierarchy is driven by **tonal surface stepping** (`dark-surface` → `dark-surface-container-low` → `dark-surface-container` → `dark-surface-container-high`) and **full-bleed color contrast** (`dark-primary-container` electric green blocks) rather than heavy drop shadows or glassmorphism. Hairline `1px` borders (`dark-outline-variant`) are used only where lists or inputs need crisp separation.

## Shapes

Tactile, native mobile corner radii tailored to component hierarchy—never making every element a pill and never using excessive rounding on large containers.

```yaml
rounded:
  sm: 8px
  DEFAULT: 12px
  md: 16px
  lg: 20px
  xl: 24px
  full: 9999px
```

## Motion & Micro-interaction

Snappy, responsive mobile feedback (`150ms–300ms`). Interactive controls compress subtly on press; surfaces slide and decelerate cleanly; reduced-motion preferences are respected.

```yaml
motion:
  state-change:
    duration: 150ms
    delay: 0ms
    timingFunction: ease-out
  surface-enter:
    duration: 260ms
    delay: 0ms
    timingFunction: cubic-bezier(0.2, 0, 0, 1)
  surface-exit:
    duration: 180ms
    delay: 0ms
    timingFunction: cubic-bezier(0.3, 0, 1, 1)
```

## Voice & Content Strategy

- **Tone:** Confident, direct, energetic, and grounded in real Nigerian and international commerce (`NGN ₦`, Ikeja, Lekki, Abuja, Aba, Lagos Mainland).
- **Action Labels:** Verb-first, outcome-driven (`Chat Seller`, `Record Sale`, `Explore Feed`, `Follow Shop`)—never generic `Submit` or `OK`.
- **Numbers:** Always formatted with `tabular-nums` (`₦485,000`, `2.4 km`, `+234 803 412 8890`).

## Components

Component implementations live as individual HTML sticker sheet files in
`components/`. Each file contains the canonical, styled HTML components with
`<!-- COMPONENT: name -->` comment markers. Read each file before use.

- **Badge** → `@components/badge.html` — `badge-numeric`, `badge-dot`
- **Button** → `@components/button.html` — `button-primary`, `button-icon`, `button-with-icon`
- **Card** → `@components/card.html` — `card-elevated`, `card-action`, `card-interactive`, `card-interactive-2`
- **Input Field** → `@components/input-field.html` — `input-field-text`, `input-field-icon`

## Do's and Don'ts

- **Do** alternate deep forest obsidian surfaces with full-bleed electric green (`bg-dark-primary-container`) hero bands, edge-to-edge photography, and citrus gold (`bg-dark-secondary-container`) badges.
- **Don't** use plain white, creamy beige, warm ivory, washed-out pastels, heavy drop shadows, `backdrop-blur` glassmorphism, or purple-to-blue AI gradients.

# TradeFair Stitch reference library

This directory preserves the supplied Stitch export as the visual source of truth for the mobile and marketplace screens. The static `code.html` files are design references; the app is implemented in React Native under `frontend/src` and should follow the tokens in `tradefair_design_system.md`.

The newest Stitch export is preserved alongside this original snapshot in `../stitch_tradefair_platform_ui_ux_system_latest/`. It includes the Emerald, Deep Charcoal, and Warm Amber direction applied across the onboarding and buyer screens.

## App launch intro

The launch splash reference supplied separately is preserved in `0._app_launch_intro/code.html`. Its animated pavilion mark, TradeFair wordmark, version label, launch indicator, and replay control are implemented natively in `frontend/src/screens/AppLaunchIntroScreen.tsx`. It appears after session/font initialization and before onboarding or authentication.

## Business setup

The ten-screen business workspace setup flow is implemented in `frontend/src/screens/BusinessSetupScreen.tsx`. It uses the business onboarding references, collects the profile data supported by the existing backend, and previews the later preferences and storefront choices locally.

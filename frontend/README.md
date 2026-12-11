# TradeFair Frontend — React Native

Mobile-first fintech and SME commerce application for Nigerian and African business owners.

## 🎨 Design System

The TradeFair design system is extracted into a fully typed TypeScript configuration supporting both **Android (Material 3)** and **iOS (Native)** design languages.

### Design Tokens

All design tokens are located in `src/theme/`:

- **`colors.ts`** — Color palette (primary, surface, semantic status colors)
- **`spacing.ts`** — Spacing scale and touch targets
- **`typography.ts`** — Font families and text styles
- **`radius.ts`** — Border radius values
- **`motion.ts`** — Animation durations
- **`index.ts`** — Main theme export

### Usage

```tsx
import { theme, colors, typography, spacing } from './src/theme';
import { StyleSheet, Text, View } from 'react-native';

const styles = StyleSheet.create({
  container: {
    backgroundColor: colors.surface,
    padding: spacing.pageMargin,
  },
  title: {
    ...typography.displayLgMobile,
    color: colors.onSurface,
  },
});
```

### Utilities

- **`utils/format.ts`** — Nigerian Naira formatting, dates (Lagos timezone), phone numbers
- **`utils/platform.ts`** — Platform detection (Android/iOS) and platform-specific helpers
- **`utils/shadow.ts`** — Cross-platform shadow/elevation generation

### Constants

- **`constants/business-data.ts`** — Business categories, types, countries, states

## 🚀 Setup

### 1. Install Dependencies

```bash
# Navigate to frontend directory
cd frontend

# Install React Native dependencies
npm install

# Install required packages
npm install react-native-vector-icons @react-native-community/picker
```

### 2. Install Custom Fonts

Download and add these fonts to your project:

- **Alatsi** (Display/Headline) — [Google Fonts](https://fonts.google.com/specimen/Alatsi)
- **Instrument Sans** (Body/UI) — [Google Fonts](https://fonts.google.com/specimen/Instrument+Sans)
- **Spline Sans Mono** (Monospace) — [Google Fonts](https://fonts.google.com/specimen/Spline+Sans+Mono)

#### Using Expo:

```bash
npx expo install expo-font @expo-google-fonts/alatsi @expo-google-fonts/instrument-sans
```

#### Without Expo:

Place font files in `assets/fonts/` and link them:

```bash
npx react-native-asset
```

### 3. Import Theme

In your root `App.tsx`:

```tsx
import { theme } from './src/theme';

// Use theme throughout your app
export default function App() {
  return (
    <ThemeProvider theme={theme}>
      {/* Your app components */}
    </ThemeProvider>
  );
}
```

## 📱 Platform Differences

The design system supports both Android and iOS with platform-specific variations:

### Android (Material 3)
- 8px rounded chips with checkmark icon
- Linear progress bars
- Outlined text fields
- Card-based business type selector

### iOS (Native)
- Full rounded pill chips
- Segmented progress dots
- Inset grouped inputs
- Segmented control for business type

Use platform utilities to apply appropriate styles:

```tsx
import { platformSelect, platformStyle } from './utils/platform';

const buttonRadius = platformSelect({
  android: 8,
  ios: 16,
});

const shadow = platformStyle(
  { shadowOffset: { width: 0, height: 2 } }, // iOS
  { elevation: 4 } // Android
);
```

## 🧪 Testing

```bash
npm test
```

## 📄 License

Proprietary — TradeFair 2026

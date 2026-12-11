# Custom Fonts Installation Guide

TradeFair uses three custom font families:
- **Alatsi** (Display/Headline)
- **Instrument Sans** (Body/UI)
- **Spline Sans Mono** (Monospace)

## Option 1: React Native CLI (Recommended)

### 1. Download Fonts

Download the font files from Google Fonts:

- **Alatsi**: https://fonts.google.com/specimen/Alatsi
- **Instrument Sans**: https://fonts.google.com/specimen/Instrument+Sans
- **Spline Sans Mono**: https://fonts.google.com/specimen/Spline+Sans+Mono

### 2. Create Assets Directory

```bash
mkdir -p assets/fonts
```

### 3. Place Font Files

Place the downloaded `.ttf` files in `assets/fonts/`:

```
assets/fonts/
├── Alatsi-Regular.ttf
├── InstrumentSans-Regular.ttf
├── InstrumentSans-Medium.ttf
├── InstrumentSans-SemiBold.ttf
├── InstrumentSans-Bold.ttf
└── SplineSansMono-Medium.ttf
```

### 4. Create react-native.config.js

Create `react-native.config.js` in the project root:

```js
module.exports = {
  project: {
    ios: {},
    android: {},
  },
  assets: ['./assets/fonts/'],
};
```

### 5. Link Fonts

```bash
npx react-native-asset
```

### 6. Rebuild App

**Android:**
```bash
npm run android
```

**iOS:**
```bash
cd ios && pod install && cd ..
npm run ios
```

---

## Option 2: Expo (If using Expo)

### 1. Install Expo Font

```bash
npx expo install expo-font @expo-google-fonts/alatsi @expo-google-fonts/instrument-sans
```

### 2. Update App.tsx

```tsx
import { useFonts } from 'expo-font';
import { Alatsi_400Regular } from '@expo-google-fonts/alatsi';
import {
  InstrumentSans_400Regular,
  InstrumentSans_500Medium,
  InstrumentSans_600SemiBold,
  InstrumentSans_700Bold,
} from '@expo-google-fonts/instrument-sans';

export default function App() {
  const [fontsLoaded] = useFonts({
    Alatsi_400Regular,
    InstrumentSans_400Regular,
    InstrumentSans_500Medium,
    InstrumentSans_600SemiBold,
    InstrumentSans_700Bold,
    'SplineSansMono-Medium': require('./assets/fonts/SplineSansMono-Medium.ttf'),
  });

  if (!fontsLoaded) {
    return null; // Or a loading screen
  }

  return <NavigationContainer>{/* ... */}</NavigationContainer>;
}
```

---

## Verifying Installation

After installation, verify fonts are loaded by checking your app's logs. If fonts don't load:

**iOS:**
1. Check `ios/[YourAppName]/Info.plist` contains font file names
2. Clean build: `cd ios && rm -rf build && cd ..`
3. Reinstall pods: `cd ios && pod install && cd ..`

**Android:**
1. Check `android/app/src/main/assets/fonts/` contains font files
2. Clean build: `cd android && ./gradlew clean && cd ..`

---

## Font Names Reference

Use these exact names in your code:

- Display/Headline: `'Alatsi'`
- Body/UI Regular: `'InstrumentSans-Regular'`
- Body/UI Medium: `'InstrumentSans-Medium'`
- Body/UI SemiBold: `'InstrumentSans-SemiBold'`
- Body/UI Bold: `'InstrumentSans-Bold'`
- Monospace: `'SplineSansMono-Medium'`

The design system in `src/theme/typography.ts` is already configured to use these font names.

---

## Troubleshooting

### Fonts not loading on iOS:
```bash
cd ios
rm -rf build Pods
pod install
cd ..
npm run ios
```

### Fonts not loading on Android:
```bash
cd android
./gradlew clean
cd ..
npm run android
```

### Still having issues?
Check that font file names match exactly in:
- `assets/fonts/` directory
- `react-native.config.js`
- Platform-specific font directories after linking

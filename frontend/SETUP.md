# TradeFair Frontend — React Native Setup Instructions

## 🚀 Quick Start

### 1. Install Dependencies

```bash
cd frontend
npm install
```

### 2. Install iOS Dependencies (macOS only)

```bash
cd ios
pod install
cd ..
```

### 3. Run the App

**Android:**
```bash
npm run android
```

**iOS (macOS only):**
```bash
npm run ios
```

## 📱 Project Structure

```
frontend/
├── src/
│   ├── theme/              # Design system tokens
│   │   ├── colors.ts
│   │   ├── typography.ts
│   │   ├── spacing.ts
│   │   ├── radius.ts
│   │   ├── motion.ts
│   │   └── index.ts
│   ├── components/         # Reusable UI components
│   │   └── common/
│   │       ├── Button.tsx
│   │       ├── Input.tsx
│   │       ├── Chip.tsx
│   │       ├── Picker.tsx
│   │       ├── ProgressBar.tsx
│   │       ├── BusinessTypeSelector.tsx
│   │       └── index.ts
│   ├── screens/            # App screens
│   │   └── BusinessSetupScreen.tsx
│   ├── services/           # API & external services
│   │   └── api.ts
│   ├── utils/              # Helper functions
│   │   ├── format.ts
│   │   ├── platform.ts
│   │   └── shadow.ts
│   ├── constants/          # Static data
│   │   └── business-data.ts
│   └── types/              # TypeScript types
│       └── design-system.types.ts
├── App.tsx                 # Root component
├── index.js                # Entry point
├── package.json
├── tsconfig.json
└── babel.config.js
```

## 🎨 Design System Features

### Platform-Aware Components

All components automatically adapt to Android (Material 3) and iOS (Native) design languages:

- **Button:** Android uses full rounded pills, iOS uses standard rounded corners
- **Chip:** Android shows checkmark icon when selected, iOS uses solid fill
- **Progress:** Android uses linear bar, iOS uses segmented dots
- **Input:** Android uses outlined style, iOS uses inset grouped style
- **BusinessTypeSelector:** Android shows 3 cards with icons, iOS shows segmented control

### Typography

Custom fonts need to be installed:
- **Alatsi** — Display/Headline
- **Instrument Sans** — Body/UI
- **Spline Sans Mono** — Monospace

### Usage Example

```tsx
import { theme, colors, typography } from '@theme';
import { Button, Input, Chip } from '@components/common';
import { formatNaira } from '@utils/format';

<Button
  title="Continue"
  onPress={handlePress}
  variant="primary"
  fullWidth
/>

<Input
  label="Business Name"
  value={businessName}
  onChangeText={setBusinessName}
  placeholder="e.g. Adaeze Cold Room"
/>

<Text style={{ color: colors.primary }}>
  {formatNaira(148500)} {/* ₦148,500 */}
</Text>
```

## 🔌 Backend Integration

The API service is configured in `src/services/api.ts`:

```tsx
import { apiService } from '@services/api';

// Create business profile
const response = await apiService.createBusinessProfile({
  businessName: 'Adaeze Cold Room',
  category: 'frozen-food',
  businessType: 'both',
  country: 'NG',
  state: 'Lagos',
});

if (response.success) {
  console.log('Business created:', response.data);
}
```

### Backend URL Configuration

Update `API_BASE_URL` in `src/services/api.ts`:
- **Development:** `http://localhost:8000/api` (or your local server)
- **Production:** `https://api.tradefair.com/api`

## 🧪 Testing

```bash
npm test
```

## 📝 TypeScript

Type checking:
```bash
npm run type-check
```

## 🎯 Next Steps

1. Install custom fonts (Alatsi, Instrument Sans, Spline Sans Mono)
2. Configure backend API URL
3. Add authentication/token management
4. Build remaining screens (Home Workspace, Record Sale, Customer Debt Book, Marketplace)
5. Set up navigation flow
6. Add state management (Redux/Zustand)

## 📄 License

Proprietary — TradeFair 2026

/**
 * TradeFair Design System TypeScript Type Definitions
 */

export type Platform = 'android' | 'ios';

export type ColorToken =
  | 'primary'
  | 'onPrimary'
  | 'primaryContainer'
  | 'onPrimaryContainer'
  | 'surface'
  | 'onSurface'
  | 'surfaceContainerLow'
  | 'surfaceContainer'
  | 'surfaceContainerHigh'
  | 'onSurfaceVariant'
  | 'outline'
  | 'outlineVariant'
  | 'warning'
  | 'onWarning'
  | 'warningContainer'
  | 'onWarningContainer'
  | 'error'
  | 'onError'
  | 'errorContainer'
  | 'onErrorContainer';

export type SpacingToken =
  | 'gutterXs'
  | 'gutterSm'
  | 'gutterMd'
  | 'gutterLg'
  | 'gutterXl'
  | 'section'
  | 'pageMargin';

export type TypographyToken =
  | 'displayLg'
  | 'displayLgMobile'
  | 'headlineLg'
  | 'headlineMd'
  | 'titleLg'
  | 'titleMd'
  | 'bodyLg'
  | 'bodyMd'
  | 'labelLg'
  | 'labelMd'
  | 'labelSm'
  | 'monoSm';

export type BorderRadiusToken = 'sm' | 'default' | 'md' | 'lg' | 'xl' | 'full';

export type MotionToken = 'stateChange' | 'surfaceEnter';

export interface BusinessCategory {
  id: string;
  label: string;
  icon?: string;
}

export interface BusinessType {
  id: 'retailer' | 'wholesaler' | 'both';
  label: string;
  shortLabel?: string;
  icon: string;
}

export interface Country {
  code: string;
  name: string;
}

export interface State {
  code: string;
  name: string;
  country: string;
}

export interface BusinessSetupFormData {
  businessName: string;
  category: string;
  businessType: 'retailer' | 'wholesaler' | 'both' | '';
  country: string;
  state: string;
  description?: string;
  city?: string;
  address?: string;
  phone?: string;
  email?: string;
  currency?: string;
  timezone?: string;
  hasEmployees?: boolean;
  hasMultipleBranches?: boolean;
  /** Physical site, asked on the setup screen. `city` carries the LGA / area. */
  shopPosition?: 'inside_market' | 'on_street' | 'along_road';
  marketName?: string;
  streetName?: string;
  lineBlock?: string;
  /** Shop pin dropped on the Maps picker during setup (optional). */
  location?: { lat: number; lng: number; formatted_address: string };
  /** Which staff option was chosen, so the screen can show what was picked rather than a bool. */
  staffBand?: string;
}

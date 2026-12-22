/**
 * TradeFair Business Configuration Data
 *
 * Static data for business categories, types, locations, etc.
 */

import type {
  BusinessCategory,
  BusinessType,
  Country,
  State,
} from '../types/design-system.types';

export const businessCategories: BusinessCategory[] = [
  { id: 'pharmacy-chemist', label: 'Pharmacy / Chemist / Patent Medicine', icon: 'local-pharmacy' },
  { id: 'food-drinks-restaurant', label: 'Food & Drinks / Restaurant / Bukka', icon: 'restaurant' },
  { id: 'bakery-confectionery', label: 'Bakery & Confectionery', icon: 'bakery-dining' },
  { id: 'gas-fuel-lpg', label: 'Gas & Fuel / Cooking Gas (LPG) Refill', icon: 'local-gas-station' },
  { id: 'phones-accessories', label: 'Phones & Accessories', icon: 'phone-android' },
  { id: 'auto-parts-mechanics', label: 'Auto Spare Parts & Mechanics', icon: 'car-repair' },
  { id: 'solar-electricals', label: 'Solar & Inverter / Electricals', icon: 'solar-power' },
  { id: 'agro-farm-produce', label: 'Agro-Allied / Farm Produce', icon: 'agriculture' },
  { id: 'household-plastics', label: 'Household & Plastics', icon: 'kitchen' },
  { id: 'stationery-printing-cybercafe', label: 'Stationery, Printing & Cybercafe', icon: 'print' },
  { id: 'general-merchandise-other', label: 'General Merchandise / Other', icon: 'storefront' },
  { id: 'frozen-food', label: 'Frozen Food', icon: 'ac-unit' },
  { id: 'provisions-grocery', label: 'Provisions/Grocery', icon: 'shopping-basket' },
  { id: 'fashion', label: 'Fashion', icon: 'checkroom' },
  { id: 'electronics', label: 'Electronics', icon: 'devices' },
  { id: 'cosmetics', label: 'Cosmetics', icon: 'spa' },
  { id: 'car-dealership', label: 'Car Dealership', icon: 'directions-car' },
  { id: 'building-materials', label: 'Building Materials', icon: 'construction' },
  { id: 'services-salon', label: 'Services/Salon', icon: 'content-cut' },
];

export const businessTypes: BusinessType[] = [
  {
    id: 'retailer',
    label: 'Retailer',
    icon: 'storefront',
  },
  {
    id: 'wholesaler',
    label: 'Wholesaler / Supplier',
    shortLabel: 'Wholesaler',
    icon: 'warehouse',
  },
  {
    id: 'both',
    label: 'Both',
    icon: 'sync-alt',
  },
];

export const countries: Country[] = [
  { code: 'NG', name: 'Nigeria' },
  { code: 'GH', name: 'Ghana' },
  { code: 'KE', name: 'Kenya' },
];

export const nigerianStates: State[] = [
  { code: 'Lagos', name: 'Lagos', country: 'NG' },
  { code: 'Abuja', name: 'Abuja', country: 'NG' },
  { code: 'Kano', name: 'Kano', country: 'NG' },
  { code: 'Rivers', name: 'Rivers', country: 'NG' },
  { code: 'Oyo', name: 'Oyo', country: 'NG' },
  { code: 'Kaduna', name: 'Kaduna', country: 'NG' },
  { code: 'Ogun', name: 'Ogun', country: 'NG' },
  { code: 'Anambra', name: 'Anambra', country: 'NG' },
  { code: 'Delta', name: 'Delta', country: 'NG' },
  { code: 'Edo', name: 'Edo', country: 'NG' },
];

export const ghanaRegions: State[] = [
  { code: 'Greater Accra', name: 'Greater Accra', country: 'GH' },
  { code: 'Ashanti', name: 'Ashanti', country: 'GH' },
  { code: 'Western', name: 'Western', country: 'GH' },
];

export const kenyaCounties: State[] = [
  { code: 'Nairobi', name: 'Nairobi', country: 'KE' },
  { code: 'Mombasa', name: 'Mombasa', country: 'KE' },
  { code: 'Kisumu', name: 'Kisumu', country: 'KE' },
];

export const allStates: State[] = [
  ...nigerianStates,
  ...ghanaRegions,
  ...kenyaCounties,
];

/**
 * Get states/regions for a specific country
 */
export function getStatesByCountry(countryCode: string): State[] {
  return allStates.filter((state) => state.country === countryCode);
}

/**
 * Where the shop physically sits, as a trader says it. Mirrors `ShopPosition` in
 * `backend/app/modules/businesses/models.py`; the `kind` decides what the location box completes
 * from, and `requires` is the field the backend refuses to save without.
 */
export interface ShopPositionOption {
  id: 'inside_market' | 'on_street' | 'along_road';
  label: string;
  icon: string;
  /** Which suggestion source feeds the site-name field. */
  kind: 'market' | 'street';
  /** The label the required name field takes, and the placeholder that makes it concrete. */
  siteLabel: string;
  sitePlaceholder: string;
  helper: string;
}

export const shopPositions: ShopPositionOption[] = [
  {
    id: 'inside_market',
    label: 'Inside Market',
    icon: 'store',
    kind: 'market',
    siteLabel: 'Market name',
    sitePlaceholder: 'e.g. Computer Village',
    helper: 'Most markets are not on any map. Naming it here is what makes your shop findable.',
  },
  {
    id: 'on_street',
    label: 'On a Street',
    icon: 'route',
    kind: 'street',
    siteLabel: 'Street name',
    sitePlaceholder: 'e.g. Adeniyi Jones Avenue',
    helper: 'Name the street buyers and riders already use for it.',
  },
  {
    id: 'along_road',
    label: 'Along Road',
    icon: 'directions',
    kind: 'street',
    siteLabel: 'Road name',
    sitePlaceholder: 'e.g. Lekki-Epe Expressway',
    helper: 'A shop along a road still needs the road, or a rider has nowhere to go.',
  },
];

/**
 * Staff, as one choice. "Just me" is the first option because it is the majority case in Nigeria and
 * the old screen offered only team sizes, which implied staff a trader does not have. The backend
 * derives `has_employees` from real hires, so this is onboarding intent, not a record of staff.
 */
export interface StaffOption {
  id: string;
  label: string;
  hasEmployees?: boolean;
}

export const staffOptions: StaffOption[] = [
  { id: 'none', label: 'Just me (No staff)', hasEmployees: false },
  { id: '1-5', label: '1–5 staff', hasEmployees: true },
  { id: '6-20', label: '6–20 staff', hasEmployees: true },
  { id: '20+', label: 'More than 20 staff', hasEmployees: true },
];

/**
 * Local government areas, by the state names `allStates` uses.
 *
 * Only three entries are filled, and that is deliberate rather than unfinished. Nigeria has 774 LGAs;
 * every published list found on the open web disagreed with the others on spelling and membership
 * (Oyo counted as both 33 and 34, "Ajeromi-Ifelodun" missing from one Lagos list, "Chikun" spelled
 * "Chukun" in two), so transcribing any one of them would put invented administrative facts into a
 * trader's signup path. The three below are corroborated across sources and match the state's own
 * count.
 *
 * An empty list is not a dead end: `LgaField` falls back to a typed value completed from the areas
 * other traders already entered (`/locations/suggest?kind=area`), which is how the rest get filled in
 * over time without anyone guessing at a gazette.
 */
export const nigerianLgas: Record<string, string[]> = {
  Lagos: [
    'Agege', 'Ajeromi-Ifelodun', 'Alimosho', 'Amuwo-Odofin', 'Apapa', 'Badagry', 'Epe', 'Eti-Osa',
    'Ibeju-Lekki', 'Ifako-Ijaiye', 'Ikeja', 'Ikorodu', 'Kosofe', 'Lagos Island', 'Lagos Mainland',
    'Mushin', 'Ojo', 'Oshodi-Isolo', 'Shomolu', 'Surulere',
  ],
  Abuja: ['Abaji', 'Abuja Municipal', 'Bwari', 'Gwagwalada', 'Kuje', 'Kwali'],
  Kaduna: [
    'Birnin Gwari', 'Chikun', 'Giwa', 'Igabi', 'Ikara', 'Jaba', "Jema'a", 'Kachia', 'Kaduna North',
    'Kaduna South', 'Kagarko', 'Kajuru', 'Kaura', 'Kauru', 'Kubau', 'Kudan', 'Lere', 'Makarfi',
    'Sabon Gari', 'Sanga', 'Soba', 'Zangon Kataf', 'Zaria',
  ],
};

/** The LGA names for a state, or an empty array meaning "let the trader type it". */
export function lgaOptionsFor(state: string | null | undefined): string[] {
  if (!state) return [];
  return nigerianLgas[state] ?? [];
}

/** The position record for an id, or undefined. Keeps the screen from indexing the array by guess. */
export function shopPositionById(id: string | null | undefined): ShopPositionOption | undefined {
  return shopPositions.find((position) => position.id === id);
}

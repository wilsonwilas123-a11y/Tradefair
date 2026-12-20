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

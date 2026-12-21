import type { PriceTier } from '../services/api';

/** Mirrors the server: the best wholesale tier the quantity reaches, else the retail price. */
export function unitPriceFor(
  retailMinor: number | null,
  tiers: PriceTier[],
  quantity: number,
): number | null {
  let best: number | null = null;
  [...tiers]
    .sort((a, b) => a.min_quantity - b.min_quantity)
    .forEach((t) => {
      if (quantity >= t.min_quantity) best = t.unit_price_minor;
    });
  return best ?? retailMinor;
}

export const lineTotalMinor = (unitMinor: number, quantity: number): number =>
  Math.round(unitMinor * quantity);

/** Next tier above the quantity, so the buyer can see what buying more would save. */
export function nextTier(tiers: PriceTier[], quantity: number): PriceTier | null {
  return [...tiers].sort((a, b) => a.min_quantity - b.min_quantity).find((t) => t.min_quantity > quantity) ?? null;
}

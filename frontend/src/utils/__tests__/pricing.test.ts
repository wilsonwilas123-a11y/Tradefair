import { lineTotalMinor, nextTier, unitPriceFor } from '../pricing';

const tiers = [
  { min_quantity: 50, unit_price_minor: 4000 },
  { min_quantity: 10, unit_price_minor: 4500 },
];

test('retail below the first tier, best tier above it', () => {
  expect(unitPriceFor(5000, tiers, 9)).toBe(5000);
  expect(unitPriceFor(5000, tiers, 10)).toBe(4500);
  expect(unitPriceFor(5000, tiers, 49.5)).toBe(4500);
  expect(unitPriceFor(5000, tiers, 50)).toBe(4000);
});

test('no retail price and no tier reached means no price', () => {
  expect(unitPriceFor(null, tiers, 2)).toBe(null);
});

test('line totals round to whole kobo and the next tier is found', () => {
  expect(lineTotalMinor(333, 1.5)).toBe(500);
  expect(nextTier(tiers, 12)?.min_quantity).toBe(50);
  expect(nextTier(tiers, 60)).toBe(null);
});

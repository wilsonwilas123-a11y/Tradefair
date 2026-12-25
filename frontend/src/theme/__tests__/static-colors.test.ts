/// <reference types="node" />
/**
 * The light-only colour alias, ratcheted.
 *
 * `theme/colors.ts` ends with `export const colors = lightColors`, so any component that imports that
 * `colors` and styles itself from it renders light-theme chrome on the dark background — a white field on
 * a near-black screen. This is not theoretical: it is what the dark business-setup mockups showed, and it
 * survived because every screenshot anyone looked at was light.
 *
 * Three components have been converted to `useTradeFairColors()` (`SelectField`, `ProgressBar`,
 * `BusinessTypeSelector`). The rest of the app has not, and converting all of it in the same commit as an
 * unrelated feature would make both changes hard to review. So this test does the honest in-between thing:
 * it freezes the list of files that still use the static alias, fails if a new one appears, and fails if a
 * converted file regresses. When the sweep is finished, the list should be empty rather than deleted.
 */
import { readdirSync, readFileSync, statSync } from 'fs';
import { join, relative } from 'path';

const ROOT = join(__dirname, '..', '..');
const STATIC_IMPORT = /import\s*\{[^}]*\bcolors\b[^}]*\}\s*from\s*['"]@theme['"]/;

function sources(dir: string): string[] {
  const out: string[] = [];
  for (const entry of readdirSync(dir)) {
    if (entry === '__tests__' || entry === 'node_modules') continue;
    const full = join(dir, entry);
    if (statSync(full).isDirectory()) out.push(...sources(full));
    else if (/\.tsx?$/.test(entry)) out.push(full);
  }
  return out;
}

/** Files that still import the light-only alias. Nothing here is *correct*; the list is the debt.
 *  White is now the default theme, so these render the default correctly — but they will not follow
 *  an explicit Dark/System choice until they are converted like the files below. */
const KNOWN_OFFENDERS: string[] = [
  // Every screen that imported the light-only alias has been converted to the
  // theme hook. The ratchet now enforces zero: any new static import fails.
];

describe('the light-only `colors` alias', () => {
  const offenders = sources(ROOT)
    .filter((file) => STATIC_IMPORT.test(readFileSync(file, 'utf8')))
    .map((file) => relative(ROOT, file))
    .sort();

  it('is no longer used by the components the business-setup screens depend on', () => {
    for (const converted of [
      'components/common/SelectField.tsx',
      'components/common/ProgressBar.tsx',
      'components/common/BusinessTypeSelector.tsx',
      'components/common/Button.tsx',
      'components/common/Chip.tsx',
      'components/common/Input.tsx',
      'components/common/Picker.tsx',
      'screens/market/common.tsx',
      'screens/market/PerksAndPayoutScreens.tsx',
      'screens/market/OrderScreens.tsx',
      'screens/market/MyListingsScreen.tsx',
      'screens/market/MarketHomeScreen.tsx',
      'screens/market/ListingDetailScreen.tsx',
      'screens/ChatScreens.tsx',
    ]) {
      const full = join(ROOT, converted);
      const source = readFileSync(full, 'utf8');
      expect(STATIC_IMPORT.test(source)).toBe(false);
      expect(source.includes('useTradeFairColors')).toBe(true);
    }
  });

  it('has not spread to any new file', () => {
    const unexpected = offenders.filter((f) => !KNOWN_OFFENDERS.includes(f));
    expect(unexpected).toEqual([]);
  });

  it('has not shrunk silently either — the list is updated when a file is converted', () => {
    const gone = KNOWN_OFFENDERS.filter((f) => !offenders.includes(f));
    expect(gone).toEqual([]);
  });

  it('counts exactly the debt that is recorded here', () => {
    expect(offenders.length).toBe(KNOWN_OFFENDERS.length);
  });
});

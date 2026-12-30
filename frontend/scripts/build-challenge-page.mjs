// Builds the image-challenge page from src/security/challenge-page.html into:
//   - src/security/challengePage.generated.ts  (React Native WebView + react-native-web iframe)
//   - ../admin/challenge-page.html             (admin console, API base from ?api=)
// The page is the only copy of the solver. Run this after editing the HTML.
import { readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const sourcePath = join(here, '../src/security/challenge-page.html');
const generatedPath = join(here, '../src/security/challengePage.generated.ts');
const adminPath = join(here, '../../admin/challenge-page.html');

const source = readFileSync(sourcePath, 'utf8');
const placeholder = '"__API_BASE__"';
if (source.split(placeholder).length !== 2) {
  throw new Error(`${placeholder} must appear exactly once in challenge-page.html`);
}

const ts = `// GENERATED from src/security/challenge-page.html by scripts/build-challenge-page.mjs.
// Do not edit by hand.
const TEMPLATE = ${JSON.stringify(source)};

/** The page with the API base URL filled in (the host app's API root, e.g. https://x/api/v1). */
export function challengePageHtml(apiBaseUrl: string): string {
  return TEMPLATE.replace('"__API_BASE__"', () => JSON.stringify(apiBaseUrl));
}
`;

writeFileSync(generatedPath, ts);
writeFileSync(adminPath, source);
console.log('wrote', generatedPath, 'and', adminPath);

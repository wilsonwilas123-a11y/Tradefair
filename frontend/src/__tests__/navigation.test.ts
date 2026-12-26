/**
 * Every quick-action tile must land on a route that is actually registered.
 *
 * React Navigation resolves `navigate('MarketIntel')` at runtime, so a tile whose route string is
 * missing from the navigator fails silently on the device: the tap does nothing and nothing in the
 * build complains. This is the check that would have caught that class of bug statically, and it is
 * the reason the new tiles were added to the array literal below rather than wired ad hoc.
 *
 * Reading the source is deliberate. There is no component renderer in this project's test setup, and
 * the contract worth pinning is "the string in the tile exists in the navigator", not how a screen
 * paints.
 */
// The project's tsconfig does not pull @types/node in on its own, and this test deliberately reads
// source files from disk (see the note above). A triple-slash reference loads them here without
// changing the app's compiler options.
/// <reference types="node" />
import { readFileSync } from 'fs';
import { resolve } from 'path';

const APP = readFileSync(resolve(__dirname, '../../App.tsx'), 'utf8');

/** Route names React Navigation registers: `<Stack.Screen name="X" ...>` */
function registeredRoutes(source: string): Set<string> {
  return new Set(matches(source, /<Stack\.Screen[^>]*name="([^"]+)"/g).map((m) => m[1]));
}

/** `route: 'X'` entries in a quick-action array */
function tileRoutes(source: string): { title: string; route: string }[] {
  return matches(source, /\{\s*title:\s*'([^']+)',\s*icon:\s*'[^']+',\s*route:\s*'([^']+)'\s*\}/g)
    .map((m) => ({ title: m[1], route: m[2] }));
}

function screenSource(rel: string) {
  return readFileSync(resolve(__dirname, '../..', rel), 'utf8');
}

/** `RegExp.exec` in a loop: `matchAll` is ES2020 and this project compiles against lib es2017. */
function matches(source: string, re: RegExp): RegExpExecArray[] {
  const out: RegExpExecArray[] = [];
  const walk = new RegExp(re.source, re.flags.includes('g') ? re.flags : `${re.flags}g`);
  let hit = walk.exec(source);
  while (hit !== null) {
    out.push(hit);
    if (hit.index === walk.lastIndex) walk.lastIndex += 1;
    hit = walk.exec(source);
  }
  return out;
}

const registered = registeredRoutes(APP);

describe('dashboard navigation', () => {
  it('finds the navigator registrations at all', () => {
    // Guards the regex itself: if this ever drops to zero, every assertion below is vacuously true.
    expect(registered.size).toBeGreaterThan(20);
    expect(registered.has('Home')).toBe(true);
    expect(registered.has('RecordSale')).toBe(true);
  });

  it('keeps only core shortcuts as tiles, with the rest as panels or list rows', () => {
    // Design rule (user direction): few important screens like a normal app.
    // Home carries only core shortcut tiles; secondary doors are Business-tools
    // rows, and Analytics/Notifications are panels embedded in Home itself —
    // never routes of their own.
    const home = screenSource('src/screens/HomeWorkspaceScreen.tsx');
    const tiles = tileRoutes(home);
    expect(tiles.length).toBeGreaterThan(7);
    const missing = tiles.filter((t) => !registered.has(t.route)).map((t) => `${t.title} -> ${t.route}`);
    expect(missing).toEqual([]);
    expect(home).toContain('SalesAnalyticsPanel');
    expect(home).toContain('NotificationsPanel');
    expect(home).not.toContain("route: 'Analytics'");
    expect(home).not.toContain("route: 'Suppliers'");
    expect(home).not.toContain("route: 'Notifications'");
    expect(registered.has('Analytics')).toBe(false);
    expect(registered.has('Suppliers')).toBe(false);
    expect(registered.has('Notifications')).toBe(false);
    expect(registered.has('SavedItems')).toBe(false);
    expect(registered.has('OrderTracking')).toBe(false);
  });

  it('reaches the market-intelligence screen from the dashboard', () => {
    expect(registered.has('MarketIntel')).toBe(true);
    expect(tileRoutes(screenSource('src/screens/HomeWorkspaceScreen.tsx')).some((t) => t.route === 'MarketIntel')).toBe(true);
  });

  it('reaches a calculator in one tap, and keeps the embedded panels too', () => {
    expect(registered.has('Calculator')).toBe(true);
    const home = screenSource('src/screens/HomeWorkspaceScreen.tsx');
    expect(tileRoutes(home).some((t) => t.route === 'Calculator')).toBe(true);
    // Your user asked for a shortcut, not a replacement: the inline calculator on the workspace and on
    // the inventory screen must survive, so both are asserted here.
    expect(home).toContain('<BusinessCalculator');
    expect(screenSource('src/screens/BusinessListScreen.tsx')).toContain('<BusinessCalculator');
  });

  it('keeps the market-intelligence screen honest about empty results', () => {
    // Two different nothings must be said differently: no markets mapped, versus none in the chosen
    // area. A single "no data" message would tell a trader to skip a screen that has data elsewhere.
    const screen = screenSource('src/screens/market/MarketIntelScreen.tsx');
    expect(screen).toContain('emptyReason');
    expect(screen).toContain('None of the ');
    expect(screen).toContain('Clear the');
  });

  it('registers the two routes with the business id they need', () => {
    // MarketIntel calls /businesses/{id}/market-intel/*, so it cannot work without the id prop.
    expect(/name="MarketIntel"[\s\S]{0,200}businessId=\{currentBusiness\.id\}/.test(APP)).toBe(true);
  });

  it('registers AI settings for signed-in buyer and business profiles', () => {
    expect(registered.has('AISettings')).toBe(true);
    // Business-profile entry on the marketplace screen; the buyer entry
    // moved to the profile hub when the buyer screens were split into
    // My Profile / Account & Settings / Subscription.
    const marketplace = screenSource('src/screens/MarketplaceScreen.tsx');
    const buyerHub = screenSource('src/screens/BuyerProfileHub.tsx');
    expect(matches(marketplace, /navigation\.navigate\('AISettings'\)/g).length).toBe(1);
    expect(matches(buyerHub, /navigation\.navigate\('AISettings'\)/g).length).toBe(1);
    expect(APP).toContain('<Stack.Screen key="AISettings" name="AISettings"');
  });

  it('routes the assistant through settings before allowing chat', () => {
    const assistant = screenSource('src/screens/AssistantScreen.tsx');
    expect(assistant).toContain("navigation.navigate('AISettings', { returnToAssistant: true })");
    expect(assistant).toContain('!response.data.enabled || !response.data.setup_complete');
    expect(assistant).toContain("apiService.askAI({");
  });
});

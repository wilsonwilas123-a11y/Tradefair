// End-to-end check of the image challenge in a real Chromium, driven by Playwright.
//
// Usage (after starting the API and serving admin/ on port 3000):
//   CHROME_PATH=/path/to/chromium PLAYWRIGHT_CORE=/path/to/playwright-core/index.js \
//   node scripts/challenge-e2e.mjs <default|stealth-scripted|stealth-human> <runs>
//
// The agent reads only what a browser user could see: the page, its pixels, and the
// public JSON responses of the challenge endpoints. It never touches the server's
// maze state. Telemetry for each solve is written to E2E_OUT for scoring.
import { mkdirSync, writeFileSync } from 'node:fs';

const pw = await import(process.env.PLAYWRIGHT_CORE || 'playwright-core');
const chromium = pw.chromium ?? pw.default.chromium;
const CHROME = process.env.CHROME_PATH;
const PAGE = process.env.CHALLENGE_PAGE_URL || 'http://localhost:3000/challenge-page.html';
const API = process.env.API_BASE || 'http://localhost:8000/api/v1';
const OUT = process.env.E2E_OUT || '/tmp/e2e/out';
const STEALTH_UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) '
  + 'Chrome/131.0.0.0 Safari/537.36';
const mode = process.argv[2] || 'default';
const runs = Number(process.argv[3] || 1);
mkdirSync(OUT, { recursive: true });

function rng(seed) {
  let s = seed >>> 0;
  return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296);
}

// Runs inside the page: BFS over the open passages, read from the canvas pixels.
const SOLVE_IN_PAGE = `(() => {
  const view = document.getElementById('view');
  const ctx = view.getContext('2d');
  const data = ctx.getImageData(0, 0, view.width, view.height).data;
  const dark = (x, y) => { const i = (y * view.width + x) * 4; return data[i] + data[i+1] + data[i+2] < 384; };
  return (cell, m, w, h) => {
    const open = (a, b) => {
      if (b.x !== a.x) {
        const ex = m + Math.max(a.x, b.x) * cell; const y0 = m + a.y * cell + 4;
        for (let y = y0; y <= y0 + cell - 8; y++) for (let d = -1; d <= 1; d++) if (dark(ex + d, y)) return false;
      } else {
        const ey = m + Math.max(a.y, b.y) * cell; const x0 = m + a.x * cell + 4;
        for (let x = x0; x <= x0 + cell - 8; x++) for (let d = -1; d <= 1; d++) if (dark(x, ey + d)) return false;
      }
      return true;
    };
    const key = (c) => c.x + ',' + c.y;
    const prev = new Map([[key({x:0,y:0}), null]]);
    const q = [{x:0,y:0}];
    while (q.length) {
      const c = q.shift();
      for (const [dx, dy] of [[1,0],[-1,0],[0,1],[0,-1]]) {
        const n = {x: c.x + dx, y: c.y + dy};
        if (n.x < 0 || n.y < 0 || n.x >= w || n.y >= h || prev.has(key(n))) continue;
        if (!open(c, n)) continue;
        prev.set(key(n), c); q.push(n);
      }
    }
    const path = []; let cur = {x: w-1, y: h-1};
    if (!prev.has(key(cur))) return null;
    while (cur) { path.push(cur); cur = prev.get(key(cur)); }
    return path.reverse();
  };
})()`;

async function statusText(page) {
  return page.evaluate(() => document.getElementById('status').textContent);
}

async function runOnce(browser, kind, seed) {
  const stealth = kind.startsWith('stealth');
  const ctx = await browser.newContext({
    viewport: { width: 480, height: 820 },
    ...(stealth ? { userAgent: STEALTH_UA } : {}),
  });
  if (stealth) {
    // What a stealth agent typically patches: the headless build has no window.chrome and
    // no plugins. The server must still catch what the patch does not cover (telemetry).
    await ctx.addInitScript(() => {
      if (typeof window.chrome === 'undefined') window.chrome = { runtime: {} };
      Object.defineProperty(navigator, 'plugins', {
        get: () => [{ name: 'PDF Viewer' }, { name: 'Chrome PDF Viewer' }],
      });
    });
  }
  const page = await ctx.newPage();
  const seen = { issue: null, powDone: 0, issueSent: 0, solve: null, solveSent: 0 };
  page.on('response', async (res) => {
    const url = res.url();
    if (url.endsWith('/auth/challenge/pow')) seen.powDone = Date.now();
    if (/\/auth\/challenge$/.test(url) && res.request().method() === 'POST' && res.status() === 200) {
      seen.issue = await res.json();
    }
  });
  page.on('request', (req) => {
    if (/\/auth\/challenge$/.test(req.url()) && req.method() === 'POST') seen.issueSent = Date.now();
    if (/\/solve$/.test(req.url())) { seen.solve = req.postDataJSON(); seen.solveSent = Date.now(); }
  });

  const started = Date.now();
  await page.goto(`${PAGE}?api=${encodeURIComponent(API)}`);
  const result = { kind, seed, outcome: null, status: null, pow_ms: null, total_ms: null };

  // Wait for the maze to be issued, or for the page to refuse.
  const refusedWords = ['could not start', 'Too many', 'Network problem'];
  for (let i = 0; i < 300 && !seen.issue; i++) {
    const s = await statusText(page);
    if (refusedWords.some((w) => s.includes(w))) break;
    await page.waitForTimeout(100);
  }
  if (!seen.issue) {
    result.outcome = 'refused_before_maze';
    result.status = await statusText(page);
    await ctx.close();
    return result;
  }
  result.pow_ms = seen.issueSent - seen.powDone;

  // Wait until the first frame is on the canvas.
  await page.waitForFunction(() => document.getElementById('view').width > 10);
  const { cell, margin, width, height } = seen.issue;
  const imgW = width * cell + 2 * margin;

  const rand = rng(seed);
  const route = await page.evaluate(
    ([code, c, m, w, h]) => eval(code)(c, m, w, h),
    [SOLVE_IN_PAGE, cell, margin, width, height],
  );
  if (!route) throw new Error('no route visible in the frame');

  const box = await page.locator('#view').boundingBox();
  const k = box.width / imgW;
  const at = (cx, cy) => ({
    x: box.x + (margin + (cx + 0.5) * cell) * k,
    y: box.y + (margin + (cy + 0.5) * cell) * k,
  });

  const start = at(0, 0);
  await page.mouse.move(start.x, start.y);
  await page.mouse.down();
  for (let i = 1; i < route.length; i++) {
    const a = route[i - 1], b = route[i];
    const from = at(a.x, a.y), to = at(b.x, b.y);
    if (stealth && kind === 'stealth-human') {
      const n = 7 + Math.floor(rand() * 6);
      const bulge = (rand() - 0.5) * 12 * k;
      const phase = rand() * Math.PI;
      for (let s = 1; s <= n; s++) {
        const t = s / n;
        const ease = 0.5 - 0.5 * Math.cos(Math.PI * t) * (0.7 + 0.3 * Math.sin(phase + 3 * t));
        const x = from.x + (to.x - from.x) * ease + bulge * Math.sin(Math.PI * t) + (rand() - 0.5) * 2;
        const y = from.y + (to.y - from.y) * ease + bulge * Math.cos(Math.PI * t) * 0.5 + (rand() - 0.5) * 2;
        await page.mouse.move(x, y);
        await page.waitForTimeout(8 + rand() * 22);
      }
    } else {
      await page.mouse.move(to.x, to.y, { steps: 4 });
    }
  }
  await page.mouse.up();

  for (let i = 0; i < 300; i++) {
    const s = await statusText(page);
    if (s === 'Verified.' || refusedWords.some((w) => s.includes(w)) || s.includes('verify')) break;
    await page.waitForTimeout(100);
  }
  result.status = await statusText(page);
  result.outcome = result.status === 'Verified.' ? 'verified' : 'refused';
  result.total_ms = Date.now() - started;
  if (seen.solve) {
    const file = `${OUT}/${kind}-${seed}.json`;
    writeFileSync(file, JSON.stringify({ kind, seed, telemetry: seen.solve.telemetry, moves: seen.solve.moves }));
    result.telemetry_samples = seen.solve.telemetry.length;
  }
  await ctx.close();
  return result;
}

const browser = await chromium.launch({
  executablePath: CHROME,
  headless: true,
  args: ['--no-sandbox', '--disable-gpu', '--no-zygote',
    ...(mode.startsWith('stealth') ? ['--disable-blink-features=AutomationControlled'] : [])],
  ignoreDefaultArgs: mode.startsWith('stealth') ? ['--enable-automation'] : [],
  env: { ...process.env, LD_LIBRARY_PATH: process.env.LD_LIBRARY_PATH || '' },
  timeout: 60000,
});
try {
  for (let i = 0; i < runs; i++) {
    const r = await runOnce(browser, mode, 1000 + i);
    console.log(JSON.stringify(r));
    await new Promise((res) => setTimeout(res, 2500));  // stay under the per-fingerprint limit
  }
} finally {
  await browser.close();
}

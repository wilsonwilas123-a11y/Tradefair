/**
 * The reasoning behind the market-intelligence screen.
 *
 * Everything here decides what a trader is *told* about the quality of a number: how old it is, how
 * many reports carry it, and why the list came back empty. Those are the parts that read fine in
 * review and go wrong in use, and none of them need a device to check.
 */
import {
  ageLabel, areaOptions, assumptionsLine, byName, emptyReason, evidenceLabel, isAging,
  nairaInputToMinor, partitionReports, reportAgeDays, spreadPct,
} from '../market-intel';

const DAY = 86_400_000;
const now = Date.UTC(2026, 11, 22, 12, 0, 0);
const iso = (daysAgo: number) => new Date(now - daysAgo * DAY).toISOString();

const result = (over = {}) => ({
  product: 'Rice 50kg',
  quantity: 5,
  transport_included: false,
  assumptions: { road_factor: 1.3, round_trip: true, max_age_days: 30 },
  markets: [],
  ...over,
});

describe('nairaInputToMinor', () => {
  it('converts a typed amount to kobo, with separators and the currency sign', () => {
    expect(nairaInputToMinor('75,000')).toBe(7_500_000);
    expect(nairaInputToMinor('₦75,000')).toBe(7_500_000);
    expect(nairaInputToMinor(' 1200 ')).toBe(120_000);
  });

  it('keeps kobo precision', () => {
    expect(nairaInputToMinor('75000.50')).toBe(7_500_050);
    expect(nairaInputToMinor('1.5')).toBe(150);
  });

  it('refuses instead of returning zero, which parseNaira does for garbage', () => {
    // The reason this wrapper exists: parseNaira('abc') === 0, and a price report of 0 would pull a
    // market's median down while looking like a real figure.
    expect(nairaInputToMinor('')).toBeNull();
    expect(nairaInputToMinor('   ')).toBeNull();
    expect(nairaInputToMinor('abc')).toBeNull();
    expect(nairaInputToMinor('0')).toBeNull();
    expect(nairaInputToMinor('-500')).toBeNull();
    expect(nairaInputToMinor('0.001')).toBeNull();
  });
});

describe('report age', () => {
  it('counts whole days', () => {
    expect(reportAgeDays(iso(0), now)).toBe(0);
    expect(reportAgeDays(iso(2.5), now)).toBe(2);
    expect(reportAgeDays('not a date', now)).toBeNull();
  });

  it('is never negative, so a clock skew cannot say "tomorrow"', () => {
    expect(reportAgeDays(iso(-3), now)).toBe(0);
  });

  it('uses trader-readable words for the recent end', () => {
    expect(ageLabel(0)).toBe('today');
    expect(ageLabel(1)).toBe('yesterday');
    expect(ageLabel(9)).toBe('9 days ago');
    expect(ageLabel(null)).toBe('date unknown');
  });
});

describe('what a ranking rests on', () => {
  it('says how many reports, in the singular when there is one', () => {
    expect(evidenceLabel({ reports: 1, confidence: 'low' }, 0)).toBe('1 report, today');
    expect(evidenceLabel({ reports: 4, confidence: 'medium' }, 3)).toBe('4 reports, 3 days ago');
  });

  it('does not round a single report up to look like evidence', () => {
    expect(evidenceLabel({ reports: 1, confidence: 'low' }, null)).toContain('date unknown');
  });

  it('flags the second half of the acceptance window as ageing', () => {
    expect(isAging(2, 30)).toBe(false);
    expect(isAging(20, 30)).toBe(true);
    // A short window must not start warning immediately, hence the floor of three days. isAging(2, 5)
    // does not exercise the floor at all (half of 5 is already 2), so the tight cases are asserted too.
    expect(isAging(2, 5)).toBe(false);
    expect(isAging(4, 5)).toBe(true);
    expect(isAging(2, 3)).toBe(false);
    expect(isAging(2, 1)).toBe(false);
    expect(isAging(4, 1)).toBe(true);
    expect(isAging(null, 30)).toBe(true);
  });
});

describe('the empty list', () => {
  it('tells a trader to report a price only when a market exists to report it into', () => {
    const copy = emptyReason(result({ markets: [] }), { product: 'Yam Tuber', marketsListed: 18, maxAgeDays: 30 });
    expect(copy).toContain('No trader has reported Yam Tuber');
    expect(copy).toContain('Be the first');
  });

  it('says nobody has mapped the area when the list is genuinely empty', () => {
    const copy = emptyReason(result({ markets: [] }), { product: 'Rice 50kg', marketsListed: 0, maxAgeDays: 30 });
    expect(copy).toContain('No markets are listed');
    // Asking someone to "be the first" when there is no market to attach a report to would waste
    // their effort, so that sentence must not appear in this branch.
    expect(copy).not.toContain('Be the first');
  });

  it('says nothing is cached when the market count itself is unknown', () => {
    expect(emptyReason(null, { product: 'Garri', marketsListed: null, maxAgeDays: 30 }))
      .toContain('No reported price for Garri');
  });

  it('is silent when there are rows', () => {
    expect(emptyReason(result({ markets: [{ x: 1 }] }), { product: 'Rice', marketsListed: 18, maxAgeDays: 30 })).toBe('');
  });
});

describe('the assumptions line', () => {
  it('states every assumption the ranking used', () => {
    const line = assumptionsLine(result({ markets: [{}] }) as never);
    expect(line).toContain('30 days');
    expect(line).toContain('1.3');
    expect(line).toContain('return journey');
    expect(line).toContain('Not a quotation');
  });

  it('mentions fuel only when transport was actually costed', () => {
    expect(assumptionsLine(result({ markets: [{}], transport_included: true }) as never)).toContain('fuel');
    expect(assumptionsLine(result({ markets: [{}] }) as never)).not.toContain('fuel');
  });
});

describe('spread', () => {
  it('reports how much the cheapest market saves against the dearest', () => {
    expect(spreadPct([{ landed_cost_minor: 100_000 }, { landed_cost_minor: 200_000 }])).toBe(50);
  });

  it('refuses to invent a saving from one market', () => {
    expect(spreadPct([{ landed_cost_minor: 100_000 }])).toBeNull();
    expect(spreadPct([])).toBeNull();
  });

  it('says zero rather than a negative when every market costs the same', () => {
    expect(spreadPct([{ landed_cost_minor: 5000 }, { landed_cost_minor: 5000 }])).toBe(0);
  });

  it('ignores a zero-cost row rather than reporting a 100% saving off it', () => {
    // The API cannot produce this (a report must be > 0), so this pins the guard itself: with the
    // non-positive costs dropped there is nothing left to compare.
    expect(spreadPct([{ landed_cost_minor: 100_000 }, { landed_cost_minor: 0 }])).toBeNull();
  });
});

describe('area list and ordering', () => {
  it('derives filters from the markets that exist, deduplicated and sorted', () => {
    expect(areaOptions([{ state: 'Oyo' }, { state: 'Lagos' }, { state: 'Lagos' }])).toEqual(['Lagos', 'Oyo']);
    expect(areaOptions(null)).toEqual([]);
  });

  it('drops blank states rather than offering an empty filter', () => {
    expect(areaOptions([{ state: '' }, { state: 'Kano' }])).toEqual(['Kano']);
  });

  it('sorts case-insensitively and without mutating the caller’s array', () => {
    const rows = [{ name: 'Zaria' }, { name: 'Bodija' }, { name: 'Mile 12' }];
    expect(byName(rows).map((r) => r.name)).toEqual(['Bodija', 'Mile 12', 'Zaria']);
    expect(rows[0].name).toBe('Zaria');
  });
});

describe('partitionReports', () => {
  const rows = [
    { product: 'Rice 50kg' },
    { product: 'Rice 50kg Local' },
    { product: '  rice 50KG  ' },
    { product: 'Garri White 1 paint' },
  ];

  it('separates the exact product from names that merely contain it', () => {
    const { exact, other } = partitionReports(rows, 'Rice 50kg');
    // The backend ranks on an exact product_key but the per-market list is a %substring% search, so
    // "Rice 50kg Local" arrives in a query for "Rice 50kg". Listing it beside the exact rows would let
    // a trader read a different bag's price as this one's.
    expect(exact).toEqual([{ product: 'Rice 50kg' }, { product: '  rice 50KG  ' }]);
    expect(other.map((r) => r.product)).toEqual(['Rice 50kg Local', 'Garri White 1 paint']);
  });

  it('ignores surrounding spaces and case, the way the backend comparison does', () => {
    expect(partitionReports(rows, 'RICE 50KG').exact.length).toBe(2);
  });

  it('puts everything in "other" when nothing matches exactly', () => {
    const { exact, other } = partitionReports([{ product: 'Yam Tuber Medium' }], 'Yam Tuber');
    expect(exact).toEqual([]);
    expect(other.length).toBe(1);
  });
});

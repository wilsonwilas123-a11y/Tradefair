import {
  formatIsoDateInput, parseDecimalText, sanitizeDecimalText, sanitizeIntegerText, sanitizePhoneText, sanitizeSignedDecimalText,
} from '../input';

describe('sanitizeDecimalText', () => {
  it('keeps a single decimal separator', () => {
    expect(sanitizeDecimalText('1.2.3')).toBe('1.23');
    expect(sanitizeDecimalText('12.50')).toBe('12.50');
    expect(sanitizeDecimalText('2500')).toBe('2500');
  });

  it('converts decimal commas and strips currency/letters', () => {
    expect(sanitizeDecimalText('1,5')).toBe('1.5');
    expect(sanitizeDecimalText('₦2 500')).toBe('2500');
    expect(sanitizeDecimalText('abc12x')).toBe('12');
    expect(sanitizeDecimalText('')).toBe('');
    expect(sanitizeDecimalText('.5')).toBe('.5');
  });

  it('output is always Number()-parseable or empty', () => {
    for (const raw of ['1.2.3', '..5..', '1,2,3', '₦9.9.9']) {
      const out = sanitizeDecimalText(raw);
      expect(out === '' || Number.isFinite(Number(out))).toBe(true);
    }
  });
});

describe('sanitizeSignedDecimalText', () => {
  it('keeps one leading minus for coordinates', () => {
    expect(sanitizeSignedDecimalText('-6.52')).toBe('-6.52');
    expect(sanitizeSignedDecimalText(' -3.38'.trim())).toBe('-3.38');
    expect(sanitizeSignedDecimalText('6.52')).toBe('6.52');
    expect(sanitizeSignedDecimalText('6-52')).toBe('652');
  });
});

describe('sanitizeIntegerText', () => {
  it('keeps digits only', () => {
    expect(sanitizeIntegerText('08a3 41')).toBe('08341');
    expect(sanitizeIntegerText('')).toBe('');
  });
});

describe('sanitizePhoneText', () => {
  it('keeps one leading plus and strips formatting/letters', () => {
    expect(sanitizePhoneText('+234 803-412 3456')).toBe('+2348034123456');
    expect(sanitizePhoneText('0803abc456')).toBe('0803456');
    expect(sanitizePhoneText('(0803) 412')).toBe('0803412');
    expect(sanitizePhoneText('')).toBe('');
  });

  it('caps at 15 digits (E.164)', () => {
    expect(sanitizePhoneText('+23480341234567890123')).toBe('+234803412345678');
  });
});

describe('parseDecimalText', () => {
  it('parses plain, comma-decimal and thousands forms', () => {
    expect(parseDecimalText('1500.5')).toBe(1500.5);
    expect(parseDecimalText('1,5')).toBe(1.5);
    expect(parseDecimalText('1,500.50')).toBe(1500.5);
    expect(parseDecimalText('₦2 500')).toBe(2500);
    expect(parseDecimalText('-6.52')).toBe(-6.52);
  });

  it('returns null when there is no number', () => {
    expect(parseDecimalText('')).toBeNull();
    expect(parseDecimalText('abc')).toBeNull();
    expect(parseDecimalText('₦')).toBeNull();
  });
});

describe('formatIsoDateInput', () => {
  it('inserts dashes as digits arrive', () => {
    expect(formatIsoDateInput('0612')).toBe('0612');
    expect(formatIsoDateInput('06121')).toBe('0612-1');
    expect(formatIsoDateInput('061219')).toBe('0612-19');
    expect(formatIsoDateInput('06121990')).toBe('0612-19-90');
  });

  it('tolerates retyping over dashes and caps length', () => {
    expect(formatIsoDateInput('0612-19-90')).toBe('0612-19-90');
    expect(formatIsoDateInput('061219901234')).toBe('0612-19-90');
    expect(formatIsoDateInput('')).toBe('');
  });
});

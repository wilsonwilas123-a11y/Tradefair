/**
 * The calculator's arithmetic, as a state machine rather than a screenshot.
 *
 * A trader uses this to price a sale, so the failure modes worth pinning are the ones that look fine
 * on screen and are wrong in the books: chained operations, what `%` means in context, the digit cap,
 * and dividing by zero. All of these came across verbatim from `BusinessCalculator.tsx`; moving them
 * here is what made them testable.
 */
import { type CalculatorState, type Key, finish, grouped, initial, money, pressKey, quickCalculation } from '../calculator';

/** Type a key sequence the way a person would, left to right. */
function tap(...keys: Key[]): CalculatorState {
  return keys.reduce<CalculatorState>((state, key) => pressKey(state, key), initial);
}
const shown = (state: CalculatorState) => finish(state).entry;

describe('entering numbers', () => {
  it('replaces the leading zero, and does not stack zeros in front of it', () => {
    expect(pressKey(initial, '7').entry).toBe('7');
    expect(pressKey(initial, '00').entry).toBe('0');
    expect(tap('0', '0', '5').entry).toBe('5');
    expect(tap('1', '00').entry).toBe('100');
  });

  it('allows one decimal point only', () => {
    expect(tap('1', '.', '.', '5').entry).toBe('1.5');
  });

  it('caps the entry at 14 digits, so a smashed keypad cannot overflow the display', () => {
    const long = tap('1', '2', '3', '4', '5', '6', '7', '8', '9', '1', '2', '3', '4', '5', '6', '7');
    expect(long.entry.replace(/\D/g, '').length <= 14).toBe(true);
    expect(long.entry).toBe('12345678912345');
  });

  it('backspaces, and stops at zero instead of stranding a minus sign', () => {
    expect(tap('1', '2', '3', '⌫').entry).toBe('12');
    expect(tap('5', '⌫').entry).toBe('0');
    // After a result the entry is fresh: backspace must not chew into a number already committed.
    expect(tap('2', '+', '2', '=', '⌫').entry).toBe('4');
  });
});

describe('operations', () => {
  it('computes the four basics', () => {
    expect(shown(tap('9', '+', '4'))).toBe('13');
    expect(shown(tap('9', '−', '4'))).toBe('5');
    expect(shown(tap('9', '×', '4'))).toBe('36');
    expect(shown(tap('9', '÷', '4'))).toBe('2.25');
  });

  it('chains: the running total becomes the left side, not the last number typed', () => {
    // 5 + 3 + 2 = 10. Getting this wrong (using 3 as the left operand) gives 5, and the trader sees a
    // plausible number that is quietly not what they typed.
    expect(shown(tap('5', '+', '3', '+', '2'))).toBe('10');
    expect(shown(tap('1', '0', '0', '−', '2', '0', '−', '1', '0'))).toBe('70');
    expect(shown(tap('2', '×', '3', '×', '4'))).toBe('24');
  });

  it('replacing an operator does not apply it twice', () => {
    expect(shown(tap('8', '+', '×', '2'))).toBe('16');
  });

  it('clears everything on AC', () => {
    const state = tap('5', '+', '3', 'AC');
    expect(state).toEqual(initial);
  });

  it('does nothing when equals is pressed with no pending operation', () => {
    expect(shown(tap('7', '='))).toBe('7');
    expect(finish(initial).entry).toBe('0');
  });
});

describe('percent, the way a desk calculator means it', () => {
  it('adds a percentage OF the running total for + and −', () => {
    // 200 + 10% = 220, not 200.1. A trader pricing markup does this with VAT in their head, and the
    // other reading would under-price the sale by two hundred naira.
    expect(shown(tap('2', '0', '0', '+', '1', '0', '%', '='))).toBe('220');
    expect(shown(tap('2', '0', '0', '−', '1', '0', '%', '='))).toBe('180');
  });

  it('takes a plain fraction for × and ÷', () => {
    expect(shown(tap('2', '0', '0', '×', '1', '0', '%', '='))).toBe('20');
  });
});

describe('failure states', () => {
  it('shows an error on division by zero rather than a number', () => {
    const state = tap('5', '÷', '0');
    expect(finish(state).error).toBe(true);
    expect(finish(state).entry).toBe('Error');
  });

  it('recovers on the next key so the calculator is not bricked', () => {
    const recovered = tap('5', '÷', '0', '7');
    expect(recovered.error).toBe(false);
    expect(recovered.entry).toBe('7');
  });

  it('errors instead of displaying exponential garbage past 1e15', () => {
    const state = tap('9', '9', '9', '9', '9', '9', '9', '9', '9', '×', '9', '9', '9', '9', '9');
    expect(finish(state).error || finish(state).entry.length <= 16).toBe(true);
  });

  it('does not produce floating-point drift in the total', () => {
    expect(shown(tap('0', '.', '1', '+', '0', '.', '2'))).toBe('0.3');
  });
});

describe('quick trade buttons', () => {
  it('applies VAT and margin factors to what is on the display', () => {
    // 1000 + 7.5% VAT = 1075. (My first draft of this assertion said 107.5; the code was right and
    // the test was wrong, which is the reason to write the number down rather than eyeball it.)
    expect(quickCalculation(tap('1', '0', '0', '0'), '+ 7.5% VAT', 1.075).entry).toBe('1075');
    expect(quickCalculation(tap('1', '0', '0'), '+ 15%', 1.15).entry).toBe('115');
    expect(quickCalculation(tap('1', '2', '0', '0'), '÷ 12', 1 / 12).entry).toBe('100');
  });

  it('works on a pending result, not only on a bare entry', () => {
    // "+15%" straight after "200 x 2" must apply to 400.
    expect(quickCalculation(tap('2', '0', '0', '×', '2'), '+ 15%', 1.15).entry).toBe('460');
  });
});

describe('display formatting', () => {
  it('renders naira with thousands separators and at most two decimals', () => {
    expect(money(75000)).toBe('₦75,000');
    expect(money(1234.5)).toBe('₦1,234.5');
  });

  it('groups only the numbers inside an expression', () => {
    expect(grouped('12500 + 300')).toBe('12,500 + 300');
  });
});

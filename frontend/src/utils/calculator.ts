/**
 * The calculator's key press state machine, with no React Native imports so it can be tested the way
 * `utils/delivery.ts` and `utils/outbox.ts` are.
 *
 * Moved verbatim out of `components/common/BusinessCalculator.tsx` after that screen landed: a
 * calculator a trader uses to price a sale is arithmetic people act on, and the behaviours below
 * (chained operations, percent context, divide-by-zero, the digit cap) are exactly the ones that read
 * correctly while looking at them and fail quietly under use.
 *
 * Kept exactly as written, so `pressKey` remains the same function the buttons call.
 */
export type Operator = '+' | '−' | '×' | '÷';
export type Key = Operator | 'AC' | '⌫' | '%' | '=' | '.' | '00' | `${number}`;
export type CalculatorState = {
  entry: string;
  left: number | null;
  operator: Operator | null;
  fresh: boolean;
  history: string;
  error: boolean;
};

export const initial: CalculatorState = { entry: '0', left: null, operator: null, fresh: true, history: '', error: false };
export const operators: Operator[] = ['+', '−', '×', '÷'];
export const keypad: Key[][] = [
  ['AC', '⌫', '%', '÷'], ['7', '8', '9', '×'], ['4', '5', '6', '−'],
  ['1', '2', '3', '+'], ['00', '0', '.', '='],
];

function calculate(a: number, b: number, op: Operator): number {
  switch (op) {
    case '+': return a + b;
    case '−': return a - b;
    case '×': return a * b;
    case '÷': return b === 0 ? NaN : a / b;
  }
}

function resultText(value: number): string | null {
  if (!Number.isFinite(value) || Math.abs(value) >= 1e15) return null;
  return String(Number(value.toPrecision(14)));
}

export function finish(state: CalculatorState): CalculatorState {
  if (state.left === null || !state.operator || state.fresh) return state;
  const right = Number(state.entry);
  const entry = resultText(calculate(state.left, right, state.operator));
  return entry === null
    ? { ...initial, entry: 'Error', error: true }
    : { entry, left: null, operator: null, fresh: true, error: false,
        history: state.left + ' ' + state.operator + ' ' + right + ' =' };
}

export function pressKey(previous: CalculatorState, key: Key): CalculatorState {
  if (key === 'AC') return initial;
  const state = previous.error ? initial : previous;
  if (key === '=') return finish(state);
  if (operators.includes(key as Operator)) {
    const op = key as Operator;
    const resolved = state.operator && !state.fresh ? finish(state) : state;
    if (resolved.error) return resolved;
    const left = state.operator && state.fresh ? state.left : Number(resolved.entry);
    return { ...resolved, left, operator: op, fresh: true, history: left + ' ' + op };
  }
  if (key === '%') {
    if (state.operator && state.fresh) return state;
    const value = Number(state.entry);
    const percent = state.left !== null && (state.operator === '+' || state.operator === '−')
      ? state.left * value / 100 : value / 100;
    const entry = resultText(percent);
    if (entry === null) return { ...initial, entry: 'Error', error: true };
    return { ...state, entry, fresh: !state.operator, history: state.operator ? state.history : value + '%' };
  }
  if (key === '⌫') {
    if (state.fresh) return state;
    const shortened = state.entry.slice(0, -1);
    return { ...state, entry: !shortened || shortened === '-' ? '0' : shortened };
  }
  const entry = state.fresh ? '0' : state.entry;
  if (key === '.') return entry.includes('.') ? state : { ...state, entry: entry + '.', fresh: false, history: state.operator ? state.history : '' };
  const next = entry === '0' ? (key === '00' ? '0' : key) : entry + key;
  if (next.replace(/[-.]/g, '').length > 14) return state;
  return { ...state, entry: next, fresh: false, history: state.operator ? state.history : '' };
}

export function quickCalculation(state: CalculatorState, label: string, factor: number): CalculatorState {
  const resolved = finish(state);
  const base = resolved.operator && resolved.fresh ? resolved.left ?? 0 : Number(resolved.entry);
  if (resolved.error) return resolved;
  const entry = resultText(base * factor);
  return entry === null ? { ...initial, entry: 'Error', error: true }
    : { ...initial, entry, history: base + ' ' + label + ' =' };
}

export function grouped(expression: string): string {
  return expression.replace(/\d+(?:\.\d+)?/g, n => Number(n).toLocaleString('en-NG', { maximumFractionDigits: 10 }));
}

export function money(value: number): string {
  return '₦' + value.toLocaleString('en-NG', { maximumFractionDigits: 2 });
}

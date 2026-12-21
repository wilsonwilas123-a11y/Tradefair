import React, { useState } from 'react';
import { Modal, ScrollView, StyleSheet, Text, TouchableOpacity, View, useWindowDimensions } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { MaterialIcons } from '@expo/vector-icons';
import * as Clipboard from 'expo-clipboard';
import { typography, useTradeFairColors } from '@theme';

type Operator = '+' | '−' | '×' | '÷';
type Key = Operator | 'AC' | '⌫' | '%' | '=' | '.' | '00' | `${number}`;
type CalculatorState = {
  entry: string;
  left: number | null;
  operator: Operator | null;
  fresh: boolean;
  history: string;
  error: boolean;
};

const initial: CalculatorState = { entry: '0', left: null, operator: null, fresh: true, history: '', error: false };
const operators: Operator[] = ['+', '−', '×', '÷'];
const keypad: Key[][] = [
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

function finish(state: CalculatorState): CalculatorState {
  if (state.left === null || !state.operator || state.fresh) return state;
  const right = Number(state.entry);
  const entry = resultText(calculate(state.left, right, state.operator));
  return entry === null
    ? { ...initial, entry: 'Error', error: true }
    : { entry, left: null, operator: null, fresh: true, error: false,
        history: state.left + ' ' + state.operator + ' ' + right + ' =' };
}

function pressKey(previous: CalculatorState, key: Key): CalculatorState {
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

function quickCalculation(state: CalculatorState, label: string, factor: number): CalculatorState {
  const resolved = finish(state);
  const base = resolved.operator && resolved.fresh ? resolved.left ?? 0 : Number(resolved.entry);
  if (resolved.error) return resolved;
  const entry = resultText(base * factor);
  return entry === null ? { ...initial, entry: 'Error', error: true }
    : { ...initial, entry, history: base + ' ' + label + ' =' };
}

function grouped(expression: string): string {
  return expression.replace(/\d+(?:\.\d+)?/g, n => Number(n).toLocaleString('en-NG', { maximumFractionDigits: 10 }));
}

function money(value: number): string {
  return '₦' + value.toLocaleString('en-NG', { maximumFractionDigits: 2 });
}

export function BusinessCalculator({ onApply, applyLabel = 'Use in Sale' }: {
  onApply?: (value: number) => void;
  applyLabel?: string;
}) {
  const c = useTradeFairColors();
  const { height } = useWindowDimensions();
  const [open, setOpen] = useState(false);
  const [state, setState] = useState<CalculatorState>(initial);
  const [feedback, setFeedback] = useState('');
  const resolved = finish(state);
  const value = Number(resolved.entry);
  const usable = !resolved.error && Number.isFinite(value) && !(state.operator && state.fresh);
  const expression = state.operator
    ? state.left + ' ' + state.operator + (state.fresh ? '' : ' ' + state.entry)
    : state.history || '';
  const press = (key: Key) => { setFeedback(''); setState(old => pressKey(old, key)); };
  const quick = (label: string, factor: number) => {
    setFeedback(''); setState(old => quickCalculation(old, label, factor));
  };
  const copy = async () => {
    if (!usable) return;
    try { await Clipboard.setStringAsync(money(value)); setFeedback('Total copied'); }
    catch { setFeedback('Could not copy total'); }
  };
  const apply = () => {
    if (!usable || value < 0 || !onApply) return;
    onApply(Math.round(value * 100) / 100);
    setOpen(false);
  };
  const keyHeight = Math.max(44, Math.min(90, (height - 320) / 5));
  return <View>
    <TouchableOpacity accessibilityRole="button" onPress={() => { setFeedback(''); setOpen(true); }}
      style={[s.trigger, { borderColor: c.divider, backgroundColor: c.surface }]}>
      <MaterialIcons name="calculate" size={22} color={c.primary} />
      <Text style={[typography.labelLg, s.flex, { color: c.onSurface }]}>Business calculator</Text>
      <MaterialIcons name="chevron-right" size={22} color={c.onSurfaceVariant} />
    </TouchableOpacity>
    <Modal visible={open} animationType="slide" onRequestClose={() => setOpen(false)}>
      <SafeAreaView style={[s.safe, { backgroundColor: c.background }]}>
        <View style={[s.header, { borderColor: c.divider }]}>
          <TouchableOpacity accessibilityLabel="Go back" onPress={() => setOpen(false)}
            style={[s.back, { backgroundColor: c.field, borderColor: c.divider }]}>
            <MaterialIcons name="arrow-back" size={22} color={c.onSurface} />
          </TouchableOpacity>
          <View pointerEvents="none" style={s.headerTitle}>
            <Text accessibilityRole="header" style={[typography.titleLg, { color: c.onSurface }]}>Calculator</Text>
          </View>
          <View style={[s.currency, { backgroundColor: c.field, borderColor: c.divider }]}>
            <Text style={[typography.monoSm, { color: c.primary }]}>NGN ₦</Text>
          </View>
        </View>
        <ScrollView contentContainerStyle={s.body} showsVerticalScrollIndicator={false}>
          <View style={[s.display, { backgroundColor: c.subtle, borderColor: c.divider }]}>
            <View style={s.displayTop}>
              <View style={[s.badge, { backgroundColor: c.secondaryContainer }]}>
                <MaterialIcons name="calculate" size={14} color={c.onSecondaryContainer} />
                <Text style={[typography.labelSm, { color: c.onSecondaryContainer }]}>Quick Trade</Text>
              </View>
              <Text numberOfLines={1} style={[typography.monoSm, s.flex, s.right, { color: c.onSurfaceVariant }]}>{grouped(expression)}</Text>
            </View>
            <Text numberOfLines={1} style={[typography.monoSm, s.right, { color: c.onSurfaceVariant }]}>{expression || ' '}</Text>
            <Text numberOfLines={1} adjustsFontSizeToFit style={[s.amount, { color: resolved.error ? c.error : c.onSurface }]}>
              {resolved.error ? 'Error' : money(value)}
            </Text>
            <View style={[s.quickRow, { borderColor: c.divider }]}>
              {([['+7.5% VAT', '+ 7.5% VAT', 1.075], ['+15%', '+ 15%', 1.15], ['+25%', '+ 25%', 1.25], ['÷ 12', '÷ 12', 1 / 12]] as const).map(([label, op, factor]) =>
                <TouchableOpacity key={label} onPress={() => quick(op, factor)} style={[s.quick, { borderColor: c.divider, backgroundColor: c.surface }]}>
                  <Text style={[typography.labelSm, s.centerText, { color: c.primary }]}>{label}</Text>
                </TouchableOpacity>)}
            </View>
          </View>
          <View style={s.keypad}>
            {keypad.map((row, index) => <View key={index} style={s.row}>
              {row.map(key => {
                const equals = key === '=';
                const op = operators.includes(key as Operator);
                const utility = key === 'AC' || key === '⌫' || key === '%';
                const bg = equals ? c.primaryContainer : utility ? c.field : op ? c.subtle : c.surface;
                const color = equals ? c.onPrimaryContainer : key === 'AC' ? c.error : op ? c.primary : c.onSurface;
                return <TouchableOpacity key={key} accessibilityRole="button"
                  accessibilityLabel={key === '⌫' ? 'Backspace' : key}
                  onPress={() => press(key)} style={[s.key, { minHeight: keyHeight, backgroundColor: bg, borderColor: equals ? c.primaryContainer : c.divider }]}>
                  {key === '⌫' ? <MaterialIcons name="backspace" size={21} color={color} /> :
                    <Text style={[typography.titleLg, s.keyText, { color }]}>{key}</Text>}
                </TouchableOpacity>;
              })}
            </View>)}
          </View>
          {!!feedback && <Text accessibilityLiveRegion="polite" style={[typography.bodySm, { color: c.onSurfaceVariant }]}>{feedback}</Text>}
          <View style={s.row}>
            <TouchableOpacity disabled={!usable} onPress={copy} style={[s.action, { backgroundColor: c.field, borderColor: c.divider, opacity: usable ? 1 : 0.5 }]}>
              <MaterialIcons name="content-copy" size={18} color={c.onSurface} />
              <Text style={[typography.labelMd, { color: c.onSurface }]}>Copy Total</Text>
            </TouchableOpacity>
            {onApply && <TouchableOpacity disabled={!usable || value < 0} onPress={apply}
              style={[s.action, { backgroundColor: c.subtle, borderColor: c.divider, opacity: usable && value >= 0 ? 1 : 0.5 }]}>
              <MaterialIcons name="point-of-sale" size={18} color={c.primary} />
              <Text style={[typography.labelMd, { color: c.primary }]}>{applyLabel}</Text>
            </TouchableOpacity>}
          </View>
        </ScrollView>
      </SafeAreaView>
    </Modal>
  </View>;
}

const s = StyleSheet.create({
  safe: { flex: 1 },
  flex: { flex: 1, minWidth: 0 },
  trigger: { minHeight: 48, borderWidth: 1, borderRadius: 12, paddingHorizontal: 12, flexDirection: 'row', alignItems: 'center', gap: 8 },
  header: { minHeight: 58, width: '100%', maxWidth: 520, alignSelf: 'center', paddingHorizontal: 16, flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  headerTitle: { position: 'absolute', left: 0, right: 0, alignItems: 'center' },
  back: { width: 40, height: 40, borderRadius: 20, borderWidth: 1, alignItems: 'center', justifyContent: 'center' },
  currency: { paddingHorizontal: 10, paddingVertical: 6, borderWidth: 1, borderRadius: 20 },
  body: { width: '100%', maxWidth: 520, alignSelf: 'center', paddingHorizontal: 16, paddingTop: 8, paddingBottom: 16, gap: 12 },
  display: { borderWidth: 1, borderRadius: 22, padding: 16, gap: 5 },
  displayTop: { flexDirection: 'row', alignItems: 'center', gap: 8, marginBottom: 8 },
  badge: { flexDirection: 'row', alignItems: 'center', gap: 4, borderRadius: 8, paddingHorizontal: 8, paddingVertical: 3 },
  right: { textAlign: 'right' },
  centerText: { textAlign: 'center' },
  amount: { textAlign: 'right', fontSize: 36, lineHeight: 44, fontWeight: '800', fontVariant: ['tabular-nums'] },
  quickRow: { flexDirection: 'row', gap: 7, borderTopWidth: StyleSheet.hairlineWidth, marginTop: 8, paddingTop: 9 },
  quick: { flex: 1, minHeight: 43, borderWidth: 1, borderRadius: 9, paddingHorizontal: 3, alignItems: 'center', justifyContent: 'center' },
  keypad: { gap: 8 },
  row: { flexDirection: 'row', gap: 8 },
  key: { flex: 1, borderWidth: 1, borderRadius: 18, alignItems: 'center', justifyContent: 'center' },
  keyText: { fontSize: 21, fontWeight: '700' },
  action: { flex: 1, minHeight: 44, borderWidth: 1, borderRadius: 12, flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 6, paddingHorizontal: 5 },
});

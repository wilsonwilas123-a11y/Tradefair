/**
 * Expenses & supplier bills panel — a component inside the Debt Ledger
 * screen (Expenses & bills segment), not a separate screen.
 *
 * Recording goes through the offline outbox (`recordExpense` / `recordBill`):
 * the backend dedupes by `client_reference`, so a cost recorded with no
 * signal in the shop syncs once when the network returns, and the panel
 * says plainly which state each save landed in (synced / queued / refused).
 * Paying an unpaid expense or a supplier bill is a live call — those
 * buttons only appear when the server says a balance is actually due.
 * Voiding an expense or bill is also live and needs a reason (the backend
 * requires one and enforces its own permissions); the expenses report can
 * be shared as a CSV file from the top of the panel.
 */
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ActivityIndicator, StyleSheet, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { typography, useTradeFairColors } from '@theme';
import { formatNaira } from '@utils/format';
import { parseDecimalText, sanitizeDecimalText } from '@utils/input';
import { newReference } from '../../utils/reference';
import { shareCsvFile } from '../../utils/shareCsv';
import { apiService } from '../../services/api';
import type { PaymentMethod, Supplier, SupplierBill, TradeExpense } from '../../services/api';

const METHODS: { label: string; value: PaymentMethod }[] = [
  { label: 'Cash', value: 'cash' },
  { label: 'Transfer', value: 'transfer' },
  { label: 'POS', value: 'card' },
  { label: 'Other', value: 'other' },
];

function makeStyles(c: ReturnType<typeof useTradeFairColors>) {
  return StyleSheet.create({
    card: { backgroundColor: c.subtle, borderWidth: 1, borderColor: c.divider, borderRadius: 14, padding: 14, gap: 8 },
    input: { borderWidth: 1, borderColor: c.divider, borderRadius: 10, padding: 12, fontSize: 15, color: c.onSurface, backgroundColor: c.field },
    chips: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
    chip: { borderWidth: 1, borderRadius: 18, paddingHorizontal: 12, paddingVertical: 7 },
    saveBtn: { backgroundColor: c.primaryContainer, borderRadius: 9, padding: 12, alignItems: 'center' },
    payBtn: { borderWidth: 1, borderColor: c.primary, borderRadius: 8, paddingHorizontal: 12, paddingVertical: 7 },
    muted: { color: c.onSurfaceVariant },
    error: { color: c.error },
    ok: { color: c.primary },
    center: { alignItems: 'center', paddingVertical: 16 },
    rowLine: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: 8 },
    dangerBtn: { borderWidth: 1, borderColor: c.error, borderRadius: 8, paddingHorizontal: 12, paddingVertical: 7 },
    confirmDanger: { backgroundColor: c.error, borderRadius: 9, padding: 12, alignItems: 'center' },
    actionRow: { flexDirection: 'row', flexWrap: 'wrap', gap: 8, alignItems: 'center' },
  });
}

export const ExpensesPanel: React.FC<{ businessId: string }> = ({ businessId }) => {
  const c = useTradeFairColors();
  const s = useMemo(() => makeStyles(c), [c]);
  const [expenses, setExpenses] = useState<TradeExpense[] | null>(null);
  const [bills, setBills] = useState<SupplierBill[] | null>(null);
  const [suppliers, setSuppliers] = useState<Supplier[]>([]);
  const [error, setError] = useState('');
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);

  // Expense form
  const [category, setCategory] = useState('');
  const [description, setDescription] = useState('');
  const [amount, setAmount] = useState('');
  const [method, setMethod] = useState<PaymentMethod>('cash');
  const [paidNow, setPaidNow] = useState(true);
  const expenseRef = useRef(newReference('expense'));

  // Bill form + per-bill payment
  const [billSupplierId, setBillSupplierId] = useState<string | null>(null);
  const [billAmount, setBillAmount] = useState('');
  const [billDesc, setBillDesc] = useState('');
  const billRef = useRef(newReference('bill'));
  const [payingBillId, setPayingBillId] = useState<string | null>(null);
  const [payAmount, setPayAmount] = useState('');
  const [voidingExpenseId, setVoidingExpenseId] = useState<string | null>(null);
  const [voidExpenseReason, setVoidExpenseReason] = useState('');
  const [voidingBillId, setVoidingBillId] = useState<string | null>(null);
  const [voidBillReason, setVoidBillReason] = useState('');
  const [sharingCsv, setSharingCsv] = useState(false);

  const load = useCallback(async () => {
    setError('');
    const [exp, bl, sup] = await Promise.all([
      apiService.listExpenses(businessId),
      apiService.listBills(businessId),
      apiService.listSuppliers(businessId),
    ]);
    if (exp.success && exp.data) setExpenses(exp.data);
    else setError(exp.error ?? 'Could not load expenses.');
    if (bl.success && bl.data) setBills(bl.data);
    if (sup.success && sup.data) setSuppliers(sup.data);
  }, [businessId]);

  useEffect(() => {
    load();
  }, [load]);

  const minorOf = (text: string) => {
    const minor = Math.round((parseDecimalText(text) ?? 0) * 100);
    return Number.isFinite(minor) && minor > 0 ? minor : null;
  };

  const submitExpense = async () => {
    const minor = minorOf(amount);
    if (category.trim().length < 1 || minor === null) {
      setError('Enter a category and an amount above zero.');
      return;
    }
    setBusy(true);
    setError('');
    setNote('');
    const outcome = await apiService.recordExpense(businessId, {
      category: category.trim(),
      ...(description.trim() ? { description: description.trim() } : {}),
      amount_minor: minor,
      method,
      paid: paidNow,
      client_reference: expenseRef.current,
    }, `${category.trim()} · ${formatNaira(minor / 100)}`);
    setBusy(false);
    if (outcome.state === 'synced' || outcome.state === 'already') {
      expenseRef.current = newReference('expense');
      setCategory('');
      setDescription('');
      setAmount('');
      setNote('Expense recorded.');
      await load();
    } else if (outcome.state === 'queued') {
      expenseRef.current = newReference('expense');
      setNote('Saved on this device — it will sync when you are back online.');
      setCategory('');
      setDescription('');
      setAmount('');
    } else {
      setError(outcome.error);
    }
  };

  const markPaid = async (expense: TradeExpense) => {
    setBusy(true);
    setError('');
    const res = await apiService.payExpense(businessId, expense.id, method);
    setBusy(false);
    if (res.success) {
      setNote(`${expense.category} marked paid.`);
      await load();
    } else setError(res.error ?? 'Could not mark it paid.');
  };

  const voidReasonOk = (reason: string, fail: string) => {
    if (reason.trim().length < 3) {
      setError(fail);
      return false;
    }
    return true;
  };

  const submitVoidExpense = async (expense: TradeExpense) => {
    if (!voidReasonOk(voidExpenseReason, 'Give a reason of at least 3 characters to void this expense.')) return;
    setBusy(true);
    setError('');
    setNote('');
    const res = await apiService.voidExpense(businessId, expense.id, { reason: voidExpenseReason.trim() });
    setBusy(false);
    if (!res.success) {
      setError(res.error ?? 'Could not void this expense.');
      return;
    }
    setVoidingExpenseId(null);
    setVoidExpenseReason('');
    setNote(`${expense.category} voided.`);
    await load();
  };

  const submitVoidBill = async (bill: SupplierBill) => {
    if (!voidReasonOk(voidBillReason, 'Give a reason of at least 3 characters to void this bill.')) return;
    setBusy(true);
    setError('');
    setNote('');
    const res = await apiService.voidBill(businessId, bill.id, {
      reason: voidBillReason.trim(),
      ...(bill.payments.length ? { payment_handling: 'issue_refund' as const } : {}),
    });
    setBusy(false);
    if (!res.success) {
      setError(res.error ?? 'Could not void this bill.');
      return;
    }
    setVoidingBillId(null);
    setVoidBillReason('');
    setNote(`${bill.bill_number} voided.`);
    await load();
  };

  const shareExpensesCsv = async () => {
    setSharingCsv(true);
    setError('');
    const res = await apiService.expensesReportCsv(businessId, { group_by: 'category' });
    if (!res.success || typeof res.data !== 'string') {
      setSharingCsv(false);
      setError(res.error ?? 'Could not prepare the CSV.');
      return;
    }
    try {
      const shared = await shareCsvFile('expenses-by-category.csv', res.data);
      if (!shared) setError('Sharing is not available on this device.');
    } catch {
      setError('Could not share the CSV.');
    }
    setSharingCsv(false);
  };

  const submitBill = async () => {
    const minor = minorOf(billAmount);
    if (!billSupplierId || minor === null) {
      setError('Pick a supplier and enter the bill amount.');
      return;
    }
    setBusy(true);
    setError('');
    setNote('');
    const outcome = await apiService.recordBill(businessId, {
      supplier_id: billSupplierId,
      amount_minor: minor,
      ...(billDesc.trim() ? { description: billDesc.trim() } : {}),
      method,
      client_reference: billRef.current,
    }, `Bill · ${formatNaira(minor / 100)}`);
    setBusy(false);
    if (outcome.state === 'synced' || outcome.state === 'already') {
      billRef.current = newReference('bill');
      setBillAmount('');
      setBillDesc('');
      setNote('Supplier bill recorded.');
      await load();
    } else if (outcome.state === 'queued') {
      billRef.current = newReference('bill');
      setNote('Bill saved on this device — it will sync when you are back online.');
      setBillAmount('');
      setBillDesc('');
    } else {
      setError(outcome.error);
    }
  };

  const submitBillPayment = async (bill: SupplierBill) => {
    const minor = minorOf(payAmount) ?? bill.balance_minor;
    setBusy(true);
    setError('');
    const res = await apiService.payBill(businessId, bill.id, { amount_minor: minor, method });
    setBusy(false);
    if (res.success) {
      setPayingBillId(null);
      setPayAmount('');
      setNote(`Paid ${formatNaira(minor / 100)} on ${bill.bill_number}.`);
      await load();
    } else setError(res.error ?? 'Could not record that payment.');
  };

  const supplierName = (id: string) => suppliers.find((x) => x.id === id)?.name ?? 'Supplier';
  const methodChips = (
    <>
      {METHODS.map((m) => (
        <TouchableOpacity
          key={m.value}
          onPress={() => setMethod(m.value)}
          accessibilityRole="button"
          accessibilityState={{ selected: method === m.value }}
          style={[s.chip, { borderColor: method === m.value ? c.primary : c.divider, backgroundColor: method === m.value ? c.primaryContainer : c.surface }]}
        >
          <Text style={[typography.labelMd, { color: method === m.value ? c.onPrimaryContainer : c.onSurface }]}>{m.label}</Text>
        </TouchableOpacity>
      ))}
    </>
  );

  return (
    <View style={{ gap: 14 }}>
      {!!error ? <Text style={s.error}>{error}</Text> : null}
      {!!note ? <Text style={[typography.bodySm, s.ok]}>{note}</Text> : null}

      <TouchableOpacity disabled={sharingCsv} onPress={shareExpensesCsv} style={[s.payBtn, { alignSelf: 'flex-start' }]} accessibilityRole="button">
        <Text style={[typography.labelMd, { color: c.primary }]}>{sharingCsv ? 'Preparing…' : 'Share expenses CSV'}</Text>
      </TouchableOpacity>

      <View style={s.card}>
        <Text style={[typography.titleMd, { color: c.onSurface }]}>Record an expense</Text>
        <TextInput value={category} onChangeText={setCategory} placeholder="Category (e.g. Transport)" placeholderTextColor={c.outline} style={s.input} accessibilityLabel="Expense category" />
        <TextInput value={description} onChangeText={setDescription} placeholder="Description (optional)" placeholderTextColor={c.outline} style={s.input} accessibilityLabel="Expense description" />
        <TextInput value={amount} onChangeText={(v) => setAmount(sanitizeDecimalText(v))} placeholder="Amount (NGN)" placeholderTextColor={c.outline} keyboardType="decimal-pad" style={s.input} accessibilityLabel="Expense amount" />
        <View style={s.chips}>{methodChips}</View>
        <View style={s.chips}>
          {([['Paid now', true], ['Not yet paid', false]] as const).map(([label, value]) => (
            <TouchableOpacity
              key={label}
              onPress={() => setPaidNow(value)}
              accessibilityRole="button"
              accessibilityState={{ selected: paidNow === value }}
              style={[s.chip, { borderColor: paidNow === value ? c.primary : c.divider, backgroundColor: paidNow === value ? c.primaryContainer : c.surface }]}
            >
              <Text style={[typography.labelMd, { color: paidNow === value ? c.onPrimaryContainer : c.onSurface }]}>{label}</Text>
            </TouchableOpacity>
          ))}
        </View>
        <TouchableOpacity disabled={busy} onPress={submitExpense} style={s.saveBtn} accessibilityRole="button">
          <Text style={[typography.labelMd, { color: c.onPrimaryContainer }]}>{busy ? 'Saving…' : 'Record expense'}</Text>
        </TouchableOpacity>
      </View>

      <Text style={[typography.titleMd, { color: c.onSurface }]}>Recent expenses</Text>
      {expenses === null ? (
        <View style={s.center}><ActivityIndicator color={c.primary} /></View>
      ) : expenses.length === 0 ? (
        <Text style={[typography.bodyMd, s.muted]}>No expenses recorded yet.</Text>
      ) : (
        expenses.slice(0, 15).map((expense) => (
          <View key={expense.id} style={s.card}>
            <View style={s.rowLine}>
              <View style={{ flex: 1 }}>
                <Text style={[typography.titleMd, { color: c.onSurface }]}>{expense.category}</Text>
                <Text style={[typography.bodySm, s.muted]}>
                  {expense.description ? `${expense.description} · ` : ''}{expense.method} · {new Date(expense.incurred_at).toLocaleDateString()}
                </Text>
              </View>
              <Text style={[typography.labelLg, { color: c.onSurface, fontVariant: ['tabular-nums'] }]}>{formatNaira(expense.amount_minor / 100)}</Text>
            </View>
            {expense.status === 'voided' ? (
              <Text style={[typography.bodySm, s.muted]}>Voided{expense.void_reason ? ` · ${expense.void_reason}` : ''}</Text>
            ) : voidingExpenseId === expense.id ? (
              <>
                <TextInput value={voidExpenseReason} onChangeText={setVoidExpenseReason} placeholder="Reason (required)" placeholderTextColor={c.outline}
                  style={s.input} accessibilityLabel="Void expense reason" />
                <View style={s.actionRow}>
                  <TouchableOpacity disabled={busy} onPress={() => submitVoidExpense(expense)} style={s.confirmDanger} accessibilityRole="button">
                    <Text style={[typography.labelMd, { color: '#FFFFFF' }]}>{busy ? 'Voiding…' : 'Confirm void'}</Text>
                  </TouchableOpacity>
                  <TouchableOpacity onPress={() => setVoidingExpenseId(null)} style={[s.payBtn, { borderColor: c.divider }]} accessibilityRole="button">
                    <Text style={[typography.labelMd, { color: c.onSurface }]}>Cancel</Text>
                  </TouchableOpacity>
                </View>
              </>
            ) : (
              <View style={s.actionRow}>
                {!expense.is_paid ? (
                  <TouchableOpacity disabled={busy} onPress={() => markPaid(expense)} style={s.payBtn} accessibilityRole="button">
                    <Text style={[typography.labelMd, { color: c.primary }]}>Mark paid</Text>
                  </TouchableOpacity>
                ) : (
                  <Text style={[typography.bodySm, s.muted]}>Paid</Text>
                )}
                <TouchableOpacity
                  onPress={() => { setVoidingExpenseId(expense.id); setVoidExpenseReason(''); setError(''); }}
                  style={s.dangerBtn}
                  accessibilityRole="button"
                >
                  <Text style={[typography.labelMd, { color: c.error }]}>Void</Text>
                </TouchableOpacity>
              </View>
            )}
          </View>
        ))
      )}

      <Text style={[typography.titleMd, { color: c.onSurface }]}>Supplier bills</Text>
      <View style={s.card}>
        <Text style={[typography.labelMd, { color: c.onSurface }]}>Record a bill from a supplier</Text>
        {suppliers.length ? (
          <View style={s.chips}>
            {suppliers.map((supplier) => (
              <TouchableOpacity
                key={supplier.id}
                onPress={() => setBillSupplierId(supplier.id)}
                accessibilityRole="button"
                accessibilityState={{ selected: billSupplierId === supplier.id }}
                style={[s.chip, { borderColor: billSupplierId === supplier.id ? c.primary : c.divider, backgroundColor: billSupplierId === supplier.id ? c.primaryContainer : c.surface }]}
              >
                <Text style={[typography.labelMd, { color: billSupplierId === supplier.id ? c.onPrimaryContainer : c.onSurface }]}>{supplier.name}</Text>
              </TouchableOpacity>
            ))}
          </View>
        ) : (
          <Text style={[typography.bodySm, s.muted]}>Add a supplier first (Suppliers tab) to record a bill.</Text>
        )}
        <TextInput value={billAmount} onChangeText={(v) => setBillAmount(sanitizeDecimalText(v))} placeholder="Bill amount (NGN)" placeholderTextColor={c.outline} keyboardType="decimal-pad" style={s.input} accessibilityLabel="Bill amount" />
        <TextInput value={billDesc} onChangeText={setBillDesc} placeholder="Description (optional)" placeholderTextColor={c.outline} style={s.input} accessibilityLabel="Bill description" />
        <TouchableOpacity disabled={busy || !suppliers.length} onPress={submitBill} style={s.saveBtn} accessibilityRole="button">
          <Text style={[typography.labelMd, { color: c.onPrimaryContainer }]}>{busy ? 'Saving…' : 'Record bill'}</Text>
        </TouchableOpacity>
      </View>

      {bills === null ? (
        <View style={s.center}><ActivityIndicator color={c.primary} /></View>
      ) : bills.length === 0 ? (
        <Text style={[typography.bodyMd, s.muted]}>No supplier bills recorded yet.</Text>
      ) : (
        bills.slice(0, 15).map((bill) => (
          <View key={bill.id} style={s.card}>
            <View style={s.rowLine}>
              <View style={{ flex: 1 }}>
                <Text style={[typography.titleMd, { color: c.onSurface }]}>{bill.bill_number} · {supplierName(bill.supplier_id)}</Text>
                <Text style={[typography.bodySm, s.muted]}>
                  {bill.description ? `${bill.description} · ` : ''}{bill.status}
                  {bill.due_date ? ` · due ${new Date(bill.due_date).toLocaleDateString()}` : ''}
                </Text>
              </View>
              <Text style={[typography.labelLg, { color: bill.balance_minor > 0 ? c.error : c.onSurface, fontVariant: ['tabular-nums'] }]}>
                {bill.balance_minor > 0 ? `${formatNaira(bill.balance_minor / 100)} due` : 'Settled'}
              </Text>
            </View>
            {bill.balance_minor > 0 ? (
              payingBillId === bill.id ? (
                <>
                  <TextInput
                    value={payAmount}
                    onChangeText={(v) => setPayAmount(sanitizeDecimalText(v))}
                    placeholder={`Amount (NGN) — blank pays full ${formatNaira(bill.balance_minor / 100)}`}
                    placeholderTextColor={c.outline}
                    keyboardType="decimal-pad"
                    style={s.input}
                    accessibilityLabel="Bill payment amount"
                  />
                  <View style={s.chips}>{methodChips}</View>
                  <TouchableOpacity disabled={busy} onPress={() => submitBillPayment(bill)} style={s.saveBtn} accessibilityRole="button">
                    <Text style={[typography.labelMd, { color: c.onPrimaryContainer }]}>{busy ? 'Paying…' : 'Pay bill'}</Text>
                  </TouchableOpacity>
                </>
              ) : (
                <TouchableOpacity
                  onPress={() => { setPayingBillId(bill.id); setPayAmount(''); }}
                  style={[s.payBtn, { alignSelf: 'flex-start' }]}
                  accessibilityRole="button"
                >
                  <Text style={[typography.labelMd, { color: c.primary }]}>Pay</Text>
                </TouchableOpacity>
              )
            ) : null}
            {bill.status === 'voided' ? (
              <Text style={[typography.bodySm, s.muted]}>Voided</Text>
            ) : voidingBillId === bill.id ? (
              <>
                <Text style={[typography.bodySm, s.muted]}>
                  Voiding cancels this bill{bill.payments.length ? ' and reverses its payments' : ''}. This cannot be undone.
                </Text>
                <TextInput value={voidBillReason} onChangeText={setVoidBillReason} placeholder="Reason (required)" placeholderTextColor={c.outline}
                  style={s.input} accessibilityLabel="Void bill reason" />
                <View style={s.actionRow}>
                  <TouchableOpacity disabled={busy} onPress={() => submitVoidBill(bill)} style={s.confirmDanger} accessibilityRole="button">
                    <Text style={[typography.labelMd, { color: '#FFFFFF' }]}>{busy ? 'Voiding…' : 'Confirm void'}</Text>
                  </TouchableOpacity>
                  <TouchableOpacity onPress={() => setVoidingBillId(null)} style={[s.payBtn, { borderColor: c.divider }]} accessibilityRole="button">
                    <Text style={[typography.labelMd, { color: c.onSurface }]}>Cancel</Text>
                  </TouchableOpacity>
                </View>
              </>
            ) : (
              <TouchableOpacity
                onPress={() => { setVoidingBillId(bill.id); setVoidBillReason(''); setError(''); }}
                style={[s.dangerBtn, { alignSelf: 'flex-start' }]}
                accessibilityRole="button"
              >
                <Text style={[typography.labelMd, { color: c.error }]}>Void bill</Text>
              </TouchableOpacity>
            )}
          </View>
        ))
      )}
    </View>
  );
};

/**
 * Customers panel — a component inside the Debt Ledger screen (Owed to me
 * segment), not a separate screen.
 *
 * Directory, balance and statement are the trade plugs
 * (`GET/POST/PATCH /customers`, `…/balance`, `…/statement`). Opening a customer
 * expands their balance and recent statement entries inline; nothing here
 * invents figures — the running balance is the server's. A customer who still
 * owes gets their outstanding sales listed here with a record-payment form
 * (`POST /sales/{id}/payments`, the same plug the POS recent-sales panel uses),
 * so collecting a debt does not mean hunting the sale down in the POS first.
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { ActivityIndicator, Alert, StyleSheet, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { MaterialIcons } from '@expo/vector-icons';
import { typography, useTradeFairColors } from '@theme';
import { formatNaira } from '@utils/format';
import { parseDecimalText, sanitizeDecimalText, sanitizePhoneText } from '@utils/input';
import { apiService } from '../../services/api';
import { newReference } from '../../utils/reference';
import type { Customer, CustomerBalance, CustomerStatement, PaymentMethod, TradeSale } from '../../services/api';

function makeStyles(c: ReturnType<typeof useTradeFairColors>) {
  return StyleSheet.create({
    card: { backgroundColor: c.subtle, borderWidth: 1, borderColor: c.divider, borderRadius: 14, padding: 14, gap: 4 },
    detail: { borderTopWidth: StyleSheet.hairlineWidth, borderColor: c.divider, paddingTop: 10, marginTop: 6, gap: 4 },
    input: { borderWidth: 1, borderColor: c.divider, borderRadius: 10, padding: 12, fontSize: 15, color: c.onSurface, backgroundColor: c.field },
    addBtn: { backgroundColor: c.primaryContainer, borderRadius: 9, padding: 12, alignItems: 'center' },
    muted: { color: c.onSurfaceVariant },
    error: { color: c.error },
    center: { alignItems: 'center', paddingVertical: 16 },
    entryRow: { flexDirection: 'row', justifyContent: 'space-between', gap: 8 },
    smallBtn: { borderWidth: 1, borderColor: c.primary, borderRadius: 8, paddingHorizontal: 12, paddingVertical: 7 },
    saveBtn: { backgroundColor: c.primaryContainer, borderRadius: 9, padding: 12, alignItems: 'center' },
    chips: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
    chip: { borderWidth: 1, borderRadius: 18, paddingHorizontal: 12, paddingVertical: 7 },
    ok: { color: c.primary },
  });
}

export const CustomersPanel: React.FC<{ businessId: string }> = ({ businessId }) => {
  const c = useTradeFairColors();
  const s = useMemo(() => makeStyles(c), [c]);
  const [customers, setCustomers] = useState<Customer[] | null>(null);
  const [error, setError] = useState('');
  const [name, setName] = useState('');
  const [phone, setPhone] = useState('');
  const [busy, setBusy] = useState(false);
  const [openId, setOpenId] = useState<string | null>(null);
  const [balances, setBalances] = useState<Record<string, CustomerBalance>>({});
  const [statements, setStatements] = useState<Record<string, CustomerStatement>>({});
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editName, setEditName] = useState('');
  const [editPhone, setEditPhone] = useState('');
  const [editEmail, setEditEmail] = useState('');
  const [editAddress, setEditAddress] = useState('');
  const [savingEdit, setSavingEdit] = useState(false);
  const [salesByCustomer, setSalesByCustomer] = useState<Record<string, TradeSale[]>>({});
  const [payingSaleId, setPayingSaleId] = useState<string | null>(null);
  const [payAmount, setPayAmount] = useState('');
  const [payMethod, setPayMethod] = useState<PaymentMethod>('cash');
  const [payBusy, setPayBusy] = useState(false);
  const [collectNote, setCollectNote] = useState('');

  const load = useCallback(async () => {
    setError('');
    const res = await apiService.listCustomers(businessId);
    if (res.success && res.data) setCustomers(res.data);
    else setError(res.error ?? 'Could not load customers.');
  }, [businessId]);

  useEffect(() => {
    load();
  }, [load]);

  const add = async () => {
    if (name.trim().length < 1) {
      setError('Enter the customer name.');
      return;
    }
    setBusy(true);
    setError('');
    const outcome = await apiService.recordCustomer(businessId, {
      name: name.trim(),
      ...(phone.trim() ? { phone: phone.trim() } : {}),
      client_reference: newReference('customer'),
    }, name.trim());
    setBusy(false);
    if (outcome.state === 'rejected') {
      setError(outcome.error);
      return;
    }
    if (outcome.state === 'queued') {
      Alert.alert('Saved on this device', `${name.trim()} will be added to your customers automatically when you are back online.`);
    }
    setName('');
    setPhone('');
    await load();
  };

  const refreshCustomer = useCallback(async (customerId: string) => {
    const [bal, stmt, sales] = await Promise.all([
      apiService.customerBalance(businessId, customerId),
      apiService.customerStatement(businessId, customerId),
      apiService.listSales(businessId, { customer_id: customerId, limit: 100 }),
    ]);
    if (bal.success && bal.data) setBalances((prev) => ({ ...prev, [customerId]: bal.data as CustomerBalance }));
    if (stmt.success && stmt.data) setStatements((prev) => ({ ...prev, [customerId]: stmt.data as CustomerStatement }));
    if (sales.success && sales.data) setSalesByCustomer((prev) => ({ ...prev, [customerId]: sales.data as TradeSale[] }));
  }, [businessId]);

  const toggle = async (customer: Customer) => {
    if (openId === customer.id) {
      setOpenId(null);
      return;
    }
    setOpenId(customer.id);
    setCollectNote('');
    if (!balances[customer.id]) await refreshCustomer(customer.id);
  };

  const openEdit = (customer: Customer) => {
    setEditingId(customer.id);
    setEditName(customer.name);
    setEditPhone(customer.phone ?? '');
    setEditEmail(customer.email ?? '');
    setEditAddress(customer.address ?? '');
    setError('');
  };

  const saveEdit = async (customer: Customer) => {
    if (editName.trim().length < 1) {
      setError('Enter the customer name.');
      return;
    }
    setSavingEdit(true);
    setError('');
    const res = await apiService.updateCustomer(businessId, customer.id, {
      name: editName.trim(),
      phone: editPhone.trim() || null,
      email: editEmail.trim() || null,
      address: editAddress.trim() || null,
    });
    setSavingEdit(false);
    if (!res.success || !res.data) {
      setError(res.error ?? 'Could not save the customer.');
      return;
    }
    setEditingId(null);
    await load();
  };

  const minorOf = (text: string) => {
    const minor = Math.round((parseDecimalText(text) ?? 0) * 100);
    return Number.isFinite(minor) && minor > 0 ? minor : null;
  };

  const recordPayment = async (customerId: string, sale: TradeSale) => {
    const minor = minorOf(payAmount) ?? sale.balance_minor;
    if (minor > sale.balance_minor) {
      setError(`That is more than the ${formatNaira(sale.balance_minor / 100)} still owed on ${sale.receipt_number}.`);
      return;
    }
    setPayBusy(true);
    setError('');
    setCollectNote('');
    const res = await apiService.recordSalePayment(businessId, sale.id, { amount_minor: minor, method: payMethod });
    setPayBusy(false);
    if (!res.success) {
      setError(res.error ?? 'Could not record that payment.');
      return;
    }
    setPayingSaleId(null);
    setPayAmount('');
    setCollectNote(`Payment of ${formatNaira(minor / 100)} recorded on ${sale.receipt_number}.`);
    await refreshCustomer(customerId);
  };

  return (
    <View style={{ gap: 12 }}>
      <Text style={[typography.titleMd, { color: c.onSurface }]}>Customers</Text>
      {!!error ? <Text style={s.error}>{error}</Text> : null}

      <View style={s.card}>
        <Text style={[typography.labelMd, { color: c.onSurface }]}>Add a customer</Text>
        <TextInput
          value={name}
          onChangeText={setName}
          placeholder="Customer name"
          placeholderTextColor={c.outline}
          style={s.input}
          accessibilityLabel="Customer name"
        />
        <TextInput
          value={phone}
          onChangeText={(v) => setPhone(sanitizePhoneText(v))}
          placeholder="Phone (optional)"
          placeholderTextColor={c.outline}
          keyboardType="phone-pad"
          style={s.input}
          accessibilityLabel="Customer phone"
        />
        <TouchableOpacity disabled={busy} onPress={add} style={s.addBtn} accessibilityRole="button">
          <Text style={[typography.labelMd, { color: c.onPrimaryContainer }]}>{busy ? 'Adding…' : 'Add customer'}</Text>
        </TouchableOpacity>
      </View>

      {customers === null ? (
        <View style={s.center}><ActivityIndicator color={c.primary} /></View>
      ) : customers.length === 0 ? (
        <Text style={[typography.bodyMd, s.muted]}>No customers recorded yet.</Text>
      ) : (
        customers.map((customer) => {
          const open = openId === customer.id;
          const balance = balances[customer.id];
          const statement = statements[customer.id];
          const entries = statement ? [...statement.entries].slice(-8).reverse() : [];
          const outstandingSales = (salesByCustomer[customer.id] ?? []).filter(
            (sale) => sale.balance_minor > 0 && sale.status !== 'voided',
          );
          return (
            <View key={customer.id} style={s.card}>
              <TouchableOpacity accessibilityRole="button" accessibilityState={{ expanded: open }} onPress={() => toggle(customer)}>
                <View style={{ flexDirection: 'row', alignItems: 'center', gap: 10 }}>
                  <View style={{ flex: 1, gap: 2 }}>
                    <Text style={[typography.titleMd, { color: c.onSurface }]}>{customer.name}</Text>
                    <Text style={[typography.bodySm, s.muted]}>{customer.phone || 'No phone recorded'}</Text>
                  </View>
                  <MaterialIcons name={open ? 'expand-less' : 'expand-more'} size={22} color={c.onSurfaceVariant} />
                </View>
              </TouchableOpacity>
              {open ? (
                balance ? (
                  <View style={s.detail}>
                    <Text style={[typography.labelLg, { color: balance.outstanding_minor > 0 ? c.error : c.onSurface }]}>
                      {balance.outstanding_minor > 0
                        ? `${formatNaira(balance.outstanding_minor / 100)} outstanding`
                        : 'Nothing outstanding'}
                    </Text>
                    <Text style={s.muted}>
                      {balance.invoices} invoices · invoiced {formatNaira(balance.invoiced_minor / 100)} · received {formatNaira(balance.received_minor / 100)}
                    </Text>
                    {entries.map((entry, i) => (
                      <View key={i} style={s.entryRow}>
                        <Text style={{ flex: 1, color: c.onSurfaceVariant }}>
                          {entry.type} · {entry.reference} · {new Date(entry.at).toLocaleDateString()}
                        </Text>
                        <Text style={{ color: c.onSurface, fontVariant: ['tabular-nums'] }}>
                          {entry.debit_minor > 0 ? formatNaira(entry.debit_minor / 100) : `-${formatNaira(entry.credit_minor / 100)}`}
                        </Text>
                      </View>
                    ))}
                    {outstandingSales.length ? (
                      <>
                        <Text style={[typography.titleMd, { color: c.onSurface, marginTop: 8 }]}>Outstanding sales</Text>
                        {outstandingSales.map((sale) => (
                          <View key={sale.id} style={{ gap: 6 }}>
                            <View style={s.entryRow}>
                              <Text style={{ flex: 1, color: c.onSurface }}>
                                {sale.receipt_number} · {new Date(sale.occurred_at).toLocaleDateString()}
                              </Text>
                              <Text style={{ color: c.error, fontVariant: ['tabular-nums'] }}>
                                {formatNaira(sale.balance_minor / 100)} owed
                              </Text>
                            </View>
                            {payingSaleId === sale.id ? (
                              <>
                                <TextInput
                                  value={payAmount}
                                  onChangeText={(v) => setPayAmount(sanitizeDecimalText(v))}
                                  placeholder={`Amount (NGN) — blank pays full ${formatNaira(sale.balance_minor / 100)}`}
                                  placeholderTextColor={c.outline}
                                  keyboardType="decimal-pad"
                                  style={s.input}
                                  accessibilityLabel="Payment amount"
                                />
                                <View style={s.chips}>
                                  {(['cash', 'transfer', 'card'] as PaymentMethod[]).map((m) => (
                                    <TouchableOpacity
                                      key={m}
                                      onPress={() => setPayMethod(m)}
                                      accessibilityRole="button"
                                      accessibilityState={{ selected: payMethod === m }}
                                      style={[s.chip, { borderColor: payMethod === m ? c.primary : c.divider, backgroundColor: payMethod === m ? c.primaryContainer : c.surface }]}
                                    >
                                      <Text style={[typography.labelMd, { color: payMethod === m ? c.onPrimaryContainer : c.onSurface }]}>{m === 'card' ? 'POS' : m}</Text>
                                    </TouchableOpacity>
                                  ))}
                                </View>
                                <TouchableOpacity disabled={payBusy} onPress={() => recordPayment(customer.id, sale)} style={s.saveBtn} accessibilityRole="button">
                                  <Text style={[typography.labelMd, { color: c.onPrimaryContainer }]}>{payBusy ? 'Recording…' : 'Record payment'}</Text>
                                </TouchableOpacity>
                              </>
                            ) : (
                              <TouchableOpacity
                                onPress={() => { setPayingSaleId(sale.id); setPayAmount(''); setCollectNote(''); }}
                                style={[s.smallBtn, { alignSelf: 'flex-start' }]}
                                accessibilityRole="button"
                              >
                                <Text style={[typography.labelMd, { color: c.primary }]}>Record payment</Text>
                              </TouchableOpacity>
                            )}
                          </View>
                        ))}
                      </>
                    ) : null}
                    {!!collectNote && <Text style={[typography.bodySm, s.ok]}>{collectNote}</Text>}
                    {editingId === customer.id ? (
                      <View style={{ gap: 8, marginTop: 8 }}>
                        <Text style={[typography.labelMd, { color: c.onSurface }]}>Edit customer</Text>
                        <TextInput value={editName} onChangeText={setEditName} placeholder="Customer name" placeholderTextColor={c.outline} style={s.input} accessibilityLabel="Edit customer name" />
                        <TextInput value={editPhone} onChangeText={(v) => setEditPhone(sanitizePhoneText(v))} placeholder="Phone" placeholderTextColor={c.outline} keyboardType="phone-pad" style={s.input} accessibilityLabel="Edit customer phone" />
                        <TextInput value={editEmail} onChangeText={setEditEmail} placeholder="Email (optional)" placeholderTextColor={c.outline} keyboardType="email-address" autoCapitalize="none" autoCorrect={false} autoComplete="email" textContentType="emailAddress" style={s.input} accessibilityLabel="Edit customer email" />
                        <TextInput value={editAddress} onChangeText={setEditAddress} placeholder="Address (optional)" placeholderTextColor={c.outline} style={s.input} accessibilityLabel="Edit customer address" />
                        <TouchableOpacity disabled={savingEdit} onPress={() => saveEdit(customer)} style={s.saveBtn} accessibilityRole="button">
                          <Text style={[typography.labelMd, { color: c.onPrimaryContainer }]}>{savingEdit ? 'Saving…' : 'Save changes'}</Text>
                        </TouchableOpacity>
                        <TouchableOpacity onPress={() => setEditingId(null)} style={[s.smallBtn, { alignSelf: 'flex-start' }]} accessibilityRole="button">
                          <Text style={[typography.labelMd, { color: c.primary }]}>Cancel</Text>
                        </TouchableOpacity>
                      </View>
                    ) : (
                      <TouchableOpacity onPress={() => openEdit(customer)} style={[s.smallBtn, { alignSelf: 'flex-start', marginTop: 6 }]} accessibilityRole="button">
                        <Text style={[typography.labelMd, { color: c.primary }]}>Edit customer</Text>
                      </TouchableOpacity>
                    )}
                  </View>
                ) : (
                  <View style={[s.detail, { alignItems: 'flex-start' }]}>
                    <ActivityIndicator color={c.primary} />
                  </View>
                )
              ) : null}
            </View>
          );
        })
      )}
    </View>
  );
};

/**
 * Customers panel — a component inside the Debt Ledger screen (Owed to me
 * segment), not a separate screen.
 *
 * Directory, balance and statement are the trade plugs
 * (`GET/POST /customers`, `…/balance`, `…/statement`). Opening a customer
 * expands their balance and recent statement entries inline; nothing here
 * invents figures — the running balance is the server's.
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { ActivityIndicator, StyleSheet, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { MaterialIcons } from '@expo/vector-icons';
import { typography, useTradeFairColors } from '@theme';
import { formatNaira } from '@utils/format';
import { apiService } from '../../services/api';
import type { Customer, CustomerBalance, CustomerStatement } from '../../services/api';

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
    const res = await apiService.createCustomer(businessId, {
      name: name.trim(),
      ...(phone.trim() ? { phone: phone.trim() } : {}),
    });
    setBusy(false);
    if (!res.success || !res.data) {
      setError(res.error ?? 'Could not add the customer.');
      return;
    }
    setName('');
    setPhone('');
    await load();
  };

  const toggle = async (customer: Customer) => {
    if (openId === customer.id) {
      setOpenId(null);
      return;
    }
    setOpenId(customer.id);
    if (!balances[customer.id]) {
      const [bal, stmt] = await Promise.all([
        apiService.customerBalance(businessId, customer.id),
        apiService.customerStatement(businessId, customer.id),
      ]);
      if (bal.success && bal.data) setBalances((prev) => ({ ...prev, [customer.id]: bal.data as CustomerBalance }));
      if (stmt.success && stmt.data) setStatements((prev) => ({ ...prev, [customer.id]: stmt.data as CustomerStatement }));
    }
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
          onChangeText={setPhone}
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
          return (
            <TouchableOpacity key={customer.id} style={s.card} accessibilityRole="button" accessibilityState={{ expanded: open }} onPress={() => toggle(customer)}>
              <View style={{ flexDirection: 'row', alignItems: 'center', gap: 10 }}>
                <View style={{ flex: 1, gap: 2 }}>
                  <Text style={[typography.titleMd, { color: c.onSurface }]}>{customer.name}</Text>
                  <Text style={[typography.bodySm, s.muted]}>{customer.phone || 'No phone recorded'}</Text>
                </View>
                <MaterialIcons name={open ? 'expand-less' : 'expand-more'} size={22} color={c.onSurfaceVariant} />
              </View>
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
                  </View>
                ) : (
                  <View style={[s.detail, { alignItems: 'flex-start' }]}>
                    <ActivityIndicator color={c.primary} />
                  </View>
                )
              ) : null}
            </TouchableOpacity>
          );
        })
      )}
    </View>
  );
};

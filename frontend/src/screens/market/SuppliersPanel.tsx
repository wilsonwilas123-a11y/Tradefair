/**
 * Suppliers panel (Stitch #28) — a component inside the Debt Ledger screen,
 * not a separate screen. Money owed *to* suppliers belongs next to money
 * owed *by customers* in the same ledger.
 *
 * Real data only: supplier directory (add/edit via `POST/PATCH /suppliers`),
 * per-supplier payable, and payables aging. Quote/RFQ actions from the mockup
 * have no backend and are omitted.
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { ActivityIndicator, Alert, StyleSheet, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { MaterialIcons } from '@expo/vector-icons';
import { typography, useTradeFairColors } from '@theme';
import { formatNaira } from '@utils/format';
import { sanitizePhoneText } from '@utils/input';
import { apiService } from '../../services/api';
import { newReference } from '../../utils/reference';
import type { PayablesAging, Supplier, SupplierPayable } from '../../services/api';

function makeStyles(c: ReturnType<typeof useTradeFairColors>) {
  return StyleSheet.create({
    card: { backgroundColor: c.subtle, borderWidth: 1, borderColor: c.divider, borderRadius: 14, padding: 14, gap: 4 },
    detail: { borderTopWidth: StyleSheet.hairlineWidth, borderColor: c.divider, paddingTop: 10, marginTop: 6, gap: 3 },
    input: { borderWidth: 1, borderRadius: 10, padding: 12, fontSize: 15 },
    addBtn: { borderRadius: 9, padding: 12, alignItems: 'center' },
    muted: { color: c.onSurfaceVariant },
    error: { color: c.error },
    center: { alignItems: 'center', paddingVertical: 16 },
    smallBtn: { borderWidth: 1, borderColor: c.primary, borderRadius: 8, paddingHorizontal: 12, paddingVertical: 7 },
  });
}

export const SuppliersPanel: React.FC<{ businessId: string }> = ({ businessId }) => {
  const c = useTradeFairColors();
  const s = useMemo(() => makeStyles(c), [c]);
  const [suppliers, setSuppliers] = useState<Supplier[] | null>(null);
  const [owing, setOwing] = useState<Record<string, number>>({});
  const [aging, setAging] = useState<PayablesAging | null>(null);
  const [error, setError] = useState('');
  const [openId, setOpenId] = useState<string | null>(null);
  const [newName, setNewName] = useState('');
  const [newPhone, setNewPhone] = useState('');
  const [newCategory, setNewCategory] = useState('');
  const [addingSupplier, setAddingSupplier] = useState(false);
  const [details, setDetails] = useState<Record<string, SupplierPayable>>({});
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editName, setEditName] = useState('');
  const [editPhone, setEditPhone] = useState('');
  const [editEmail, setEditEmail] = useState('');
  const [editContact, setEditContact] = useState('');
  const [editCategory, setEditCategory] = useState('');
  const [savingEdit, setSavingEdit] = useState(false);

  const load = useCallback(async () => {
    setError('');
    const [list, debts, agingRes] = await Promise.all([
      apiService.listSuppliers(businessId),
      apiService.getDebts(businessId),
      apiService.payablesAging(businessId),
    ]);
    if (list.success && list.data) setSuppliers(list.data);
    else setError(list.error ?? 'Could not load suppliers.');
    if (debts.success && debts.data) {
      setOwing(Object.fromEntries(debts.data.payables.map((p) => [p.supplier_id, p.outstanding_minor])));
    }
    if (agingRes.success && agingRes.data) setAging(agingRes.data);
  }, [businessId]);

  useEffect(() => {
    load();
  }, [load]);

  const toggle = async (supplier: Supplier) => {
    if (openId === supplier.id) {
      setOpenId(null);
      return;
    }
    setOpenId(supplier.id);
    if (!details[supplier.id]) {
      const res = await apiService.supplierPayable(businessId, supplier.id);
      if (res.success && res.data) setDetails((prev) => ({ ...prev, [supplier.id]: res.data as SupplierPayable }));
    }
  };

  const openEdit = (supplier: Supplier) => {
    setEditingId(supplier.id);
    setEditName(supplier.name);
    setEditPhone(supplier.phone ?? '');
    setEditEmail(supplier.email ?? '');
    setEditContact(supplier.contact_name ?? '');
    setEditCategory(supplier.category ?? '');
    setError('');
  };

  const saveEdit = async (supplier: Supplier) => {
    if (editName.trim().length < 1) {
      setError('Enter the supplier name.');
      return;
    }
    setSavingEdit(true);
    setError('');
    const res = await apiService.updateSupplier(businessId, supplier.id, {
      name: editName.trim(),
      phone: editPhone.trim() || null,
      email: editEmail.trim() || null,
      contact_name: editContact.trim() || null,
      category: editCategory.trim() || null,
    });
    setSavingEdit(false);
    if (!res.success || !res.data) {
      setError(res.error ?? 'Could not save the supplier.');
      return;
    }
    setEditingId(null);
    await load();
  };

  const addSupplier = async () => {
    if (newName.trim().length < 1) {
      setError('Enter the supplier name.');
      return;
    }
    setAddingSupplier(true);
    setError('');
    const outcome = await apiService.recordSupplier(businessId, {
      name: newName.trim(),
      ...(newPhone.trim() ? { phone: newPhone.trim() } : {}),
      ...(newCategory.trim() ? { category: newCategory.trim() } : {}),
      client_reference: newReference('supplier'),
    }, newName.trim());
    setAddingSupplier(false);
    if (outcome.state === 'rejected') {
      setError(outcome.error);
      return;
    }
    if (outcome.state === 'queued') {
      Alert.alert('Saved on this device', `${newName.trim()} will be added to your suppliers automatically when you are back online.`);
    }
    setNewName('');
    setNewPhone('');
    setNewCategory('');
    await load();
  };

  const overdueMinor = aging
    ? aging.buckets_minor['31_60'] + aging.buckets_minor['61_90'] + aging.buckets_minor['over_90']
    : null;

  return (
    <View style={{ gap: 12 }}>
      <View>
        <Text style={[typography.titleMd, { color: c.onSurface }]}>Suppliers you owe</Text>
        <Text style={[typography.bodySm, s.muted]}>
          {aging ? `${formatNaira(aging.total_minor / 100)} total payable` : '…'}
          {overdueMinor !== null ? ` · ${formatNaira(overdueMinor / 100)} overdue (31+ days)` : ''}
          {suppliers ? ` · ${suppliers.length} suppliers` : ''}
        </Text>
      </View>
      {!!error ? <Text style={s.error}>{error}</Text> : null}
      <View style={s.card}>
        <Text style={[typography.labelMd, { color: c.onSurface }]}>Add a supplier</Text>
        <TextInput value={newName} onChangeText={setNewName} placeholder="Supplier name" placeholderTextColor={c.outline}
          style={[s.input, { color: c.onSurface, backgroundColor: c.field, borderColor: c.divider }]} accessibilityLabel="Supplier name" />
        <TextInput value={newPhone} onChangeText={(v) => setNewPhone(sanitizePhoneText(v))} placeholder="Phone (optional)" placeholderTextColor={c.outline} keyboardType="phone-pad"
          style={[s.input, { color: c.onSurface, backgroundColor: c.field, borderColor: c.divider }]} accessibilityLabel="Supplier phone" />
        <TextInput value={newCategory} onChangeText={setNewCategory} placeholder="Category (optional)" placeholderTextColor={c.outline}
          style={[s.input, { color: c.onSurface, backgroundColor: c.field, borderColor: c.divider }]} accessibilityLabel="Supplier category" />
        <TouchableOpacity disabled={addingSupplier} onPress={addSupplier} style={[s.addBtn, { backgroundColor: c.primaryContainer }]} accessibilityRole="button">
          <Text style={[typography.labelMd, { color: c.onPrimaryContainer }]}>{addingSupplier ? 'Adding…' : 'Add supplier'}</Text>
        </TouchableOpacity>
      </View>
      {suppliers === null ? (
        <View style={s.center}><ActivityIndicator color={c.primary} /></View>
      ) : suppliers.length === 0 ? (
        <View style={s.card}>
          <Text style={[typography.bodyMd, s.muted]}>No suppliers recorded yet.</Text>
        </View>
      ) : (
        suppliers.map((supplier) => {
          const owed = owing[supplier.id] ?? 0;
          const detail = details[supplier.id];
          const open = openId === supplier.id;
          return (
            <View key={supplier.id} style={s.card}>
              <TouchableOpacity accessibilityRole="button" accessibilityState={{ expanded: open }} onPress={() => toggle(supplier)}>
              <View style={{ flexDirection: 'row', alignItems: 'center', gap: 10 }}>
                <View style={{ flex: 1, gap: 2 }}>
                  <Text style={[typography.titleMd, { color: c.onSurface }]}>{supplier.name}</Text>
                  <Text style={[typography.bodySm, s.muted]}>
                    {[supplier.category, supplier.contact_name, supplier.phone].filter(Boolean).join(' · ') || 'No contact details'}
                  </Text>
                </View>
                <Text style={[typography.labelLg, { color: owed > 0 ? c.error : c.onSurface, fontVariant: ['tabular-nums'] }]}>
                  {owed > 0 ? formatNaira(owed / 100) : 'Nothing owing'}
                </Text>
                <MaterialIcons name={open ? 'expand-less' : 'expand-more'} size={22} color={c.onSurfaceVariant} />
              </View>
              </TouchableOpacity>
              {open ? (
                detail ? (
                  <View style={s.detail}>
                    <Text style={s.muted}>{detail.bills} bill{detail.bills === 1 ? '' : 's'} · billed {formatNaira(detail.billed_minor / 100)}</Text>
                    <Text style={s.muted}>Paid {formatNaira(detail.paid_minor / 100)} · outstanding {formatNaira(detail.outstanding_minor / 100)}</Text>
                    {editingId === supplier.id ? (
                      <View style={{ gap: 8, marginTop: 8 }}>
                        <Text style={[typography.labelMd, { color: c.onSurface }]}>Edit supplier</Text>
                        <TextInput value={editName} onChangeText={setEditName} placeholder="Supplier name" placeholderTextColor={c.outline}
                          style={[s.input, { color: c.onSurface, backgroundColor: c.field, borderColor: c.divider }]} accessibilityLabel="Edit supplier name" />
                        <TextInput value={editPhone} onChangeText={(v) => setEditPhone(sanitizePhoneText(v))} placeholder="Phone" placeholderTextColor={c.outline} keyboardType="phone-pad"
                          style={[s.input, { color: c.onSurface, backgroundColor: c.field, borderColor: c.divider }]} accessibilityLabel="Edit supplier phone" />
                        <TextInput value={editEmail} onChangeText={setEditEmail} placeholder="Email (optional)" placeholderTextColor={c.outline} keyboardType="email-address" autoCapitalize="none" autoCorrect={false} autoComplete="email" textContentType="emailAddress"
                          style={[s.input, { color: c.onSurface, backgroundColor: c.field, borderColor: c.divider }]} accessibilityLabel="Edit supplier email" />
                        <TextInput value={editContact} onChangeText={setEditContact} placeholder="Contact name (optional)" placeholderTextColor={c.outline}
                          style={[s.input, { color: c.onSurface, backgroundColor: c.field, borderColor: c.divider }]} accessibilityLabel="Edit supplier contact name" />
                        <TextInput value={editCategory} onChangeText={setEditCategory} placeholder="Category (optional)" placeholderTextColor={c.outline}
                          style={[s.input, { color: c.onSurface, backgroundColor: c.field, borderColor: c.divider }]} accessibilityLabel="Edit supplier category" />
                        <TouchableOpacity disabled={savingEdit} onPress={() => saveEdit(supplier)} style={[s.addBtn, { backgroundColor: c.primaryContainer }]} accessibilityRole="button">
                          <Text style={[typography.labelMd, { color: c.onPrimaryContainer }]}>{savingEdit ? 'Saving…' : 'Save changes'}</Text>
                        </TouchableOpacity>
                        <TouchableOpacity onPress={() => setEditingId(null)} style={[s.smallBtn, { alignSelf: 'flex-start' }]} accessibilityRole="button">
                          <Text style={[typography.labelMd, { color: c.primary }]}>Cancel</Text>
                        </TouchableOpacity>
                      </View>
                    ) : (
                      <TouchableOpacity onPress={() => openEdit(supplier)} style={[s.smallBtn, { alignSelf: 'flex-start', marginTop: 6 }]} accessibilityRole="button">
                        <Text style={[typography.labelMd, { color: c.primary }]}>Edit supplier</Text>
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
      {aging && aging.bills.length ? (
        <View style={s.card}>
          <Text style={[typography.titleMd, { color: c.onSurface }]}>Oldest supplier bills</Text>
          {aging.bills.slice(0, 5).map((bill) => (
            <View key={bill.bill_number} style={{ flexDirection: 'row', justifyContent: 'space-between', gap: 8 }}>
              <Text style={{ flex: 1, color: c.onSurface }}>
                {bill.bill_number} · {bill.supplier ?? 'Supplier'}
              </Text>
              <Text style={{ color: bill.days_overdue > 0 ? c.error : c.onSurface, fontVariant: ['tabular-nums'] }}>
                {formatNaira(bill.outstanding_minor / 100)}{bill.days_overdue > 0 ? ` · ${bill.days_overdue}d overdue` : ''}
              </Text>
            </View>
          ))}
        </View>
      ) : null}
      <Text style={[typography.bodySm, s.muted]}>
        Quotes and purchase requests are not on the backend yet — this shows your supplier
        directory and what you owe them.
      </Text>
    </View>
  );
};

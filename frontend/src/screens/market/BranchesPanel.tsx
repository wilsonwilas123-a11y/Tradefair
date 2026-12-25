/**
 * Branches panel — a component at the foot of Storefront settings, not a
 * separate screen.
 *
 * Lists the business's branches (`GET /businesses/{id}/branches`; a
 * branch-pinned staff account only ever sees its own branch, which the list
 * simply reflects) and adds new ones (`POST`, needs the manage-business
 * permission the backend enforces). Setup creates the head-office branch;
 * this is where the second shop gets added.
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { ActivityIndicator, StyleSheet, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { MaterialIcons } from '@expo/vector-icons';
import { typography, useTradeFairColors } from '@theme';
import { apiService } from '../../services/api';
import { sanitizePhoneText } from '@utils/input';
import type { Branch } from '../../services/api';

function makeStyles(c: ReturnType<typeof useTradeFairColors>) {
  return StyleSheet.create({
    card: { backgroundColor: c.subtle, borderWidth: 1, borderColor: c.divider, borderRadius: 14, padding: 14, gap: 4 },
    input: { borderWidth: 1, borderColor: c.divider, borderRadius: 10, padding: 12, fontSize: 15, color: c.onSurface, backgroundColor: c.field },
    addBtn: { backgroundColor: c.primaryContainer, borderRadius: 9, padding: 12, alignItems: 'center' },
    muted: { color: c.onSurfaceVariant },
    error: { color: c.error },
    ok: { color: c.primary },
    center: { alignItems: 'center', paddingVertical: 16 },
    badge: { backgroundColor: c.primaryContainer, borderRadius: 999, paddingHorizontal: 9, paddingVertical: 3 },
  });
}

export const BranchesPanel: React.FC<{ businessId: string }> = ({ businessId }) => {
  const c = useTradeFairColors();
  const s = useMemo(() => makeStyles(c), [c]);
  const [branches, setBranches] = useState<Branch[] | null>(null);
  const [error, setError] = useState('');
  const [note, setNote] = useState('');
  const [name, setName] = useState('');
  const [city, setCity] = useState('');
  const [state, setState] = useState('');
  const [phone, setPhone] = useState('');
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setError('');
    const res = await apiService.listBranches(businessId);
    if (res.success && res.data) setBranches(res.data);
    else setError(res.error ?? 'Could not load branches.');
  }, [businessId]);

  useEffect(() => {
    load();
  }, [load]);

  const add = async () => {
    if (name.trim().length < 2) {
      setError('Enter a branch name (at least 2 characters).');
      return;
    }
    setBusy(true);
    setError('');
    setNote('');
    const res = await apiService.createBranch(businessId, {
      name: name.trim(),
      ...(city.trim() ? { city: city.trim() } : {}),
      ...(state.trim() ? { state: state.trim() } : {}),
      ...(phone.trim() ? { phone: phone.trim() } : {}),
    });
    setBusy(false);
    if (!res.success || !res.data) {
      setError(res.status === 403
        ? 'Adding a branch needs the manage-business permission.'
        : (res.error ?? 'Could not add the branch.'));
      return;
    }
    setName('');
    setCity('');
    setState('');
    setPhone('');
    setNote(`${res.data.name} added.`);
    await load();
  };

  return (
    <View style={{ gap: 12 }}>
      <Text style={[typography.titleMd, { color: c.onSurface }]}>Branches</Text>
      {!!error ? <Text style={s.error}>{error}</Text> : null}
      {!!note ? <Text style={[typography.bodySm, s.ok]}>{note}</Text> : null}

      {branches === null ? (
        <View style={s.center}><ActivityIndicator color={c.primary} /></View>
      ) : branches.length === 0 ? (
        <Text style={[typography.bodyMd, s.muted]}>No branches listed yet.</Text>
      ) : (
        branches.map((branch) => (
          <View key={branch.id} style={s.card}>
            <View style={{ flexDirection: 'row', alignItems: 'center', gap: 10 }}>
              <View style={{ flex: 1, gap: 2 }}>
                <Text style={[typography.titleMd, { color: c.onSurface }]}>{branch.name}</Text>
                <Text style={[typography.bodySm, s.muted]}>
                  {[branch.city, branch.state, branch.address, branch.phone].filter(Boolean).join(' · ') || 'No location recorded'}
                </Text>
              </View>
              {branch.is_headquarters ? (
                <View style={s.badge}>
                  <Text style={[typography.labelSm, { color: c.onPrimaryContainer }]}>Head office</Text>
                </View>
              ) : null}
            </View>
          </View>
        ))
      )}

      <View style={s.card}>
        <Text style={[typography.labelMd, { color: c.onSurface }]}>Add a branch</Text>
        <TextInput value={name} onChangeText={setName} placeholder="Branch name (e.g. Main market shop)" placeholderTextColor={c.outline}
          style={s.input} accessibilityLabel="Branch name" />
        <TextInput value={city} onChangeText={setCity} placeholder="City (optional)" placeholderTextColor={c.outline}
          style={s.input} accessibilityLabel="Branch city" />
        <TextInput value={state} onChangeText={setState} placeholder="State (optional)" placeholderTextColor={c.outline}
          style={s.input} accessibilityLabel="Branch state" />
        <TextInput value={phone} onChangeText={(v) => setPhone(sanitizePhoneText(v))} placeholder="Phone (optional)" placeholderTextColor={c.outline} keyboardType="phone-pad"
          style={s.input} accessibilityLabel="Branch phone" />
        <TouchableOpacity disabled={busy} onPress={add} style={s.addBtn} accessibilityRole="button">
          <Text style={[typography.labelMd, { color: c.onPrimaryContainer }]}>{busy ? 'Adding…' : 'Add branch'}</Text>
        </TouchableOpacity>
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: 6 }}>
          <MaterialIcons name="info-outline" size={15} color={c.onSurfaceVariant} />
          <Text style={[typography.bodySm, s.muted, { flex: 1 }]}>
            Staff pinned to a branch only see their own branch here.
          </Text>
        </View>
      </View>
    </View>
  );
};

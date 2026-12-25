/**
 * Recent sales panel — a component at the foot of the POS screen, not a
 * separate screen. Today's recorded sales (`GET /sales` for the Lagos day),
 * expandable to the sale's own items and payments (`GET /sales/{id}`).
 * Queued-offline sales made on this device are not listed here (the server
 * does not have them yet); the POS completion alert already says so.
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { ActivityIndicator, StyleSheet, Text, TextInput, TouchableOpacity, View } from 'react-native';
import type { NavigationProp } from '@react-navigation/native';
import { typography, useTradeFairColors } from '@theme';
import { formatNaira } from '@utils/format';
import { apiService } from '../../services/api';
import type { PaymentMethod, TradeSale } from '../../services/api';

const todayLagos = () => new Date().toLocaleDateString('en-CA', { timeZone: 'Africa/Lagos' });

function makeStyles(c: ReturnType<typeof useTradeFairColors>) {
  return StyleSheet.create({
    card: { backgroundColor: c.subtle, borderWidth: 1, borderColor: c.divider, borderRadius: 14, padding: 14, gap: 4 },
    detail: { borderTopWidth: StyleSheet.hairlineWidth, borderColor: c.divider, paddingTop: 10, marginTop: 6, gap: 3 },
    muted: { color: c.onSurfaceVariant },
    error: { color: c.error },
    center: { alignItems: 'center', paddingVertical: 16 },
    rowLine: { flexDirection: 'row', justifyContent: 'space-between', gap: 8 },
    input: { borderWidth: 1, borderRadius: 10, padding: 12, fontSize: 15 },
    payChip: { borderWidth: 1, borderRadius: 18, paddingHorizontal: 12, paddingVertical: 7 },
    payBtn: { borderRadius: 9, padding: 12, alignItems: 'center' },
  });
}

export const RecentSalesPanel: React.FC<{ businessId: string; navigation?: NavigationProp<any> }> = ({ businessId, navigation }) => {
  const c = useTradeFairColors();
  const s = useMemo(() => makeStyles(c), [c]);
  const [sales, setSales] = useState<TradeSale[] | null>(null);
  const [error, setError] = useState('');
  const [openId, setOpenId] = useState<string | null>(null);
  const [details, setDetails] = useState<Record<string, TradeSale>>({});
  const [payAmount, setPayAmount] = useState('');
  const [payMethod, setPayMethod] = useState<PaymentMethod>('cash');
  const [payBusy, setPayBusy] = useState(false);
  const [payNote, setPayNote] = useState('');
  const [payError, setPayError] = useState('');

  const load = useCallback(async () => {
    setError('');
    const day = todayLagos();
    const res = await apiService.listSales(businessId, { date_from: day, date_to: day, limit: 30 });
    if (res.success && res.data) setSales(res.data);
    else setError(res.error ?? 'Could not load today\'s sales.');
  }, [businessId]);

  useEffect(() => {
    load();
    if (!navigation) return;
    const unsubscribe = navigation.addListener('focus', load);
    return unsubscribe;
  }, [load, navigation]);

  const toggle = async (sale: TradeSale) => {
    if (openId === sale.id) {
      setOpenId(null);
      return;
    }
    setOpenId(sale.id);
    if (!details[sale.id]) {
      const res = await apiService.getSale(businessId, sale.id);
      if (res.success && res.data) setDetails((prev) => ({ ...prev, [sale.id]: res.data as TradeSale }));
    }
  };

  const submitPayment = async (sale: TradeSale) => {
    const typed = Math.round((parseFloat(payAmount.replace(',', '.')) || 0) * 100);
    const minor = typed > 0 ? typed : sale.balance_minor;
    setPayBusy(true);
    setPayNote('');
    setPayError('');
    const res = await apiService.recordSalePayment(businessId, sale.id, { amount_minor: minor, method: payMethod });
    setPayBusy(false);
    if (res.success) {
      delete details[sale.id];
      setDetails({ ...details });
      setPayAmount('');
      setPayNote(`Payment of ${formatNaira(minor / 100)} recorded on ${sale.receipt_number}.`);
      await load();
    } else {
      setPayError(res.error ?? 'Could not record that payment.');
    }
  };

  return (
    <View style={{ gap: 10 }}>
      <Text style={[typography.titleMd, { color: c.onSurface }]}>Today&apos;s sales</Text>
      {!!error ? <Text style={s.error}>{error}</Text> : null}
      {sales === null ? (
        <View style={s.center}><ActivityIndicator color={c.primary} /></View>
      ) : sales.length === 0 ? (
        <Text style={[typography.bodyMd, s.muted]}>No sales recorded today yet.</Text>
      ) : (
        sales.map((sale) => {
          const open = openId === sale.id;
          const detail = details[sale.id] ?? sale;
          return (
            <TouchableOpacity key={sale.id} style={s.card} accessibilityRole="button" accessibilityState={{ expanded: open }} onPress={() => toggle(sale)}>
              <View style={s.rowLine}>
                <Text style={[typography.titleMd, { flex: 1, color: c.onSurface }]}>{sale.receipt_number}</Text>
                <Text style={[typography.labelLg, { color: c.onSurface, fontVariant: ['tabular-nums'] }]}>
                  {formatNaira(sale.total_minor / 100)}
                </Text>
              </View>
              <Text style={[typography.bodySm, s.muted]}>
                {new Date(sale.occurred_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
                {sale.customer_name ? ` · ${sale.customer_name}` : ''}
                {' · '}{sale.status}
                {sale.balance_minor > 0 ? ` · ${formatNaira(sale.balance_minor / 100)} still owed` : ' · fully paid'}
              </Text>
              {open ? (
                detail ? (
                  <View style={s.detail}>
                    {detail.items.map((item) => (
                      <View key={item.id} style={s.rowLine}>
                        <Text style={{ flex: 1, color: c.onSurfaceVariant }}>
                          {item.quantity} × {item.description}
                        </Text>
                        <Text style={{ color: c.onSurface }}>{formatNaira(item.line_total_minor / 100)}</Text>
                      </View>
                    ))}
                    {detail.payments.map((payment) => (
                      <Text key={payment.id} style={[typography.bodySm, s.muted]}>
                        Paid {formatNaira(payment.amount_minor / 100)} by {payment.method}
                        {payment.reference ? ` · ${payment.reference}` : ''}
                      </Text>
                    ))}
                    {detail.balance_minor > 0 ? (
                      <>
                        <Text style={[typography.bodySm, { color: c.error }]}>
                          Still owed {formatNaira(detail.balance_minor / 100)}
                        </Text>
                        {!!payNote && <Text style={[typography.bodySm, { color: c.primary }]}>{payNote}</Text>}
                        {!!payError && <Text style={[typography.bodySm, { color: c.error }]}>{payError}</Text>}
                        <TextInput
                          value={payAmount}
                          onChangeText={setPayAmount}
                          placeholder={`Amount (NGN) — blank pays full ${formatNaira(detail.balance_minor / 100)}`}
                          placeholderTextColor={c.outline}
                          keyboardType="decimal-pad"
                          style={[s.input, { color: c.onSurface, backgroundColor: c.field, borderColor: c.divider }]}
                          accessibilityLabel="Payment amount"
                        />
                        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
                          {(['cash', 'transfer', 'card'] as PaymentMethod[]).map((m) => (
                            <TouchableOpacity
                              key={m}
                              onPress={() => setPayMethod(m)}
                              accessibilityRole="button"
                              accessibilityState={{ selected: payMethod === m }}
                              style={[s.payChip, { borderColor: payMethod === m ? c.primary : c.divider, backgroundColor: payMethod === m ? c.primaryContainer : c.surface }]}
                            >
                              <Text style={[typography.labelMd, { color: payMethod === m ? c.onPrimaryContainer : c.onSurface }]}>{m === 'card' ? 'POS' : m}</Text>
                            </TouchableOpacity>
                          ))}
                        </View>
                        <TouchableOpacity disabled={payBusy} onPress={() => submitPayment(detail)} style={[s.payBtn, { backgroundColor: c.primaryContainer }]} accessibilityRole="button">
                          <Text style={[typography.labelMd, { color: c.onPrimaryContainer }]}>{payBusy ? 'Recording…' : 'Record payment'}</Text>
                        </TouchableOpacity>
                      </>
                    ) : null}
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

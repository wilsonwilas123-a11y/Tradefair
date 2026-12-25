/**
 * Recent sales panel — a component at the foot of the POS screen, not a
 * separate screen. Today's recorded sales (`GET /sales` for the Lagos day),
 * expandable to the sale's own items and payments (`GET /sales/{id}`).
 * Queued-offline sales made on this device are not listed here (the server
 * does not have them yet); the POS completion alert already says so.
 *
 * Corrections live here too, behind a reason form because the backend
 * requires one: refund a single payment (`…/payments/{id}/refund`) or void
 * the whole sale (`…/void`, stock restored, payments reversed). Who may do
 * either is the backend's permissions call (`sales:edit` / `sales:delete`);
 * a refusal is shown as the server worded it.
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { ActivityIndicator, StyleSheet, Text, TextInput, TouchableOpacity, View } from 'react-native';
import type { NavigationProp } from '@react-navigation/native';
import { typography, useTradeFairColors } from '@theme';
import { formatNaira } from '@utils/format';
import { parseDecimalText, sanitizeDecimalText } from '@utils/input';
import { apiService } from '../../services/api';
import type { PaymentMethod, TradeSale } from '../../services/api';

const todayLagos = () => new Date().toLocaleDateString('en-CA', { timeZone: 'Africa/Lagos' });

const minorOfText = (text: string) => {
  const minor = Math.round((parseDecimalText(text) ?? 0) * 100);
  return Number.isFinite(minor) && minor > 0 ? minor : null;
};

function makeStyles(c: ReturnType<typeof useTradeFairColors>) {
  return StyleSheet.create({
    card: { backgroundColor: c.subtle, borderWidth: 1, borderColor: c.divider, borderRadius: 14, padding: 14, gap: 4 },
    detail: { borderTopWidth: StyleSheet.hairlineWidth, borderColor: c.divider, paddingTop: 10, marginTop: 6, gap: 3 },
    muted: { color: c.onSurfaceVariant },
    error: { color: c.error },
    ok: { color: c.primary },
    center: { alignItems: 'center', paddingVertical: 16 },
    rowLine: { flexDirection: 'row', justifyContent: 'space-between', gap: 8 },
    input: { borderWidth: 1, borderRadius: 10, padding: 12, fontSize: 15 },
    payChip: { borderWidth: 1, borderRadius: 18, paddingHorizontal: 12, paddingVertical: 7 },
    payBtn: { borderRadius: 9, padding: 12, alignItems: 'center' },
    dangerBtn: { borderWidth: 1, borderColor: c.error, borderRadius: 8, paddingHorizontal: 12, paddingVertical: 7 },
    confirmDanger: { backgroundColor: c.error, borderRadius: 9, padding: 12, alignItems: 'center' },
    cancelBtn: { borderWidth: 1, borderColor: c.divider, borderRadius: 8, paddingHorizontal: 12, paddingVertical: 7 },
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
  const [voiding, setVoiding] = useState(false);
  const [voidReason, setVoidReason] = useState('');
  const [refundingId, setRefundingId] = useState<string | null>(null);
  const [refundAmount, setRefundAmount] = useState('');
  const [refundReason, setRefundReason] = useState('');
  const [actionBusy, setActionBusy] = useState(false);
  const [actionNote, setActionNote] = useState('');
  const [actionError, setActionError] = useState('');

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

  const refreshDetail = useCallback(async (saleId: string) => {
    const res = await apiService.getSale(businessId, saleId);
    if (res.success && res.data) setDetails((prev) => ({ ...prev, [saleId]: res.data as TradeSale }));
  }, [businessId]);

  const toggle = async (sale: TradeSale) => {
    setPayNote('');
    setPayError('');
    setActionNote('');
    setActionError('');
    setVoiding(false);
    setRefundingId(null);
    if (openId === sale.id) {
      setOpenId(null);
      return;
    }
    setOpenId(sale.id);
    if (!details[sale.id]) await refreshDetail(sale.id);
  };

  const submitPayment = async (sale: TradeSale) => {
    const typed = Math.round((parseDecimalText(payAmount) ?? 0) * 100);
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

  const reasonOk = (reason: string) => reason.trim().length >= 3;

  const submitVoid = async (sale: TradeSale) => {
    if (!reasonOk(voidReason)) {
      setActionError('Give a reason of at least 3 characters.');
      return;
    }
    setActionBusy(true);
    setActionError('');
    setActionNote('');
    const res = await apiService.voidSale(businessId, sale.id, {
      reason: voidReason.trim(),
      ...(sale.payments.length ? { payment_handling: 'issue_refund' as const } : {}),
    });
    setActionBusy(false);
    if (!res.success) {
      setActionError(res.error ?? 'Could not void this sale.');
      return;
    }
    setVoiding(false);
    setVoidReason('');
    setActionNote(`${sale.receipt_number} voided. Stock and payments were reversed.`);
    await Promise.all([refreshDetail(sale.id), load()]);
  };

  const submitRefund = async (sale: TradeSale, paymentId: string, paymentAmountMinor: number) => {
    if (!reasonOk(refundReason)) {
      setActionError('Give a reason of at least 3 characters.');
      return;
    }
    const minor = minorOfText(refundAmount) ?? paymentAmountMinor;
    if (minor > paymentAmountMinor) {
      setActionError(`That is more than the ${formatNaira(paymentAmountMinor / 100)} paid.`);
      return;
    }
    setActionBusy(true);
    setActionError('');
    setActionNote('');
    const res = await apiService.refundSalePayment(businessId, sale.id, paymentId, {
      amount_minor: minor,
      reason: refundReason.trim(),
    });
    setActionBusy(false);
    if (!res.success) {
      setActionError(res.error ?? 'Could not refund that payment.');
      return;
    }
    setRefundingId(null);
    setRefundAmount('');
    setRefundReason('');
    setActionNote(`Refunded ${formatNaira(minor / 100)} on ${sale.receipt_number}.`);
    await Promise.all([refreshDetail(sale.id), load()]);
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
          const voided = detail.status === 'voided';
          return (
            <View key={sale.id} style={s.card}>
              <TouchableOpacity accessibilityRole="button" accessibilityState={{ expanded: open }} onPress={() => toggle(sale)}>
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
                  {voided ? '' : sale.balance_minor > 0 ? ` · ${formatNaira(sale.balance_minor / 100)} still owed` : ' · fully paid'}
                </Text>
              </TouchableOpacity>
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
                    {!!actionNote && <Text style={[typography.bodySm, s.ok]}>{actionNote}</Text>}
                    {!!actionError && <Text style={[typography.bodySm, s.error]}>{actionError}</Text>}
                    {detail.payments.map((payment) => (
                      <View key={payment.id} style={{ gap: 6 }}>
                        <View style={s.rowLine}>
                          <Text style={[typography.bodySm, { flex: 1, color: c.onSurfaceVariant }]}>
                            Paid {formatNaira(payment.amount_minor / 100)} by {payment.method}
                            {payment.reference ? ` · ${payment.reference}` : ''}
                          </Text>
                          {!voided ? (
                            <TouchableOpacity
                              onPress={() => {
                                setRefundingId(payment.id);
                                setRefundAmount('');
                                setRefundReason('');
                                setActionError('');
                                setActionNote('');
                              }}
                              style={s.dangerBtn}
                              accessibilityRole="button"
                            >
                              <Text style={[typography.labelMd, { color: c.error }]}>Refund</Text>
                            </TouchableOpacity>
                          ) : null}
                        </View>
                        {refundingId === payment.id && !voided ? (
                          <>
                            <TextInput
                              value={refundAmount}
                              onChangeText={(v) => setRefundAmount(sanitizeDecimalText(v))}
                              placeholder={`Amount (NGN) — blank refunds full ${formatNaira(payment.amount_minor / 100)}`}
                              placeholderTextColor={c.outline}
                              keyboardType="decimal-pad"
                              style={[s.input, { color: c.onSurface, backgroundColor: c.field, borderColor: c.divider }]}
                              accessibilityLabel="Refund amount"
                            />
                            <TextInput
                              value={refundReason}
                              onChangeText={setRefundReason}
                              placeholder="Reason (required)"
                              placeholderTextColor={c.outline}
                              style={[s.input, { color: c.onSurface, backgroundColor: c.field, borderColor: c.divider }]}
                              accessibilityLabel="Refund reason"
                            />
                            <TouchableOpacity disabled={actionBusy} onPress={() => submitRefund(detail, payment.id, payment.amount_minor)} style={s.confirmDanger} accessibilityRole="button">
                              <Text style={[typography.labelMd, { color: '#FFFFFF' }]}>{actionBusy ? 'Refunding…' : 'Confirm refund'}</Text>
                            </TouchableOpacity>
                            <TouchableOpacity onPress={() => setRefundingId(null)} style={[s.cancelBtn, { alignSelf: 'flex-start' }]} accessibilityRole="button">
                              <Text style={[typography.labelMd, { color: c.onSurface }]}>Cancel</Text>
                            </TouchableOpacity>
                          </>
                        ) : null}
                      </View>
                    ))}
                    {voided ? (
                      <Text style={[typography.bodySm, s.muted]}>This sale was voided.</Text>
                    ) : (
                      <>
                        {detail.balance_minor > 0 ? (
                          <>
                            <Text style={[typography.bodySm, { color: c.error }]}>
                              Still owed {formatNaira(detail.balance_minor / 100)}
                            </Text>
                            {!!payNote && <Text style={[typography.bodySm, { color: c.primary }]}>{payNote}</Text>}
                            {!!payError && <Text style={[typography.bodySm, { color: c.error }]}>{payError}</Text>}
                            <TextInput
                              value={payAmount}
                              onChangeText={(v) => setPayAmount(sanitizeDecimalText(v))}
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
                        {voiding ? (
                          <>
                            <Text style={[typography.bodySm, s.muted]}>
                              Voiding restores the stock and reverses any payments on this sale. This cannot be undone.
                            </Text>
                            <TextInput
                              value={voidReason}
                              onChangeText={setVoidReason}
                              placeholder="Reason (required)"
                              placeholderTextColor={c.outline}
                              style={[s.input, { color: c.onSurface, backgroundColor: c.field, borderColor: c.divider }]}
                              accessibilityLabel="Void reason"
                            />
                            <TouchableOpacity disabled={actionBusy} onPress={() => submitVoid(detail)} style={s.confirmDanger} accessibilityRole="button">
                              <Text style={[typography.labelMd, { color: '#FFFFFF' }]}>{actionBusy ? 'Voiding…' : 'Confirm void sale'}</Text>
                            </TouchableOpacity>
                            <TouchableOpacity onPress={() => setVoiding(false)} style={[s.cancelBtn, { alignSelf: 'flex-start' }]} accessibilityRole="button">
                              <Text style={[typography.labelMd, { color: c.onSurface }]}>Cancel</Text>
                            </TouchableOpacity>
                          </>
                        ) : (
                          <TouchableOpacity
                            onPress={() => { setVoiding(true); setActionError(''); setActionNote(''); }}
                            style={[s.dangerBtn, { alignSelf: 'flex-start' }]}
                            accessibilityRole="button"
                          >
                            <Text style={[typography.labelMd, { color: c.error }]}>Void sale</Text>
                          </TouchableOpacity>
                        )}
                      </>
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

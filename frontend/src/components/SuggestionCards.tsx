/**
 * "Push this today" and "Restock soon" on the workspace home.
 *
 * Both cards answer the same question twice, on purpose: once from the server, and once from what the
 * handset already knows. The server wins whenever it answers — including when it answers *"not enough
 * activity yet"*, because that verdict is made over every device in the shop while the local list can only
 * see the one phone. The local path is what makes the card useful in a dead zone instead of absent.
 *
 * The `source` label is shown rather than inferred. A trader deciding what to buy for the shop needs to
 * know whether they are looking at the whole ledger or one till, and a card that silently switches between
 * the two is how software loses a person's money.
 *
 * Restock is the stricter half: the fourteen-day history floor is enforced in `belowReorderFrom`, so an
 * offline card cannot warn about a run-rate the device has not actually observed.
 */
import React, { useCallback, useEffect, useState } from 'react';
import { StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { MaterialIcons } from '@expo/vector-icons';
import { typography, useTradeFairColors } from '@theme';
import { apiService, type RecQuickSellItem, type RecRestockItem } from '../services/api';
import { cachedThresholds, oldestEventDaysAgo, readRecEvents, rememberThresholds } from '../services/reclog';
import { belowReorderFrom, quickSell, resolveQuickSell, resolveRestock, type SuggestionCard } from '../utils/recommendations';

interface Props {
  businessId: string;
  /** Bumped by the parent's pull-to-refresh so the cards reload with the rest of the screen. */
  refreshKey?: number;
  onOpenInventory?: () => void;
}

export function SuggestionCards({ businessId, refreshKey = 0, onOpenInventory }: Props) {
  const c = useTradeFairColors();
  const [sell, setSell] = useState<SuggestionCard | null>(null);
  const [restock, setRestock] = useState<SuggestionCard | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);

    // Thresholds first: the offline scorer should use the operator's numbers, and a device that has been
    // online once keeps them for the next time it has not.
    const configRes = await apiService.getRecThresholds();
    const thresholds = configRes.success && configRes.data
      ? await rememberThresholds(configRes.data)
      : await cachedThresholds();

    const [sellRes, restockRes, events, oldest, dash, products] = await Promise.all([
      apiService.quickSell(businessId),
      apiService.restockAdvice(businessId),
      readRecEvents({ withinDays: thresholds.quicksellHalfLifeDays * 6 }),
      oldestEventDaysAgo(),
      apiService.cachedDashboard(businessId, today()),
      apiService.cachedProducts(businessId),
    ]);
    const labels: Record<string, string> = {};
    for (const product of products.value ?? []) labels[product.id] = product.name;

    // A `refused` answer (the server said no, e.g. a permission the staff role does not have) is treated
    // as no answer: showing the device's own list with a stated source is honest, showing the server's
    // error as an empty recommendation list is not.
    setSell(resolveQuickSell(
      sellRes.success && sellRes.data
        ? { source: sellRes.data.source, reason: sellRes.data.reason, items: sellRes.data.items as RecQuickSellItem[] }
        : null,
      quickSell(events, thresholds, Date.now()),
      labels,
    ));
    setRestock(resolveRestock(
      restockRes.success && restockRes.data
        ? { reason: restockRes.data.reason, items: restockRes.data.items as RecRestockItem[] }
        : null,
      belowReorderFrom(dash.value?.products_below_reorder ?? [], oldest ?? 0, thresholds),
    ));
    setLoading(false);
  }, [businessId]);

  // `.catch` rather than `void`: a failed load leaves the previous cards on screen, and an unhandled
  // rejection here would surface as a red box on a trader's home screen.
  useEffect(() => { load().catch(() => undefined); }, [load, refreshKey]);

  if (loading) return null;

  return (
    <View style={styles.wrap}>
      <Card
        colors={c}
        icon="local-fire-department"
        title="Push today"
        card={sell}
        empty="Nothing has moved in the last week."
      />
      <Card
        colors={c}
        icon="inventory"
        title="Restock soon"
        card={restock}
        empty={restock && restock.source === 'server'
          ? 'Nothing is under its reorder level.'
          : 'Needs more sales history before a restock warning is trustworthy.'}
        onPress={onOpenInventory}
        actionLabel="Open inventory"
      />
    </View>
  );
}

function Card({
  colors: c, icon, title, card, empty, onPress, actionLabel,
}: {
  colors: ReturnType<typeof useTradeFairColors>;
  icon: React.ComponentProps<typeof MaterialIcons>['name'];
  title: string;
  card: SuggestionCard | null;
  empty: string;
  onPress?: () => void;
  actionLabel?: string;
}) {
  if (!card) return null;
  const items = card.items.slice(0, 4);
  return (
    <View style={[styles.card, { backgroundColor: c.surface, borderColor: c.divider }]}>
      <View style={styles.head}>
        <MaterialIcons name={icon} size={17} color={c.primary} />
        <Text style={[styles.title, { color: c.onSurface }]}>{title}</Text>
        <Text style={[styles.source, { color: c.onSurfaceVariant }]}>
          {card.source === 'server' ? 'From your ledger' : card.source === 'device' ? 'This phone' : 'No data'}
        </Text>
      </View>

      {items.length ? (
        items.map((item, index) => (
          <View key={`${item.productId}-${index}`} style={styles.row}>
            <Text style={[styles.itemName, { color: c.onSurface }]} numberOfLines={1}>
              {item.name ?? 'Item'}
            </Text>
            <Text style={[styles.itemDetail, { color: c.onSurfaceVariant }]} numberOfLines={1}>
              {item.detail}
            </Text>
          </View>
        ))
      ) : (
        <Text style={[styles.empty, { color: c.onSurfaceVariant }]}>{empty}</Text>
      )}

      {card.reason ? (
        <Text style={[styles.reason, { color: c.onSurfaceVariant }]}>{card.reason}</Text>
      ) : null}

      {onPress && items.length ? (
        <TouchableOpacity onPress={onPress} accessibilityRole="button" style={styles.action}>
          <Text style={[styles.actionText, { color: c.primary }]}>{actionLabel ?? 'See all'}</Text>
        </TouchableOpacity>
      ) : null}
    </View>
  );
}

const today = () => new Date().toLocaleDateString('en-CA', { timeZone: 'Africa/Lagos' });

const styles = StyleSheet.create({
  wrap: { gap: 10 },
  card: { borderRadius: 14, borderWidth: StyleSheet.hairlineWidth, padding: 12, gap: 6 },
  head: { flexDirection: 'row', alignItems: 'center', gap: 6 },
  title: { ...typography.titleMd, flex: 1 },
  source: { fontSize: 11, fontWeight: '500' },
  row: { flexDirection: 'row', justifyContent: 'space-between', gap: 10, marginTop: 2 },
  itemName: { ...typography.bodyMd, flex: 1 },
  itemDetail: { ...typography.bodySm, textAlign: 'right' },
  empty: { ...typography.bodySm, marginTop: 2 },
  reason: { ...typography.bodySm, marginTop: 4, opacity: 0.85 },
  action: { marginTop: 4 },
  actionText: { ...typography.labelMd },
});

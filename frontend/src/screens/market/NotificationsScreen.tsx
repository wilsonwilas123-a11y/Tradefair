/**
 * Notifications & Price Alerts (Stitch #25, white variant).
 *
 * There is no push/notifications backend yet, so this screen derives its list
 * on-device from three real sources — order history, low stock (seller), and
 * saved-price drops — via the pure builders in `utils/notifications.ts`, and
 * says so at the top. Read state is kept on this device only.
 *
 * Plug swap path: when the backend grows `GET /me/notifications`, replace the
 * derivation in `load()` with that call and keep the `Notice` shape; the UI
 * and navigation below stay unchanged. See docs/FRONTEND_BACKEND_PLUGS.md.
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { ActivityIndicator, RefreshControl, ScrollView, StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { MaterialIcons } from '@expo/vector-icons';
import type { NavigationProp } from '@react-navigation/native';
import { typography, useTradeFairColors } from '@theme';
import { apiService } from '../../services/api';
import { readJson, writeJson } from '../../services/storage';
import { loadWatchlist } from '../../services/watchlist';
import {
  orderNotices,
  priceNotices,
  sortNewestFirst,
  stockNotices,
  type Notice,
  type NoticeKind,
} from '../../utils/notifications';

const READ_KEY = 'tradefair_notice_read_v1';
const FILTERS: { id: NoticeKind | 'all'; label: string }[] = [
  { id: 'all', label: 'All' },
  { id: 'order', label: 'Orders' },
  { id: 'price', label: 'Price drops' },
  { id: 'stock', label: 'Low stock' },
];

const ICONS: Record<NoticeKind, React.ComponentProps<typeof MaterialIcons>['name']> = {
  order: 'local-shipping',
  stock: 'warning',
  price: 'local-offer',
};

function makeStyles(c: ReturnType<typeof useTradeFairColors>) {
  return StyleSheet.create({
    safe: { flex: 1, backgroundColor: c.background },
    header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 10, padding: 16, minHeight: 58, borderBottomWidth: StyleSheet.hairlineWidth, borderColor: c.divider },
    body: { padding: 16, gap: 12, width: '100%', maxWidth: 680, alignSelf: 'center' },
    note: { backgroundColor: c.subtle, borderWidth: 1, borderColor: c.divider, borderRadius: 12, padding: 12 },
    chips: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
    chip: { borderWidth: 1, borderRadius: 18, paddingHorizontal: 12, paddingVertical: 7 },
    card: { backgroundColor: c.subtle, borderWidth: 1, borderColor: c.divider, borderRadius: 14, padding: 12, flexDirection: 'row', gap: 10 },
    icon: { width: 40, height: 40, borderRadius: 8, alignItems: 'center', justifyContent: 'center', backgroundColor: c.surfaceContainer },
    dot: { width: 9, height: 9, borderRadius: 5, marginTop: 6 },
    muted: { color: c.onSurfaceVariant },
    dated: { color: c.onSurfaceVariant, fontVariant: ['tabular-nums'] },
    center: { alignItems: 'center', gap: 10, padding: 24 },
  });
}

interface Props {
  navigation: NavigationProp<any>;
  /** Present in the business workspace: notices then cover incoming orders and stock. */
  businessId?: string | null;
}

export const NotificationsScreen: React.FC<Props> = ({ navigation, businessId }) => {
  const c = useTradeFairColors();
  const s = useMemo(() => makeStyles(c), [c]);
  const [notices, setNotices] = useState<Notice[] | null>(null);
  const [readIds, setReadIds] = useState<string[]>([]);
  const [filter, setFilter] = useState<NoticeKind | 'all'>('all');
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(async () => {
    const [ordersRes, watch] = await Promise.all([
      businessId ? apiService.sellerOrders(businessId) : apiService.myOrders(),
      loadWatchlist(),
    ]);
    const derived: Notice[] = [];
    if (ordersRes.success && ordersRes.data) {
      derived.push(...orderNotices(ordersRes.data.items, businessId ? 'seller' : 'buyer'));
    }
    if (businessId) {
      const products = await apiService.listProducts(businessId);
      if (products.success && products.data) derived.push(...stockNotices(products.data));
    }
    if (watch.length) {
      const live = await Promise.all(
        watch.map(async (item) => {
          const res = await apiService.getListing(item.listing_id);
          return [item.listing_id, res.success && res.data ? res.data.retail_price_minor : null] as const;
        }),
      );
      derived.push(...priceNotices(watch, Object.fromEntries(live)));
    }
    const { value } = await readJson<string[]>(READ_KEY, []);
    setReadIds(Array.isArray(value) ? value.filter((v) => typeof v === 'string') : []);
    setNotices(sortNewestFirst(derived));
  }, [businessId]);

  useEffect(() => {
    load();
    const unsubscribe = navigation.addListener('focus', load);
    return unsubscribe;
  }, [load, navigation]);

  const refresh = async () => {
    setRefreshing(true);
    await load();
    setRefreshing(false);
  };

  const markRead = async (ids: string[]) => {
    const next = [...new Set([...readIds, ...ids])];
    setReadIds(next);
    await writeJson(READ_KEY, next);
  };

  const open = (notice: Notice) => {
    void markRead([notice.id]);
    if (notice.orderId) {
      navigation.navigate('OrderTracking', {
        orderId: notice.orderId,
        side: businessId ? 'seller' : 'buyer',
        businessId: businessId ?? undefined,
      });
    } else if (notice.listingId) {
      navigation.navigate('SavedItems');
    }
  };

  const visible = (notices ?? []).filter((n) => filter === 'all' || n.kind === filter);
  const unread = (notices ?? []).filter((n) => !readIds.includes(n.id)).length;

  return (
    <SafeAreaView style={s.safe}>
      <View style={s.header}>
        <TouchableOpacity onPress={() => navigation.goBack()} accessibilityLabel="Go back">
          <MaterialIcons name="arrow-back" size={24} color={c.onSurface} />
        </TouchableOpacity>
        <Text style={[typography.titleLg, { color: c.onSurface }]}>Notifications</Text>
        <TouchableOpacity
          onPress={() => notices && markRead(notices.map((n) => n.id))}
          accessibilityRole="button"
          disabled={!notices || unread === 0}
        >
          <Text style={[typography.labelMd, { color: c.primary, opacity: unread ? 1 : 0.4 }]}>Mark read</Text>
        </TouchableOpacity>
      </View>
      <ScrollView
        contentContainerStyle={s.body}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={refresh} tintColor={c.primary} />}
      >
        <View style={s.note}>
          <Text style={[typography.bodySm, s.muted]}>
            Push notifications are not set up yet. These are built on this device from your real
            orders{businessId ? ', stock and ' : ' and '}saved prices — pull to refresh.
          </Text>
        </View>
        <View style={s.chips}>
          {FILTERS.map((f) => (
            <TouchableOpacity
              key={f.id}
              onPress={() => setFilter(f.id)}
              accessibilityRole="button"
              accessibilityState={{ selected: filter === f.id }}
              style={[s.chip, { borderColor: filter === f.id ? c.primary : c.divider, backgroundColor: filter === f.id ? c.primaryContainer : c.surface }]}
            >
              <Text style={[typography.labelMd, { color: filter === f.id ? c.onPrimaryContainer : c.onSurface }]}>{f.label}</Text>
            </TouchableOpacity>
          ))}
        </View>
        {notices === null ? (
          <View style={s.center}><ActivityIndicator color={c.primary} /></View>
        ) : visible.length === 0 ? (
          <View style={s.center}>
            <MaterialIcons name="notifications-none" size={36} color={c.onSurfaceVariant} />
            <Text style={[typography.bodyMd, s.muted]}>
              {filter === 'all' ? 'Nothing to show yet.' : 'Nothing in this group yet.'}
            </Text>
          </View>
        ) : (
          visible.map((notice) => {
            const read = readIds.includes(notice.id);
            return (
              <TouchableOpacity key={notice.id} style={s.card} accessibilityRole="button" onPress={() => open(notice)}>
                <View style={s.icon}>
                  <MaterialIcons name={ICONS[notice.kind]} size={22} color={c.primary} />
                </View>
                <View style={{ flex: 1, gap: 2 }}>
                  <Text style={[typography.titleMd, { color: c.onSurface }]}>{notice.title}</Text>
                  <Text style={[typography.bodySm, s.muted]}>{notice.body}</Text>
                  {notice.kind !== 'stock' ? (
                    <Text style={[typography.bodySm, s.dated]}>{new Date(notice.at).toLocaleString()}</Text>
                  ) : null}
                </View>
                {!read ? <View style={[s.dot, { backgroundColor: c.primary }]} /> : null}
              </TouchableOpacity>
            );
          })
        )}
      </ScrollView>
    </SafeAreaView>
  );
};

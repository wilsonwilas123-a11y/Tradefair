/**
 * Notifications panel (Stitch #25) — a component embedded in Home (seller)
 * and Profile (buyer), not a separate screen.
 *
 * There is no push/notifications backend yet, so the panel derives its list
 * on-device from order history, low stock (seller) and saved-price drops via
 * the pure builders in `utils/notifications.ts`, and says so in its footer.
 * Read state is kept on this device only. Swap path: when the backend grows
 * `GET /me/notifications`, replace the derivation in `load()` and keep the
 * `Notice` shape — hosts do not change. See docs/FRONTEND_BACKEND_PLUGS.md.
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { ActivityIndicator, StyleSheet, Text, TouchableOpacity, View } from 'react-native';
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

const ICONS: Record<NoticeKind, React.ComponentProps<typeof MaterialIcons>['name']> = {
  order: 'local-shipping',
  stock: 'warning',
  price: 'local-offer',
};

function makeStyles(c: ReturnType<typeof useTradeFairColors>) {
  return StyleSheet.create({
    card: { backgroundColor: c.subtle, borderWidth: 1, borderColor: c.divider, borderRadius: 14, padding: 12, flexDirection: 'row', gap: 10 },
    icon: { width: 40, height: 40, borderRadius: 8, alignItems: 'center', justifyContent: 'center', backgroundColor: c.surfaceContainer },
    dot: { width: 9, height: 9, borderRadius: 5, marginTop: 6 },
    muted: { color: c.onSurfaceVariant },
    center: { alignItems: 'center', paddingVertical: 16 },
  });
}

interface Props {
  navigation: NavigationProp<any>;
  /** Workspace Home passes its business id (seller notices); Profile passes none (buyer). */
  businessId?: string | null;
  /** Home shows only the latest few; Profile shows more. */
  limit?: number;
}

export const NotificationsPanel: React.FC<Props> = ({ navigation, businessId, limit }) => {
  const c = useTradeFairColors();
  const s = useMemo(() => makeStyles(c), [c]);
  const [notices, setNotices] = useState<Notice[] | null>(null);
  const [readIds, setReadIds] = useState<string[]>([]);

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

  const markRead = async (ids: string[]) => {
    const next = [...new Set([...readIds, ...ids])];
    setReadIds(next);
    await writeJson(READ_KEY, next);
  };

  const open = (notice: Notice) => {
    void markRead([notice.id]);
    if (notice.orderId) {
      navigation.navigate('OrderDetail', {
        orderId: notice.orderId,
        side: businessId ? 'seller' : 'buyer',
        businessId: businessId ?? undefined,
      });
    } else if (notice.listingId) {
      navigation.navigate('ListingDetail', { listingId: notice.listingId });
    }
  };

  const visible = (notices ?? []).slice(0, limit ?? 30);
  const unread = (notices ?? []).filter((n) => !readIds.includes(n.id)).length;

  return (
    <View style={{ gap: 10 }}>
      {notices === null ? (
        <View style={s.center}><ActivityIndicator color={c.primary} /></View>
      ) : visible.length === 0 ? (
        <Text style={[typography.bodyMd, s.muted]}>Nothing new yet.</Text>
      ) : (
        <>
          {unread > 0 ? (
            <TouchableOpacity onPress={() => markRead(notices.map((n) => n.id))} accessibilityRole="button" style={{ alignSelf: 'flex-end' }}>
              <Text style={[typography.labelMd, { color: c.primary }]}>Mark all read ({unread})</Text>
            </TouchableOpacity>
          ) : null}
          {visible.map((notice) => {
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
                    <Text style={[typography.bodySm, s.muted]}>{new Date(notice.at).toLocaleString()}</Text>
                  ) : null}
                </View>
                {!read ? <View style={[s.dot, { backgroundColor: c.primary }]} /> : null}
              </TouchableOpacity>
            );
          })}
          <Text style={[typography.bodySm, s.muted]}>
            Push notifications are not set up yet — these are built on this device from your real orders, stock and saved prices.
          </Text>
        </>
      )}
    </View>
  );
};

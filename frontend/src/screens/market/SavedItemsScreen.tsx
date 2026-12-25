/**
 * Saved & Price Watchlist (Stitch #26, white variant).
 *
 * Saved items are held by the on-device watchlist plug (`services/watchlist.ts`);
 * this screen re-reads every saved listing live (`GET /marketplace/listings/{id}`)
 * so the price shown — and any "price drop" badge — is the server's current
 * price compared with the snapshot taken when the buyer saved it. A listing the
 * server no longer returns is shown as unavailable from its snapshot, never
 * silently dropped and never presented as buyable.
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { ActivityIndicator, Alert, Image, RefreshControl, ScrollView, StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { MaterialIcons } from '@expo/vector-icons';
import type { NavigationProp } from '@react-navigation/native';
import { typography, useTradeFairColors } from '@theme';
import { formatNaira } from '@utils/format';
import { apiService } from '../../services/api';
import type { MarketListing } from '../../services/api';
import { loadWatchlist, priceDrop, removeSaved, type SavedListing } from '../../services/watchlist';

interface Row { saved: SavedListing; live: MarketListing | null }

function makeStyles(c: ReturnType<typeof useTradeFairColors>) {
  return StyleSheet.create({
    safe: { flex: 1, backgroundColor: c.background },
    header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 10, padding: 16, minHeight: 58, borderBottomWidth: StyleSheet.hairlineWidth, borderColor: c.divider },
    body: { padding: 16, gap: 12, width: '100%', maxWidth: 680, alignSelf: 'center' },
    summary: { backgroundColor: c.primaryContainer, borderRadius: 12, padding: 16, flexDirection: 'row', alignItems: 'center', gap: 10 },
    card: { backgroundColor: c.subtle, borderWidth: 1, borderColor: c.divider, borderRadius: 14, padding: 12, gap: 8 },
    row: { flexDirection: 'row', gap: 12 },
    thumb: { width: 64, height: 64, borderRadius: 10, backgroundColor: c.surfaceContainer },
    drop: { alignSelf: 'flex-start', backgroundColor: c.primaryContainer, borderRadius: 8, paddingHorizontal: 8, paddingVertical: 3 },
    rowBtns: { flexDirection: 'row', gap: 8, marginTop: 4 },
    viewBtn: { backgroundColor: c.primaryContainer, borderRadius: 8, paddingHorizontal: 14, paddingVertical: 8 },
    ghostBtn: { borderWidth: 1, borderColor: c.divider, borderRadius: 8, paddingHorizontal: 12, paddingVertical: 8, backgroundColor: c.surface },
    muted: { color: c.onSurfaceVariant },
    error: { color: c.error },
    center: { alignItems: 'center', gap: 10, padding: 24 },
    sellerRow: { flexDirection: 'row', alignItems: 'center', gap: 10, paddingVertical: 8 },
  });
}

export const SavedItemsScreen: React.FC<{ navigation: NavigationProp<any> }> = ({ navigation }) => {
  const c = useTradeFairColors();
  const s = useMemo(() => makeStyles(c), [c]);
  const [rows, setRows] = useState<Row[] | null>(null);
  const [error, setError] = useState('');
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(async () => {
    setError('');
    const saved = await loadWatchlist();
    const settled = await Promise.all(
      saved.map(async (item) => {
        const res = await apiService.getListing(item.listing_id);
        return { saved: item, live: res.success && res.data ? res.data : null };
      }),
    );
    setRows(settled);
  }, []);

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

  const remove = async (listingId: string) => {
    const next = await removeSaved(listingId);
    setRows((prev) => (prev ?? []).filter((r) => next.some((n) => n.listing_id === r.saved.listing_id)));
  };

  const chat = async (listing: MarketListing) => {
    const res = await apiService.startChat(listing.seller.seller_code);
    if (res.success && res.data) navigation.navigate('ChatThread', { conversation: res.data });
    else Alert.alert('Could not open chat', res.error ?? 'Try again.');
  };

  const drops = useMemo(
    () => (rows ?? []).filter((r) => priceDrop(r.saved, r.live?.retail_price_minor ?? null).dropped).length,
    [rows],
  );

  const sellers = useMemo(() => {
    const byCode = new Map<string, { code: string; name: string; place: string; count: number }>();
    for (const r of rows ?? []) {
      if (!r.live) continue;
      const prev = byCode.get(r.live.seller.seller_code);
      byCode.set(r.live.seller.seller_code, {
        code: r.live.seller.seller_code,
        name: r.live.seller.name,
        place: [r.live.seller.city, r.live.seller.state].filter(Boolean).join(' · '),
        count: (prev?.count ?? 0) + 1,
      });
    }
    return [...byCode.values()];
  }, [rows]);

  return (
    <SafeAreaView style={s.safe}>
      <View style={s.header}>
        <TouchableOpacity onPress={() => navigation.goBack()} accessibilityLabel="Go back">
          <MaterialIcons name="arrow-back" size={24} color={c.onSurface} />
        </TouchableOpacity>
        <Text style={[typography.titleLg, { flex: 1, textAlign: 'center', color: c.onSurface }]}>Saved & Watchlist</Text>
        <View style={{ width: 24 }} />
      </View>
      <ScrollView
        contentContainerStyle={s.body}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={refresh} tintColor={c.primary} />}
      >
        <View style={s.summary}>
          <MaterialIcons name="notifications-active" size={26} color={c.onPrimaryContainer} />
          <View style={{ flex: 1 }}>
            <Text style={[typography.titleMd, { color: c.onPrimaryContainer }]}>
              {drops ? `${drops} price drop${drops === 1 ? '' : 's'} on saved items` : 'Prices checked live'}
            </Text>
            <Text style={[typography.bodySm, { color: c.onPrimaryContainer }]}>
              Compared with the price when you saved each item
            </Text>
          </View>
        </View>

        {!!error && <Text style={s.error}>{error}</Text>}
        {rows === null ? (
          <View style={s.center}><ActivityIndicator color={c.primary} /></View>
        ) : rows.length === 0 ? (
          <View style={s.center}>
            <MaterialIcons name="bookmark-border" size={36} color={c.onSurfaceVariant} />
            <Text style={[typography.bodyMd, s.muted]}>No saved items yet. Tap Save on a product to watch its price here.</Text>
          </View>
        ) : (
          rows.map((r) => {
            const drop = priceDrop(r.saved, r.live?.retail_price_minor ?? null);
            const priceMinor = r.live?.retail_price_minor ?? r.saved.saved_price_minor;
            return (
              <View key={r.saved.listing_id} style={s.card}>
                <View style={s.row}>
                  {r.live?.photos[0] ? (
                    <Image source={{ uri: apiService.mediaUrl(r.live.photos[0].url) }} style={s.thumb} resizeMode="cover" />
                  ) : (
                    <View style={[s.thumb, { alignItems: 'center', justifyContent: 'center' }]}>
                      <MaterialIcons name="inventory-2" size={26} color={c.primary} />
                    </View>
                  )}
                  <View style={{ flex: 1, gap: 3 }}>
                    <Text style={[typography.titleMd, { color: c.onSurface }]}>{r.live?.name ?? r.saved.name}</Text>
                    <Text style={[typography.bodySm, s.muted]}>
                      {r.live ? `${r.live.seller.name}${r.live.seller.city ? ` · ${r.live.seller.city}` : ''}` : r.saved.seller_name ?? ''}
                    </Text>
                    {drop.dropped ? (
                      <View style={s.drop}>
                        <Text style={[typography.labelSm, { color: c.onPrimaryContainer }]}>
                          Drop -{drop.pct}% · save {formatNaira(drop.savingMinor / 100)}
                        </Text>
                      </View>
                    ) : null}
                    <Text style={[typography.labelLg, { color: c.onSurface }]}>
                      {priceMinor != null ? `${formatNaira(priceMinor / 100)}${r.live ? ` / ${r.live.unit}` : ''}` : 'Ask the seller for a price'}
                    </Text>
                    {!r.live ? (
                      <Text style={[typography.bodySm, s.error]}>No longer available — shown at the price when you saved it.</Text>
                    ) : !r.live.in_stock ? (
                      <Text style={[typography.bodySm, s.muted]}>Currently out of stock</Text>
                    ) : null}
                  </View>
                </View>
                <View style={s.rowBtns}>
                  {r.live ? (
                    <>
                      <TouchableOpacity
                        style={s.viewBtn}
                        accessibilityRole="button"
                        onPress={() => navigation.navigate('ListingDetail', { listingId: r.live!.id })}
                      >
                        <Text style={[typography.labelMd, { color: c.onPrimaryContainer }]}>View item</Text>
                      </TouchableOpacity>
                      <TouchableOpacity style={s.ghostBtn} accessibilityRole="button" onPress={() => chat(r.live!)}>
                        <Text style={[typography.labelMd, { color: c.primary }]}>Chat seller</Text>
                      </TouchableOpacity>
                    </>
                  ) : null}
                  <TouchableOpacity
                    style={s.ghostBtn}
                    accessibilityRole="button"
                    accessibilityLabel={`Remove ${r.saved.name}`}
                    onPress={() => remove(r.saved.listing_id)}
                  >
                    <Text style={[typography.labelMd, { color: c.error }]}>Remove</Text>
                  </TouchableOpacity>
                </View>
              </View>
            );
          })
        )}

        {sellers.length ? (
          <>
            <Text style={[typography.titleMd, { color: c.onSurface, marginTop: 8 }]}>Sellers in your saved items</Text>
            <View style={s.card}>
              {sellers.map((seller) => (
                <TouchableOpacity
                  key={seller.code}
                  style={s.sellerRow}
                  accessibilityRole="button"
                  onPress={() => navigation.navigate('SellerPage', { sellerCode: seller.code })}
                >
                  <MaterialIcons name="storefront" size={22} color={c.primary} />
                  <View style={{ flex: 1 }}>
                    <Text style={[typography.bodyLg, { color: c.onSurface }]}>{seller.name}</Text>
                    <Text style={[typography.bodySm, s.muted]}>
                      {seller.place ? `${seller.place} · ` : ''}{seller.count} saved item{seller.count === 1 ? '' : 's'}
                    </Text>
                  </View>
                  <MaterialIcons name="chevron-right" size={22} color={c.onSurfaceVariant} />
                </TouchableOpacity>
              ))}
            </View>
          </>
        ) : null}
      </ScrollView>
    </SafeAreaView>
  );
};

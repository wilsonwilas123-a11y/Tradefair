/**
 * Saved items panel (Stitch #26) — a component inside the buyer Profile
 * screen, not a separate screen.
 *
 * Saved listings are held by the on-device watchlist plug
 * (`services/watchlist.ts`); this panel re-reads each one live
 * (`GET /marketplace/listings/{id}`) so prices and drop badges compare the
 * server's current price with the snapshot from save time. Unavailable
 * listings stay visible at their snapshot price, labelled as such.
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { ActivityIndicator, Alert, Image, StyleSheet, Text, TouchableOpacity, View } from 'react-native';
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
    card: { backgroundColor: c.subtle, borderWidth: 1, borderColor: c.divider, borderRadius: 14, padding: 12, gap: 8 },
    row: { flexDirection: 'row', gap: 12 },
    thumb: { width: 56, height: 56, borderRadius: 10, backgroundColor: c.surfaceContainer },
    drop: { alignSelf: 'flex-start', backgroundColor: c.primaryContainer, borderRadius: 8, paddingHorizontal: 8, paddingVertical: 3 },
    rowBtns: { flexDirection: 'row', gap: 8 },
    viewBtn: { backgroundColor: c.primaryContainer, borderRadius: 8, paddingHorizontal: 14, paddingVertical: 8 },
    ghostBtn: { borderWidth: 1, borderColor: c.divider, borderRadius: 8, paddingHorizontal: 12, paddingVertical: 8, backgroundColor: c.surface },
    muted: { color: c.onSurfaceVariant },
    error: { color: c.error },
    center: { alignItems: 'center', paddingVertical: 16 },
  });
}

export const SavedItemsPanel: React.FC<{ navigation: NavigationProp<any> }> = ({ navigation }) => {
  const c = useTradeFairColors();
  const s = useMemo(() => makeStyles(c), [c]);
  const [rows, setRows] = useState<Row[] | null>(null);

  const load = useCallback(async () => {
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

  const remove = async (listingId: string) => {
    const next = await removeSaved(listingId);
    setRows((prev) => (prev ?? []).filter((r) => next.some((n) => n.listing_id === r.saved.listing_id)));
  };

  const chat = async (listing: MarketListing) => {
    const res = await apiService.startChat(listing.seller.seller_code);
    if (res.success && res.data) navigation.navigate('ChatThread', { conversation: res.data });
    else Alert.alert('Could not open chat', res.error ?? 'Try again.');
  };

  if (rows === null) {
    return <View style={s.center}><ActivityIndicator color={c.primary} /></View>;
  }
  if (rows.length === 0) {
    return (
      <Text style={[typography.bodyMd, s.muted]}>
        No saved items yet — tap “Save for later” on a product and it will appear here.
      </Text>
    );
  }

  const drops = rows.filter((r) => priceDrop(r.saved, r.live?.retail_price_minor ?? null).dropped).length;

  return (
    <View style={{ gap: 10 }}>
      <Text style={[typography.bodySm, s.muted]}>
        {rows.length} saved{drops ? ` · ${drops} price drop${drops === 1 ? '' : 's'} since you saved` : ' · prices checked live'}
      </Text>
      {rows.map((r) => {
        const drop = priceDrop(r.saved, r.live?.retail_price_minor ?? null);
        const priceMinor = r.live?.retail_price_minor ?? r.saved.saved_price_minor;
        return (
          <View key={r.saved.listing_id} style={s.card}>
            <View style={s.row}>
              {r.live?.photos[0] ? (
                <Image source={{ uri: apiService.mediaUrl(r.live.photos[0].url) }} style={s.thumb} resizeMode="cover" />
              ) : (
                <View style={[s.thumb, { alignItems: 'center', justifyContent: 'center' }]}>
                  <MaterialIcons name="inventory-2" size={24} color={c.primary} />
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
      })}
    </View>
  );
};

/** A seller's public storefront: profile, categories and products. */
import React, { useEffect, useState } from 'react';
import { Alert, FlatList, Image, Share, StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { MaterialIcons } from '@expo/vector-icons';
import type { NavigationProp, RouteProp } from '@react-navigation/native';
import { typography, useTradeFairColors } from '@theme';
import { formatNaira } from '@utils/format';
import { apiService } from '../../services/api';
import type { MarketListing, SellerDetail } from '../../services/api';
import { Chip, styles } from './common';
import { ShopMap } from '../../maps/ShopMap';

type Props = {
  navigation: NavigationProp<any>;
  route: RouteProp<{ SellerPage: { sellerCode: string } }, 'SellerPage'>;
};

export const SellerPageScreen: React.FC<Props> = ({ navigation, route }) => {
  const c = useTradeFairColors();
  const code = route.params.sellerCode;
  const [seller, setSeller] = useState<SellerDetail | null>(null);
  const [items, setItems] = useState<MarketListing[]>([]);
  const [category, setCategory] = useState<string | undefined>();
  const [error, setError] = useState<string | null>(null);
  const [following, setFollowing] = useState(false);

  useEffect(() => {
    apiService.getSeller(code).then((r) => (r.data ? setSeller(r.data) : setError(r.error ?? 'Seller not found.')));
  }, [code]);
  useEffect(() => {
    apiService.searchListings({ seller_code: code, category, limit: 50 }).then((r) => r.data && setItems(r.data.items));
  }, [code, category]);

  const message = async () => {
    const res = await apiService.startChat(code);
    if (res.success && res.data) navigation.navigate('ChatThread', { conversation: res.data });
    else Alert.alert('Could not open chat', res.error ?? 'Try again.');
  };

  const share = async () => {
    try {
      await Share.share({ message: `${seller?.name ?? 'TradeFair seller'} on TradeFair` });
    } catch {
      /* dismissed */
    }
  };

  return (
    <SafeAreaView style={styles.safe}>
      {/* Contextual top bar: round back, seller name, share. */}
      <View style={[s.topBar, { borderColor: c.outlineVariant, backgroundColor: c.surface }]}>
        <TouchableOpacity onPress={() => navigation.goBack()} accessibilityLabel="Go back" style={[s.roundBtn, { borderColor: c.outlineVariant, backgroundColor: c.surface }]}>
          <MaterialIcons name="arrow-back" size={22} color={c.onSurface} />
        </TouchableOpacity>
        <Text style={[typography.titleLg, s.flex, { color: c.onSurface }]} numberOfLines={1}>{seller?.name ?? 'Seller'}</Text>
        <TouchableOpacity onPress={share} accessibilityLabel="Share seller" style={[s.roundBtn, { borderColor: c.outlineVariant, backgroundColor: c.surface }]}>
          <MaterialIcons name="share" size={22} color={c.onSurface} />
        </TouchableOpacity>
      </View>
      <FlatList
        data={items}
        keyExtractor={(i) => i.id}
        contentContainerStyle={styles.body}
        ListHeaderComponent={
          seller ? (
            <View style={{ gap: 12 }}>
              {/* Storefront cover */}
              <View style={[s.cover, s.coverPlaceholder, { backgroundColor: c.surfaceContainerLow }]}>
                <MaterialIcons name="storefront" size={48} color={c.onSurfaceVariant} />
              </View>
              {[seller.city, seller.state].filter(Boolean).join(' · ') ? (
                <View style={[s.locBadge, { backgroundColor: c.inverseSurface }]}>
                  <MaterialIcons name="location-on" size={13} color={c.inverseOnSurface} />
                  <Text style={[typography.monoSm, { color: c.inverseOnSurface }]} numberOfLines={1}>
                    {[seller.city, seller.state].filter(Boolean).join(' · ')}
                  </Text>
                </View>
              ) : null}
              {/* Profile */}
              <View style={{ gap: 6 }}>
                <View style={s.nameRow}>
                  <Text style={[typography.headlineMd, { color: c.onSurface }]} numberOfLines={1}>{seller.name}</Text>
                  {seller.verified ? <MaterialIcons name="verified" size={22} color={c.primary} /> : null}
                </View>
                {seller.tagline ? <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>{seller.tagline}</Text> : null}
                <View style={s.actions}>
                  <TouchableOpacity onPress={() => setFollowing((v) => !v)} accessibilityRole="button"
                    style={[s.actionBtn, { borderColor: c.outlineVariant, backgroundColor: c.surface }]}>
                    <MaterialIcons name={following ? 'person-remove' : 'person-add'} size={20} color={c.onSurface} />
                    <Text style={[typography.labelLg, { color: c.onSurface }]}>{following ? 'Following' : 'Follow'}</Text>
                  </TouchableOpacity>
                  <TouchableOpacity onPress={message} accessibilityRole="button"
                    style={[s.actionBtn, { backgroundColor: c.primary }]}>
                    <MaterialIcons name="chat" size={20} color={c.onPrimary} />
                    <Text style={[typography.labelLg, { color: c.onPrimary }]}>Message</Text>
                  </TouchableOpacity>
                </View>
              </View>
              {seller.location_address ? <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>{seller.location_address}</Text> : null}
              {seller.location_lat != null && seller.location_lng != null ? (
                <ShopMap
                  pins={[{
                    lat: seller.location_lat,
                    lng: seller.location_lng,
                    label: seller.location_address ?? seller.name,
                  }]}
                  height={180}
                />
              ) : null}
              {seller.announcement ? (
                <View style={[styles.card, { backgroundColor: c.primaryContainer }]}>
                  <Text style={[typography.labelMd, { color: c.onPrimaryContainer }]}>{seller.announcement}</Text>
                </View>
              ) : null}
              {seller.description ? <Text style={[typography.bodyMd, { color: c.onSurfaceVariant }]}>{seller.description}</Text> : null}
              <View style={styles.wrap}>
                {seller.categories.map((c) => (
                  <Chip
                    key={c.category}
                    label={`${c.category} (${c.listings})`}
                    on={category === c.category}
                    onPress={() => setCategory(category === c.category ? undefined : c.category)}
                  />
                ))}
              </View>
            </View>
          ) : (
            <Text style={styles.empty}>{error ?? 'Loading…'}</Text>
          )
        }
        renderItem={({ item }) => (
          <TouchableOpacity style={[styles.card, { backgroundColor: c.surface }]} onPress={() => navigation.navigate('ListingDetail', { listingId: item.id })}>
            {item.photos[0] ? (
              <Image source={{ uri: apiService.mediaUrl(item.photos[0].url) }} style={s.thumb} />
            ) : null}
            <View style={s.flex}>
              <Text style={[styles.text, { color: c.onSurface }]} numberOfLines={1}>{item.name}</Text>
              <Text style={[styles.price, { color: c.primary }]}>
                {item.retail_price_minor != null ? formatNaira(item.retail_price_minor / 100) : 'Ask for price'}
                {item.wholesale_tiers.length ? '  · wholesale' : ''}
              </Text>
            </View>
          </TouchableOpacity>
        )}
      />
    </SafeAreaView>
  );
};

const s = StyleSheet.create({
  topBar: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 8, paddingHorizontal: 16, paddingVertical: 10, borderBottomWidth: StyleSheet.hairlineWidth },
  roundBtn: { width: 36, height: 36, borderRadius: 18, borderWidth: 1, alignItems: 'center', justifyContent: 'center' },
  flex: { flex: 1, minWidth: 0 },
  cover: { width: '100%', height: 150, borderRadius: 12, overflow: 'hidden' },
  coverPlaceholder: { alignItems: 'center', justifyContent: 'center' },
  locBadge: { position: 'absolute', left: 12, bottom: 12, borderRadius: 8, flexDirection: 'row', alignItems: 'center', gap: 3, paddingHorizontal: 10, paddingVertical: 4 },
  nameRow: { flexDirection: 'row', alignItems: 'center', gap: 6 },
  actions: { flexDirection: 'row', gap: 8, marginTop: 4 },
  actionBtn: { flex: 1, flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 6, borderWidth: 1, borderRadius: 8, paddingVertical: 12 },
  thumb: { width: 56, height: 56, borderRadius: 8, backgroundColor: '#00000010' },
});

export default SellerPageScreen;

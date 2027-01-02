/** A seller's public storefront: profile, categories and products. */
import React, { useEffect, useState } from 'react';
import { Alert, FlatList, Image, StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import type { NavigationProp, RouteProp } from '@react-navigation/native';
import { MaterialIcons } from '@expo/vector-icons';
import { useTradeFairColors } from '@theme';
import { formatNaira } from '@utils/format';
import { apiService } from '../../services/api';
import type { MarketListing, SellerDetail } from '../../services/api';
import { Chip, styles } from './common';
import { ShopMap } from '../../maps/ShopMap';

type Props = {
  navigation: NavigationProp<any>;
  route: RouteProp<{ SellerPage: { sellerCode: string } }, 'SellerPage'>;
};

const ls = StyleSheet.create({
  band: { borderBottomLeftRadius: 28, borderBottomRightRadius: 28, padding: 16, paddingBottom: 20, gap: 14, marginHorizontal: -16, marginTop: -16 },
  topBar: { flexDirection: 'row', alignItems: 'center', gap: 10 },
  backBtn: { width: 36, height: 36, borderRadius: 18, backgroundColor: 'rgba(255,255,255,0.16)', alignItems: 'center', justifyContent: 'center' },
  topTitle: { color: '#FFFFFF', fontSize: 17, fontWeight: '700' },
  heroRow: { flexDirection: 'row', alignItems: 'center', gap: 14 },
  avatar: { width: 62, height: 62, borderRadius: 31, backgroundColor: '#FFFFFF', borderWidth: 2.5, borderColor: '#FDE400', alignItems: 'center', justifyContent: 'center' },
  avatarText: { color: '#00452D', fontSize: 24, fontWeight: '800' },
  nameRow: { flexDirection: 'row', alignItems: 'center', gap: 5 },
  name: { color: '#FFFFFF', fontSize: 20, fontWeight: '700', flexShrink: 1 },
  locRow: { flexDirection: 'row', alignItems: 'center', gap: 4 },
  locText: { color: 'rgba(255,255,255,0.88)', fontSize: 13, flexShrink: 1 },
  pill: { borderRadius: 999, backgroundColor: 'rgba(255,255,255,0.16)', paddingHorizontal: 10, paddingVertical: 5 },
  pillText: { color: '#FFFFFF', fontSize: 12, fontWeight: '600' },
  actionRow: { flexDirection: 'row', gap: 10 },
  actionBtn: { flex: 1, height: 48, borderRadius: 12, alignItems: 'center', justifyContent: 'center' },
  followBtn: { backgroundColor: '#FDE400' },
  followText: { color: '#201C00', fontSize: 15, fontWeight: '700' },
  followingBtn: { backgroundColor: 'rgba(255,255,255,0.18)' },
  followingText: { color: '#FFFFFF', fontSize: 15, fontWeight: '700' },
  outlineBtn: { height: 48, borderRadius: 12, borderWidth: 1, borderColor: 'rgba(255,255,255,0.55)', alignItems: 'center', justifyContent: 'center' },
  outlineBtnText: { color: '#FFFFFF', fontSize: 15, fontWeight: '600' },
  item: { borderRadius: 16, borderWidth: 1, overflow: 'hidden', marginHorizontal: 0 },
  itemPhoto: { width: '100%', aspectRatio: 1.18 },
  itemBody: { padding: 12, gap: 4 },
});

export const SellerPageScreen: React.FC<Props> = ({ navigation, route }) => {
  const c = useTradeFairColors();
  const code = route.params.sellerCode;
  const [seller, setSeller] = useState<SellerDetail | null>(null);
  const [items, setItems] = useState<MarketListing[]>([]);
  const [category, setCategory] = useState<string | undefined>();
  const [error, setError] = useState<string | null>(null);
  const [follow, setFollow] = useState<{ is_followed: boolean; followers_count: number } | null>(null);
  const [followBusy, setFollowBusy] = useState(false);

  useEffect(() => {
    apiService.getSeller(code).then((r) => (r.data ? setSeller(r.data) : setError(r.error ?? 'Seller not found.')));
    // Follow state needs a signed-in buyer; guests get the public count only.
    apiService.getSellerFollow(code).then((r) => r.data && setFollow(r.data)).catch(() => {});
  }, [code]);

  const toggleFollow = async () => {
    if (!follow || followBusy) return;
    setFollowBusy(true);
    const res = await apiService.setSellerFollow(code, !follow.is_followed);
    setFollowBusy(false);
    if (res.data) setFollow(res.data);
    else Alert.alert('Could not update follow', res.error ?? 'Try again.');
  };
  useEffect(() => {
    apiService.searchListings({ seller_code: code, category, limit: 50 }).then((r) => r.data && setItems(r.data.items));
  }, [code, category]);

  const message = async () => {
    const res = await apiService.startChat(code);
    if (res.success && res.data) navigation.navigate('ChatThread', { conversation: res.data });
    else Alert.alert('Could not open chat', res.error ?? 'Try again.');
  };

  return (
    <SafeAreaView style={styles.safe}>
      <FlatList
        data={items}
        keyExtractor={(i) => i.id}
        contentContainerStyle={styles.body}
        ListHeaderComponent={
          seller ? (
            <View style={{ gap: 8 }}>
              {/* Android storefront hero: emerald band, 28dp bottom corners, back row, gold-ringed avatar. */}
              <View style={[ls.band, { backgroundColor: c.primary }]}>
                <View style={ls.topBar}>
                  <TouchableOpacity onPress={() => navigation.goBack()} accessibilityRole="button" accessibilityLabel="Go back" style={ls.backBtn}>
                    <MaterialIcons name="arrow-back" size={20} color="#FFFFFF" />
                  </TouchableOpacity>
                  <Text style={ls.topTitle}>Verified Storefront</Text>
                </View>
                <View style={ls.heroRow}>
                  <View style={ls.avatar}>
                    <Text style={ls.avatarText}>{(seller.name || 'S').charAt(0).toUpperCase()}</Text>
                  </View>
                  <View style={[styles.flex, { gap: 3 }]}>
                    <View style={ls.nameRow}>
                      <Text style={ls.name} numberOfLines={1}>{seller.name}</Text>
                      {seller.verified ? <MaterialIcons name="verified" size={18} color="#FDE400" accessibilityLabel="Verified" /> : null}
                    </View>
                    {[seller.city, seller.state].some(Boolean) ? (
                      <View style={ls.locRow}>
                        <MaterialIcons name="location-on" size={14} color="#FDE400" />
                        <Text style={ls.locText}>{[seller.city, seller.state].filter(Boolean).join(', ')}</Text>
                      </View>
                    ) : null}
                  </View>
                </View>
                {seller.tagline ? <Text style={{ color: 'rgba(255,255,255,0.9)', fontSize: 14 }}>{seller.tagline}</Text> : null}
                <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
                  {seller.verified ? <View style={ls.pill}><Text style={ls.pillText}>Verified seller</Text></View> : null}
                  <View style={ls.pill}>
                    <Text style={ls.pillText}>{`${seller.categories.reduce((n, cat) => n + cat.listings, 0)} listings`}</Text>
                  </View>
                  <View style={ls.pill}>
                    <Text style={ls.pillText}>{`${(follow?.followers_count ?? seller.followers_count)} followers`}</Text>
                  </View>
                </View>
                <View style={ls.actionRow}>
                  {follow ? (
                    <TouchableOpacity
                      onPress={toggleFollow}
                      disabled={followBusy}
                      accessibilityRole="button"
                      accessibilityState={{ selected: follow.is_followed }}
                      style={[ls.actionBtn, follow.is_followed ? ls.followingBtn : ls.followBtn]}
                    >
                      <Text style={follow.is_followed ? ls.followingText : ls.followText}>
                        {follow.is_followed ? 'Following' : 'Follow shop'}
                      </Text>
                    </TouchableOpacity>
                  ) : null}
                  <TouchableOpacity onPress={message} accessibilityRole="button" style={[ls.actionBtn, ls.outlineBtn]}>
                    <Text style={ls.outlineBtnText}>Chat seller</Text>
                  </TouchableOpacity>
                </View>
              </View>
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
              {seller.tagline ? <Text style={styles.text}>{seller.tagline}</Text> : null}
              {seller.announcement ? <Text style={styles.card}>{seller.announcement}</Text> : null}
              {seller.description ? <Text style={styles.text}>{seller.description}</Text> : null}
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
          <TouchableOpacity
            style={[ls.item, { backgroundColor: c.surface, borderColor: c.divider }]}
            onPress={() => navigation.navigate('ListingDetail', { listingId: item.id })}
          >
            {item.photos[0] ? (
              <Image source={{ uri: apiService.mediaUrl(item.photos[0].url) }} style={ls.itemPhoto} resizeMode="cover" />
            ) : null}
            <View style={ls.itemBody}>
              <Text style={styles.text}>{item.name}</Text>
              <Text style={styles.price}>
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

export default SellerPageScreen;

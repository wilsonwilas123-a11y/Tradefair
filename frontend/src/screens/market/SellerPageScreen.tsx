/** A seller's public storefront: profile, categories and products. */
import React, { useEffect, useState } from 'react';
import { Alert, FlatList, Image, StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import type { NavigationProp, RouteProp } from '@react-navigation/native';
import { useTradeFairColors } from '@theme';
import { formatNaira } from '@utils/format';
import { apiService } from '../../services/api';
import type { MarketListing, SellerDetail } from '../../services/api';
import { Button, Chip, Header, styles } from './common';
import { ShopMap } from '../../maps/ShopMap';

type Props = {
  navigation: NavigationProp<any>;
  route: RouteProp<{ SellerPage: { sellerCode: string } }, 'SellerPage'>;
};

const ls = StyleSheet.create({
  band: { borderBottomLeftRadius: 28, borderBottomRightRadius: 28, padding: 20, gap: 6, marginHorizontal: -16, marginTop: -16 },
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

  return (
    <SafeAreaView style={styles.safe}>
      <Header title={seller?.name ?? 'Seller'} onBack={() => navigation.goBack()} />
      <FlatList
        data={items}
        keyExtractor={(i) => i.id}
        contentContainerStyle={styles.body}
        ListHeaderComponent={
          seller ? (
            <View style={{ gap: 8 }}>
              {/* Android storefront: emerald band with 28dp rounded bottom corners */}
              <View style={[ls.band, { backgroundColor: c.primary }]}>
                <Text style={[styles.h1, { color: '#FFFFFF' }]}>
                  {seller.name}
                  {seller.verified ? '  ✓' : ''}
                </Text>
                <Text style={[styles.muted, { color: 'rgba(255,255,255,0.86)' }]}>{[seller.city, seller.state].filter(Boolean).join(', ')}</Text>
                {seller.location_address ? <Text style={[styles.muted, { color: 'rgba(255,255,255,0.86)' }]}>{seller.location_address}</Text> : null}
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
              <Button label="Message seller" tone="plain" onPress={message} />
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

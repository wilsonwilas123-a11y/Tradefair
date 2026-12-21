/** Public discovery: search products or sellers, filter, page through results. */
import React, { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, FlatList, Image, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import type { NavigationProp } from '@react-navigation/native';
import { colors } from '@theme';
import { formatNaira } from '@utils/format';
import { apiService } from '../../services/api';
import type { MarketListing, SellerSummary } from '../../services/api';
import { Chip, Header, styles } from './common';

const PAGE = 20;
const SORTS = [
  { id: 'new', label: 'Newest' },
  { id: 'price_asc', label: 'Price: low' },
  { id: 'price_desc', label: 'Price: high' },
];

export const MarketHomeScreen: React.FC<{ navigation: NavigationProp<any>; onLogout?: () => void }> = ({
  navigation,
  onLogout,
}) => {
  const [mode, setMode] = useState<'products' | 'sellers'>('products');
  const [q, setQ] = useState('');
  const [submitted, setSubmitted] = useState('');
  const [category, setCategory] = useState<string | undefined>();
  const [categories, setCategories] = useState<string[]>([]);
  const [wholesale, setWholesale] = useState(false);
  const [inStock, setInStock] = useState(false);
  const [sort, setSort] = useState('new');
  const [items, setItems] = useState<(MarketListing | SellerSummary)[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    apiService.listCategories().then((r) => r.data && setCategories(r.data.map((c) => c.category)));
  }, []);

  const load = useCallback(
    async (offset: number) => {
      setLoading(true);
      setError(null);
      const res =
        mode === 'products'
          ? await apiService.searchListings({
              q: submitted || undefined, category, sort, limit: PAGE, offset,
              wholesale: wholesale || undefined, in_stock: inStock || undefined,
            })
          : await apiService.searchSellers({ q: submitted || undefined, limit: PAGE, offset });
      setLoading(false);
      if (!res.success || !res.data) {
        setError(res.error ?? 'Could not load results.');
        return;
      }
      setTotal(res.data.total);
      setItems((prev) => (offset === 0 ? res.data!.items : [...prev, ...res.data!.items]));
    },
    [mode, submitted, category, sort, wholesale, inStock],
  );

  useEffect(() => {
    load(0);
  }, [load]);

  return (
    <SafeAreaView style={styles.safe}>
      <Header
        title="Marketplace"
        onBack={() => navigation.canGoBack() && navigation.goBack()}
        right={
          <View style={styles.row}>
            <TouchableOpacity onPress={() => navigation.navigate('MyOrders')}>
              <Text style={styles.link}>Orders</Text>
            </TouchableOpacity>
            <TouchableOpacity onPress={() => navigation.navigate('Messages')}>
              <Text style={styles.link}>Chat</Text>
            </TouchableOpacity>
            {onLogout ? (
              <TouchableOpacity onPress={onLogout}>
                <Text style={styles.link}>Log out</Text>
              </TouchableOpacity>
            ) : null}
          </View>
        }
      />
      <View style={[styles.body, { paddingBottom: 0 }]}>
        <TextInput
          style={styles.input}
          value={q}
          onChangeText={setQ}
          onSubmitEditing={() => setSubmitted(q.trim())}
          returnKeyType="search"
          placeholder={mode === 'products' ? 'Search products' : 'Search sellers'}
          placeholderTextColor={colors.outline}
        />
        <View style={styles.wrap}>
          <Chip label="Products" on={mode === 'products'} onPress={() => setMode('products')} />
          <Chip label="Sellers" on={mode === 'sellers'} onPress={() => setMode('sellers')} />
          {mode === 'products' ? (
            <>
              <Chip label="Wholesale" on={wholesale} onPress={() => setWholesale(!wholesale)} />
              <Chip label="In stock" on={inStock} onPress={() => setInStock(!inStock)} />
              {SORTS.map((s) => (
                <Chip key={s.id} label={s.label} on={sort === s.id} onPress={() => setSort(s.id)} />
              ))}
              {categories.map((c) => (
                <Chip key={c} label={c} on={category === c} onPress={() => setCategory(category === c ? undefined : c)} />
              ))}
            </>
          ) : null}
        </View>
      </View>
      <FlatList
        data={items}
        keyExtractor={(i) => ('id' in i ? i.id : i.seller_code)}
        contentContainerStyle={styles.body}
        onEndReachedThreshold={0.4}
        onEndReached={() => !loading && items.length < total && load(items.length)}
        ListEmptyComponent={
          loading ? <ActivityIndicator color={colors.primary} /> : <Text style={styles.empty}>{error ?? 'Nothing found.'}</Text>
        }
        renderItem={({ item }) =>
          'id' in item ? (
            <TouchableOpacity
              style={[styles.card, styles.row]}
              onPress={() => navigation.navigate('ListingDetail', { listingId: item.id })}
            >
              {item.photos[0] ? (
                <Image source={{ uri: apiService.mediaUrl(item.photos[0].url) }} style={{ width: 64, height: 64, borderRadius: 10 }} />
              ) : null}
              <View style={styles.flex}>
                <Text style={styles.text}>{item.name}</Text>
                <Text style={styles.muted}>
                  {item.seller.name}
                  {item.seller.city ? ` · ${item.seller.city}` : ''}
                </Text>
                <Text style={styles.price}>
                  {item.retail_price_minor != null ? formatNaira(item.retail_price_minor / 100) : 'Ask for price'}
                  {item.wholesale_tiers.length ? '  · wholesale' : ''}
                  {item.in_stock ? '' : '  · out of stock'}
                </Text>
              </View>
            </TouchableOpacity>
          ) : (
            <TouchableOpacity
              style={styles.card}
              onPress={() => navigation.navigate('SellerPage', { sellerCode: item.seller_code })}
            >
              <Text style={styles.text}>
                {item.name}
                {item.verified ? '  ✓' : ''}
              </Text>
              <Text style={styles.muted}>
                {[item.city, item.state].filter(Boolean).join(', ')} · {item.listings} products
              </Text>
              {item.tagline ? <Text style={styles.muted}>{item.tagline}</Text> : null}
            </TouchableOpacity>
          )
        }
      />
    </SafeAreaView>
  );
};

export default MarketHomeScreen;

/** Public discovery: search products or sellers, filter, page through results. */
import React, { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, FlatList, Image, StyleSheet, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { MaterialIcons } from '@expo/vector-icons';
import type { NavigationProp, ParamListBase } from '@react-navigation/native';
import { useTradeFairColors } from '@theme';
import { formatNaira } from '@utils/format';
import { apiService } from '../../services/api';
import type { MarketListing, SellerSummary } from '../../services/api';
import { Chip, styles } from './common';
import { AdBox } from '../../ads/AdBox';
import { SellerAdCard } from '../../ads/SellerAdCard';
import { useFeedAd } from '../../ads/useFeedAd';
import { loadEntitlements } from '../../utils/entitlements';
import { AD_AFTER_ITEMS } from '../../ads/adConfig';
import { useAppLocale } from '../../i18n';

const PAGE = 20;
const SORTS = [
  { id: 'new', label: 'Newest' },
  { id: 'price_asc', label: 'Price: low' },
  { id: 'price_desc', label: 'Price: high' },
];

export const MarketHomeScreen: React.FC<{
  navigation: NavigationProp<ParamListBase>;
  onLogout?: () => void;
  /** Derived from the authenticated server age-policy status; defaults to teen-safe. */
  serverIsUnder18?: boolean;
}> = ({
  navigation,
  onLogout,
  serverIsUnder18 = true,
}) => {
  const c = useTradeFairColors();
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
  const { t } = useAppLocale();

  const [adsRemoved, setAdsRemoved] = useState(false);
  useEffect(() => {
    loadEntitlements().then((view) => setAdsRemoved(!!view?.features.includes('ads:none')));
  }, []);
  const ad = useFeedAd(items.length > 0 && !adsRemoved, serverIsUnder18);
  const adIndex = Math.min(AD_AFTER_ITEMS, items.length) - 1;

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
      {/* Flagship TradeFair top bar: emerald brand mark, title, location, dual-mode pill. */}
      <View style={[brandStyles.brandHeader, { borderColor: c.outlineVariant, backgroundColor: c.surface }]}>
        <View style={brandStyles.brandLeft}>
          <View style={[brandStyles.brandMark, { backgroundColor: c.primary }]}>
            <MaterialIcons name="storefront" size={18} color={c.onPrimary} />
          </View>
          <View style={styles.flex}>
            <Text style={[brandStyles.brandTitle, { color: c.onSurface }]}>TradeFair</Text>
            <View style={brandStyles.locationPill}>
              <MaterialIcons name="location-on" size={13} color={c.primary} />
              <Text style={[brandStyles.locationText, { color: c.primary }]}>Near you</Text>
              <MaterialIcons name="expand-more" size={13} color={c.primary} />
            </View>
          </View>
        </View>
        <View style={brandStyles.brandRight}>
          {/* Dual-mode Shop / Sell pill */}
          <View style={[brandStyles.modePill, { backgroundColor: c.surfaceContainerLow, borderColor: c.outlineVariant }]}>
            <TouchableOpacity onPress={() => setMode('products')} accessibilityRole="button"
              style={[brandStyles.modeTab, mode === 'products' && { backgroundColor: c.primary }]}>
              <Text style={[brandStyles.modeText, mode === 'products' ? { color: c.onPrimary } : { color: c.onSurfaceVariant }]}>Shop</Text>
            </TouchableOpacity>
            <TouchableOpacity onPress={() => setMode('sellers')} accessibilityRole="button"
              style={[brandStyles.modeTab, mode === 'sellers' && { backgroundColor: c.primary }]}>
              <Text style={[brandStyles.modeText, mode === 'sellers' ? { color: c.onPrimary } : { color: c.onSurfaceVariant }]}>Sell</Text>
            </TouchableOpacity>
          </View>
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
            <TouchableOpacity accessibilityRole="button" accessibilityLabel={t('languageSettings')}
              onPress={() => navigation.navigate('LanguageSettings')} style={{ minWidth: 44, minHeight: 44, alignItems: 'center', justifyContent: 'center' }}>
              <MaterialIcons name="language" size={22} color={c.primary} />
            </TouchableOpacity>
          </View>
        </View>
      </View>
      <View style={[styles.body, { paddingBottom: 0 }]}>
        <TextInput
          style={styles.input}
          value={q}
          onChangeText={setQ}
          onSubmitEditing={() => setSubmitted(q.trim())}
          returnKeyType="search"
          placeholder={mode === 'products' ? 'Search products' : 'Search sellers'}
          placeholderTextColor={c.outline}
        />
        <View style={styles.wrap}>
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
          loading ? <ActivityIndicator color={c.primary} /> : <Text style={styles.empty}>{error ?? 'Nothing found.'}</Text>
        }
        extraData={ad}
        renderItem={({ item, index }) => (
          <View style={{ gap: 12 }}>
            {'id' in item ? (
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
                    {item.seller.verified ? '  ✓' : ''}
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
            )}
            {index === adIndex ? (ad ? <AdBox ad={ad} /> : !adsRemoved ? <SellerAdCard navigation={navigation} /> : null) : null}
          </View>
        )}
      />
    </SafeAreaView>
  );
};

const brandStyles = StyleSheet.create({
  brandHeader: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 10, paddingHorizontal: 16, paddingVertical: 8, minHeight: 60, borderBottomWidth: StyleSheet.hairlineWidth },
  brandLeft: { flexDirection: 'row', alignItems: 'center', gap: 10, minWidth: 0 },
  brandMark: { width: 32, height: 32, borderRadius: 8, alignItems: 'center', justifyContent: 'center', flexShrink: 0 },
  brandTitle: { fontSize: 18, fontWeight: '700', letterSpacing: -0.2 },
  locationPill: { flexDirection: 'row', alignItems: 'center', gap: 2, marginTop: 2 },
  locationText: { fontSize: 12, fontWeight: '500' },
  brandRight: { flexDirection: 'row', alignItems: 'center', gap: 10 },
  modePill: { flexDirection: 'row', borderRadius: 999, padding: 2, borderWidth: 1 },
  modeTab: { borderRadius: 999, paddingHorizontal: 12, paddingVertical: 5 },
  modeText: { fontSize: 13, fontWeight: '600' },
});

export default MarketHomeScreen;

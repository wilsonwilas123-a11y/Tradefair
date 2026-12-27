/** Public discovery: search products or sellers, filter, page through results. */
import React, { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, FlatList, Image, ScrollView, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { MaterialIcons } from '@expo/vector-icons';
import type { NavigationProp, ParamListBase } from '@react-navigation/native';
import { useTradeFairColors } from '@theme';
import { formatNaira } from '@utils/format';
import { apiService } from '../../services/api';
import type { MarketListing, SellerSummary } from '../../services/api';
import { Chip, Header, useMarketStyles } from './common';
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
  const styles = useMarketStyles();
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
      <Header
        title="Marketplace"
        onBack={() => navigation.canGoBack() && navigation.goBack()}
        right={
          <View style={[styles.row, { gap: 0 }]}>
            <TouchableOpacity accessibilityRole="button" accessibilityLabel="My orders"
              onPress={() => navigation.navigate('MyOrders')} style={styles.iconButton}>
              <MaterialIcons name="receipt-long" size={22} color={c.onSurface} />
            </TouchableOpacity>
            <TouchableOpacity accessibilityRole="button" accessibilityLabel="Messages"
              onPress={() => navigation.navigate('Messages')} style={styles.iconButton}>
              <MaterialIcons name="chat-bubble-outline" size={22} color={c.onSurface} />
            </TouchableOpacity>
            <TouchableOpacity accessibilityRole="button" accessibilityLabel={t('languageSettings')}
              onPress={() => navigation.navigate('LanguageSettings')} style={styles.iconButton}>
              <MaterialIcons name="language" size={22} color={c.onSurface} />
            </TouchableOpacity>
            {onLogout ? (
              <TouchableOpacity accessibilityRole="button" accessibilityLabel="Log out"
                onPress={onLogout} style={styles.iconButton}>
                <MaterialIcons name="logout" size={22} color={c.onSurfaceVariant} />
              </TouchableOpacity>
            ) : null}
          </View>
        }
      />
      <View style={[styles.body, { paddingBottom: 4 }]}>
        <View style={[styles.input, styles.row, { gap: 10 }]}>
          <MaterialIcons name="search" size={20} color={c.onSurfaceVariant} />
          <TextInput
            style={[styles.flex, { ...styles.text, minHeight: 46, color: c.onSurface }]}
            value={q}
            onChangeText={setQ}
            onSubmitEditing={() => setSubmitted(q.trim())}
            returnKeyType="search"
            accessibilityLabel={mode === 'products' ? 'Search products' : 'Search sellers'}
            placeholder={mode === 'products' ? 'Search products' : 'Search sellers'}
            placeholderTextColor={c.outline}
          />
          {q ? (
            <TouchableOpacity accessibilityRole="button" accessibilityLabel="Clear search"
              onPress={() => { setQ(''); setSubmitted(''); }} hitSlop={{ top: 12, bottom: 12, left: 12, right: 12 }}>
              <MaterialIcons name="close" size={18} color={c.onSurfaceVariant} />
            </TouchableOpacity>
          ) : null}
        </View>
      </View>
      <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ flexGrow: 0 }}
        contentContainerStyle={[styles.row, { paddingHorizontal: 16, paddingVertical: 8 }]}>
        <View style={styles.row}>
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
      </ScrollView>
      <FlatList
        data={items}
        keyExtractor={(i) => ('id' in i ? i.id : i.seller_code)}
        contentContainerStyle={styles.body}
        onEndReachedThreshold={0.4}
        onEndReached={() => !loading && items.length < total && load(items.length)}
        ListEmptyComponent={
          loading ? (
            <ActivityIndicator color={c.primary} style={{ marginTop: 40 }} accessibilityLabel="Loading results" />
          ) : (
            <View style={[styles.center, { marginTop: 24 }]} accessibilityLiveRegion="polite">
              <MaterialIcons name={error ? 'wifi-off' : 'search-off'} size={36} color={c.onSurfaceVariant} />
              <Text style={styles.h1}>{error ? 'Could not load results' : 'Nothing found'}</Text>
              <Text style={[styles.muted, { textAlign: 'center' }]}>
                {error ?? 'Try another search term or clear a filter.'}
              </Text>
              {error ? (
                <TouchableOpacity accessibilityRole="button" onPress={() => load(0)}
                  style={[styles.button, styles.buttonPlain, { alignSelf: 'stretch' }]}>
                  <Text style={[styles.buttonText, styles.buttonPlainText]}>Try again</Text>
                </TouchableOpacity>
              ) : null}
            </View>
          )
        }
        ListFooterComponent={
          loading && items.length > 0 ? <ActivityIndicator color={c.primary} style={{ paddingVertical: 16 }} /> : undefined
        }
        extraData={ad}
        renderItem={({ item, index }) => (
          <View style={{ gap: 12 }}>
            {'id' in item ? (
              <TouchableOpacity
                style={[styles.card, styles.row, { gap: 12, alignItems: 'flex-start' }]}
                accessibilityRole="button"
                accessibilityLabel={[
                  item.name,
                  item.retail_price_minor != null ? formatNaira(item.retail_price_minor / 100) : 'Ask for price',
                  `sold by ${item.seller.name}${item.seller.verified ? ', verified seller' : ''}`,
                  item.in_stock ? null : 'out of stock',
                ].filter(Boolean).join(', ')}
                onPress={() => navigation.navigate('ListingDetail', { listingId: item.id })}
              >
                {item.photos[0] ? (
                  <Image source={{ uri: apiService.mediaUrl(item.photos[0].url) }}
                    style={{ width: 76, height: 76, borderRadius: 10, backgroundColor: c.surfaceContainerHigh }} />
                ) : (
                  <View style={{ width: 76, height: 76, borderRadius: 10, backgroundColor: c.surfaceContainer, alignItems: 'center', justifyContent: 'center' }}>
                    <MaterialIcons name="image-not-supported" size={24} color={c.onSurfaceVariant} />
                  </View>
                )}
                <View style={[styles.flex, { gap: 3 }]}>
                  <Text style={[styles.text, { fontFamily: styles.h2.fontFamily }]} numberOfLines={2}>{item.name}</Text>
                  <View style={[styles.row, { gap: 4 }]}>
                    <Text style={[styles.muted, { flexShrink: 1 }]} numberOfLines={1}>
                      {item.seller.name}{item.seller.city ? ` · ${item.seller.city}` : ''}
                    </Text>
                    {item.seller.verified ? <MaterialIcons name="verified" size={14} color={c.primary} /> : null}
                  </View>
                  <Text style={styles.price}>
                    {item.retail_price_minor != null ? formatNaira(item.retail_price_minor / 100) : 'Ask for price'}
                  </Text>
                  {item.wholesale_tiers.length || !item.in_stock ? (
                    <View style={[styles.row, { gap: 6 }]}>
                      {item.wholesale_tiers.length ? (
                        <Text style={[styles.muted, { color: c.onSecondaryContainer, backgroundColor: c.secondaryContainer, paddingHorizontal: 8, paddingVertical: 2, borderRadius: 6 }]}>Wholesale</Text>
                      ) : null}
                      {!item.in_stock ? (
                        <Text style={[styles.muted, { color: c.onErrorContainer, backgroundColor: c.errorContainer, paddingHorizontal: 8, paddingVertical: 2, borderRadius: 6 }]}>Out of stock</Text>
                      ) : null}
                    </View>
                  ) : null}
                </View>
              </TouchableOpacity>
            ) : (
              <TouchableOpacity
                style={[styles.card, styles.row, { gap: 12 }]}
                accessibilityRole="button"
                accessibilityLabel={`${item.name}${item.verified ? ', verified seller' : ''}, ${item.listings} products`}
                onPress={() => navigation.navigate('SellerPage', { sellerCode: item.seller_code })}
              >
                <View style={{ width: 48, height: 48, borderRadius: 12, backgroundColor: c.primaryContainer, alignItems: 'center', justifyContent: 'center' }}>
                  <MaterialIcons name="storefront" size={24} color={c.onPrimaryContainer} />
                </View>
                <View style={[styles.flex, { gap: 2 }]}>
                  <View style={[styles.row, { gap: 4 }]}>
                    <Text style={[styles.text, { flexShrink: 1, fontFamily: styles.h2.fontFamily }]} numberOfLines={1}>{item.name}</Text>
                    {item.verified ? <MaterialIcons name="verified" size={14} color={c.primary} /> : null}
                  </View>
                  <Text style={styles.muted} numberOfLines={1}>
                    {[item.city, item.state].filter(Boolean).join(', ')} · {item.listings} products
                  </Text>
                  {item.tagline ? <Text style={styles.muted} numberOfLines={2}>{item.tagline}</Text> : null}
                </View>
                <MaterialIcons name="chevron-right" size={22} color={c.onSurfaceVariant} />
              </TouchableOpacity>
            )}
            {index === adIndex ? (ad ? <AdBox ad={ad} /> : !adsRemoved ? <SellerAdCard navigation={navigation} /> : null) : null}
          </View>
        )}
      />
    </SafeAreaView>
  );
};

export default MarketHomeScreen;

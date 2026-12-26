import React, { useState } from 'react';
import { Image, ScrollView, StyleSheet, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { MaterialIcons } from '@expo/vector-icons';
import { lightColors, typography, useTradeFairColors } from '@theme';
import type { MarketListing, MarketRow } from '../services/api';
import { MarketHubsRail, SellersRail } from './discover/DiscoverRails';

export type DiscoverScope = 'All' | 'Market Hubs' | 'Users' | 'Products';
interface Props {
  query: string;
  onQuery: (value: string) => void;
  scope: DiscoverScope;
  onScope: (value: DiscoverScope) => void;
  city: string;
  onCity: (value: string) => void;
  listings: MarketListing[];
  listingError: string | null;
  renderListing: (item: MarketListing) => React.ReactNode;
  onHub: (market: MarketRow) => void;
  onSeller: (code: string) => void;
  onChat: (code: string) => void;
}
const scopes: { name: DiscoverScope; icon?: React.ComponentProps<typeof MaterialIcons>['name'] }[] = [
  { name: 'All' }, { name: 'Market Hubs', icon: 'storefront' }, { name: 'Users', icon: 'group' }, { name: 'Products', icon: 'inventory-2' },
];

const previewProducts = [
  { name: 'Commercial Espresso Grinder', hub: 'Computer Village', price: '₦185,000', tag: 'Wholesale', image: require('../assets/marketplace-preview/product_2.jpg') },
  { name: 'Ariaria Handcrafted Tote', hub: 'Ariaria Market', price: '₦28,500', tag: 'MOQ 5', image: require('../assets/marketplace-preview/product_4.jpg') },
  { name: 'Nordic Ceramic Tea Set', hub: 'Balogun Market', price: '₦34,000', tag: 'In Stock', image: require('../assets/marketplace-preview/product_3.jpg') },
  { name: 'Ceremonial Matcha Tins', hub: 'Mile 12 Fresh', price: '₦14,200', tag: 'Bulk Deal', image: require('../assets/marketplace-preview/product_5.jpg') },
];

export function DiscoverContent(p: Props) {
  const c = useTradeFairColors();
  const light = c === lightColors;
  const neutral = light ? '#F9FAF9' : c.surfaceContainerLow;
  const q = p.query.trim().toLowerCase();
  const showHubs = p.scope === 'All' || p.scope === 'Market Hubs';
  const showUsers = p.scope === 'All' || p.scope === 'Users';
  const showProducts = p.scope === 'All' || p.scope === 'Products';
  const demoProducts = !p.listings.length ? previewProducts.filter(v => !q || (v.name + ' ' + v.hub).toLowerCase().includes(q)) : [];
  const [savedPreview, setSavedPreview] = useState<string[]>([]);
  const heading = (title: string, detail: string) => <View style={s.line}>
    <Text accessibilityRole="header" style={[typography.titleLg, s.flex, { color: c.onSurface }]}>{title}</Text>
    <Text style={[typography.labelSm, { color: c.onSurfaceVariant }]}>{detail}</Text>
  </View>;
  return <View style={s.content}>
    <View style={s.section}>
      <View style={[s.search, { backgroundColor: light ? c.field : c.surfaceContainerHigh, borderColor: c.divider }]}>
        <MaterialIcons name="travel-explore" size={20} color={c.primary} />
        <TextInput value={p.query} onChangeText={p.onQuery} placeholder="Search hubs, products, or @users..."
          accessibilityLabel="Search market hubs, products, services or users" placeholderTextColor={c.onSurfaceVariant}
          style={[typography.bodyMd, s.flex, { color: c.onSurface }]} />
        {!!p.query && <TouchableOpacity onPress={() => p.onQuery('')} accessibilityLabel="Clear search">
          <MaterialIcons name="close" size={20} color={c.onSurfaceVariant} /></TouchableOpacity>}
      </View>
      <ScrollView horizontal style={s.rail} showsHorizontalScrollIndicator={false} contentContainerStyle={s.row}>
        {scopes.map(scope => {
          const active = p.scope === scope.name;
          return <TouchableOpacity key={scope.name} accessibilityRole="tab" accessibilityState={{ selected: active }}
            onPress={() => p.onScope(scope.name)} style={[s.pill, { backgroundColor: active ? c.primaryContainer : neutral, borderColor: active ? c.primaryContainer : c.divider }]}>
            {scope.icon && <MaterialIcons name={scope.icon} size={16} color={active ? c.onPrimaryContainer : c.onSurfaceVariant} />}
            <Text style={[typography.labelMd, { color: active ? c.onPrimaryContainer : c.onSurfaceVariant }]}>{scope.name}</Text>
          </TouchableOpacity>;
        })}
      </ScrollView>
    </View>
    {showHubs && <MarketHubsRail city={p.city} query={p.query} onSelect={p.onHub} />}
    {showUsers && <SellersRail query={p.query} city={p.city} onSelect={p.onSeller} onChat={p.onChat} />}
    {showProducts && !!(p.listings.length || demoProducts.length) && <View style={s.section}>
      {heading('Products & Services', demoProducts.length ? 'Sample listings' : 'Live listings')}
      <View style={s.grid}>{p.listings.map(p.renderListing)}
        {demoProducts.map(product => <View key={product.name} style={[s.product, { backgroundColor: light ? '#FFFFFF' : neutral, borderColor: c.divider }]}>
          <View>
            <Image source={product.image} style={s.productImage} resizeMode="cover" />
            <View style={s.badge}><Text style={s.badgeText}>{product.tag}</Text></View>
          </View>
          <View style={s.productBody}>
            <Text style={[typography.labelMd, { color: c.onSurface }]}>{product.name}</Text>
            <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>{product.hub}</Text>
            <View style={s.line}>
              <Text style={[typography.monoSm, s.flex, { color: c.primary }]}>{product.price}</Text>
              <TouchableOpacity accessibilityLabel={'Save ' + product.name} onPress={() => setSavedPreview(old => old.includes(product.name) ? old.filter(n => n !== product.name) : [...old, product.name])}
                style={[s.saveButton, { backgroundColor: neutral, borderColor: c.divider }]}>
                <MaterialIcons name={savedPreview.includes(product.name) ? 'bookmark' : 'bookmark-border'} size={17} color={c.primary} />
              </TouchableOpacity>
            </View>
          </View>
        </View>)}
      </View>
    </View>}
    {showProducts && p.listingError && !demoProducts.length && <Text style={[typography.bodySm, { color: c.error }]}>{p.listingError}</Text>}
    {showProducts && !p.listings.length && !demoProducts.length && <View style={[s.empty, { backgroundColor: neutral, borderColor: c.divider }]}>
      <MaterialIcons name="search-off" size={30} color={c.onSurfaceVariant} />
      <Text style={[typography.titleMd, { color: c.onSurface }]}>No matches found</Text>
      <Text style={[typography.bodySm, { color: c.onSurfaceVariant, textAlign: 'center' }]}>Try another hub name, @username, or product keyword.</Text>
      <TouchableOpacity onPress={() => { p.onQuery(''); p.onCity('All Nigeria'); p.onScope('All'); }}
        style={[s.pill, { backgroundColor: c.primaryContainer, borderColor: c.primaryContainer }]}>
        <Text style={[typography.labelMd, { color: c.onPrimaryContainer }]}>Reset Search</Text></TouchableOpacity>
    </View>}
  </View>;
}

const s = StyleSheet.create({
  content: { paddingHorizontal: 16, paddingTop: 12, paddingBottom: 24, gap: 20 },
  section: { gap: 10 }, flex: { flex: 1, minWidth: 0 },
  line: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  row: { flexDirection: 'row', alignItems: 'center', gap: 10 },
  rail: { height: 38, flexGrow: 0, flexShrink: 0 },
  search: { minHeight: 46, borderRadius: 24, borderWidth: 1, flexDirection: 'row', alignItems: 'center', gap: 10, paddingHorizontal: 14 },
  pill: { borderRadius: 24, borderWidth: 1, paddingHorizontal: 14, paddingVertical: 6, flexDirection: 'row', alignItems: 'center', gap: 6 },
  product: { width: '48%', borderRadius: 14, borderWidth: 1, overflow: 'hidden' },
  productImage: { width: '100%', height: 128 },
  productBody: { padding: 12, gap: 4, flex: 1 },
  badge: { position: 'absolute', top: 8, left: 8, backgroundColor: '#FDE400', borderRadius: 12, paddingHorizontal: 8, paddingVertical: 2 },
  badgeText: { color: '#201C00', fontSize: 12, fontWeight: '600' },
  saveButton: { width: 32, height: 32, borderRadius: 16, borderWidth: 1, alignItems: 'center', justifyContent: 'center' },
  grid: { flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'space-between', gap: 8 },
  empty: { padding: 24, borderRadius: 16, borderWidth: 1, alignItems: 'center', gap: 8 },
});

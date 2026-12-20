import React, { useEffect, useState } from 'react';
import { ActivityIndicator, Image, ScrollView, StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { MaterialIcons } from '@expo/vector-icons';
import { typography, useTradeFairColors } from '@theme';
import { formatNaira } from '@utils/format';
import { apiService, type Product } from '../services/api';

interface Props {
  businessId: string;
  name?: string | null;
  tagline?: string | null;
  description?: string | null;
  cover?: string | null;
  logo?: string | null;
  announcement?: string | null;
  phone?: string | null;
  email?: string | null;
}
export function StorefrontPreview({ businessId, name, tagline, description, cover, logo, announcement, phone, email }: Props) {
  const c = useTradeFairColors();
  const [tab, setTab] = useState('Catalog');
  const [products, setProducts] = useState<Product[] | null>(null);
  const [error, setError] = useState('');
  const load = () => {
    setError(''); setProducts(null);
    apiService.listProducts(businessId).then(res => {
      if (res.success && res.data) setProducts(res.data);
      else setError(res.error ?? 'Could not load the catalog.');
    });
  };
  useEffect(load, [businessId]);
  return <ScrollView showsVerticalScrollIndicator={false}>
    {cover ? <Image source={{ uri: cover }} style={s.cover} /> :
      <View style={[s.cover, s.placeholder, { backgroundColor: c.primaryContainer }]}><MaterialIcons name="storefront" size={52} color={c.onPrimaryContainer} /></View>}
    <View style={s.info}>
      {logo ? <Image source={{ uri: logo }} style={s.logo} /> : null}
      <Text style={[typography.headlineMd, { color: c.onSurface }]}>{name || 'Your storefront'}</Text>
      {!!tagline && <Text style={[typography.bodyMd, { color: c.onSurfaceVariant }]}>{tagline}</Text>}
      {!!announcement && <View style={[s.notice, { backgroundColor: c.primaryContainer }]}>
        <Text style={[typography.labelMd, { color: c.onPrimaryContainer }]}>{announcement}</Text>
      </View>}
      <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>Storefront preview</Text>
    </View>
    <View style={[s.tabs, { borderColor: c.divider }]}>{['Catalog', 'About'].map(t =>
      <TouchableOpacity key={t} onPress={() => setTab(t)} style={[s.tab, { backgroundColor: t === tab ? c.primaryContainer : c.field }]}>
        <Text style={[typography.labelMd, { color: t === tab ? c.onPrimaryContainer : c.onSurface }]}>{t}</Text>
      </TouchableOpacity>)}</View>
    {tab === 'About' ? <View style={s.info}>
      <Text style={[typography.titleLg, { color: c.onSurface }]}>About the shop</Text>
      <Text style={[typography.bodyMd, { color: c.onSurfaceVariant }]}>{description || 'No description added yet.'}</Text>
      {!!phone && <Text style={[typography.bodyMd, { color: c.onSurface }]}>{phone}</Text>}
      {!!email && <Text style={[typography.bodyMd, { color: c.onSurface }]}>{email}</Text>}
    </View> : <View style={s.info}>
      {error ? <><Text style={{ color: c.error }}>{error}</Text><TouchableOpacity onPress={load}><Text style={{ color: c.primary }}>Try again</Text></TouchableOpacity></>
        : products === null ? <ActivityIndicator color={c.primary} />
        : products.length === 0 ? <Text style={[typography.bodyMd, { color: c.onSurfaceVariant }]}>Your catalog is empty.</Text>
        : <View style={s.grid}>{products.map(p => <View key={p.id} style={[s.product, { borderColor: c.divider, backgroundColor: c.subtle }]}>
          <View style={[s.productImage, { backgroundColor: c.field }]}><MaterialIcons name="inventory-2" size={30} color={c.outline} /></View>
          <View style={s.productCopy}><Text style={[typography.titleMd, { color: c.onSurface }]}>{p.name}</Text>
            <Text style={[typography.labelMd, { color: c.primary }]}>{p.sale_price_minor === null ? 'Price unavailable' : formatNaira(p.sale_price_minor / 100)}</Text></View>
        </View>)}</View>}
    </View>}
  </ScrollView>;
}
const s = StyleSheet.create({
  cover: { width: '100%', height: 150 }, placeholder: { alignItems: 'center', justifyContent: 'center' },
  logo: { width: 52, height: 52, borderRadius: 10 }, info: { padding: 16, gap: 8 },
  notice: { padding: 10, borderRadius: 8 }, tabs: { flexDirection: 'row', gap: 8, padding: 16, borderTopWidth: StyleSheet.hairlineWidth, borderBottomWidth: StyleSheet.hairlineWidth },
  tab: { paddingHorizontal: 16, paddingVertical: 8, borderRadius: 20 }, grid: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  product: { width: '48%', borderWidth: 1, borderRadius: 10, overflow: 'hidden' }, productImage: { aspectRatio: 1.4, alignItems: 'center', justifyContent: 'center' },
  productCopy: { padding: 10, gap: 4 },
});

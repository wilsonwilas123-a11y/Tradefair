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
  category?: string | null;
  verified?: boolean;
  location?: string | null;
  onMessage?: () => void;
}
export function StorefrontPreview({ businessId, name, tagline, description, cover, logo, announcement, phone, email, category, verified, location, onMessage }: Props) {
  const c = useTradeFairColors();
  const [tab, setTab] = useState('Catalog');
  const [following, setFollowing] = useState(false);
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
    {/* Cover with overlay badge */}
    <View>
      {cover ? <Image source={{ uri: cover }} style={s.cover} /> :
        <View style={[s.cover, s.placeholder, { backgroundColor: c.surfaceContainerLow }]}><MaterialIcons name="storefront" size={52} color={c.onSurfaceVariant} /></View>}
      {(!!location || !!announcement) && (
        <View style={[s.badge, { backgroundColor: c.inverseSurface }]}>
          <MaterialIcons name="location-on" size={13} color={c.inverseOnSurface} />
          <Text style={[typography.monoSm, { color: c.inverseOnSurface }]} numberOfLines={1}>{location || announcement}</Text>
        </View>
      )}
    </View>
    {/* Profile: overlapping logo, name, tagline, actions */}
    <View style={s.profile}>
      <View style={s.logoRow}>
        {logo ? <Image source={{ uri: logo }} style={[s.logo, { borderColor: c.surface }]} /> :
          <View style={[s.logo, { backgroundColor: c.primaryContainer, borderColor: c.surface, alignItems: 'center', justifyContent: 'center' }]}><MaterialIcons name="storefront" size={26} color={c.onPrimaryContainer} /></View>}
        {!!category && (
          <View style={[s.categoryBadge, { backgroundColor: c.secondaryContainer }]}>
            <Text style={[typography.labelSm, { color: c.onSecondaryContainer }]}>{category}</Text>
          </View>
        )}
      </View>
      <View style={s.nameRow}>
        <Text style={[typography.headlineMd, { color: c.onSurface }]} numberOfLines={1}>{name || 'Your storefront'}</Text>
        {verified ? <MaterialIcons name="verified" size={22} color={c.primary} /> : null}
      </View>
      {!!tagline && <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>{tagline}</Text>}
      <View style={s.actions}>
        <TouchableOpacity onPress={() => setFollowing((v) => !v)} accessibilityRole="button"
          style={[s.actionBtn, { borderColor: c.outlineVariant, backgroundColor: c.surface }]}>
          <MaterialIcons name={following ? 'person-remove' : 'person-add'} size={20} color={c.onSurface} />
          <Text style={[typography.labelLg, { color: c.onSurface }]}>{following ? 'Following' : 'Follow'}</Text>
        </TouchableOpacity>
        <TouchableOpacity onPress={onMessage} accessibilityRole="button"
          style={[s.actionBtn, { backgroundColor: c.primary }]}>
          <MaterialIcons name="chat" size={20} color={c.onPrimary} />
          <Text style={[typography.labelLg, { color: c.onPrimary }]}>Message</Text>
        </TouchableOpacity>
      </View>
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
  badge: { position: 'absolute', bottom: 12, right: 12, flexDirection: 'row', alignItems: 'center', gap: 3, borderRadius: 8, paddingHorizontal: 10, paddingVertical: 4 },
  profile: { padding: 16, paddingTop: 4, gap: 8 },
  logoRow: { flexDirection: 'row', alignItems: 'flex-end', justifyContent: 'space-between', marginTop: -36 },
  logo: { width: 64, height: 64, borderRadius: 12 },
  categoryBadge: { borderRadius: 8, paddingHorizontal: 10, paddingVertical: 4, paddingBottom: 6 },
  nameRow: { flexDirection: 'row', alignItems: 'center', gap: 6, marginTop: 4 },
  actions: { flexDirection: 'row', gap: 8, marginTop: 4 },
  actionBtn: { flex: 1, flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 6, borderWidth: 1, borderRadius: 8, paddingVertical: 12 },
  info: { padding: 16, gap: 8 },
  tabs: { flexDirection: 'row', gap: 8, padding: 16, borderTopWidth: StyleSheet.hairlineWidth, borderBottomWidth: StyleSheet.hairlineWidth },
  tab: { paddingHorizontal: 16, paddingVertical: 8, borderRadius: 20 }, grid: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  product: { width: '48%', borderWidth: 1, borderRadius: 10, overflow: 'hidden' }, productImage: { aspectRatio: 1.4, alignItems: 'center', justifyContent: 'center' },
  productCopy: { padding: 10, gap: 4 },
});

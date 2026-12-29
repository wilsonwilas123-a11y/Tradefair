/** The seller's side: choose which products buyers can see, and set wholesale prices. */
import React, { useCallback, useEffect, useState } from 'react';
import { Alert, FlatList, Image, ScrollView, StyleSheet, Switch, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { MaterialIcons } from '@expo/vector-icons';
import { SafeAreaView } from 'react-native-safe-area-context';
import type { NavigationProp, RouteProp } from '@react-navigation/native';
import { typography, useTradeFairColors } from '@theme';
import { formatNaira } from '@utils/format';
import { parseDecimalText, sanitizeDecimalText } from '@utils/input';
import { apiService } from '../../services/api';
import { takeFreshProductPhoto } from '../../utils/photos';
import type { MarketListing, PriceTier, Product } from '../../services/api';
import { Button, styles } from './common';
import { BusinessCalculator } from '../../components/common/BusinessCalculator';

interface Row {
  product: Product;
  listing: MarketListing | undefined;
}

export const MyListingsScreen: React.FC<{ navigation: NavigationProp<any>; businessId: string }> = ({
  navigation,
  businessId,
}) => {
  const c = useTradeFairColors();
  const [rows, setRows] = useState<Row[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    const [products, listings] = await Promise.all([apiService.listProducts(businessId), apiService.myListings(businessId)]);
    if (!products.success || !products.data) return setError(products.error ?? 'Could not load products.');
    if (listings.status === 403) return setError('You do not have permission to manage listings.');
    const byProduct = new Map((listings.data ?? []).map((l) => [l.product_id, l]));
    setRows(products.data.map((p) => ({ product: p, listing: byProduct.get(p.id) })));
    setError(null);
  }, [businessId]);

  useEffect(() => {
    load();
    return navigation.addListener('focus', load);
  }, [load, navigation]);

  return (
    <SafeAreaView style={styles.safe}>
      <View style={[mlStyles.topBar, { borderColor: c.outlineVariant, backgroundColor: c.surface }]}>
        <TouchableOpacity onPress={() => navigation.goBack()} accessibilityLabel="Go back" style={[mlStyles.roundBtn, { borderColor: c.outlineVariant, backgroundColor: c.surface }]}>
          <MaterialIcons name="arrow-back" size={22} color={c.onSurface} />
        </TouchableOpacity>
        <Text style={[typography.titleLg, mlStyles.flex, { color: c.onSurface }]}>Marketplace listings</Text>
        <View style={{ width: 36 }} />
      </View>
      <FlatList
        data={rows ?? []}
        keyExtractor={(r) => r.product.id}
        contentContainerStyle={styles.body}
        ListEmptyComponent={<Text style={styles.empty}>{error ?? (rows ? 'Add products first.' : 'Loading…')}</Text>}
        renderItem={({ item }) => (
          <TouchableOpacity style={styles.card} onPress={() => navigation.navigate('ListingEditor', { product: item.product, listing: item.listing })}>
            <Text style={styles.text}>{item.product.name}</Text>
            <Text style={styles.muted}>
              {item.listing
                ? item.listing.is_published
                  ? item.listing.publicly_visible
                    ? 'Published'
                    : 'Published, but your storefront is hidden'
                  : 'Saved, not published'
                : 'Not listed'}
              {item.listing?.wholesale_tiers.length ? ` · ${item.listing.wholesale_tiers.length} wholesale tiers` : ''}
            </Text>
          </TouchableOpacity>
        )}
      />
    </SafeAreaView>
  );
};

type EditorProps = {
  navigation: NavigationProp<any>;
  businessId: string;
  route: RouteProp<{ ListingEditor: { product: Product; listing?: MarketListing } }, 'ListingEditor'>;
};

export const ListingEditorScreen: React.FC<EditorProps> = ({ navigation, businessId, route }) => {
  const c = useTradeFairColors();
  const { product, listing } = route.params;
  const [description, setDescription] = useState(listing?.description ?? '');
  const [minQty, setMinQty] = useState(String(listing?.min_order_quantity ?? 1));
  const [published, setPublished] = useState(listing?.is_published ?? true);
  const [tiers, setTiers] = useState<{ qty: string; price: string }[]>(
    (listing?.wholesale_tiers ?? []).map((t) => ({ qty: String(t.min_quantity), price: String(t.unit_price_minor / 100) })),
  );
  const [busy, setBusy] = useState(false);
  // Photos attach to a saved listing, so the editor stays open after the
  // first save: save once, then take fresh camera photos (no gallery path —
  // docs/IMAGE_UPLOAD_POLICY.md).
  const [hasListing, setHasListing] = useState(!!listing);
  const [photos, setPhotos] = useState(listing?.photos ?? []);
  const [photoBusy, setPhotoBusy] = useState(false);
  const [savedNote, setSavedNote] = useState(false);

  const save = async () => {
    const price_tiers: PriceTier[] = tiers
      .filter((t) => t.qty.trim() && t.price.trim())
      .map((t) => ({ min_quantity: (parseDecimalText(t.qty) ?? NaN), unit_price_minor: Math.round((parseDecimalText(t.price) ?? 0) * 100) }));
    if (price_tiers.some((t) => !(t.min_quantity > 0) || !(t.unit_price_minor > 0))) {
      Alert.alert('Check the wholesale prices', 'Each tier needs a quantity and a price above zero.');
      return;
    }
    setBusy(true);
    setSavedNote(false);
    const res = await apiService.publishListing(businessId, product.id, {
      description: description.trim() || null,
      min_order_quantity: (parseDecimalText(minQty) ?? NaN) > 0 ? (parseDecimalText(minQty) ?? NaN) : 1,
      is_published: published,
      price_tiers,
    });
    setBusy(false);
    if (res.success) {
      setHasListing(true);
      setPhotos(res.data?.photos ?? photos);
      setSavedNote(true);
    } else Alert.alert('Not saved', res.error ?? 'Try again.');
  };

  const takePhoto = async () => {
    if (!hasListing) {
      Alert.alert('Save the listing first', 'Photos attach to a saved listing. Tap Save below, then take your photo.');
      return;
    }
    const shot = await takeFreshProductPhoto();
    if (!shot) return; // cancelled or permission denied — nothing to undo
    setPhotoBusy(true);
    const res = await apiService.uploadListingPhoto(businessId, product.id, shot);
    setPhotoBusy(false);
    if (res.success && res.data) {
      const added = res.data;
      setPhotos((prev) => [...prev, added]);
    }
    else Alert.alert('Photo not added', res.error ?? 'Take a fresh photo with the camera and try again.');
  };

  const deletePhoto = async (photoId: string) => {
    setPhotoBusy(true);
    const res = await apiService.deleteListingPhoto(businessId, product.id, photoId);
    setPhotoBusy(false);
    if (res.success) setPhotos((prev) => prev.filter((p) => p.id !== photoId));
    else Alert.alert('Could not remove photo', res.error ?? 'Try again.');
  };

  const remove = async () => {
    setBusy(true);
    const res = await apiService.unpublishListing(businessId, product.id);
    setBusy(false);
    if (res.success) navigation.goBack();
    else Alert.alert('Could not remove', res.error ?? 'Try again.');
  };

  return (
    <SafeAreaView style={styles.safe}>
      <View style={[mlStyles.topBar, { borderColor: c.outlineVariant, backgroundColor: c.surface }]}>
        <TouchableOpacity onPress={() => navigation.goBack()} accessibilityLabel="Go back" style={[mlStyles.roundBtn, { borderColor: c.outlineVariant, backgroundColor: c.surface }]}>
          <MaterialIcons name="arrow-back" size={22} color={c.onSurface} />
        </TouchableOpacity>
        <Text style={[typography.titleLg, mlStyles.flex, { color: c.onSurface }]} numberOfLines={1}>{product.name}</Text>
        <View style={{ width: 36 }} />
      </View>
      <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
        <Text style={styles.muted}>
          Retail price:{' '}
          {product.sale_price_minor != null ? formatNaira(product.sale_price_minor / 100) : 'not set (add a wholesale tier)'}
        </Text>
        <TextInput
          style={[styles.input, { minHeight: 80 }]}
          value={description}
          onChangeText={setDescription}
          placeholder="Description buyers will see"
          placeholderTextColor={c.outline}
          multiline
          maxLength={2000}
        />
        <Text style={styles.h2}>Minimum order ({product.unit})</Text>
        <TextInput style={styles.input} value={minQty} onChangeText={(v) => setMinQty(sanitizeDecimalText(v))} keyboardType="decimal-pad" />
        <Text style={styles.h2}>Wholesale prices</Text>
        <Text style={styles.muted}>From this quantity, each unit costs this much. Prices must not rise as quantity grows.</Text>
        {tiers.map((t, i) => (
          <View key={i}>
          <View style={styles.row}>
            <TextInput
              style={[styles.input, styles.flex]}
              value={t.qty}
              keyboardType="decimal-pad"
              placeholder="From qty"
              placeholderTextColor={c.outline}
              onChangeText={(v) => setTiers(tiers.map((x, j) => (j === i ? { ...x, qty: sanitizeDecimalText(v) } : x)))}
            />
            <TextInput
              style={[styles.input, styles.flex]}
              value={t.price}
              keyboardType="decimal-pad"
              placeholder="Each (₦)"
              placeholderTextColor={c.outline}
              onChangeText={(v) => setTiers(tiers.map((x, j) => (j === i ? { ...x, price: sanitizeDecimalText(v) } : x)))}
            />
            <TouchableOpacity onPress={() => setTiers(tiers.filter((_, j) => j !== i))}>
              <Text style={styles.link}>Remove</Text>
            </TouchableOpacity>
          </View>
          {(parseDecimalText(t.qty) ?? NaN) > 0 && (parseDecimalText(t.price) ?? 0) > 0 && <Text style={styles.muted}>
            {t.qty} × {formatNaira((parseDecimalText(t.price) ?? 0), true)} = {formatNaira((parseDecimalText(t.qty) ?? NaN) * (parseDecimalText(t.price) ?? 0), true)}
          </Text>}
          </View>
        ))}
        <BusinessCalculator onApply={value => navigation.navigate('RecordSale', { calculatorPrice: value })} />
        <Button label="Add wholesale tier" tone="plain" onPress={() => setTiers([...tiers, { qty: '', price: '' }])} />
        <Text style={styles.h2}>Photos</Text>
        <Text style={styles.muted}>
          Fresh photos taken with the camera in the app (up to 6). Gallery uploads and picture
          links are not allowed, so a listing can never show someone else's product. Location
          data is removed from every photo.
        </Text>
        <View style={styles.photoRow}>
          {photos.map((p) => (
            <View key={p.id} style={styles.photoThumb}>
              <Image
                source={{ uri: apiService.mediaUrl(p.url) }}
                style={styles.photoThumbImage}
                accessibilityLabel="Listing photo"
              />
              <TouchableOpacity
                onPress={() => deletePhoto(p.id)}
                disabled={photoBusy}
                accessibilityRole="button"
                accessibilityLabel="Remove photo"
                style={styles.photoThumbRemove}
              >
                <MaterialIcons name="close" size={14} color="#fff" />
              </TouchableOpacity>
            </View>
          ))}
        </View>
        <Button
          label={photoBusy ? 'Working…' : 'Take a fresh photo'}
          tone="plain"
          onPress={takePhoto}
          disabled={photoBusy || busy}
        />
        <View style={styles.row}>
          <Text style={[styles.text, styles.flex]}>Visible to buyers</Text>
          <Switch value={published} onValueChange={setPublished} />
        </View>
        <Button label={busy ? 'Saving…' : 'Save'} onPress={save} disabled={busy} />
        {savedNote && <Text style={styles.muted}>Saved. You can add photos above, then go back.</Text>}
        {hasListing ? <Button label="Remove from marketplace" tone="danger" onPress={remove} disabled={busy} /> : null}
      </ScrollView>
    </SafeAreaView>
  );
};

const mlStyles = StyleSheet.create({
  topBar: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 8, paddingHorizontal: 16, paddingVertical: 10, borderBottomWidth: StyleSheet.hairlineWidth },
  roundBtn: { width: 36, height: 36, borderRadius: 18, borderWidth: 1, alignItems: 'center', justifyContent: 'center' },
  flex: { flex: 1, minWidth: 0 },
});

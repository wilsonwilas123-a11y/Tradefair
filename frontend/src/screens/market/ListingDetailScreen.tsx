/** One product: photos, retail and wholesale prices, and the order request. */
import React, { useEffect, useRef, useState } from 'react';
import { Alert, Image, ScrollView, Share, StyleSheet, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { MaterialIcons } from '@expo/vector-icons';
import type { NavigationProp, RouteProp } from '@react-navigation/native';
import { typography, useTradeFairColors } from '@theme';
import { formatNaira } from '@utils/format';
import { parseDecimalText, sanitizeDecimalText } from '@utils/input';
import { apiService } from '../../services/api';
import type { MarketListing } from '../../services/api';
import { lineTotalMinor, nextTier, unitPriceFor } from '../../utils/pricing';
import { isSaved, loadWatchlist, toggleSaved } from '../../services/watchlist';
import { Button, styles } from './common';

type Props = {
  navigation: NavigationProp<any>;
  route: RouteProp<{ ListingDetail: { listingId: string } }, 'ListingDetail'>;
};

const newReference = () => `ord-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;

const ProductTopBar: React.FC<{
  sku: string;
  saved: boolean;
  onBack: () => void;
  onSave: () => void;
  onShare: () => void;
}> = ({ sku, saved, onBack, onSave, onShare }) => {
  const c = useTradeFairColors();
  return (
    <View style={[productStyles.topBar, { borderColor: c.outlineVariant, backgroundColor: c.surface }]}>
      <TouchableOpacity onPress={onBack} accessibilityLabel="Go back" style={[productStyles.roundBtn, { borderColor: c.outlineVariant, backgroundColor: c.surface }]}>
        <MaterialIcons name="arrow-back" size={22} color={c.onSurface} />
      </TouchableOpacity>
      <Text style={[typography.monoSm, productStyles.sku, { color: c.onSurfaceVariant }]} numberOfLines={1}>{sku}</Text>
      <View style={productStyles.topRight}>
        <TouchableOpacity onPress={onSave} accessibilityLabel={saved ? 'Remove from saved' : 'Save product'} style={[productStyles.roundBtn, { borderColor: c.outlineVariant, backgroundColor: c.surface }]}>
          <MaterialIcons name={saved ? 'bookmark' : 'bookmark-border'} size={22} color={saved ? c.primary : c.onSurface} />
        </TouchableOpacity>
        <TouchableOpacity onPress={onShare} accessibilityLabel="Share product" style={[productStyles.roundBtn, { borderColor: c.outlineVariant, backgroundColor: c.surface }]}>
          <MaterialIcons name="share" size={22} color={c.onSurface} />
        </TouchableOpacity>
      </View>
    </View>
  );
};

const productStyles = StyleSheet.create({
  topBar: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 8, paddingHorizontal: 16, paddingVertical: 10, borderBottomWidth: StyleSheet.hairlineWidth },
  roundBtn: { width: 36, height: 36, borderRadius: 18, borderWidth: 1, alignItems: 'center', justifyContent: 'center' },
  sku: { flex: 1, textAlign: 'center' },
  topRight: { flexDirection: "row", alignItems: "center", gap: 8 },
  stockBadge: { position: "absolute", left: 12, bottom: 12, borderRadius: 8, paddingHorizontal: 10, paddingVertical: 4 },
});

export const ListingDetailScreen: React.FC<Props> = ({ navigation, route }) => {
  const c = useTradeFairColors();
  const [listing, setListing] = useState<MarketListing | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [qty, setQty] = useState('');
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const reference = useRef(newReference());

  // Watchlist plug state (Stitch #26): rechecked on focus so unsaving from the
  // Saved screen is reflected when the buyer comes back to this listing.
  useEffect(() => {
    const check = () => {
      loadWatchlist().then((list) => setSaved(isSaved(list, route.params.listingId))).catch(() => undefined);
    };
    check();
    const unsubscribe = navigation.addListener('focus', check);
    return unsubscribe;
  }, [navigation, route.params.listingId]);

  useEffect(() => {
    apiService.getListing(route.params.listingId).then((res) => {
      if (res.success && res.data) {
        setListing(res.data);
        setQty(String(res.data.min_order_quantity));
      } else setError(res.error ?? 'This product is no longer available.');
    });
  }, [route.params.listingId]);

  if (!listing) {
    return (
      <SafeAreaView style={styles.safe}>
        <ProductTopBar sku="" saved={false} onBack={() => navigation.goBack()} onSave={() => {}} onShare={() => {}} />
        <Text style={styles.empty}>{error ?? 'Loading…'}</Text>
      </SafeAreaView>
    );
  }

  const quantity = parseDecimalText(qty) ?? NaN;
  const valid = quantity >= listing.min_order_quantity;
  const unit = valid ? unitPriceFor(listing.retail_price_minor, listing.wholesale_tiers, quantity) : null;
  const upsell = valid ? nextTier(listing.wholesale_tiers, quantity) : null;

  const order = async () => {
    if (!valid || unit === null) return;
    setBusy(true);
    const body = {
      lines: [{ listing_id: listing.id, quantity }],
      note: note.trim() || undefined,
      client_reference: reference.current,
    };
    const outcome = await apiService.submitOrder(body, `${listing.name} x${quantity}`);
    setBusy(false);
    if (outcome.state === 'synced') {
      reference.current = newReference();
      const created = outcome.order as { id?: string } | undefined;
      if (created?.id) navigation.navigate('OrderDetail', { orderId: created.id, side: 'buyer' });
      else navigation.navigate('MyOrders');
      return;
    }
    if (outcome.state === 'already') {
      // Our reference already produced an order; do not create a second one.
      reference.current = newReference();
      navigation.navigate('MyOrders');
      return;
    }
    if (outcome.state === 'queued') {
      // There is no server-side order to open yet, so send them to the list and say what is happening
      // rather than to a detail page for a row that does not exist.
      reference.current = newReference();
      Alert.alert('Saved on this device', 'Your order will be sent to the seller automatically once you are back online.', [
        { text: 'OK', onPress: () => navigation.navigate('MyOrders') },
      ]);
      return;
    }
    if (outcome.state === 'rejected') Alert.alert('Order not sent', outcome.error);
  };

  const message = async () => {
    const res = await apiService.startChat(listing.seller.seller_code);
    if (res.success && res.data) navigation.navigate('ChatThread', { conversation: res.data });
    else Alert.alert('Could not open chat', res.error ?? 'Try again.');
  };

  const share = async () => {
    try {
      await Share.share({ message: `${listing.name} — ${formatNaira((listing.retail_price_minor ?? 0) / 100)} per ${listing.unit} (TradeFair)` });
    } catch {
      /* share dismissed or unavailable — no-op */
    }
  };

  const toggleSave = async () => {
    const next = await toggleSaved({
      listing_id: listing.id,
      name: listing.name,
      seller_name: listing.seller.name,
      saved_price_minor: listing.retail_price_minor,
      saved_at: new Date().toISOString(),
    });
    setSaved(isSaved(next, listing.id));
  };

  return (
    <SafeAreaView style={styles.safe}>
      <ProductTopBar
        sku={`SKU: ${listing.seller.seller_code}`}
        saved={saved}
        onBack={() => navigation.goBack()}
        onSave={toggleSave}
        onShare={share}
      />
      <ScrollView contentContainerStyle={styles.body}>
        <View>
          {listing.photos.map((p) => (
            <Image key={p.id} source={{ uri: apiService.mediaUrl(p.url) }} style={styles.photo} resizeMode="cover" />
          ))}
          <View style={[productStyles.stockBadge, { backgroundColor: c.secondaryContainer }]}>
            <Text style={[typography.labelSm, { color: c.onSurface }]}>
              {listing.in_stock ? `${listing.min_order_quantity} units ready` : 'Currently out of stock'}
            </Text>
          </View>
        </View>
        <Text style={styles.h1}>{listing.name}</Text>
        <Text
          style={[styles.link]}
          onPress={() => navigation.navigate('SellerPage', { sellerCode: listing.seller.seller_code })}
        >
          {listing.seller.name}
          {listing.seller.city ? ` · ${listing.seller.city}` : ''}
          {listing.seller.verified ? '  ✓ Verified' : ''}
        </Text>
        {listing.description ? <Text style={styles.text}>{listing.description}</Text> : null}
        <Text style={styles.price}>
          {listing.retail_price_minor != null
            ? `${formatNaira(listing.retail_price_minor / 100)} per ${listing.unit}`
            : 'Ask the seller for a price'}
        </Text>
        {listing.wholesale_tiers.length ? (
          <View style={styles.card}>
            <Text style={styles.h2}>Wholesale prices</Text>
            {listing.wholesale_tiers.map((t) => (
              <Text key={t.min_quantity} style={styles.text}>
                {t.min_quantity}+ {listing.unit}: {formatNaira(t.unit_price_minor / 100)} each
              </Text>
            ))}
          </View>
        ) : null}
        <Text style={styles.muted}>
          Minimum order {listing.min_order_quantity} {listing.unit}
          {listing.in_stock ? '' : ' · currently out of stock'}
        </Text>
        <Button label={saved ? 'Saved — tap to remove' : 'Save for later'} tone="plain" onPress={toggleSave} />

        <Text style={styles.h2}>Quantity</Text>
        <TextInput
          style={styles.input}
          value={qty}
          onChangeText={(v) => setQty(sanitizeDecimalText(v))}
          keyboardType="decimal-pad"
          accessibilityLabel="Quantity"
          placeholderTextColor={c.outline}
        />
        {!valid ? <Text style={styles.error}>The minimum order is {listing.min_order_quantity}.</Text> : null}
        {unit !== null ? (
          <>
            <Text style={styles.text}>
              {formatNaira(unit / 100)} each · Total {formatNaira(lineTotalMinor(unit, quantity) / 100)}
            </Text>
            {upsell ? (
              <Text style={styles.muted}>
                Buy {upsell.min_quantity}+ to pay {formatNaira(upsell.unit_price_minor / 100)} each.
              </Text>
            ) : null}
          </>
        ) : null}
        <TextInput
          style={styles.input}
          value={note}
          onChangeText={setNote}
          placeholder="Note to the seller (optional)"
          placeholderTextColor={c.outline}
          maxLength={500}
        />
        <Button label={busy ? 'Sending…' : 'Request order'} onPress={order} disabled={busy || !valid || unit === null} />
        <Text style={styles.muted}>The seller reviews your request. Payment is arranged directly with the seller.</Text>
        <Button label="Message seller" tone="plain" onPress={message} />
      </ScrollView>
    </SafeAreaView>
  );
};

export default ListingDetailScreen;

/** One product: photos, retail and wholesale prices, and the order request. */
import React, { useEffect, useRef, useState } from 'react';
import { Alert, Image, ScrollView, Text, TextInput, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import type { NavigationProp, RouteProp } from '@react-navigation/native';
import { colors } from '@theme';
import { formatNaira } from '@utils/format';
import { apiService } from '../../services/api';
import type { MarketListing } from '../../services/api';
import { lineTotalMinor, nextTier, unitPriceFor } from '../../utils/pricing';
import { Button, Header, styles } from './common';

type Props = {
  navigation: NavigationProp<any>;
  route: RouteProp<{ ListingDetail: { listingId: string } }, 'ListingDetail'>;
};

const newReference = () => `ord-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;

export const ListingDetailScreen: React.FC<Props> = ({ navigation, route }) => {
  const [listing, setListing] = useState<MarketListing | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [qty, setQty] = useState('');
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const reference = useRef(newReference());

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
        <Header title="Product" onBack={() => navigation.goBack()} />
        <Text style={styles.empty}>{error ?? 'Loading…'}</Text>
      </SafeAreaView>
    );
  }

  const quantity = Number(qty);
  const valid = quantity >= listing.min_order_quantity;
  const unit = valid ? unitPriceFor(listing.retail_price_minor, listing.wholesale_tiers, quantity) : null;
  const upsell = valid ? nextTier(listing.wholesale_tiers, quantity) : null;

  const order = async () => {
    if (!valid || unit === null) return;
    setBusy(true);
    const res = await apiService.placeOrder({
      lines: [{ listing_id: listing.id, quantity }],
      note: note.trim() || undefined,
      client_reference: reference.current,
    });
    setBusy(false);
    if (res.success && res.data) {
      reference.current = newReference();
      navigation.navigate('OrderDetail', { orderId: res.data.id, side: 'buyer' });
    } else if (res.status === 409 && /already/i.test(res.error ?? '')) {
      navigation.navigate('MyOrders');
    } else Alert.alert('Order not sent', res.error ?? 'Try again.');
  };

  const message = async () => {
    const res = await apiService.startChat(listing.seller.seller_code);
    if (res.success && res.data) navigation.navigate('ChatThread', { conversation: res.data });
    else Alert.alert('Could not open chat', res.error ?? 'Try again.');
  };

  return (
    <SafeAreaView style={styles.safe}>
      <Header title={listing.name} onBack={() => navigation.goBack()} />
      <ScrollView contentContainerStyle={styles.body}>
        {listing.photos.map((p) => (
          <Image key={p.id} source={{ uri: apiService.mediaUrl(p.url) }} style={styles.photo} resizeMode="cover" />
        ))}
        <Text style={styles.h1}>{listing.name}</Text>
        <Text
          style={[styles.link]}
          onPress={() => navigation.navigate('SellerPage', { sellerCode: listing.seller.seller_code })}
        >
          {listing.seller.name}
          {listing.seller.city ? ` · ${listing.seller.city}` : ''}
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

        <Text style={styles.h2}>Quantity</Text>
        <TextInput
          style={styles.input}
          value={qty}
          onChangeText={setQty}
          keyboardType="decimal-pad"
          accessibilityLabel="Quantity"
          placeholderTextColor={colors.outline}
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
          placeholderTextColor={colors.outline}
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

import React, { useEffect, useState } from 'react';
import { BackHandler, Image, type ImageSourcePropType, ScrollView, StyleSheet, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { MaterialIcons } from '@expo/vector-icons';
import { typography, useTradeFairColors } from '@theme';
import { formatNaira } from '@utils/format';

interface ProductPreview {
  name: string; seller: string; price: string; category: string; image: ImageSourcePropType;
}
interface Props { product: ProductPreview; saved: boolean; onSave: () => void; onClose: () => void }
type Page = 'product' | 'shop' | 'checkout' | 'chat';

export function MarketplaceProductPreview({ product, saved, onSave, onClose }: Props) {
  const c = useTradeFairColors();
  const [page, setPage] = useState<Page>('product');
  const [qty, setQty] = useState(1);
  const [delivery, setDelivery] = useState('Pickup');
  const [message, setMessage] = useState('');
  const [messages, setMessages] = useState<string[]>([]);
  const unit = Number(product.price.replace(/[^0-9.]/g, '')) || 0;
  const back = () => page === 'product' ? onClose() : setPage('product');
  useEffect(() => {
    const sub = BackHandler.addEventListener('hardwareBackPress', () => {
      if (page !== 'product') { setPage('product'); return true; }
      return false;
    });
    return () => sub.remove();
  }, [page]);
  const send = () => {
    if (!message.trim()) return;
    setMessages(prev => [...prev, message.trim()]); setMessage('');
  };
  const action = (label: string, icon: React.ComponentProps<typeof MaterialIcons>['name'], next: Page, primary = false) =>
    <TouchableOpacity onPress={() => setPage(next)} accessibilityRole="button" style={[s.action, { backgroundColor: primary ? c.primaryContainer : c.surface, borderColor: c.divider }]}>
      <MaterialIcons name={icon} size={21} color={primary ? c.onPrimaryContainer : c.primary} />
      <Text style={[typography.labelLg, { color: primary ? c.onPrimaryContainer : c.onSurface }]}>{label}</Text>
    </TouchableOpacity>;
  return <View style={s.flex}>
    <View style={[s.header, { borderColor: c.divider, backgroundColor: c.surface }]}>
      <TouchableOpacity onPress={back} accessibilityRole="button" accessibilityLabel="Go back" style={s.iconButton}><MaterialIcons name="arrow-back" size={24} color={c.onSurface} /></TouchableOpacity>
      <Text accessibilityRole="header" numberOfLines={1} style={[typography.titleLg, s.title, { color: c.onSurface }]}>{page === 'product' ? 'Product Details' : page === 'shop' ? 'Storefront' : page === 'checkout' ? 'Checkout' : 'TradeFair Chat'}</Text>
      {page === 'product' ? <TouchableOpacity onPress={onSave} accessibilityRole="button" accessibilityState={{ selected: saved }}
        accessibilityLabel={saved ? 'Remove saved item' : 'Save item'} style={s.iconButton}>
        <MaterialIcons name={saved ? 'bookmark' : 'bookmark-border'} size={24} color={c.primary} />
      </TouchableOpacity> : <View style={s.iconButton} />}
    </View>
    <Text style={[s.preview, { backgroundColor: c.field, color: c.onSurfaceVariant }]}>Design preview · sample listing</Text>
    {page === 'chat' ? <>
      <View style={[s.section, { borderColor: c.divider }]}><Text style={[typography.titleLg, { color: c.onSurface }]}>{product.seller}</Text>
        <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>Deal Room · preview only</Text></View>
      <ScrollView contentContainerStyle={s.section}>
        <View style={[s.bubble, { backgroundColor: c.field }]}><Text style={[typography.bodyMd, { color: c.onSurface }]}>Hello! How can we help with {product.name}?</Text></View>
        {messages.map((m, i) => <View key={i} style={[s.bubble, s.outgoing, { backgroundColor: c.primaryContainer }]}>
          <Text style={[typography.bodyMd, { color: c.onPrimaryContainer }]}>{m}</Text></View>)}
      </ScrollView>
      <View style={[s.composer, { borderColor: c.divider }]}>
        <TextInput value={message} onChangeText={setMessage} onSubmitEditing={send} returnKeyType="send"
          accessibilityLabel="Message" placeholder="Write a preview message" placeholderTextColor={c.outline}
          style={[s.flex, typography.bodyMd, { color: c.onSurface, minHeight: 44 }]} />
        <TouchableOpacity onPress={send} accessibilityRole="button" accessibilityLabel="Send message" style={s.iconButton}><MaterialIcons name="send" size={24} color={c.primary} /></TouchableOpacity>
      </View>
    </> : <ScrollView showsVerticalScrollIndicator={false}>
      {page === 'product' ? <>
        <Image source={product.image} style={[s.photo, { backgroundColor: c.surfaceContainer }]} resizeMode="cover"
          accessibilityLabel={product.name} />
        <View style={s.section}>
          <Text style={[typography.labelSm, { color: c.primary }]}>{product.category}</Text>
          <Text style={[typography.headlineMd, { color: c.onSurface }]}>{product.name}</Text>
          <Text style={[typography.titleLg, { color: c.primary }]}>{product.price}</Text>
          <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>per unit · Retail</Text>
        </View>
        {product.name === 'Commercial Burr Grinder' && <View style={[s.section, s.divider, { borderColor: c.divider }]}>
          <Text style={[typography.titleMd, { color: c.onSurface }]}>Wholesale pricing tiers</Text>
          <Text style={[typography.bodyMd, { color: c.onSurface }]}>1–4 units · ₦485,000</Text>
          <Text style={[typography.bodyMd, { color: c.primary }]}>5+ units · ₦440,000</Text>
        </View>}
        <TouchableOpacity onPress={() => setPage('shop')} accessibilityRole="button"
          accessibilityLabel={`Seller ${product.seller}. View storefront`} style={[s.section, s.divider, { borderColor: c.divider }]}>
          <Text style={[typography.labelSm, { color: c.onSurfaceVariant }]}>Seller</Text>
          <Text style={[typography.titleLg, { color: c.onSurface }]}>{product.seller}  ›</Text>
          <Text style={[typography.bodySm, { color: c.primary }]}>View storefront</Text>
        </TouchableOpacity>
        <View style={[s.section, s.divider, { borderColor: c.divider }]}>
          <Text style={[typography.titleMd, { color: c.onSurface }]}>About this item</Text>
          <Text style={[typography.bodyMd, { color: c.onSurfaceVariant }]}>{product.name} · {product.category}</Text>
        </View>
        <View style={s.actions}>{action('Chat', 'chat-bubble-outline', 'chat')}{action('Buy Now', 'shopping-bag', 'checkout', true)}</View>
      </> : page === 'shop' ? <>
        <Image source={product.image} style={s.photo} resizeMode="cover" />
        <View style={s.section}><Text style={[typography.headlineMd, { color: c.onSurface }]}>{product.seller}</Text>
          <Text style={[typography.bodyMd, { color: c.onSurfaceVariant }]}>{product.category}</Text></View>
        <View style={[s.section, s.divider, { borderColor: c.divider }]}>
          <Text style={[typography.titleLg, { color: c.onSurface }]}>Catalog</Text>
          <TouchableOpacity onPress={() => setPage('product')} accessibilityRole="button" style={[s.action, { borderColor: c.divider }]}>
            <Text style={[typography.labelLg, { color: c.onSurface }]}>{product.name} · {product.price}</Text></TouchableOpacity>
        </View>
        <View style={s.actions}>{action('Chat seller', 'chat-bubble-outline', 'chat', true)}</View>
      </> : <>
        <View style={s.section}>
          <Text style={[typography.titleLg, { color: c.onSurface }]}>Order Summary</Text>
          <Text style={[typography.bodyMd, { color: c.onSurfaceVariant }]}>{product.seller}</Text>
          <View style={s.composer}><Image source={product.image} style={s.thumb} />
            <View style={s.flex}><Text style={[typography.titleMd, { color: c.onSurface }]}>{product.name}</Text>
              <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>{product.price} / unit</Text></View></View>
          <View style={s.quantity}>
            <TouchableOpacity onPress={() => setQty(n => Math.max(1, n - 1))} disabled={qty <= 1} accessibilityRole="button"
              accessibilityLabel="Decrease quantity" accessibilityState={{ disabled: qty <= 1 }} style={[s.iconButton, qty <= 1 && { opacity: 0.4 }]}>
              <MaterialIcons name="remove-circle-outline" size={25} color={c.primary} /></TouchableOpacity>
            <Text accessibilityLabel={`Quantity ${qty}`} style={[typography.titleMd, { color: c.onSurface, minWidth: 28, textAlign: 'center', fontVariant: ['tabular-nums'] }]}>{qty}</Text>
            <TouchableOpacity onPress={() => setQty(n => Math.min(99, n + 1))} disabled={qty >= 99} accessibilityRole="button"
              accessibilityLabel="Increase quantity" accessibilityState={{ disabled: qty >= 99 }} style={[s.iconButton, qty >= 99 && { opacity: 0.4 }]}>
              <MaterialIcons name="add-circle-outline" size={25} color={c.primary} /></TouchableOpacity>
          </View>
        </View>
        <View style={[s.section, s.divider, { borderColor: c.divider }]}>
          <Text style={[typography.titleLg, { color: c.onSurface }]}>Delivery or Pickup</Text>
          {['Pickup', 'Dispatch'].map(d => <TouchableOpacity key={d} onPress={() => setDelivery(d)} accessibilityRole="radio"
            accessibilityState={{ checked: d === delivery }} style={[s.quantity, { minHeight: 44 }]}>
            <MaterialIcons name={d === delivery ? 'radio-button-checked' : 'radio-button-unchecked'} size={21} color={c.primary} />
            <Text style={[typography.bodyMd, { color: c.onSurface }]}>{d}</Text>
          </TouchableOpacity>)}
          <Text style={[typography.titleLg, { color: c.onSurface }]}>Subtotal · {formatNaira(unit * qty)}</Text>
          <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>Sample checkout. No payment or order will be submitted.</Text>
          <TouchableOpacity onPress={onClose} accessibilityRole="button" style={[s.action, { backgroundColor: c.primaryContainer, borderColor: c.divider }]}>
            <Text style={[typography.labelLg, { color: c.onPrimaryContainer }]}>Back to marketplace</Text>
          </TouchableOpacity>
        </View>
      </>}
    </ScrollView>}
  </View>;
}
const s = StyleSheet.create({
  iconButton: { width: 44, height: 44, alignItems: 'center', justifyContent: 'center' },
  title: { flex: 1, textAlign: 'center' },
  flex: { flex: 1, minWidth: 0 }, header: { minHeight: 58, paddingHorizontal: 8, flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', borderBottomWidth: StyleSheet.hairlineWidth },
  preview: { paddingHorizontal: 16, paddingVertical: 5, fontSize: 12 }, photo: { width: '100%', aspectRatio: 1.65 },
  section: { padding: 16, gap: 7 }, divider: { borderTopWidth: StyleSheet.hairlineWidth },
  actions: { flexDirection: 'row', gap: 8, padding: 16 }, action: { flex: 1, minHeight: 48, borderWidth: 1, borderRadius: 10, flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 7, padding: 10 },
  composer: { flexDirection: 'row', alignItems: 'center', gap: 12, padding: 14, borderTopWidth: StyleSheet.hairlineWidth },
  bubble: { padding: 12, borderRadius: 12, alignSelf: 'flex-start', maxWidth: '85%' }, outgoing: { alignSelf: 'flex-end' },
  thumb: { width: 64, height: 55, borderRadius: 8 }, quantity: { flexDirection: 'row', alignItems: 'center', gap: 10, paddingVertical: 5 },
});

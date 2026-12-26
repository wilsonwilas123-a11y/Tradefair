import React from 'react';
import { MaterialIcons } from '@expo/vector-icons';
import { StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { lightColors, typography, useTradeFairColors } from '@theme';
import type { MarketRow, SellerSummary } from '../../services/api';

type IconName = React.ComponentProps<typeof MaterialIcons>['name'];

const marketCategory = (name: string): { label: string; icon: IconName } => {
  const value = name.toLowerCase();
  if (value.includes('computer') || value.includes('phone') || value.includes('tech')) return { label: 'Electronics', icon: 'devices' };
  if (value.includes('fashion') || value.includes('balogun') || value.includes('cloth')) return { label: 'Fashion', icon: 'checkroom' };
  if (value.includes('food') || value.includes('fresh') || value.includes('mile 12')) return { label: 'Food & Groceries', icon: 'shopping-basket' };
  return { label: 'Market hub', icon: 'storefront' };
};

export function MarketHubCard({ market, featured, onPress }: { market: MarketRow; featured: boolean; onPress: () => void }) {
  const c = useTradeFairColors();
  const category = marketCategory(market.name);
  const ink = featured ? c.onPrimaryContainer : c.onSurface;
  return <TouchableOpacity accessibilityRole="button" onPress={onPress} style={[styles.hub, {
    backgroundColor: featured ? c.primaryContainer : c === lightColors ? '#F9FAF9' : c.surfaceContainerLow,
    borderColor: featured ? c.primaryContainer : c.divider,
  }]}>
    <View style={styles.row}>
      <View style={styles.flex}>
        <Text numberOfLines={1} style={[typography.titleMd, { color: ink }]}>{market.name}</Text>
        <Text numberOfLines={1} style={[typography.bodySm, { color: featured ? ink : c.onSurfaceVariant }]}>{market.city}, {market.state}</Text>
      </View>
      <MaterialIcons name="arrow-outward" size={20} color={ink} />
    </View>
    <View style={[styles.footer, { borderColor: featured ? 'rgba(0,0,0,0.2)' : c.divider }]}>
      <Text numberOfLines={1} style={[typography.labelSm, styles.flex, { color: featured ? ink : c.primary }]}>{category.label}</Text>
      <MaterialIcons name={category.icon} size={19} color={featured ? ink : c.primary} />
    </View>
  </TouchableOpacity>;
}

export function SellerCard({ seller, followed, onFollow, onPress, onChat }: {
  seller: SellerSummary;
  followed: boolean;
  onFollow: () => void;
  onPress: () => void;
  onChat: () => void;
}) {
  const c = useTradeFairColors();
  const light = c === lightColors;
  const initials = seller.name.trim().split(/\s+/).slice(0, 2).map(word => word[0]).join('').toUpperCase();
  return <View style={[styles.seller, { backgroundColor: light ? '#FFFFFF' : c.surfaceContainerLow, borderColor: c.divider }]}>
    <TouchableOpacity accessibilityRole="button" onPress={onPress} style={styles.sellerMain}>
      <View style={styles.row}>
        <View style={[styles.avatar, { backgroundColor: c.primaryContainer }]}>
          <Text style={[typography.titleMd, { color: c.onPrimaryContainer }]}>{initials}</Text>
        </View>
        {seller.verified && <MaterialIcons name="verified" size={18} color={c.primary} />}
      </View>
      <Text numberOfLines={1} style={[typography.labelMd, { color: c.onSurface }]}>{seller.name}</Text>
      <Text numberOfLines={1} style={[typography.monoSm, { color: c.primary }]}>@{seller.seller_code}</Text>
      <Text numberOfLines={1} style={[typography.bodySm, { color: c.onSurfaceVariant }]}>{seller.category ?? 'Shop'}</Text>
    </TouchableOpacity>
    <View style={styles.row}>
      <TouchableOpacity accessibilityRole="button" accessibilityState={{ selected: followed }} onPress={onFollow}
        style={[styles.follow, { backgroundColor: followed ? c.surfaceContainerLow : c.primaryContainer, borderColor: followed ? c.divider : c.primaryContainer }]}>
        <Text style={[typography.labelSm, { color: followed ? c.onSurface : c.onPrimaryContainer }]}>{followed ? 'Following' : 'Follow'}</Text>
      </TouchableOpacity>
      <TouchableOpacity accessibilityRole="button" accessibilityLabel={'Chat with ' + seller.name} onPress={onChat}
        style={[styles.chat, { backgroundColor: c.surfaceContainerLow, borderColor: c.divider }]}>
        <MaterialIcons name="chat-bubble-outline" size={16} color={c.onSurface} />
      </TouchableOpacity>
    </View>
  </View>;
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  flex: { flex: 1, minWidth: 0 },
  hub: { width: 208, minHeight: 112, borderRadius: 12, borderWidth: 1, padding: 14, justifyContent: 'space-between', gap: 12 },
  footer: { flexDirection: 'row', alignItems: 'center', borderTopWidth: 1, paddingTop: 4, gap: 6 },
  seller: { width: 160, minHeight: 176, borderRadius: 12, borderWidth: 1, padding: 12, justifyContent: 'space-between', gap: 10 },
  sellerMain: { gap: 4 },
  avatar: { width: 44, height: 44, borderRadius: 22, alignItems: 'center', justifyContent: 'center' },
  follow: { flex: 1, minHeight: 32, borderRadius: 18, borderWidth: 1, alignItems: 'center', justifyContent: 'center' },
  chat: { width: 32, height: 32, borderRadius: 16, borderWidth: 1, alignItems: 'center', justifyContent: 'center' },
});

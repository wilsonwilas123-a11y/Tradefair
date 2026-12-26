import React, { useEffect, useState } from 'react';
import { Image, ScrollView, StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { MaterialIcons } from '@expo/vector-icons';
import type { NavigationProp } from '@react-navigation/native';
import { lightColors, typography, useTradeFairColors } from '@theme';
import { apiService, type User } from '../services/api';
import { loadWatchlist } from '../services/watchlist';

interface Props {
  navigation: NavigationProp<any>;
  user?: User | null;
  location: string;
  onSaved: () => void;
  onFollowing: () => void;
  onMerchant?: () => void;
  onLogout?: () => void;
  aiLabel: string;
}

export function BuyerProfileHub({ navigation, user, location, onSaved, onFollowing, onMerchant, onLogout, aiLabel }: Props) {
  const c = useTradeFairColors();
  const [saved, setSaved] = useState<number | null>(null);
  const [orders, setOrders] = useState<number | null>(null);

  useEffect(() => {
    let active = true;
    const load = () => {
      loadWatchlist().then(items => { if (active) setSaved(items.length); }).catch(() => {});
      apiService.myOrders().then(res => { if (active && res.success && res.data) setOrders(res.data.total); }).catch(() => {});
    };
    load();
    const unsubscribe = navigation.addListener('focus', load);
    return () => { active = false; unsubscribe(); };
  }, [navigation, user?.id]);

  const avatar = user?.avatar_url;
  const uri = avatar ? (/^https?:\/\//.test(avatar) ? avatar : apiService.mediaUrl(avatar)) : null;
  const initial = user?.full_name?.trim().charAt(0).toUpperCase() || 'B';
  // Wire these to your real fields once available — kept optional so this
  // renders safely if the user object doesn't have them yet.
  const isVerified = Boolean((user as any)?.is_verified);
  const isPremium = Boolean((user as any)?.is_premium);

  const surfaceOnHero = c === lightColors ? '#FFFFFF' : c.surfaceContainerLowest;

  const stats = [
    { label: 'Saved', count: saved, icon: 'bookmark-border' as const, action: onSaved },
    { label: 'Following', count: null, icon: 'people-outline' as const, action: onFollowing },
    { label: 'Orders', count: orders, icon: 'shopping-bag' as const, action: () => navigation.navigate('MyOrders') },
  ];
  const rows = [
    { label: 'My Profile', detail: 'Public bio & market hub', icon: 'person-outline' as const, action: () => navigation.navigate('BuyerProfile') },
    { label: 'Account & Settings', detail: 'Password, alerts & NGN', icon: 'settings' as const, action: () => navigation.navigate('BuyerAccountSettings') },
    { label: 'Subscription', detail: 'Plans, billing & extras', icon: 'credit-card' as const, action: () => navigation.navigate('BuyerBilling') },
    { label: aiLabel, detail: 'Voice wake & stock alerts', icon: 'support-agent' as const, action: () => navigation.navigate('AISettings') },
  ];

  return (
    <ScrollView style={{ flex: 1 }} contentContainerStyle={s.content} showsVerticalScrollIndicator={false}>
      <View style={[s.hero, s.heroCard, { backgroundColor: c.primaryContainer }]}>
        <View style={s.heroInner}>
          <View style={s.identity}>
            <View style={s.avatarWrap}>
              <View style={[s.avatar, { backgroundColor: surfaceOnHero }]}>
                {uri ? (
                  <Image source={{ uri }} style={s.avatarImage} />
                ) : (
                  <Text style={[s.initial, { color: c.onSurface }]}>{initial}</Text>
                )}
              </View>
              {isVerified && (
                <View style={[s.verifiedBadge, { backgroundColor: surfaceOnHero, borderColor: c.primary }]}>
                  <MaterialIcons name="check" size={13} color={c.primary} />
                </View>
              )}
            </View>
            <View style={s.flex}>
              <View style={s.nameRow}>
                <Text style={[typography.displayLgMobile, { color: c.onPrimaryContainer }]} numberOfLines={2}>
                  {user?.full_name || 'Buyer'}
                </Text>
                {isPremium && <MaterialIcons name="workspace-premium" size={20} color="#F5A623" />}
              </View>
              {!!user?.email && (
                <Text style={[typography.bodySm, { color: c.onPrimaryContainer }]} numberOfLines={2}>
                  {user.email}
                </Text>
              )}
            </View>
          </View>

          <TouchableOpacity
            onPress={() => navigation.navigate('BuyerProfile')}
            accessibilityRole="button"
            accessibilityLabel={`Market hub, ${location}`}
            style={[s.location, { backgroundColor: 'rgba(255,255,255,0.18)' }]}
          >
            <MaterialIcons name="location-on" size={16} color={c.onPrimaryContainer} />
            <Text style={[typography.labelSm, s.flex, { color: c.onPrimaryContainer }]} numberOfLines={1}>
              Market hub · {location}
            </Text>
            <MaterialIcons name="chevron-right" size={16} color={c.onPrimaryContainer} />
          </TouchableOpacity>

          <View style={s.stats}>
            {stats.map(item => (
              <TouchableOpacity
                key={item.label}
                onPress={item.action}
                accessibilityRole="button"
                accessibilityLabel={`${item.label}, ${item.count ?? 'loading'}`}
                style={[s.stat, { backgroundColor: surfaceOnHero }]}
              >
                <View style={s.statTop}>
                  {item.count === null ? (
                    <View style={[s.skeleton, { backgroundColor: c.surfaceContainerLow }]} />
                  ) : (
                    <Text style={[typography.titleLg, { color: item.label === 'Orders' ? c.secondary : c.primary }]}>
                      {item.count}
                    </Text>
                  )}
                  <MaterialIcons name={item.icon} size={20} color={item.label === 'Orders' ? c.primary : c.onSurfaceVariant} />
                </View>
                <Text style={[typography.labelMd, { color: c.onSurface }]}>{item.label}</Text>
              </TouchableOpacity>
            ))}
          </View>
        </View>
      </View>

      <View style={s.body}>
        <View
          style={[
            s.group,
            { backgroundColor: c === lightColors ? c.subtle : c.surfaceContainerLow, borderColor: c === lightColors ? c.divider : c.outlineVariant },
          ]}
        >
          {rows.map((row, index) => (
            <TouchableOpacity
              key={row.label}
              onPress={row.action}
              accessibilityRole="button"
              accessibilityLabel={`${row.label}. ${row.detail}`}
              style={[s.row, index > 0 && { borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: c.divider }]}
            >
              <MaterialIcons name={row.icon} size={22} color={row.icon === 'support-agent' ? c.secondary : c.primary} />
              <View style={s.flex}>
                <Text style={[typography.titleMd, { color: c.onSurface }]}>{row.label}</Text>
                <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>{row.detail}</Text>
              </View>
              <MaterialIcons name="chevron-right" size={21} color={c.primary} />
            </TouchableOpacity>
          ))}
        </View>

        <View
          style={[
            s.merchant,
            { backgroundColor: c === lightColors ? c.field : c.surfaceContainer, borderColor: c === lightColors ? c.divider : c.outlineVariant },
          ]}
        >
          <View style={s.identity}>
            <View style={s.flex}>
              <Text style={[typography.labelSm, { color: c.primary }]}>Sell on TradeFair</Text>
              <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>
                Launch your POS, stock ledger, and storefront.
              </Text>
            </View>
            <View style={[s.shopIcon, { backgroundColor: c.surface, borderColor: c.divider }]}>
              <MaterialIcons name="storefront" size={22} color={c.primary} />
            </View>
          </View>
          <TouchableOpacity
            onPress={onMerchant}
            accessibilityRole="button"
            accessibilityLabel="Become a merchant"
            style={[s.cta, { backgroundColor: c.primaryContainer }]}
          >
            <Text style={[typography.labelLg, { color: c.onPrimaryContainer }]}>Become a merchant</Text>
            <MaterialIcons name="arrow-forward" size={19} color={c.onPrimaryContainer} />
          </TouchableOpacity>
        </View>

        <TouchableOpacity
          onPress={onLogout}
          accessibilityRole="button"
          accessibilityLabel="Sign out"
          style={s.signOut}
        >
          <MaterialIcons name="logout" size={20} color={c.onSurface} />
          <Text style={[typography.labelMd, { color: c.onSurface }]}>Sign out</Text>
        </TouchableOpacity>
      </View>
    </ScrollView>
  );
}

const s = StyleSheet.create({
  content: { flexGrow: 1 },
  hero: { paddingHorizontal: 16, paddingVertical: 20 },
  heroCard: {
    marginHorizontal: 16,
    marginTop: 12,
    borderRadius: 20,
    shadowColor: '#000',
    shadowOpacity: 0.08,
    shadowRadius: 10,
    shadowOffset: { width: 0, height: 4 },
    elevation: 3,
  },
  heroInner: { width: '100%', maxWidth: 680, alignSelf: 'center', gap: 16 },
  identity: { flexDirection: 'row', alignItems: 'center', gap: 14 },
  flex: { flex: 1, minWidth: 0 },
  avatarWrap: { position: 'relative' },
  avatar: { width: 64, height: 64, borderRadius: 12, alignItems: 'center', justifyContent: 'center', overflow: 'hidden' },
  avatarImage: { width: '100%', height: '100%' },
  initial: { fontSize: 30, fontWeight: '800' },
  verifiedBadge: {
    position: 'absolute',
    bottom: -4,
    right: -4,
    width: 20,
    height: 20,
    borderRadius: 10,
    borderWidth: 1.5,
    alignItems: 'center',
    justifyContent: 'center',
  },
  nameRow: { flexDirection: 'row', alignItems: 'center', gap: 6 },
  location: { alignSelf: 'flex-start', flexDirection: 'row', alignItems: 'center', gap: 5, borderRadius: 20, paddingHorizontal: 10, paddingVertical: 6, maxWidth: '100%', minHeight: 44 },
  stats: { flexDirection: 'row', gap: 8 },
  stat: {
    flex: 1,
    minWidth: 0,
    borderRadius: 12,
    padding: 12,
    gap: 6,
    minHeight: 70,
    justifyContent: 'space-between',
    shadowColor: '#000',
    shadowOpacity: 0.06,
    shadowRadius: 6,
    shadowOffset: { width: 0, height: 2 },
    elevation: 2,
  },
  statTop: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 3 },
  skeleton: { width: 28, height: 20, borderRadius: 4, opacity: 0.6 },
  body: { width: '100%', maxWidth: 680, alignSelf: 'center', paddingHorizontal: 16, paddingVertical: 20, gap: 16 },
  group: {
    borderWidth: 1,
    borderRadius: 16,
    overflow: 'hidden',
    shadowColor: '#000',
    shadowOpacity: 0.05,
    shadowRadius: 8,
    shadowOffset: { width: 0, height: 2 },
    elevation: 2,
  },
  row: { minHeight: 66, flexDirection: 'row', alignItems: 'center', gap: 12, paddingHorizontal: 16, paddingVertical: 14 },
  merchant: { borderWidth: 1, borderRadius: 16, padding: 16, gap: 12 },
  shopIcon: { width: 40, height: 40, borderWidth: 1, borderRadius: 12, alignItems: 'center', justifyContent: 'center' },
  cta: { minHeight: 46, borderRadius: 12, flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 8, paddingHorizontal: 10 },
  signOut: { minHeight: 44, flexDirection: 'row', alignItems: 'center', gap: 10, paddingHorizontal: 5 },
});
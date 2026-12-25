/**
 * House seller-ad card for the feed slot.
 *
 * Renders only when a paid campaign is live (`GET /ads/feed`); impressions
 * and clicks are counted server-side on live flights only. Sits in the same
 * slot as the AdMob box and shows exactly when AdMob has nothing to show —
 * until production ad units exist, paid seller campaigns fill the slot.
 * Renders null on any failure: never a placeholder fake.
 */
import React, { useEffect, useRef, useState } from 'react';
import { Image, Linking, StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import type { NavigationProp } from '@react-navigation/native';
import { typography, useTradeFairColors } from '@theme';
import { apiService } from '../services/api';
import type { SellerAdFeedItem } from '../services/api';

export const SellerAdCard: React.FC<{ navigation: NavigationProp<any> }> = ({ navigation }) => {
  const c = useTradeFairColors();
  const [ad, setAd] = useState<SellerAdFeedItem | null>(null);
  const counted = useRef<string | null>(null);

  useEffect(() => {
    let active = true;
    apiService.getSellerAdFeed(1).then((res) => {
      if (!active || !res.success || !res.data?.length) return;
      const first = res.data[0];
      setAd(first);
      if (counted.current !== first.id) {
        counted.current = first.id;
        void apiService.recordSellerAd(first.id, 'impression');
      }
    }).catch(() => {});
    return () => { active = false; };
  }, []);

  if (!ad) return null;

  const open = async () => {
    void apiService.recordSellerAd(ad.id, 'click');
    if (ad.link_url) {
      try { await Linking.openURL(ad.link_url); } catch { /* counted; nothing else to do */ }
    } else {
      navigation.navigate('SellerPage', { sellerCode: ad.seller_code });
    }
  };

  return (
    <TouchableOpacity
      onPress={() => void open()}
      accessibilityRole="button"
      accessibilityLabel={`Sponsored by ${ad.business_name}: ${ad.title}`}
      style={[styles.card, { borderColor: c.outlineVariant, backgroundColor: c.surface }]}
    >
      <Text style={[styles.badge, { color: c.onSurfaceVariant }]}>Ad · {ad.business_name}</Text>
      {!!ad.image_url && (
        <Image source={{ uri: ad.image_url }} style={[styles.image, { backgroundColor: c.surfaceContainer }]} resizeMode="cover" />
      )}
      <Text style={[typography.titleMd, { color: c.onSurface }]}>{ad.title}</Text>
      <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]} numberOfLines={3}>{ad.body}</Text>
      <Text style={[typography.labelMd, { color: c.primary }]}>Visit shop →</Text>
    </TouchableOpacity>
  );
};

const styles = StyleSheet.create({
  card: { borderWidth: 1, borderRadius: 14, padding: 12, gap: 6, marginTop: 10 },
  badge: { fontSize: 11, letterSpacing: 0.4, textTransform: 'uppercase' },
  image: { width: '100%', height: 120, borderRadius: 10 },
});

import React from 'react';
import { Image, StyleSheet, Text, View } from 'react-native';
import type { NativeAd } from 'react-native-google-mobile-ads';
import { useTradeFairColors } from '@theme';
import { adsModule } from './useFeedAd';

/** Renders nothing without a loaded ad, so there is never an empty gap. */
export const AdBox: React.FC<{ ad: NativeAd | null }> = ({ ad }) => {
  const colors = useTradeFairColors();
  const ads = ad ? adsModule() : null;
  if (!ad || !ads) return null;
  const { NativeAdView, NativeAsset, NativeAssetType, NativeMediaView } = ads;

  return (
    <NativeAdView nativeAd={ad} style={[styles.box, { borderColor: colors.outlineVariant, backgroundColor: colors.surface }]}>
      <Text style={styles.badge}>Ad</Text>
      <View style={styles.head}>
        {ad.icon ? (
          <NativeAsset assetType={NativeAssetType.ICON}>
            <Image source={{ uri: ad.icon.url }} style={styles.icon} />
          </NativeAsset>
        ) : null}
        <View style={styles.flex}>
          <NativeAsset assetType={NativeAssetType.HEADLINE}>
            <Text style={[styles.headline, { color: colors.onSurface }]} numberOfLines={2}>{ad.headline}</Text>
          </NativeAsset>
          {ad.advertiser ? (
            <NativeAsset assetType={NativeAssetType.ADVERTISER}>
              <Text style={[styles.muted, { color: colors.onSurfaceVariant }]} numberOfLines={1}>{ad.advertiser}</Text>
            </NativeAsset>
          ) : null}
        </View>
      </View>
      <NativeMediaView style={styles.media} resizeMode="contain" />
      {ad.body ? (
        <NativeAsset assetType={NativeAssetType.BODY}>
          <Text style={[styles.muted, { color: colors.onSurfaceVariant }]} numberOfLines={2}>{ad.body}</Text>
        </NativeAsset>
      ) : null}
      {ad.callToAction ? (
        // Must stay a plain Text: a Touchable here would swallow the ad click.
        <NativeAsset assetType={NativeAssetType.CALL_TO_ACTION}>
          <Text style={[styles.cta, { backgroundColor: colors.primary, color: colors.onPrimary }]}>{ad.callToAction}</Text>
        </NativeAsset>
      ) : null}
    </NativeAdView>
  );
};

const styles = StyleSheet.create({
  // Margin plus the list's own gap keeps about 20dp between the ad and the listings.
  box: {
    marginVertical: 8,
    padding: 12,
    gap: 8,
    borderRadius: 14,
    borderWidth: 1,
  },
  badge: {
    alignSelf: 'flex-start',
    paddingHorizontal: 6,
    paddingVertical: 2,
    borderRadius: 4,
    overflow: 'hidden',
    backgroundColor: '#FFCC4D',
    color: '#000000',
    fontSize: 11,
    fontWeight: '700',
  },
  // Right padding leaves the top corner free for Google's AdChoices icon.
  head: { flexDirection: 'row', alignItems: 'center', gap: 10, paddingRight: 24 },
  flex: { flex: 1 },
  icon: { width: 40, height: 40, borderRadius: 8 },
  headline: { fontSize: 15, fontWeight: '700' },
  muted: { fontSize: 13 },
  media: { width: '100%', height: 160 },
  cta: {
    alignSelf: 'flex-start',
    paddingHorizontal: 16,
    paddingVertical: 10,
    borderRadius: 10,
    overflow: 'hidden',
    fontWeight: '700',
  },
});

import React, { useEffect, useMemo, useState } from 'react';
import { ScrollView, StyleSheet, Text, View } from 'react-native';
import AsyncStorage from '@react-native-async-storage/async-storage';
import { typography, useTradeFairColors } from '@theme';
import { apiService, type MarketRow, type SellerSummary } from '../../services/api';
import { MarketHubCard, SellerCard } from './DiscoverCards';

function Rail<T>({ items, keyOf, render, height, interval }: {
  items: T[];
  keyOf: (item: T) => string;
  render: (item: T, index: number) => React.ReactNode;
  height: number;
  interval: number;
}) {
  return <ScrollView horizontal showsHorizontalScrollIndicator={false} style={[styles.scroll, { height }]}
    contentContainerStyle={styles.items} snapToInterval={interval} decelerationRate="fast">
    {items.map((item, index) => <View key={keyOf(item)}>{render(item, index)}</View>)}
  </ScrollView>;
}

function SectionHeading({ title, hint }: { title: string; hint: string }) {
  const c = useTradeFairColors();
  return <View style={styles.heading}>
    <Text accessibilityRole="header" style={[typography.titleLg, styles.flex, { color: c.onSurface }]}>{title}</Text>
    <Text style={[typography.labelSm, { color: c.onSurfaceVariant }]}>{hint}</Text>
  </View>;
}

function cityParam(city: string) {
  return city === 'All Nigeria' ? undefined : city.split(',')[0].trim();
}

export function MarketHubsRail({ city, query, onSelect }: { city: string; query: string; onSelect: (market: MarketRow) => void }) {
  const c = useTradeFairColors();
  const [markets, setMarkets] = useState<MarketRow[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const visibleMarkets = useMemo(() => {
    const term = query.trim().toLowerCase();
    return markets.filter(market => !term || `${market.name} ${market.city} ${market.state}`.toLowerCase().includes(term));
  }, [markets, query]);
  useEffect(() => {
    let active = true;
    setLoading(true);
    apiService.listMarkets({ city: cityParam(city) }).then(result => {
      if (!active) return;
      if (result.success && result.data) {
        const priority = ['computer village', 'balogun', 'mile 12', 'ariaria'];
        setMarkets([...result.data].sort((a, b) => {
          const rank = (name: string) => {
            const index = priority.findIndex(value => name.toLowerCase().includes(value));
            return index < 0 ? priority.length : index;
          };
          return rank(a.name) - rank(b.name) || a.name.localeCompare(b.name);
        }));
        setError(null);
      } else {
        setMarkets([]);
        setError(result.error ?? 'Market hubs could not be loaded.');
      }
      setLoading(false);
    }).catch(() => {
      if (active) {
        setMarkets([]);
        setError('Market hubs could not be loaded.');
        setLoading(false);
      }
    });
    return () => { active = false; };
  }, [city]);
  return <View style={styles.section}>
    <SectionHeading title="Market Hubs" hint="Slide to explore" />
    {visibleMarkets.length ? <Rail items={visibleMarkets} height={120} interval={218} keyOf={market => market.id}
      render={(market, index) => <MarketHubCard market={market} featured={index === 0} onPress={() => onSelect(market)} />} />
      : <Text style={[typography.bodySm, { color: error ? c.error : c.onSurfaceVariant }]}>
        {loading ? 'Loading market hubs…' : error ?? (markets.length ? 'No hubs match this search.' : 'No market hubs listed yet.')}
      </Text>}
  </View>;
}

export function SellersRail({ query, city, onSelect, onChat }: {
  query: string;
  city: string;
  onSelect: (code: string) => void;
  onChat: (code: string) => void;
}) {
  const c = useTradeFairColors();
  const [sellers, setSellers] = useState<SellerSummary[]>([]);
  const [following, setFollowing] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    AsyncStorage.getItem('discover.following').then(raw => {
      if (raw) {
        const parsed: unknown = JSON.parse(raw);
        if (Array.isArray(parsed)) setFollowing(parsed.filter((value): value is string => typeof value === 'string'));
      }
    }).catch(() => {});
  }, []);
  useEffect(() => {
    let active = true;
    const timer = setTimeout(() => {
      setLoading(true);
      apiService.searchSellers({ q: query.trim().replace(/^@/, '') || undefined, city: cityParam(city), limit: 24 })
        .then(result => {
          if (!active) return;
          if (result.success && result.data) {
            setSellers(result.data.items);
            setError(null);
          } else {
            setSellers([]);
            setError(result.error ?? 'Shops could not be loaded.');
          }
          setLoading(false);
        }).catch(() => {
          if (active) {
            setSellers([]);
            setError('Shops could not be loaded.');
            setLoading(false);
          }
        });
    }, 250);
    return () => { active = false; clearTimeout(timer); };
  }, [query, city]);
  const toggleFollow = (code: string) => {
    const next = following.includes(code) ? following.filter(value => value !== code) : [...following, code];
    setFollowing(next);
    AsyncStorage.setItem('discover.following', JSON.stringify(next)).catch(() => {});
  };
  const ordered = useMemo(() => [...sellers].sort((a, b) => Number(b.verified) - Number(a.verified)), [sellers]);
  return <View style={styles.section}>
    <SectionHeading title="People & Shops" hint="Swipe for more" />
    {ordered.length ? <Rail items={ordered} height={188} interval={170} keyOf={seller => seller.seller_code} render={seller =>
      <SellerCard seller={seller} followed={following.includes(seller.seller_code)}
        onFollow={() => toggleFollow(seller.seller_code)} onPress={() => onSelect(seller.seller_code)}
        onChat={() => onChat(seller.seller_code)} />
    } /> : <Text style={[typography.bodySm, { color: error ? c.error : c.onSurfaceVariant }]}>
      {loading ? 'Loading shops…' : error ?? 'No shops match this search yet.'}
    </Text>}
  </View>;
}

const styles = StyleSheet.create({
  section: { gap: 10 },
  heading: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  flex: { flex: 1, minWidth: 0 },
  scroll: { flexGrow: 0, flexShrink: 0 },
  items: { flexDirection: 'row', alignItems: 'stretch', gap: 10 },
});

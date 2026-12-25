import React, { useEffect, useState } from 'react';
import {
  BackHandler, Image, KeyboardAvoidingView, Modal, Platform, ScrollView, StyleSheet, Text as NativeText,
  TextInput, type TextProps, TouchableOpacity, View, useWindowDimensions,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { MaterialIcons } from '@expo/vector-icons';
import AsyncStorage from '@react-native-async-storage/async-storage';
import { apiService } from '../services/api';
import type { MarketListing, RecFeedItem, RecList, User } from '../services/api';
import { formatNaira } from '../utils/format';
import { AdBox } from '../ads/AdBox';
import { useFeedAd } from '../ads/useFeedAd';
import { loadEntitlements } from '../utils/entitlements';
import type { NavigationProp, RouteProp } from '@react-navigation/native';
import { typography, useTradeFairColors } from '@theme';
import { useAppLocale } from '../i18n';
import { MarketNavigation, type MarketTab } from './MarketNavigation';
import { MarketplaceProductPreview } from './MarketplaceProductPreview';

const examples = [
  { name: 'Commercial Burr Grinder', seller: 'Lekki Roasters', price: '₦485,000', category: 'Electronics', image: require('../assets/marketplace-preview/product_2.jpg') },
  { name: '6-Piece Ceramic Table Set', seller: 'Yaba Home Craft', price: '₦42,500', category: 'Home', image: require('../assets/marketplace-preview/product_3.jpg') },
  { name: 'Full-Grain Leather Tote', seller: 'Aba Leather Guild', price: '₦68,000', category: 'Fashion', image: require('../assets/marketplace-preview/product_4.jpg') },
  { name: 'Extra Virgin Pantry Pack', seller: 'Eko Fresh Mart', price: '₦19,800', category: 'Food & Groceries', image: require('../assets/marketplace-preview/product_5.jpg') },
];
const categories = ['All', 'Food & Groceries', 'Electronics', 'Home', 'Fashion'];
const Text: React.FC<TextProps> = (props) => <NativeText maxFontSizeMultiplier={1.15} {...props} />;

const hubs = [
  { name: 'Computer Village', icon: 'devices' as const, category: 'Electronics', location: 'Ikeja, Lagos' },
  { name: 'Balogun Market', icon: 'checkroom' as const, category: 'Fashion', location: 'Lagos Island' },
  { name: 'Mile 12 Fresh', icon: 'shopping-basket' as const, category: 'Food & Groceries', location: 'Ketu, Lagos' },
  { name: 'Ariaria Market', icon: 'storefront' as const, category: 'Fashion', location: 'Aba' },
];
interface Props {
  navigation: NavigationProp<any>;
  route?: RouteProp<any>;
  workspace?: boolean;
  buyer?: boolean;
  user?: User | null;
  onBuyerSelected?: () => void;
  onBusiness?: () => void;
  onBuyerMode?: () => void;
  onEditProfile?: () => void;
  onLogout?: () => void;
}

export function MarketplaceScreen({ navigation, route, workspace = false, buyer = false, user, onBuyerSelected, onBusiness, onBuyerMode, onEditProfile, onLogout }: Props) {
  const c = useTradeFairColors();
  const { t } = useAppLocale();
  const { width } = useWindowDimensions();
  const initial = route?.params?.tab as MarketTab | undefined;
  const [tab, setTab] = useState<MarketTab>(initial ?? 'Feed');
  const [category, setCategory] = useState('All');
  const [query, setQuery] = useState('');
  const [detail, setDetail] = useState<number | null>(null);
  const [savedPage, setSavedPage] = useState(false);
  const [sheet, setSheet] = useState<'location' | 'filters' | 'notifications' | 'following' | 'orders' | null>(null);
  const [location, setLocation] = useState('Ikeja, Lagos');
  const [locationDraft, setLocationDraft] = useState(location);
  const [saved, setSaved] = useState<number[]>([]);
  const [buyerFeed, setBuyerFeed] = useState<RecList<RecFeedItem> | null>(null);
  const [buyerFeedLoading, setBuyerFeedLoading] = useState(false);
  const [buyerFeedError, setBuyerFeedError] = useState<string | null>(null);
  const [guestListings, setGuestListings] = useState<MarketListing[] | null>(null);
  const [guestLoading, setGuestLoading] = useState(false);
  const [guestError, setGuestError] = useState<string | null>(null);
  const [adsRemoved, setAdsRemoved] = useState(false);
  useEffect(() => {
    loadEntitlements().then((view) => setAdsRemoved(!!view?.features.includes('ads:none')));
  }, []);
  const feedAd = useFeedAd(!adsRemoved);
  const selected = detail === null ? null : examples[detail];
  useEffect(() => {
    const sub = BackHandler.addEventListener('hardwareBackPress', () => {
      if (detail !== null) { setDetail(null); return true; }
      if (savedPage) { setSavedPage(false); return true; }
      return false;
    });
    return () => sub.remove();
  }, [detail, savedPage]);
  useEffect(() => {
    if (!buyer || !user?.id) return;
    let active = true;
    AsyncStorage.getItem('tradefair_buyer_preferences:' + user.id).then(value => {
      if (active && value) {
        try { const prefs = JSON.parse(value); if (prefs.location) setLocation(prefs.location); } catch {}
      }
    }).catch(() => {});
    AsyncStorage.getItem('tradefair_saved_preview:' + user.id).then(value => {
      if (active && value) {
        try { const ids = JSON.parse(value); if (Array.isArray(ids)) setSaved(ids.filter(i => Number.isInteger(i) && i >= 0 && i < examples.length)); } catch {}
      }
    }).catch(() => {});
    return () => { active = false; };
  }, [buyer, user?.id]);
  useEffect(() => {
    if (!buyer || !user?.id) {
      setBuyerFeed(null);
      setBuyerFeedError(null);
      setBuyerFeedLoading(false);
      return undefined;
    }
    let active = true;
    setBuyerFeed(null);
    setBuyerFeedError(null);
    setBuyerFeedLoading(true);
    apiService.buyerFeed().then((response) => {
      if (!active) return;
      setBuyerFeedLoading(false);
      if (response.success && response.data) setBuyerFeed(response.data);
      else setBuyerFeedError(response.error ?? 'Live Trending is unavailable right now.');
    }).catch(() => {
      if (active) {
        setBuyerFeedLoading(false);
        setBuyerFeedError('Live Trending is unavailable right now.');
      }
    });
    return () => { active = false; };
  }, [buyer, user?.id]);
  // Everyone who is not a signed-in buyer (signed-out guests, workspace users
  // browsing the legacy feed) sees the real public listings here. The search
  // endpoint is public; buying or chatting from the detail screen is what
  // prompts sign-in. This replaces the old labelled sample listings.
  useEffect(() => {
    if (buyer && user?.id) return undefined;
    let active = true;
    setGuestLoading(true);
    const timer = setTimeout(() => {
      apiService.searchListings({
        q: query.trim() || undefined,
        category: category === 'All' ? undefined : category,
        limit: 24,
      }).then((response) => {
        if (!active) return;
        setGuestLoading(false);
        if (response.success && response.data) {
          setGuestListings(response.data.items);
          setGuestError(null);
        } else {
          setGuestError(response.error ?? 'Live listings are unavailable right now.');
        }
      }).catch(() => {
        if (active) {
          setGuestLoading(false);
          setGuestError('Live listings are unavailable right now.');
        }
      });
    }, 300);
    return () => { active = false; clearTimeout(timer); };
  }, [buyer, user?.id, category, query]);
  const saveLocation = async () => {
    const next = locationDraft.trim();
    if (!next) return;
    setLocation(next); setSheet(null);
    if (buyer && user?.id) {
      const key = 'tradefair_buyer_preferences:' + user.id;
      try {
        const previous = await AsyncStorage.getItem(key);
        const prefs = previous ? JSON.parse(previous) : {};
        await AsyncStorage.setItem(key, JSON.stringify({ ...prefs, location: next }));
      } catch {}
    }
  };
  const toggleSaved = (id: number) => {
    const next = saved.includes(id) ? saved.filter(i => i !== id) : [...saved, id];
    setSaved(next);
    if (buyer && user?.id) AsyncStorage.setItem('tradefair_saved_preview:' + user.id, JSON.stringify(next)).catch(() => {});
  };
  const chooseTab = (next: MarketTab) => {
    if (next === 'Business') {
      if (workspace) { if (navigation.canGoBack()) navigation.goBack(); else navigation.navigate('Home'); }
      else if (buyer) onBusiness?.();
      else navigation.navigate('RoleSelection');
      return;
    }
    setDetail(null); setSavedPage(false); setTab(next); setQuery(''); setCategory('All');
  };
  const signIn = () => { onBuyerSelected?.(); navigation.navigate('BuyerLogin'); };
  const openWorkspace = (screen: string) => navigation.navigate(screen);
  const showLiveTrending = tab === 'Feed' && buyer && Boolean(user?.id);
  const text = (color = c.onSurface) => ({ color });
  const chip = (name: string) => <TouchableOpacity key={name} onPress={() => setCategory(name)}
    style={[s.chip, { backgroundColor: category === name ? c.primaryContainer : c.surface, borderColor: category === name ? c.primaryContainer : c.divider }]}>
    <Text style={[typography.labelMd, text(category === name ? c.onPrimaryContainer : c.onSurface)]}>{name}</Text>
  </TouchableOpacity>;
  const liveCard = (item: MarketListing) => <TouchableOpacity key={item.id}
    accessibilityRole="button" onPress={() => navigation.navigate('ListingDetail', { listingId: item.id })}
    style={[s.product, { width: width >= 700 ? '32%' : '48.5%', backgroundColor: c.surface, borderColor: c.divider }]}>
    {item.photos[0] ? (
      <Image source={{ uri: apiService.mediaUrl(item.photos[0].url) }} style={s.photo} resizeMode="cover" />
    ) : (
      <View style={[s.photo, { backgroundColor: c.surfaceContainer, alignItems: 'center', justifyContent: 'center' }]}>
        <MaterialIcons name="storefront" size={34} color={c.onSurfaceVariant} />
      </View>
    )}
    <View style={s.cardBody}>
      <Text style={[typography.bodySm, text(c.onSurfaceVariant)]} numberOfLines={1}>
        {item.seller.name}{item.seller.city ? ` · ${item.seller.city}` : ''}{item.seller.verified ? '  ✓' : ''}
      </Text>
      <Text style={[typography.titleMd, text()]} numberOfLines={2}>{item.name}</Text>
      <Text style={[typography.titleMd, text(c.primary)]}>
        {item.retail_price_minor != null ? formatNaira(item.retail_price_minor / 100) : 'Ask for price'}
      </Text>
    </View>
  </TouchableOpacity>;
  const card = (p: typeof examples[number] & { i: number }) => <TouchableOpacity key={p.i}
    accessibilityRole="button" onPress={() => { setDetail(p.i); }}
    style={[s.product, { width: width >= 700 ? '32%' : '48.5%', backgroundColor: c.surface, borderColor: c.divider }]}>
    <Image source={p.image} style={s.photo} resizeMode="cover" />
    <View style={s.cardBody}>
      <Text style={[typography.bodySm, text(c.onSurfaceVariant)]} numberOfLines={1}>{p.seller}</Text>
      <Text style={[typography.titleMd, text()]} numberOfLines={2}>{p.name}</Text>
      <Text style={[typography.titleMd, text(c.primary)]}>{p.price}</Text>
    </View>
  </TouchableOpacity>;
  return <SafeAreaView style={[s.safe, { backgroundColor: c.background }]}>
    {selected && detail !== null ? <MarketplaceProductPreview product={selected} saved={saved.includes(detail)}
      onSave={() => toggleSaved(detail)}
      onClose={() => setDetail(null)} /> : savedPage ? <>
      <View style={[s.header, { borderColor: c.divider }]}>
        <TouchableOpacity onPress={() => setSavedPage(false)} accessibilityLabel="Go back"><MaterialIcons name="arrow-back" size={24} color={c.onSurface} /></TouchableOpacity>
        <Text style={[typography.titleLg, text()]}>Saved & Watchlist</Text><View style={{ width: 24 }} />
      </View>
      <ScrollView contentContainerStyle={s.section}>
        <View style={{ alignItems: 'center', gap: 10, paddingTop: 24 }}>
          <MaterialIcons name="bookmark-border" size={34} color={c.primary} />
          <Text style={[typography.titleLg, text()]}>Saved items</Text>
          {!buyer && !workspace ? <>
            <Text style={[typography.bodyMd, text(c.onSurfaceVariant)]}>Sign in to save listings and find them here.</Text>
            <TouchableOpacity onPress={signIn} style={[s.cta, { backgroundColor: c.primaryContainer }]} accessibilityRole="button">
              <Text style={[typography.labelLg, text(c.onPrimaryContainer)]}>Sign in</Text>
            </TouchableOpacity>
          </> : buyer ? <>
            <Text style={[typography.bodyMd, text(c.onSurfaceVariant)]}>Your saved listings live in your buyer profile.</Text>
            <TouchableOpacity onPress={() => navigation.navigate('BuyerProfile')} style={[s.cta, { backgroundColor: c.primaryContainer }]} accessibilityRole="button">
              <Text style={[typography.labelLg, text(c.onPrimaryContainer)]}>Open buyer profile</Text>
            </TouchableOpacity>
          </> : <>
            <Text style={[typography.bodyMd, text(c.onSurfaceVariant)]}>Saved listings are a buyer feature{onBuyerMode ? ' — switch to Buyer Mode to use them' : ''}.</Text>
            {!!onBuyerMode && <TouchableOpacity onPress={onBuyerMode} style={[s.cta, { backgroundColor: c.primaryContainer }]} accessibilityRole="button">
              <Text style={[typography.labelLg, text(c.onPrimaryContainer)]}>Switch to Buyer Mode</Text>
            </TouchableOpacity>}
          </>}
        </View>
      </ScrollView>
      <MarketNavigation selected="Profile" onSelect={chooseTab} showBusiness={workspace}
        onLanguagePress={() => navigation.navigate('LanguageSettings')} />
    </> : <>
      {tab === 'Profile' && buyer ? <View style={[s.header, { borderColor: c.divider, backgroundColor: c.surface }]}>
        <Text style={[typography.titleLg, s.flex, text()]}>Profile</Text>
        <View style={[s.badge, { backgroundColor: c.primaryContainer }]}><Text style={[typography.labelMd, text(c.onPrimaryContainer)]}>Buyer</Text></View>
        <TouchableOpacity style={s.headerIcon} onPress={() => (buyer ? navigation.navigate('BuyerProfile') : workspace ? navigation.navigate('Home') : setSheet('notifications'))} accessibilityLabel="Notifications"><MaterialIcons name="notifications-none" size={23} color={c.onSurface} /></TouchableOpacity>
        <TouchableOpacity style={s.headerIcon} onPress={onEditProfile} accessibilityLabel="Edit profile"><MaterialIcons name="edit" size={22} color={c.onSurface} /></TouchableOpacity>
      </View> : <View style={[s.header, { borderColor: c.divider, backgroundColor: c.surface }]}>
        <View style={s.brand}>
          <View style={[s.mark, { backgroundColor: c.primaryContainer }]}><MaterialIcons name="storefront" size={22} color={c.onPrimaryContainer} /></View>
          <View style={s.brandCopy}><Text style={[typography.titleLg, text()]}>TradeFair</Text>
            <TouchableOpacity onPress={() => { setLocationDraft(location); setSheet('location'); }} style={s.locationRow}>
              <MaterialIcons name="location-on" size={14} color={c.primary} />
              <Text numberOfLines={1} style={[typography.bodySm, s.flex, text(c.onSurfaceVariant)]}>{location} · 15 km</Text>
              <MaterialIcons name="expand-more" size={16} color={c.onSurfaceVariant} />
            </TouchableOpacity>
          </View>
        </View>
        <TouchableOpacity style={s.headerIcon} onPress={() => (buyer ? navigation.navigate('BuyerProfile') : workspace ? navigation.navigate('Home') : setSheet('notifications'))} accessibilityLabel="Notifications">
          <MaterialIcons name="notifications-none" size={23} color={c.onSurface} />
        </TouchableOpacity>
        <TouchableOpacity style={s.headerIcon} onPress={() => chooseTab('Chat')} accessibilityLabel="Chat">
          <MaterialIcons name="chat-bubble-outline" size={22} color={c.onSurface} />
        </TouchableOpacity>
        {!buyer && !workspace && <TouchableOpacity onPress={signIn} style={[s.signIn, { borderColor: c.divider }]}>
          <Text style={[typography.labelMd, text(c.primary)]}>Sign in</Text>
        </TouchableOpacity>}
      </View>}
      {(tab === 'Feed' || tab === 'Discover') ? <KeyboardAvoidingView
        style={s.scrollFrame} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={s.feedContent} showsVerticalScrollIndicator={false} keyboardShouldPersistTaps="handled">
        <View style={s.searchWrap}>
          <View style={[s.search, { backgroundColor: c.field, borderColor: c.divider }]}>
            <MaterialIcons name="search" size={21} color={c.onSurfaceVariant} />
            <TextInput value={query} onChangeText={setQuery} placeholder={tab === 'Feed' ? 'Search products or Lagos markets…' : 'Find markets or suppliers…'}
              placeholderTextColor={c.onSurfaceVariant} style={[s.searchInput, text()]} maxFontSizeMultiplier={1.2} />
            {!!query && <TouchableOpacity onPress={() => setQuery('')} accessibilityLabel="Clear search" style={s.searchAction}><MaterialIcons name="close" size={19} color={c.onSurfaceVariant} /></TouchableOpacity>}
            <TouchableOpacity onPress={() => setSheet('filters')} accessibilityLabel="Filter categories" style={s.searchAction}><MaterialIcons name="tune" size={20} color={c.onSurfaceVariant} /></TouchableOpacity>
          </View>
        </View>
        <View style={[s.hero, { backgroundColor: c.primaryContainer }]}>
          <View style={s.heroCopy}>
            <Text style={[typography.labelMd, text(c.onPrimaryContainer)]}>⚡  {tab === 'Feed' ? 'Lagos Live Drops' : 'Wholesale Hub'}</Text>
            <Text style={[typography.headlineMd, text(c.onPrimaryContainer)]}>{tab === 'Feed' ? 'Fresh stock near Ikeja' : 'Lagos Trade Corridor'}</Text>
            <Text style={[typography.bodySm, text(c.onPrimaryContainer)]}>{tab === 'Feed' ? 'Direct wholesale & retail from local merchants.' : 'Explore markets and suppliers across Nigeria.'}</Text>
          </View>
          {tab === 'Feed' && <TouchableOpacity style={[s.heroButton, { backgroundColor: c.onPrimaryContainer }]} onPress={() => chooseTab('Discover')}>
            <Text style={[typography.labelMd, { color: c.primaryContainer }]}>Explore</Text>
          </TouchableOpacity>}
        </View>
        <View style={[s.chips, { borderColor: c.divider }]}>{categories.map(chip)}</View>
        <AdBox ad={feedAd} />
        {tab === 'Discover' && <View style={s.section}>
          <Text accessibilityRole="header" style={[typography.titleLg, text()]}>Browse by market hub</Text>
          <View style={s.grid}>{hubs.filter(h => (category === 'All' || h.category === category) && (!query || (h.name + h.location).toLowerCase().includes(query.toLowerCase()))).map(h =>
            <TouchableOpacity key={h.name} onPress={() => { setCategory(h.category); setQuery(''); setTab('Feed'); }}
              style={[s.hub, { backgroundColor: c.subtle, borderColor: c.divider }]}>
              <MaterialIcons name={h.icon} size={25} color={c.primary} />
              <Text style={[typography.titleMd, text()]}>{h.name}</Text>
              <Text style={[typography.bodySm, text(c.onSurfaceVariant)]}>{h.location}</Text>
            </TouchableOpacity>)}</View>
        </View>}
        <View style={s.section}>
          <View style={s.sectionTitle}><Text accessibilityRole="header" style={[typography.titleLg, text()]}>{tab === 'Feed' ? 'Trending near Ikeja' : 'Explore products'}</Text>
            <Text style={[typography.labelSm, text(c.onSurfaceVariant)]}>
              {showLiveTrending ? 'Live feed' : 'Live listings'}
            </Text></View>
          {showLiveTrending ? <>
            {buyerFeedLoading ? <Text style={[typography.bodySm, text(c.onSurfaceVariant)]}>Loading live recommendations…</Text> :
              buyerFeed ? <>
                {(() => {
                  const isFallback = buyerFeed.source.toLowerCase().includes('fallback');
                  const isThin = `${buyerFeed.source} ${buyerFeed.reason}`.toLowerCase().includes('thin');
                  return <View style={[s.feedSource, { backgroundColor: c.subtle, borderColor: c.divider }]}>
                    <Text style={[typography.labelMd, text(isFallback || isThin ? c.error : c.onSurfaceVariant)]}>
                      Source: {buyerFeed.source}{isThin ? ' · Thin data' : isFallback ? ' · Fallback data' : ''}
                    </Text>
                    <Text style={[typography.bodySm, text(c.onSurfaceVariant)]}>{buyerFeed.reason}</Text>
                  </View>;
                })()}
                {buyerFeed.items.length ? <View style={s.liveList}>{buyerFeed.items.map((item) => (
                  <View key={item.product_id} style={[s.liveItem, { backgroundColor: c.surface, borderColor: c.divider }]}>
                    <Text style={[typography.titleMd, s.liveName, text()]}>{item.name || 'Unnamed product'}</Text>
                    {item.unit && <Text style={[typography.bodySm, text(c.onSurfaceVariant)]}>Unit: {item.unit}</Text>}
                    <Text style={[typography.bodySm, text(c.onSurfaceVariant)]}>Why: {item.why}</Text>
                  </View>
                ))}</View> :
                  <Text style={[typography.bodyMd, text(c.onSurfaceVariant)]}>
                    No live Trending items are available right now.
                  </Text>}
              </> : <Text style={[typography.bodyMd, text(c.onSurfaceVariant)]}>
                {buyerFeedError || 'Live Trending is unavailable right now.'}
              </Text>}
          </> : <>
            <Text style={[typography.bodySm, text(c.onSurfaceVariant)]}>
              Live listings near you{!buyer && !workspace ? ' · sign in to buy or chat' : ''}.
            </Text>
            {guestLoading && guestListings === null ? (
              <Text style={[typography.bodyMd, text(c.onSurfaceVariant)]}>Loading live listings…</Text>
            ) : guestError ? (
              <Text style={[typography.bodyMd, text(c.error)]}>{guestError}</Text>
            ) : guestListings && guestListings.length ? (
              <View style={s.grid}>{guestListings.map(liveCard)}</View>
            ) : (
              <Text style={[typography.bodyMd, text(c.onSurfaceVariant)]}>No matching listings right now.</Text>
            )}
          </>}
        </View>
        </ScrollView>
      </KeyboardAvoidingView> : <View style={s.section}>
        {tab === 'Chat' ? <>
          <MaterialIcons name="chat-bubble-outline" size={34} color={c.primary} />
          <Text style={[typography.headlineMd, text()]}>TradeFair Chat</Text>
          <Text style={[typography.bodyMd, text(c.onSurfaceVariant)]}>{workspace || buyer ? 'Your conversations will appear here when chat is available.' : 'Sign in to keep your seller conversations in one place.'}</Text>
          {!workspace && !buyer && <TouchableOpacity style={[s.cta, { backgroundColor: c.primaryContainer }]} onPress={signIn}><Text style={[typography.labelLg, text(c.onPrimaryContainer)]}>Sign in</Text></TouchableOpacity>}
        </> : workspace ? <>
          <MaterialIcons name="storefront" size={34} color={c.primary} />
          <Text style={[typography.headlineMd, text()]}>Business profile</Text>
          {['Storefront', 'TeamInvite'].map((name) => <TouchableOpacity key={name} style={[s.outline, { borderColor: c.divider }]} onPress={() => openWorkspace(name)}>
            <Text style={[typography.labelLg, text()]}>{name === 'TeamInvite' ? 'Team access' : name}</Text>
          </TouchableOpacity>)}
          <TouchableOpacity style={[s.outline, { borderColor: c.divider }]} onPress={() => navigation.navigate('BuyerProfile')}>
            <MaterialIcons name="card-membership" size={22} color={c.onSurface} />
            <Text style={[typography.labelLg, s.flex, text()]}>Plans & billing</Text>
          </TouchableOpacity>
          <TouchableOpacity style={[s.outline, { borderColor: c.divider }]} onPress={() => navigation.navigate('AISettings')}>
            <MaterialIcons name="support-agent" size={22} color={c.primary} />
            <Text style={[typography.labelLg, s.flex, text()]}>{t('aiSettingsTitle')}</Text>
          </TouchableOpacity>
          <TouchableOpacity style={[s.cta, { backgroundColor: c.primaryContainer }]} onPress={onBuyerMode}><Text style={[typography.labelLg, text(c.onPrimaryContainer)]}>Switch to Buyer Mode</Text></TouchableOpacity>
          <TouchableOpacity onPress={onLogout}><Text style={[typography.labelLg, text(c.primary)]}>Sign out</Text></TouchableOpacity>
        </> : buyer ? <>
          <View style={[s.profileCard, { backgroundColor: c.subtle, borderColor: c.divider }]}>
            <View style={s.profileRow}>
              <View style={[s.avatar, { backgroundColor: c.primaryContainer }]}><MaterialIcons name="person" size={32} color={c.onPrimaryContainer} /></View>
              <View style={s.flex}><Text style={[typography.headlineMd, text()]}>{user?.full_name || 'Buyer'}</Text>
                <Text style={[typography.bodySm, text(c.onSurfaceVariant)]}>{user?.email || ''}</Text></View>
            </View>
            <Text style={[typography.bodyMd, text(c.onSurfaceVariant)]}>Market hub · {location}</Text>
          </View>
          <TouchableOpacity style={[s.outline, { borderColor: c.divider }]} onPress={() => navigation.navigate('BuyerProfile')}>
            <MaterialIcons name="person-outline" size={22} color={c.primary} /><Text style={[typography.labelLg, text()]}>My Profile</Text></TouchableOpacity>
          <View style={s.profileRow}>
            {([['Saved', 'bookmark-border'], ['Following', 'person-outline'], ['Orders', 'shopping-bag']] as const).map(([label, icon]) =>
              <TouchableOpacity key={label} onPress={() => label === 'Saved' ? (buyer ? navigation.navigate('BuyerProfile') : setSavedPage(true)) : label === 'Orders' && buyer ? navigation.navigate('MyOrders') : setSheet(label === 'Following' ? 'following' : 'orders')}
                style={[s.profileTile, { backgroundColor: c.field, borderColor: c.divider }]}>
                <MaterialIcons name={icon} size={23} color={c.primary} />
                <Text style={[typography.labelMd, text()]}>{label}</Text>
              </TouchableOpacity>)}
          </View>
          <TouchableOpacity style={[s.outline, { borderColor: c.divider }]} onPress={() => navigation.navigate('BuyerProfile')}>
            <MaterialIcons name="settings" size={22} color={c.primary} /><Text style={[typography.labelLg, text()]}>Account & Settings</Text></TouchableOpacity>
          <TouchableOpacity style={[s.outline, { borderColor: c.divider }]} onPress={() => navigation.navigate('AISettings')}>
            <MaterialIcons name="support-agent" size={22} color={c.primary} />
            <Text style={[typography.labelLg, s.flex, text()]}>{t('aiSettingsTitle')}</Text>
          </TouchableOpacity>
          <TouchableOpacity style={[s.cta, { backgroundColor: c.primaryContainer }]} onPress={onBusiness}>
            <Text style={[typography.labelLg, text(c.onPrimaryContainer)]}>Become a merchant</Text></TouchableOpacity>
          <TouchableOpacity onPress={onLogout}><Text style={[typography.labelLg, text(c.primary)]}>Sign out</Text></TouchableOpacity>
        </> : <>
          <MaterialIcons name="person-outline" size={34} color={c.primary} />
          <Text style={[typography.headlineMd, text()]}>Your TradeFair profile</Text>
          <Text style={[typography.bodyMd, text(c.onSurfaceVariant)]}>Sign in to view your account and saved items.</Text>
          <TouchableOpacity style={[s.cta, { backgroundColor: c.primaryContainer }]} onPress={signIn}><Text style={[typography.labelLg, text(c.onPrimaryContainer)]}>Sign in</Text></TouchableOpacity>
          <TouchableOpacity onPress={() => navigation.navigate('RoleSelection')}><Text style={[typography.labelLg, text(c.primary)]}>Create account</Text></TouchableOpacity>
        </>}
      </View>}
      <MarketNavigation selected={tab} onSelect={chooseTab} showBusiness={workspace}
        onLanguagePress={() => navigation.navigate('LanguageSettings')} />
      <Modal transparent visible={sheet !== null} animationType="fade" onRequestClose={() => setSheet(null)}>
        <View style={s.modalBackdrop}>
          <View style={[s.sheet, { backgroundColor: c.surface }]}>
            <View style={s.sectionTitle}>
              <Text style={[typography.titleLg, text()]}>{sheet === 'location' ? 'Discovery location' : sheet === 'filters' ? 'Filter by category' : sheet === 'following' ? 'Following' : sheet === 'orders' ? 'Orders' : 'Notifications'}</Text>
              <TouchableOpacity onPress={() => setSheet(null)} accessibilityLabel="Close"><MaterialIcons name="close" size={24} color={c.onSurface} /></TouchableOpacity>
            </View>
            {sheet === 'location' ? <>
              <TextInput value={locationDraft} onChangeText={setLocationDraft} placeholder="Enter city or market hub"
                placeholderTextColor={c.outline} style={[s.sheetInput, { backgroundColor: c.field, color: c.onSurface, borderColor: c.divider }]} />
              <TouchableOpacity onPress={saveLocation} style={[s.cta, { backgroundColor: c.primaryContainer }]}><Text style={[typography.labelLg, text(c.onPrimaryContainer)]}>Save location</Text></TouchableOpacity>
            </> : sheet === 'filters' ? <View style={s.chips}>{categories.map(name =>
              <TouchableOpacity key={name} onPress={() => { setCategory(name); setSheet(null); }}
                style={[s.chip, { borderColor: c.divider, backgroundColor: category === name ? c.primaryContainer : c.field }]}>
                <Text style={[typography.labelMd, text(category === name ? c.onPrimaryContainer : c.onSurface)]}>{name}</Text>
              </TouchableOpacity>)}</View> : <>
              <Text style={[typography.bodyMd, text(c.onSurfaceVariant)]}>{sheet === 'following' || sheet === 'orders' ? 'This marketplace preview has no connected data for this section.' : buyer || workspace ? 'No notifications to display.' : 'Sign in to see your notifications.'}</Text>
              {!buyer && !workspace && <TouchableOpacity onPress={() => { setSheet(null); signIn(); }} style={[s.cta, { backgroundColor: c.primaryContainer }]}>
                <Text style={[typography.labelLg, text(c.onPrimaryContainer)]}>Sign in</Text></TouchableOpacity>}
            </>}
          </View>
        </View>
      </Modal>
    </>}
  </SafeAreaView>;
}

const s = StyleSheet.create({
  safe: { flex: 1 }, flex: { flex: 1, flexShrink: 1, minWidth: 0 }, scrollFrame: { flex: 1, minWidth: 0 },
  feedContent: { flexGrow: 1, minWidth: 0 },
  brandCopy: { flex: 1, minWidth: 0 }, locationRow: { flexDirection: 'row', alignItems: 'center', gap: 2, minHeight: 44 },
  headerIcon: { width: 44, height: 44, alignItems: 'center', justifyContent: 'center' },
  modalBackdrop: { flex: 1, backgroundColor: 'rgba(0,0,0,0.4)', justifyContent: 'center', padding: 24 },
  sheet: { padding: 18, gap: 14, borderRadius: 14 }, sheetInput: { minHeight: 46, borderWidth: 1, borderRadius: 10, paddingHorizontal: 12 },
  profileCard: { padding: 16, borderWidth: 1, borderRadius: 12, gap: 10 },
  profileRow: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  avatar: { width: 54, height: 54, borderRadius: 27, alignItems: 'center', justifyContent: 'center' },
  profileTile: { flex: 1, minHeight: 68, borderWidth: 1, borderRadius: 10, alignItems: 'center', justifyContent: 'center', gap: 4 },
  badge: { paddingHorizontal: 10, paddingVertical: 5, borderRadius: 16 }, header: { paddingHorizontal: 16, paddingVertical: 10, minHeight: 58, borderBottomWidth: StyleSheet.hairlineWidth, flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 5 },
  brand: { flex: 1, flexDirection: 'row', alignItems: 'center', gap: 9 }, mark: { width: 36, height: 36, borderRadius: 10, alignItems: 'center', justifyContent: 'center' },
  signIn: { borderWidth: 1, borderRadius: 18, paddingHorizontal: 13, paddingVertical: 8, minHeight: 44, justifyContent: 'center' },
  searchWrap: { paddingHorizontal: 16, paddingVertical: 10 }, search: { flexDirection: 'row', alignItems: 'center', gap: 8, borderWidth: 1, borderRadius: 24, paddingHorizontal: 10, minHeight: 44 },
  searchInput: { flex: 1, minWidth: 0, fontSize: 14, paddingVertical: 8 }, searchAction: { minWidth: 44, minHeight: 44, alignItems: 'center', justifyContent: 'center' },
  hero: { padding: 18, flexDirection: 'row', alignItems: 'center', gap: 12 },
  heroCopy: { flex: 1, minWidth: 0, gap: 4 }, heroButton: { minHeight: 44, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 13, paddingVertical: 9, borderRadius: 8 },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: 7, padding: 16, borderBottomWidth: StyleSheet.hairlineWidth }, chip: { minHeight: 44, justifyContent: 'center', paddingHorizontal: 12, paddingVertical: 6, borderRadius: 22, borderWidth: 1 },
  section: { padding: 16, gap: 12 }, sectionTitle: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  feedSource: { padding: 12, borderWidth: 1, borderRadius: 10, gap: 4, minWidth: 0 },
  liveList: { gap: 8 }, liveItem: { padding: 12, borderWidth: 1, borderRadius: 12, gap: 5, minWidth: 0 },
  liveName: { flexShrink: 1, minWidth: 0 },
  grid: { flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'space-between', gap: 8 },
  product: { borderWidth: 1, borderRadius: 12, overflow: 'hidden' }, photo: { width: '100%', aspectRatio: 1.35 }, cardBody: { padding: 10, gap: 3 },
  hub: { width: '48%', borderWidth: 1, borderRadius: 12, padding: 12, gap: 5 },
  detailBody: { padding: 16, gap: 14 }, detailPhoto: { width: '100%', aspectRatio: 1.4, borderRadius: 12 },
  outline: { minHeight: 48, borderWidth: 1, borderRadius: 10, padding: 12, flexDirection: 'row', alignItems: 'center', gap: 8 },
  cta: { minHeight: 48, borderRadius: 10, alignItems: 'center', justifyContent: 'center', padding: 12 },
});

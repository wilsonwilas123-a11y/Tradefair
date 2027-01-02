import React, { useEffect, useMemo, useState } from 'react';
import {
  Alert, BackHandler, Image, KeyboardAvoidingView, Modal, PanResponder, Platform, ScrollView, StyleSheet, Text as NativeText,
  TextInput, type TextProps, TouchableOpacity, View, useWindowDimensions,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { MaterialIcons } from '@expo/vector-icons';
import AsyncStorage from '@react-native-async-storage/async-storage';
import { apiService } from '../services/api';
import type { MarketListing, MarketRow, RecFeedItem, RecList, User } from '../services/api';
import { formatNaira } from '../utils/format';
import { AdBox } from '../ads/AdBox';
import { useFeedAd } from '../ads/useFeedAd';
import { loadEntitlements } from '../utils/entitlements';
import { loadWatchlist, isSaved as isWatched, toggleSaved as toggleWatchlist, type SavedListing } from '../services/watchlist';
import type { NavigationProp, RouteProp } from '@react-navigation/native';
import { typography, useTradeFairColors } from '@theme';
import { useAppLocale } from '../i18n';
import { MarketNavigation, type MarketTab } from './MarketNavigation';
import { MarketplaceProductPreview } from './MarketplaceProductPreview';
import { SavedItemsPanel } from './market/SavedItemsPanel';
import { BuyerProfileHub } from './BuyerProfileHub';
import { MarketplaceChat } from './MarketplaceChat';
import { FeedFiltersOverlay } from './FeedFiltersOverlay';
import { LinearGradient } from 'expo-linear-gradient';
import { DiscoverContent, type DiscoverScope } from './DiscoverContent';
import { NotificationsPanel } from './market/NotificationsPanel';
import { TradeFairMark } from './auth/AuthShared';
import { readJson } from '../services/storage';
import { orderNotices } from '../utils/notifications';

const examples = [
  { name: 'Commercial Burr Grinder', seller: 'Lekki Roasters', price: '₦485,000', category: 'Electronics', image: require('../assets/marketplace-preview/product_2.jpg') },
  { name: '6-Piece Ceramic Table Set', seller: 'Yaba Home Craft', price: '₦42,500', category: 'Home', image: require('../assets/marketplace-preview/product_3.jpg') },
  { name: 'Full-Grain Leather Tote', seller: 'Aba Leather Guild', price: '₦68,000', category: 'Fashion', image: require('../assets/marketplace-preview/product_4.jpg') },
  { name: 'Extra Virgin Pantry Pack', seller: 'Eko Fresh Mart', price: '₦19,800', category: 'Food & Groceries', image: require('../assets/marketplace-preview/product_5.jpg') },
];
const categories = ['All', 'Food & Groceries', 'Electronics', 'Home', 'Fashion'];
const Text: React.FC<TextProps> = (props) => <NativeText maxFontSizeMultiplier={1.15} {...props} />;

const isDiscoverPage = (tab: MarketTab) => tab === 'Discover';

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
  const [selectedCategories, setSelectedCategories] = useState<string[]>([]);
  const toggleCategory = (name: string) => setSelectedCategories(previous =>
    name === 'All' ? [] : previous.includes(name) ? previous.filter(item => item !== name) : [...previous, name]);
  const categorySelected = (name: string) => name === 'All' ? selectedCategories.length === 0 : selectedCategories.includes(name);
  const [query, setQuery] = useState('');
  const [discoverScope, setDiscoverScope] = useState<DiscoverScope>('All');
  const [discoverCity, setDiscoverCity] = useState('All Nigeria');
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
  const [watchlist, setWatchlist] = useState<SavedListing[]>([]);
  useEffect(() => { loadWatchlist().then(setWatchlist).catch(() => {}); }, []);
  const toggleWatch = async (item: MarketListing) => {
    const entry: SavedListing = { listing_id: item.id, name: item.name, seller_name: item.seller.name, saved_price_minor: item.retail_price_minor, saved_at: new Date().toISOString() };
    setWatchlist(await toggleWatchlist(entry));
  };
  const [guestLoading, setGuestLoading] = useState(false);
  const [guestError, setGuestError] = useState<string | null>(null);
  const [featured, setFeatured] = useState<MarketListing | null>(null);
  const [unreadNotice, setUnreadNotice] = useState(false);
  useEffect(() => {
    if (!buyer || !user?.id || tab !== 'Feed' || sheet !== null) return;
    let active = true;
    Promise.all([apiService.myOrders(), readJson<string[]>('tradefair_notice_read_v1', [])]).then(([orders, read]) => {
      if (active && orders.success && orders.data) {
        setUnreadNotice(orderNotices(orders.data.items, 'buyer').some(notice => !read.value.includes(notice.id)));
      }
    }).catch(() => {});
    return () => { active = false; };
  }, [buyer, user?.id, tab, sheet]);
  const [adsRemoved, setAdsRemoved] = useState(false);
  useEffect(() => {
    loadEntitlements().then((view) => setAdsRemoved(!!view?.features.includes('ads:none')));
  }, []);
  useEffect(() => {
    let active = true;
    apiService.searchListings({ limit: 1, product_only: true }).then(result => {
      if (active && result.success && result.data) setFeatured(result.data.items[0] ?? null);
    }).catch(() => {});
    return () => { active = false; };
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
    if (tab !== 'Feed' && tab !== 'Discover') return;
    let active = true;
    setGuestLoading(true);
    const timer = setTimeout(() => {
      const filters: (string | undefined)[] = selectedCategories.length ? selectedCategories : [undefined];
      Promise.all(filters.map(category => apiService.searchListings({
        q: query.trim() || undefined,
        category,
        city: tab === 'Discover' && discoverCity !== 'All Nigeria' ? discoverCity : undefined,
        product_only: tab === 'Feed',
        limit: 24,
      }))).then(responses => {
        if (!active) return;
        setGuestLoading(false);
        const failed = responses.find(response => !response.success || !response.data);
        if (failed) {
          setGuestError(failed.error ?? 'Live listings are unavailable right now.');
          return;
        }
        const unique = new Map<string, MarketListing>();
        responses.forEach(response => response.data?.items.forEach(item => unique.set(String(item.id), item)));
        setGuestListings([...unique.values()]);
        setGuestError(null);
      }).catch(() => {
        if (active) {
          setGuestLoading(false);
          setGuestError('Live listings are unavailable right now.');
        }
      });
    }, 300);
    return () => { active = false; clearTimeout(timer); };
  }, [tab, buyer, user?.id, selectedCategories, query, discoverCity]);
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
    setDetail(null); setSavedPage(false); setTab(next); setQuery(''); setSelectedCategories([]);
    setDiscoverScope('All'); setDiscoverCity('All Nigeria');
  };
  const tabOrder: MarketTab[] = ['Feed', 'Discover', 'Chat', 'Profile'];
  const tabSwipe = useMemo(() => PanResponder.create({
    onMoveShouldSetPanResponder: (_event, gesture) =>
      sheet === null && Math.abs(gesture.dx) > 48 && Math.abs(gesture.dx) > Math.abs(gesture.dy) * 1.35,
    onPanResponderRelease: (_event, gesture) => {
      if (Math.abs(gesture.dx) < 68 || Math.abs(gesture.dx) < Math.abs(gesture.dy) * 1.35) return;
      const index = tabOrder.indexOf(tab);
      const next = tabOrder[index + (gesture.dx < 0 ? 1 : -1)];
      if (next) chooseTab(next);
    },
    onPanResponderTerminationRequest: () => true,
    onShouldBlockNativeResponder: () => false,
  }), [sheet, tab, chooseTab]);
  const signIn = () => { onBuyerSelected?.(); navigation.navigate('BuyerLogin'); };
  const openWorkspace = (screen: string) => navigation.navigate(screen);
  const showLiveTrending = tab === 'Feed' && buyer && Boolean(user?.id) && selectedCategories.length === 0 && !query.trim();
  const sampleProducts = examples.map((item, i) => ({ ...item, i })).filter(item =>
    (!selectedCategories.length || selectedCategories.includes(item.category)) &&
    (!query.trim() || (item.name + ' ' + item.category).toLowerCase().includes(query.trim().toLowerCase())));
  const text = (color = c.onSurface) => ({ color });
  const chip = (name: string) => <TouchableOpacity key={name} accessibilityRole="button" accessibilityState={{ selected: categorySelected(name) }} onPress={() => toggleCategory(name)}
    style={[s.chip, { backgroundColor: categorySelected(name) ? c.primaryContainer : c.surface, borderColor: categorySelected(name) ? c.primaryContainer : c.divider }]}>
    <Text style={[typography.labelMd, text(categorySelected(name) ? c.onPrimaryContainer : c.onSurface)]}>{name}</Text>
  </TouchableOpacity>;
  // Android MarketplaceProductCard: rounded 16dp card, gold badge on the photo, round save button.
  const liveCard = (item: MarketListing) => { const watched = isWatched(watchlist, item.id); return <View key={item.id}
    style={[s.product, s.liveProduct, { width: width >= 700 ? '32%' : '48.5%', backgroundColor: c.surface, borderColor: c.divider }]}>
    <TouchableOpacity accessibilityRole="button" onPress={() => navigation.navigate('ListingDetail', { listingId: item.id })} style={s.flex}>
    {item.photos[0] ? (
      <Image source={{ uri: apiService.mediaUrl(item.photos[0].url) }} style={s.livePhoto} resizeMode="cover" />
    ) : (
      <View style={[s.livePhoto, { backgroundColor: c.surfaceContainer, alignItems: 'center', justifyContent: 'center' }]}>
        <MaterialIcons name="storefront" size={34} color={c.onSurfaceVariant} />
      </View>
    )}
    <View style={[s.liveBadge, { backgroundColor: '#FDE400' }]}>
      <Text style={[typography.labelSm, { color: '#201C00', fontWeight: '700' }]}>{item.wholesale_tiers.length ? 'Wholesale' : 'In Stock'}</Text>
    </View>
    <View style={s.cardBody}>
      <Text style={[typography.labelMd, text()]} numberOfLines={2}>{item.name}</Text>
      <View style={s.sellerLine}>
        <Text style={[typography.bodySm, text(c.onSurfaceVariant), s.flex]} numberOfLines={1}>
          {item.seller.name}{item.seller.city ? ` · ${item.seller.city}` : ''}
        </Text>
        {item.seller.verified && <MaterialIcons name="verified" size={13} color={c.primary} accessibilityLabel="Verified seller" />}
      </View>
      <View style={[s.cardFooter, { borderColor: c.divider }]}>
        <Text style={[typography.monoSm, text(c.primary), s.flex]} numberOfLines={1}>
          {item.retail_price_minor != null ? formatNaira(item.retail_price_minor / 100) : 'Ask for price'}
        </Text>
        <Text style={[typography.labelSm, s.feedMicroLabel, text(c.onSurfaceVariant)]}>MOQ {item.min_order_quantity}</Text>
      </View>
    </View>
    </TouchableOpacity>
    <TouchableOpacity accessibilityRole="button" accessibilityLabel={watched ? 'Remove from saved' : 'Save listing'}
      onPress={() => void toggleWatch(item)} style={[s.saveBtn, { backgroundColor: 'rgba(255,255,255,0.92)', borderColor: c.divider }]}>
      <MaterialIcons name={watched ? 'bookmark' : 'bookmark-border'} size={18} color={c.primary} />
    </TouchableOpacity>
  </View>; };
  const card = (p: typeof examples[number] & { i: number }) => <TouchableOpacity key={p.i}
    accessibilityRole="button" onPress={() => { setDetail(p.i); }}
    style={[s.product, { width: width >= 700 ? '32%' : '48.5%', backgroundColor: c.surface, borderColor: c.divider }]}>
    <Image source={p.image} style={s.photo} resizeMode="cover" />
    <View style={s.cardBody}>
      <Text style={[typography.labelMd, text()]} numberOfLines={2}>{p.name}</Text>
      <Text style={[typography.bodySm, text(c.onSurfaceVariant)]} numberOfLines={1}>{p.seller}</Text>
      <View style={[s.cardFooter, { borderColor: c.divider }]}>
        <Text style={[typography.monoSm, text(c.primary), s.flex]} numberOfLines={1}>{p.price}</Text>
        <Text style={[typography.labelSm, s.feedMicroLabel, text(c.onSurfaceVariant)]}>MOQ {[2, 1, 5, 1][p.i]}</Text>
      </View>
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
          </> : buyer ? (
            <View style={{ alignSelf: 'stretch' }}>
              <SavedItemsPanel navigation={navigation} />
            </View>
          ) : <>
            <Text style={[typography.bodyMd, text(c.onSurfaceVariant)]}>Saved listings are a buyer feature{onBuyerMode ? ' — switch to Buyer Mode to use them' : ''}.</Text>
            {!!onBuyerMode && <TouchableOpacity onPress={onBuyerMode} style={[s.cta, { backgroundColor: c.primaryContainer }]} accessibilityRole="button">
              <Text style={[typography.labelLg, text(c.onPrimaryContainer)]}>Switch to Buyer Mode</Text>
            </TouchableOpacity>}
          </>}
        </View>
      </ScrollView>
      <MarketNavigation selected="Profile" onSelect={chooseTab}
        canUseAI={buyer || workspace} onAssistant={() => buyer || workspace ? navigation.navigate('Assistant') : signIn()} />
    </> : <>
      {tab === 'Profile' && buyer ? <View style={[s.header, { borderColor: c.divider, backgroundColor: c.surface }]}>
        <Text style={[typography.titleLg, s.flex, text()]}>Profile</Text>
        <View style={[s.badge, { backgroundColor: c.primaryContainer }]}><Text style={[typography.labelMd, text(c.onPrimaryContainer)]}>Buyer</Text></View>
        <TouchableOpacity style={[s.profileHeaderIcon, { backgroundColor: c.field, borderColor: c.divider }]} onPress={() => setSheet('notifications')} accessibilityLabel="Notifications"><MaterialIcons name="notifications" size={21} color={c.onSurface} /></TouchableOpacity>
        <TouchableOpacity style={[s.profileHeaderIcon, { backgroundColor: c.field, borderColor: c.divider }]} onPress={() => navigation.navigate('BuyerProfile')} accessibilityLabel="Edit profile"><MaterialIcons name="edit" size={21} color={c.onSurface} /></TouchableOpacity>
      </View> : <View style={[s.header, (tab === 'Feed' || tab === 'Discover') && s.feedHeader, tab === 'Feed' ? { borderColor: 'transparent', backgroundColor: c.primary } : { borderColor: c.divider, backgroundColor: c.surface }]}>
        <View style={s.brand}>
          <TradeFairMark size={tab === 'Feed' ? 34 : 40} />
          <View style={s.brandCopy}><Text numberOfLines={1} style={[(tab === 'Feed' || tab === 'Discover') ? typography.titleMd : typography.titleLg, text(tab === 'Feed' ? '#FFFFFF' : c.onSurface)]}>TradeFair</Text>
            <TouchableOpacity onPress={() => { setLocationDraft(location); setSheet('location'); }} hitSlop={8} style={[s.locationRow, (tab === 'Feed' || tab === 'Discover') && s.feedLocation]}>
              <MaterialIcons name="location-on" size={14} color={tab === 'Feed' ? '#FDE400' : c.primary} />
              <Text numberOfLines={1} style={[typography.bodySm, (tab === 'Feed' || tab === 'Discover') ? s.locationText : s.flex, text(tab === 'Feed' ? 'rgba(255,255,255,0.86)' : c.onSurfaceVariant)]}>{location} · 15 km</Text>
              <MaterialIcons name="expand-more" size={16} color={tab === 'Feed' ? 'rgba(255,255,255,0.86)' : c.onSurfaceVariant} />
            </TouchableOpacity>
          </View>
        </View>
        {tab === 'Feed' && <TouchableOpacity onPress={() => chooseTab('Business')} accessibilityRole="button" accessibilityLabel="Business" style={s.businessPill}>
          <MaterialIcons name="storefront" size={16} color="#201C00" />
          <Text style={[typography.labelMd, { color: '#201C00' }]}>Business</Text>
        </TouchableOpacity>}
        <TouchableOpacity style={tab === 'Feed' ? [s.profileHeaderIcon, { backgroundColor: 'rgba(255,255,255,0.15)', borderColor: 'transparent' }] : tab === 'Chat' || tab === 'Discover' ? [s.profileHeaderIcon, { backgroundColor: c.field, borderColor: c.divider }] : s.headerIcon} onPress={() => setSheet('notifications')} accessibilityLabel="Notifications">
          <MaterialIcons name="notifications-none" size={23} color={tab === 'Feed' ? '#FFFFFF' : c.onSurface} />
          {tab === 'Feed' && unreadNotice && <View style={[s.noticeDot, { backgroundColor: c.primaryContainer }]} />}
        </TouchableOpacity>
        {tab === 'Feed' || tab === 'Discover' ? (
          <View accessibilityLabel="Profile picture"
            style={[s.profileHeaderIcon, s.avatarHeader, { backgroundColor: c.primaryContainer, borderColor: c.divider }]}>
            {user?.avatar_url ? <Image source={{ uri: /^https?:\/\//.test(user.avatar_url) ? user.avatar_url : apiService.mediaUrl(user.avatar_url) }}
              style={s.headerAvatarImage} /> : user?.full_name ? (
              <Text style={[typography.titleMd, text(c.onPrimaryContainer)]}>{user.full_name.trim().charAt(0).toUpperCase()}</Text>
            ) : <MaterialIcons name="person" size={23} color={c.onPrimaryContainer} />}
          </View>
        ) : <TouchableOpacity style={tab === 'Chat' ? [s.profileHeaderIcon, { backgroundColor: c.field, borderColor: c.divider }] : s.headerIcon} onPress={() => tab === 'Chat' && (buyer || workspace) ? navigation.navigate('Messages') : chooseTab('Chat')} accessibilityLabel="Active conversations">
          <MaterialIcons name="chat-bubble-outline" size={22} color={c.onSurface} />
        </TouchableOpacity>}
        {!buyer && !workspace && <TouchableOpacity onPress={signIn} style={[s.signIn, { borderColor: tab === 'Feed' ? 'rgba(255,255,255,0.55)' : c.divider }, tab === 'Feed' && s.signInFeed]}>
          {/* On the green feed header the label must be white; primary green text was invisible there. */}
          <Text style={[typography.labelMd, text(tab === 'Feed' ? '#FFFFFF' : c.primary)]}>Sign in</Text>
        </TouchableOpacity>}
      </View>}
      <View style={s.mainTabContent} {...tabSwipe.panHandlers}>
      {(tab === 'Feed' || tab === 'Discover') ? <KeyboardAvoidingView
        style={s.scrollFrame} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={s.feedContent} showsVerticalScrollIndicator={false} keyboardShouldPersistTaps="handled">
        {isDiscoverPage(tab) ? <DiscoverContent query={query} onQuery={setQuery}
          scope={discoverScope} onScope={setDiscoverScope} city={discoverCity} onCity={setDiscoverCity}
          listings={guestListings ?? []}
          listingError={guestError} renderListing={liveCard}
          onSeller={code => navigation.navigate('SellerPage', { sellerCode: code })}
          onChat={async code => {
            const res = await apiService.startChat(code);
            if (res.success && res.data) navigation.navigate('ChatThread', { conversation: res.data });
            else Alert.alert('Could not open chat', res.error ?? 'Try again.');
          }}
          onHub={(market: MarketRow) => { setQuery(market.city); setDiscoverCity('All Nigeria'); setDiscoverScope('All'); }} />
        : <>
        <View style={[s.searchWrap, tab === 'Feed' && { backgroundColor: c.primary, borderBottomLeftRadius: 26, borderBottomRightRadius: 26, paddingBottom: 16 }]}>
          <View style={[s.search, { backgroundColor: c.field, borderColor: tab === 'Feed' ? 'transparent' : c.divider }]}>
            <MaterialIcons name="search" size={21} color={c.onSurfaceVariant} />
            <TextInput value={query} onChangeText={setQuery} placeholder={tab === 'Feed' ? 'Search products…' : 'Search products, suppliers or markets…'}
              placeholderTextColor={c.onSurfaceVariant} style={[s.searchInput, text()]} maxFontSizeMultiplier={1.2} />
            {!!query && <TouchableOpacity onPress={() => setQuery('')} accessibilityLabel="Clear search" style={s.searchAction}><MaterialIcons name="close" size={19} color={c.onSurfaceVariant} /></TouchableOpacity>}
            <TouchableOpacity onPress={() => setSheet('filters')} accessibilityLabel="Filter categories" style={tab === 'Feed' ? [s.filterButton, { backgroundColor: c.primaryContainer }] : s.searchAction}><MaterialIcons name="tune" size={19} color={tab === 'Feed' ? c.onPrimaryContainer : c.onSurfaceVariant} /></TouchableOpacity>
          </View>
        </View>
        {tab === 'Feed' ? <>
          {!!selectedCategories.length && <ScrollView horizontal style={s.filterRailFrame} showsHorizontalScrollIndicator={false} contentContainerStyle={s.filterRail}>
            {selectedCategories.map(name => <TouchableOpacity key={name} onPress={() => toggleCategory(name)}
              accessibilityLabel={'Remove ' + name} style={[s.filterPill, { backgroundColor: c.primaryContainer, borderColor: c.primaryContainer }]}>
              <Text style={[typography.labelMd, text(c.onPrimaryContainer)]}>{name}</Text>
              <MaterialIcons name="close" size={16} color={c.onPrimaryContainer} />
            </TouchableOpacity>)}
          </ScrollView>}
          <View style={s.feedHero}>
            {!query.trim() && selectedCategories.length === 0 && (
              <TouchableOpacity accessibilityRole="button" onPress={() => chooseTab('Discover')} style={s.banner}>
                <Image source={require('../assets/intro/img_market_hero.jpg')} style={StyleSheet.absoluteFill} resizeMode="cover" />
                <LinearGradient colors={['rgba(0,33,11,0.13)', 'rgba(0,36,18,0.88)']} style={StyleSheet.absoluteFill} />
                <View style={s.bannerRow}>
                  <View style={s.bannerCopy}>
                    <View style={s.bannerTag}>
                      <Text style={[typography.labelSm, { color: '#201C00', fontWeight: '700' }]}>WHOLESALE HUBS · LIVE</Text>
                    </View>
                    <Text style={[typography.titleMd, { color: '#FFFFFF' }]}>Direct from Computer Village, Balogun & Ariaria</Text>
                    <Text style={[typography.bodySm, { color: 'rgba(255,255,255,0.88)' }]}>Compare bulk tiers & chat verified sellers</Text>
                  </View>
                  <View style={s.bannerPill}>
                    <Text style={[typography.labelSm, { color: '#FFFFFF', fontWeight: '700' }]}>Explore →</Text>
                  </View>
                </View>
              </TouchableOpacity>
            )}
            {featured && <TouchableOpacity style={[s.featured, { backgroundColor: c.surface }]}
              onPress={() => navigation.navigate('ListingDetail', { listingId: featured.id })}>
              {featured.photos[0] ? <Image source={{ uri: apiService.mediaUrl(featured.photos[0].url) }} style={s.featuredImage} /> :
                <View style={[s.featuredImage, { backgroundColor: c.field, alignItems: 'center', justifyContent: 'center' }]}>
                  <MaterialIcons name="inventory-2" size={22} color={c.primary} /></View>}
              <View style={s.flex}>
                <Text numberOfLines={1} style={[typography.labelMd, text()]}>{featured.name} · {featured.seller.name}</Text>
                <Text numberOfLines={1} style={[typography.bodySm, text(c.onSurfaceVariant)]}> {featured.seller.city || 'Local seller'}</Text>
              </View>
              {featured.retail_price_minor != null && <Text style={[typography.monoSm, text(c.primary)]}>{formatNaira(featured.retail_price_minor / 100)}</Text>}
            </TouchableOpacity>}
            {!featured && <TouchableOpacity style={[s.featured, { backgroundColor: c.surface }]} onPress={() => setDetail(0)}>
              <Image source={examples[0].image} style={s.featuredImage} resizeMode="cover" />
              <View style={s.flex}><Text numberOfLines={1} style={[typography.labelMd, text()]}>{examples[0].name}</Text>
                <Text style={[typography.bodySm, text(c.onSurfaceVariant)]}>Sample listing · {examples[0].seller}</Text></View>
              <Text style={[typography.monoSm, text(c.primary)]}>{examples[0].price}</Text>
            </TouchableOpacity>}
          </View>
        </> : <>
          <View style={[s.hero, { backgroundColor: c.primaryContainer }]}>
            <View style={s.heroCopy}>
              <Text style={[typography.labelMd, text(c.onPrimaryContainer)]}>Wholesale Hub</Text>
              <Text style={[typography.headlineMd, text(c.onPrimaryContainer)]}>Lagos Trade Corridor</Text>
              <Text style={[typography.bodySm, text(c.onPrimaryContainer)]}>Explore markets and suppliers across Nigeria.</Text>
            </View>
          </View>
          <View style={[s.chips, { borderColor: c.divider }]}>{categories.map(chip)}</View>
        </>}
        <AdBox ad={feedAd} />
        <View style={s.section}>
          <View style={s.sectionTitle}>
            <View style={s.flex}>
              <Text accessibilityRole="header" style={[typography.titleLg, text()]}>{tab === 'Feed' ? (selectedCategories.length ? selectedCategories.join(', ') : 'Trending Listings') : 'Explore products'}</Text>
              <Text style={[typography.bodySm, s.feedMicroLabel, text(c.onSurfaceVariant)]}>{showLiveTrending && buyerFeedLoading ? 'Loading recommendations…' : 'Live listings'}</Text>
            </View>
            {tab === 'Feed' && <TouchableOpacity onPress={() => chooseTab('Discover')} style={s.heroBadge}>
              <Text style={[typography.labelMd, text(c.primary)]}>See all</Text>
              <MaterialIcons name="chevron-right" size={17} color={c.primary} />
            </TouchableOpacity>}
          </View>
          {showLiveTrending && buyerFeed && <View style={[s.feedSource, { backgroundColor: c.subtle, borderColor: c.divider }]}>
            <Text style={[typography.bodySm, text(c.onSurfaceVariant)]}>{buyerFeed.reason}</Text>
          </View>}
          {showLiveTrending && buyerFeedError && <Text style={[typography.bodySm, text(c.onSurfaceVariant)]}>
            Recommendations are unavailable. Showing listings.
          </Text>}
          {guestLoading && guestListings === null ? (
            <Text style={[typography.bodyMd, text(c.onSurfaceVariant)]}>Loading live listings…</Text>
          ) : tab === 'Feed' && !guestListings?.length && sampleProducts.length ? (
            <><Text style={[typography.bodySm, s.feedMicroLabel, text(c.onSurfaceVariant)]}>Sample products · preview</Text>
              <View style={s.grid}>{sampleProducts.map(card)}</View></>
          ) : guestError ? (
            <Text style={[typography.bodyMd, text(c.error)]}>{guestError}</Text>
          ) : guestListings && guestListings.length ? (
            <View style={s.grid}>{[...guestListings].sort((a, b) => {
              if (!showLiveTrending || !buyerFeed) return 0;
              const rank = (item: MarketListing) => {
                const index = buyerFeed.items.findIndex(rec => rec.product_id === item.product_id);
                return index < 0 ? Number.MAX_SAFE_INTEGER : index;
              };
              return rank(a) - rank(b);
            }).map(liveCard)}</View>
          ) : <Text style={[typography.bodyMd, text(c.onSurfaceVariant)]}>No matching listings right now.</Text>}
        </View>
        </>}
        </ScrollView>
      </KeyboardAvoidingView> : tab === 'Profile' && buyer ? (
        <BuyerProfileHub navigation={navigation} user={user} location={location}
          onSaved={() => setSavedPage(true)} onFollowing={() => setSheet('following')}
          onMerchant={onBusiness} onLogout={onLogout} aiLabel={t('aiSettingsTitle')} />
      ) : tab === 'Chat' ? (
        <MarketplaceChat navigation={navigation} authenticated={buyer || workspace}
          onDiscover={() => chooseTab('Discover')} onBrowse={() => chooseTab('Feed')} />
      ) : <View style={s.section}>
        {workspace ? <>
          <MaterialIcons name="storefront" size={34} color={c.primary} />
          <Text style={[typography.headlineMd, text()]}>Business profile</Text>
          {['Storefront', 'TeamInvite'].map((name) => <TouchableOpacity key={name} style={[s.outline, { borderColor: c.divider }]} onPress={() => openWorkspace(name)}>
            <Text style={[typography.labelLg, text()]}>{name === 'TeamInvite' ? 'Team access' : name}</Text>
          </TouchableOpacity>)}
          <TouchableOpacity style={[s.outline, { borderColor: c.divider }]} onPress={() => navigation.navigate('BuyerBilling')}>
            <MaterialIcons name="card-membership" size={22} color={c.onSurface} />
            <Text style={[typography.labelLg, s.flex, text()]}>Plans & billing</Text>
          </TouchableOpacity>
          <TouchableOpacity style={[s.outline, { borderColor: c.divider }]} onPress={() => navigation.navigate('AISettings')}>
            <MaterialIcons name="support-agent" size={22} color={c.primary} />
            <Text style={[typography.labelLg, s.flex, text()]}>{t('aiSettingsTitle')}</Text>
          </TouchableOpacity>
          <TouchableOpacity style={[s.cta, { backgroundColor: c.primaryContainer }]} onPress={onBuyerMode}><Text style={[typography.labelLg, text(c.onPrimaryContainer)]}>Switch to Buyer Mode</Text></TouchableOpacity>
          <TouchableOpacity onPress={onLogout}><Text style={[typography.labelLg, text(c.primary)]}>Sign out</Text></TouchableOpacity>
        </> : <>
          <MaterialIcons name="person-outline" size={34} color={c.primary} />
          <Text style={[typography.headlineMd, text()]}>Your TradeFair profile</Text>
          <Text style={[typography.bodyMd, text(c.onSurfaceVariant)]}>Sign in to view your account and saved items.</Text>
          <TouchableOpacity style={[s.cta, { backgroundColor: c.primaryContainer }]} onPress={signIn}><Text style={[typography.labelLg, text(c.onPrimaryContainer)]}>Sign in</Text></TouchableOpacity>
          <TouchableOpacity onPress={() => navigation.navigate('RoleSelection')}><Text style={[typography.labelLg, text(c.primary)]}>Create account</Text></TouchableOpacity>
        </>}
      </View>}
      </View>
      <MarketNavigation selected={tab} onSelect={chooseTab}
        canUseAI={buyer || workspace} onAssistant={() => buyer || workspace ? navigation.navigate('Assistant') : signIn()} />
      {sheet === 'filters' && tab === 'Feed' && <FeedFiltersOverlay selected={selectedCategories} location={location}
        onClose={() => setSheet(null)} onApply={items => { setSelectedCategories(items); setSheet(null); }} />}
      <Modal transparent visible={sheet !== null && !(sheet === 'filters' && tab === 'Feed')} animationType="fade" onRequestClose={() => setSheet(null)}>
        <View style={s.modalBackdrop}>
          <View style={[s.sheet, { backgroundColor: c.surface }]}>
            <View style={s.sectionTitle}>
              <Text style={[typography.titleLg, text()]}>{sheet === 'location' ? 'Discovery location' : sheet === 'filters' ? 'Filter by category' : sheet === 'following' ? 'Following' : sheet === 'orders' ? 'Orders' : 'Notifications'}</Text>
              <TouchableOpacity onPress={() => setSheet(null)} accessibilityLabel="Close"><MaterialIcons name="close" size={24} color={c.onSurface} /></TouchableOpacity>
            </View>
            {sheet === 'notifications' && buyer ? (
              <ScrollView style={{ maxHeight: 420 }}><NotificationsPanel navigation={navigation} limit={6} /></ScrollView>
            ) : sheet === 'location' ? <>
              <TextInput value={locationDraft} onChangeText={setLocationDraft} placeholder="Enter city or market hub"
                placeholderTextColor={c.outline} style={[s.sheetInput, { backgroundColor: c.field, color: c.onSurface, borderColor: c.divider }]} />
              <TouchableOpacity onPress={saveLocation} style={[s.cta, { backgroundColor: c.primaryContainer }]}><Text style={[typography.labelLg, text(c.onPrimaryContainer)]}>Save location</Text></TouchableOpacity>
            </> : sheet === 'filters' ? <View><View style={s.chips}>{categories.map(name =>
              <TouchableOpacity key={name} accessibilityRole="button" accessibilityState={{ selected: categorySelected(name) }} onPress={() => toggleCategory(name)}
                style={[s.chip, { borderColor: c.divider, backgroundColor: categorySelected(name) ? c.primaryContainer : c.field }]}>
                <Text style={[typography.labelMd, text(categorySelected(name) ? c.onPrimaryContainer : c.onSurface)]}>{name}</Text>
              </TouchableOpacity>)}</View>
              <TouchableOpacity onPress={() => setSheet(null)} style={[s.cta, { backgroundColor: c.primaryContainer }]}>
                <Text style={[typography.labelLg, text(c.onPrimaryContainer)]}>Done</Text>
              </TouchableOpacity>
            </View> : <>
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
  mainTabContent: { flex: 1, minHeight: 0 },
  feedContent: { flexGrow: 1, minWidth: 0 },
  brandCopy: { flex: 1, minWidth: 0 }, locationRow: { flexDirection: 'row', alignItems: 'center', gap: 2, minHeight: 44 },
  feedHeader: { minHeight: 64, paddingVertical: 10, gap: 8 },
  feedLocation: { minHeight: 22 },
  locationText: { flexShrink: 1 },
  headerIcon: { width: 44, height: 44, alignItems: 'center', justifyContent: 'center' },
  profileHeaderIcon: { width: 40, height: 40, borderRadius: 20, borderWidth: 1, alignItems: 'center', justifyContent: 'center' },
  avatarHeader: { overflow: 'hidden' },
  headerAvatarImage: { width: '100%', height: '100%' },
  noticeDot: { position: 'absolute', top: 6, right: 7, width: 9, height: 9, borderRadius: 5 },
  modalBackdrop: { flex: 1, backgroundColor: 'rgba(0,0,0,0.4)', justifyContent: 'center', padding: 24 },
  sheet: { padding: 18, gap: 14, borderRadius: 14 }, sheetInput: { minHeight: 46, borderWidth: 1, borderRadius: 10, paddingHorizontal: 12 },
  profileCard: { padding: 16, borderWidth: 1, borderRadius: 12, gap: 10 },
  profileRow: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  avatar: { width: 54, height: 54, borderRadius: 27, alignItems: 'center', justifyContent: 'center' },
  profileTile: { flex: 1, minHeight: 68, borderWidth: 1, borderRadius: 10, alignItems: 'center', justifyContent: 'center', gap: 4 },
  badge: { paddingHorizontal: 10, paddingVertical: 5, borderRadius: 16 }, header: { paddingHorizontal: 16, paddingVertical: 10, minHeight: 58, borderBottomWidth: StyleSheet.hairlineWidth, flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 5 },
  brand: { flex: 1, minWidth: 0, flexDirection: 'row', alignItems: 'center', gap: 9 }, mark: { width: 36, height: 36, borderRadius: 10, alignItems: 'center', justifyContent: 'center' },
  businessPill: { flexDirection: 'row', alignItems: 'center', gap: 5, backgroundColor: '#FDE400', borderRadius: 999, paddingHorizontal: 11, paddingVertical: 7, minHeight: 36 },
  signIn: { borderWidth: 1, borderRadius: 18, paddingHorizontal: 13, paddingVertical: 8, minHeight: 44, justifyContent: 'center' },
  signInFeed: { paddingHorizontal: 10, minHeight: 40 },
  searchWrap: { paddingHorizontal: 16, paddingVertical: 10 }, search: { flexDirection: 'row', alignItems: 'center', gap: 8, borderWidth: 1, borderRadius: 24, paddingHorizontal: 10, minHeight: 44 },
  // Transparent background is load-bearing on Android: without it the
  // platform draws its default thick EditText box inside the search pill.
  searchInput: { flex: 1, minWidth: 0, fontSize: 14, paddingVertical: 8, backgroundColor: 'transparent' }, searchAction: { minWidth: 44, minHeight: 44, alignItems: 'center', justifyContent: 'center' },
  filterButton: { width: 34, height: 34, borderRadius: 17, alignItems: 'center', justifyContent: 'center', marginRight: 6 },
  filterRailFrame: { height: 44, flexGrow: 0, flexShrink: 0 },
  filterRail: { flexDirection: 'row', alignItems: 'center', gap: 8, paddingHorizontal: 16 },
  filterPill: { flexDirection: 'row', alignItems: 'center', gap: 6, paddingHorizontal: 12, paddingVertical: 7, borderWidth: 1, borderRadius: 24 },
  filterCount: { minWidth: 20, height: 20, borderRadius: 10, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 4 },
  feedMicroLabel: { letterSpacing: 0.2 },
  feedHero: { marginHorizontal: 16, marginTop: 12, padding: 16, borderRadius: 20, gap: 14 },
  heroBadge: { flexDirection: 'row', alignItems: 'center', gap: 4, borderRadius: 20, paddingHorizontal: 9, paddingVertical: 3 },
  heroBottom: { flexDirection: 'row', alignItems: 'flex-end', gap: 10 },
  featured: { flexDirection: 'row', alignItems: 'center', gap: 10, padding: 10, borderRadius: 12 },
  featuredImage: { width: 44, height: 44, borderRadius: 8 },
  cardBadge: { position: 'absolute', top: 8, left: 8, borderRadius: 16, paddingHorizontal: 8, paddingVertical: 3 },
  cardFooter: { borderTopWidth: StyleSheet.hairlineWidth, paddingTop: 6, marginTop: 'auto', flexDirection: 'row', alignItems: 'center', gap: 4 },
  hero: { padding: 18, flexDirection: 'row', alignItems: 'center', gap: 12 },
  heroCopy: { flex: 1, minWidth: 0, gap: 4 }, heroButton: { minHeight: 44, flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 4, paddingHorizontal: 12, paddingVertical: 9, borderRadius: 8 },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: 7, padding: 16, borderBottomWidth: StyleSheet.hairlineWidth }, chip: { minHeight: 44, justifyContent: 'center', paddingHorizontal: 12, paddingVertical: 6, borderRadius: 999, borderWidth: 1 },
  section: { padding: 16, gap: 12 }, sectionTitle: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  feedSource: { padding: 12, borderWidth: 1, borderRadius: 10, gap: 4, minWidth: 0 },
  liveList: { gap: 8 }, liveItem: { padding: 12, borderWidth: 1, borderRadius: 12, gap: 5, minWidth: 0 },
  liveName: { flexShrink: 1, minWidth: 0 },
  grid: { flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'space-between', gap: 8 },
  product: { borderWidth: 1, borderRadius: 12, overflow: 'hidden' },
  liveProduct: { borderRadius: 16, elevation: 2 },
  livePhoto: { width: '100%', aspectRatio: 1.18 },
  liveBadge: { position: 'absolute', top: 8, left: 8, borderRadius: 8, paddingHorizontal: 8, paddingVertical: 3 },
  saveBtn: { position: 'absolute', top: 8, right: 8, width: 32, height: 32, borderRadius: 16, borderWidth: 1, alignItems: 'center', justifyContent: 'center' },
  sellerLine: { flexDirection: 'row', alignItems: 'center', gap: 3 },
  banner: { borderRadius: 20, overflow: 'hidden', minHeight: 170, justifyContent: 'flex-end' },
  bannerRow: { flexDirection: 'row', alignItems: 'flex-end', gap: 10, padding: 16 },
  bannerCopy: { flex: 1, gap: 4 },
  bannerTag: { alignSelf: 'flex-start', backgroundColor: '#FDE400', borderRadius: 6, paddingHorizontal: 8, paddingVertical: 2 },
  bannerPill: { borderRadius: 999, backgroundColor: 'rgba(255,255,255,0.22)', paddingHorizontal: 12, paddingVertical: 7 },
  photo: { width: '100%', height: 128 }, cardBody: { flexGrow: 1, padding: 12, gap: 4 },
  hub: { width: '48%', borderWidth: 1, borderRadius: 12, padding: 12, gap: 5 },
  detailBody: { padding: 16, gap: 14 }, detailPhoto: { width: '100%', aspectRatio: 1.4, borderRadius: 12 },
  outline: { minHeight: 48, borderWidth: 1, borderRadius: 10, padding: 12, flexDirection: 'row', alignItems: 'center', gap: 8 },
  cta: { minHeight: 48, borderRadius: 10, alignItems: 'center', justifyContent: 'center', padding: 12 },
});

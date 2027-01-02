import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { ActivityIndicator, Alert, ScrollView, StyleSheet, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { MaterialIcons } from '@expo/vector-icons';
import type { NavigationProp } from '@react-navigation/native';
import { lightColors, typography, useTradeFairColors } from '@theme';
import { apiService, type Conversation } from '../services/api';

interface Props {
  navigation: NavigationProp<any>;
  authenticated: boolean;
  onDiscover: () => void;
  onBrowse: () => void;
}

function formatChatDate(value: string | null | undefined) {
  if (!value) return '';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '';
  const today = new Date();
  if (date.toDateString() === today.toDateString()) return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  const yesterday = new Date(today);
  yesterday.setDate(today.getDate() - 1);
  return date.toDateString() === yesterday.toDateString() ? 'Yesterday' : date.toLocaleDateString();
}

export function MarketplaceChat({ navigation, authenticated, onDiscover, onBrowse }: Props) {
  const c = useTradeFairColors();
  const light = c === lightColors;
  const s = useMemo(() => StyleSheet.create({
    content: { flexGrow: 1, paddingHorizontal: 20, paddingVertical: 32, gap: 32 },
    center: { flex: 1, alignItems: 'center', justifyContent: 'center', gap: 20 },
    iconWrap: { width: 80, height: 80, borderRadius: 24, backgroundColor: c.primaryContainer, alignItems: 'center', justifyContent: 'center' },
    live: { position: 'absolute', top: -6, right: -10, borderRadius: 20, borderWidth: 2, borderColor: c.background, backgroundColor: c.secondaryContainer, paddingHorizontal: 8, paddingVertical: 2 },
    copy: { alignItems: 'center', gap: 8, maxWidth: 320 },
    actions: { width: '100%', maxWidth: 320, paddingTop: 8, gap: 10 },
    primary: { minHeight: 48, borderRadius: 12, backgroundColor: c.primaryContainer, flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 8, paddingHorizontal: 20 },
    secondary: { minHeight: 44, borderRadius: 12, borderWidth: 1, borderColor: c.divider, backgroundColor: light ? c.subtle : c.surfaceContainer, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 20 },
    strip: { flexDirection: 'row', alignItems: 'center', gap: 12, borderRadius: 16, borderWidth: 1, borderColor: c.divider, backgroundColor: light ? c.subtle : c.surfaceContainerLow, padding: 16 },
    tile: { width: 40, height: 40, borderRadius: 12, borderWidth: 1, borderColor: c.divider, backgroundColor: light ? '#FFFFFF' : c.surfaceContainerHigh, alignItems: 'center', justifyContent: 'center' },
    // Android Messages card: rounded 16dp surface rows; unread rows get a primary border.
    row: { flexDirection: 'row', alignItems: 'center', gap: 12, padding: 14, marginHorizontal: 16, marginTop: 10, borderRadius: 16, borderWidth: 1, borderColor: c.divider, backgroundColor: c.surface },
    band: { borderBottomLeftRadius: 28, borderBottomRightRadius: 28, padding: 16, paddingBottom: 22, gap: 4, backgroundColor: c.primary },
    bandRow: { flexDirection: 'row', alignItems: 'center', gap: 12 },
    bandPill: { backgroundColor: '#FDE400', borderRadius: 999, paddingHorizontal: 10, paddingVertical: 4 },
    listHeader: { padding: 16, gap: 12, borderBottomWidth: StyleSheet.hairlineWidth, borderColor: c.divider },
    search: { flexDirection: 'row', alignItems: 'center', gap: 10, borderWidth: 1, borderRadius: 28, paddingHorizontal: 14, minHeight: 48 },
    input: { flex: 1, minWidth: 0, paddingVertical: 6 },
    chip: { borderRadius: 24, paddingHorizontal: 14, paddingVertical: 7 },
    avatar: { width: 48, height: 48, borderRadius: 24, backgroundColor: light ? c.field : c.surfaceContainerHigh, alignItems: 'center', justifyContent: 'center' },
    line: { flexDirection: 'row', alignItems: 'center', gap: 6 },
    unread: { backgroundColor: c.primaryContainer, borderRadius: 20, minWidth: 22, alignItems: 'center', paddingHorizontal: 5 },
    compose: { position: 'absolute', bottom: 16, right: 16, width: 56, height: 56, borderRadius: 16, backgroundColor: c.primaryContainer, alignItems: 'center', justifyContent: 'center', elevation: 3 },
  }), [c, light]);
  const [rows, setRows] = useState<Conversation[] | null>(authenticated ? null : []);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState<'All' | 'Unread' | 'Pinned' | 'Orders'>('All');
  const [pinned, setPinned] = useState<string[]>([]);
  const load = useCallback(async () => {
    if (!authenticated) { setRows([]); return; }
    const result = await apiService.listConversations();
    if (result.success && result.data) { setRows(result.data); setError(null); }
    else setError(result.error ?? 'Could not load conversations.');
  }, [authenticated]);
  useEffect(() => {
    void load();
    const unsubscribe = navigation.addListener('focus', () => void load());
    const timer = authenticated ? setInterval(load, 15000) : undefined;
    return () => { unsubscribe(); if (timer) clearInterval(timer); };
  }, [load, navigation, authenticated]);

  if (error) return <View style={s.center}><Text style={{ color: c.onSurface }}>{error}</Text><TouchableOpacity onPress={() => void load()}><Text style={{ color: c.primary }}>Try again</Text></TouchableOpacity></View>;
  if (rows === null) return <View style={s.center}><ActivityIndicator color={c.primary} /></View>;
  if (rows.length) {
    const name = (item: Conversation) => item.side === 'seller' ? item.buyer.name : item.business.name;
    const visible = rows.filter(item => {
      const matches = (name(item) + ' ' + (item.last_message ?? '')).toLowerCase().includes(query.trim().toLowerCase());
      return matches && (filter === 'All' || (filter === 'Unread' && item.unread > 0) ||
        (filter === 'Pinned' && pinned.includes(item.id)) || (filter === 'Orders' && !!item.order_id));
    });
    const unreadThreads = rows.filter(item => item.unread > 0).length;
    return <View style={{ flex: 1 }}>
      <View style={s.band}>
        <View style={s.bandRow}>
          <View style={{ flex: 1, gap: 2 }}>
            <Text accessibilityRole="header" style={{ color: '#FFFFFF', fontSize: 20, fontWeight: '700' }}>Messages</Text>
            <Text style={{ color: 'rgba(255,255,255,0.84)', fontSize: 13 }}>{`${rows.length} active threads`}</Text>
          </View>
          {unreadThreads > 0 && <View style={s.bandPill}><Text style={{ color: '#201C00', fontSize: 12, fontWeight: '700' }}>{`${unreadThreads} unread`}</Text></View>}
        </View>
      </View>
      <View style={s.listHeader}>
        <View style={[s.search, { backgroundColor: light ? c.field : c.surfaceContainerHigh, borderColor: c.divider }]}>
          <MaterialIcons name="search" size={22} color={c.onSurfaceVariant} />
          <TextInput value={query} onChangeText={setQuery} placeholder="Search suppliers, buyers, or orders..."
            placeholderTextColor={c.onSurfaceVariant} style={[typography.bodyMd, s.input, { color: c.onSurface }]}
            accessibilityLabel="Search conversations" />
        </View>
        <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: 8 }}>
          {(['All', 'Unread', 'Pinned', 'Orders'] as const).map(value => <TouchableOpacity key={value} accessibilityRole="tab"
            accessibilityState={{ selected: filter === value }} onPress={() => setFilter(value)}
            style={[s.chip, { backgroundColor: filter === value ? c.primaryContainer : light ? c.field : c.surfaceContainerHigh }]}>
            <Text style={[typography.labelMd, { color: filter === value ? c.onPrimaryContainer : c.onSurfaceVariant }]}>{value}</Text>
          </TouchableOpacity>)}
        </ScrollView>
      </View>
      <ScrollView keyboardShouldPersistTaps="handled">
        {visible.length === 0 && <Text style={[typography.bodyMd, { color: c.onSurfaceVariant, textAlign: 'center', padding: 32 }]}>No matching conversations found.</Text>}
        {visible.map(item => <TouchableOpacity key={item.id} style={[s.row, item.unread > 0 && { borderColor: c.primary }]}
          onPress={() => navigation.navigate('ChatThread', { conversation: item })}
          onLongPress={() => Alert.alert(name(item), undefined, [
            { text: pinned.includes(item.id) ? 'Unpin' : 'Pin', onPress: () => setPinned(prev => prev.includes(item.id) ? prev.filter(id => id !== item.id) : [...prev, item.id]) },
            { text: 'Cancel', style: 'cancel' },
          ])}>
          <View style={[s.avatar, item.unread > 0 && { borderWidth: 2, borderColor: '#FDE400' }]}><Text style={[typography.titleMd, { color: c.onSurface }]}>{name(item).split(/\s+/).slice(0, 2).map(word => word[0]).join('').toUpperCase()}</Text></View>
          <View style={{ flex: 1, gap: 4 }}>
            <View style={s.line}><Text numberOfLines={1} style={[typography.titleMd, s.input, { color: c.onSurface }]}>{name(item)}</Text>
              <Text style={[typography.labelSm, { color: c.onSurfaceVariant }]}>{formatChatDate(item.last_message_at)}</Text></View>
            <View style={s.line}><Text numberOfLines={1} style={[typography.bodySm, s.input, { color: c.onSurfaceVariant }]}>{item.last_message ?? 'No messages yet'}</Text>
              {pinned.includes(item.id) && <MaterialIcons name="push-pin" size={16} color={c.primary} />}
              {item.unread > 0 && <View style={s.unread}><Text style={[typography.labelSm, { color: c.onPrimaryContainer }]}>{item.unread}</Text></View>}</View>
          </View>
        </TouchableOpacity>)}
      </ScrollView>
      <TouchableOpacity accessibilityRole="button" accessibilityLabel="New message" onPress={onDiscover} style={s.compose}>
        <MaterialIcons name="add-comment" size={25} color={c.onPrimaryContainer} />
      </TouchableOpacity>
    </View>;
  }

  return <ScrollView contentContainerStyle={s.content} showsVerticalScrollIndicator={false}>
    <View style={s.center}>
      <View><View style={s.iconWrap}><MaterialIcons name="forum" size={38} color={c.onPrimaryContainer} /></View>
        <View style={s.live}><Text style={[typography.labelSm, { color: c.onSecondaryContainer }]}>Live</Text></View></View>
      <View style={s.copy}>
        <Text style={[typography.displayLgMobile, { color: c.onSurface, textAlign: 'center' }]}>TradeFair Chat</Text>
        <Text style={[typography.bodyMd, { color: c.onSurfaceVariant, textAlign: 'center' }]}>Your conversations will appear here when chat is available.</Text>
      </View>
      <View style={s.actions}>
        <TouchableOpacity style={s.primary} onPress={onDiscover} accessibilityRole="button">
          <MaterialIcons name="explore" size={22} color={c.onPrimaryContainer} /><Text style={[typography.labelLg, { color: c.onPrimaryContainer }]}>Discover suppliers</Text>
        </TouchableOpacity>
        <TouchableOpacity style={s.secondary} onPress={onBrowse} accessibilityRole="button"><Text style={[typography.labelLg, { color: c.onSurface }]}>Browse Marketplace</Text></TouchableOpacity>
      </View>
    </View>
    <View style={s.strip}><View style={s.tile}><MaterialIcons name="verified-user" size={22} color={c.primary} /></View>
      <View style={{ flex: 1, gap: 2 }}><Text style={[typography.labelMd, { color: c.onSurface }]}>Direct merchant messaging</Text>
        <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>Negotiate wholesale prices &amp; confirm dispatch in real time.</Text></View></View>
  </ScrollView>;
}

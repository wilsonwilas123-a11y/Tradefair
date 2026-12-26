import React from 'react';
import { StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { MaterialIcons } from '@expo/vector-icons';
import { useTradeFairColors } from '@theme';
import { useAppLocale } from '../i18n';
import { useVoiceDock } from '../components/VoiceDock';

export type MarketTab = 'Feed' | 'Discover' | 'Business' | 'Chat' | 'Profile';
const tabs = [
  { title: 'Feed' as const, icon: 'home' as const },
  { title: 'Discover' as const, icon: 'explore' as const },
  { title: 'Chat' as const, icon: 'chat-bubble-outline' as const },
  { title: 'Profile' as const, icon: 'person-outline' as const },
];

export function MarketNavigation({ selected, onSelect, onAssistant, businessId, canUseAI = true }: {
  selected: MarketTab;
  onSelect: (tab: MarketTab) => void;
  onAssistant: () => void;
  businessId?: string;
  canUseAI?: boolean;
}) {
  const c = useTradeFairColors();
  const { t } = useAppLocale();
  const dock = useVoiceDock();
  const tab = (item: typeof tabs[number]) => {
    const active = selected === item.title;
    const label = item.title === 'Feed' ? t('feed') : item.title === 'Discover' ? t('discover') : item.title === 'Chat' ? t('chat') : t('profile');
    return <TouchableOpacity key={item.title} accessibilityRole="tab" accessibilityState={{ selected: active }}
      onPress={() => onSelect(item.title)} style={s.tab}>
      <MaterialIcons name={active && item.title === 'Profile' ? 'person' : active && item.title === 'Chat' ? 'chat' : item.icon} size={24}
        color={active ? c.primary : c.onSurfaceVariant} />
      <Text maxFontSizeMultiplier={1.15} style={[s.label, { color: active ? c.primary : c.onSurfaceVariant }]}>{label}</Text>
    </TouchableOpacity>;
  };
  return <View style={[s.bar, { backgroundColor: c.surface, borderColor: c.divider }]}>
    <View style={s.side}>{tabs.slice(0, 2).map(tab)}</View>
    <TouchableOpacity accessibilityRole="button" accessibilityLabel="Hold to talk to TradeFair AI"
      onPressIn={() => { if (canUseAI) dock.begin(onAssistant, businessId); else onAssistant(); }}
      onPressOut={dock.end} style={[s.mic, { backgroundColor: c.primaryContainer }]}>
      <MaterialIcons name="mic" size={28} color={c.onPrimaryContainer} />
    </TouchableOpacity>
    <View style={s.side}>{tabs.slice(2).map(tab)}</View>
  </View>;
}
const s = StyleSheet.create({
  bar: { flexDirection: 'row', alignItems: 'center', borderTopWidth: StyleSheet.hairlineWidth, paddingHorizontal: 8, paddingVertical: 6 },
  side: { flex: 1, flexDirection: 'row', alignItems: 'center', justifyContent: 'center' },
  tab: { flex: 1, minWidth: 0, alignItems: 'center', justifyContent: 'center', gap: 2, minHeight: 48 },
  label: { fontSize: 12, fontWeight: '600' },
  mic: { width: 52, height: 52, borderRadius: 26, alignItems: 'center', justifyContent: 'center', marginHorizontal: 4 },
});

import React from 'react';
import { StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { MaterialIcons } from '@expo/vector-icons';
import { useTradeFairColors } from '@theme';
import { useAppLocale } from '../i18n';

export type MarketTab = 'Feed' | 'Discover' | 'Business' | 'Chat' | 'Profile';
const tabs: { title: MarketTab; icon: React.ComponentProps<typeof MaterialIcons>['name'] }[] = [
  { title: 'Feed', icon: 'home' }, { title: 'Discover', icon: 'explore' },
  { title: 'Business', icon: 'storefront' }, { title: 'Chat', icon: 'chat-bubble-outline' },
  { title: 'Profile', icon: 'person-outline' },
];

export function MarketNavigation({ selected, onSelect, showBusiness = true, onLanguagePress }: {
  selected: MarketTab;
  onSelect: (tab: MarketTab) => void;
  showBusiness?: boolean;
  onLanguagePress?: () => void;
}) {
  const c = useTradeFairColors();
  const { t } = useAppLocale();
  const labels: Record<MarketTab, string> = {
    Feed: t('feed'),
    Discover: t('discover'),
    Business: t('business'),
    Chat: t('chat'),
    Profile: t('profile'),
  };
  return <View style={[s.bar, { backgroundColor: c.surface, borderColor: c.divider }]}>
    {tabs.filter(({ title }) => showBusiness || title !== 'Business').map(({ title, icon }) => {
      const active = selected === title;
      return <TouchableOpacity key={title} accessibilityRole="tab" accessibilityState={{ selected: active }}
        onPress={() => onSelect(title)} style={s.tab}>
        <View style={[s.icon, active && { backgroundColor: c.primaryContainer }]}>
          <MaterialIcons name={icon} size={22} color={active ? c.onPrimaryContainer : c.onSurfaceVariant} />
        </View>
        <Text maxFontSizeMultiplier={1.1} style={[s.label, { color: active ? c.primary : c.onSurfaceVariant }]}>{labels[title]}</Text>
      </TouchableOpacity>;
    })}
    {onLanguagePress ? (
      <TouchableOpacity
        accessibilityRole="button"
        accessibilityLabel={t('languageSettings')}
        onPress={onLanguagePress}
        style={s.language}
      >
        <MaterialIcons name="language" size={22} color={c.onSurfaceVariant} />
      </TouchableOpacity>
    ) : null}
  </View>;
}

const s = StyleSheet.create({
  bar: { flexDirection: 'row', borderTopWidth: StyleSheet.hairlineWidth, paddingHorizontal: 5, paddingVertical: 5 },
  tab: { flex: 1, minWidth: 0, alignItems: 'center', gap: 2, minHeight: 46, justifyContent: 'center' },
  icon: { width: 42, height: 27, borderRadius: 16, alignItems: 'center', justifyContent: 'center' },
  label: { fontSize: 11, fontWeight: '600', textAlign: 'center' },
  language: { width: 44, minHeight: 44, alignItems: 'center', justifyContent: 'center' },
});

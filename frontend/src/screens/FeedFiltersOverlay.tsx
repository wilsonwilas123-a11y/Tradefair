import React, { useState } from 'react';
import { Modal, ScrollView, StyleSheet, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { MaterialIcons } from '@expo/vector-icons';
import { lightColors, typography, useTradeFairColors } from '@theme';

type IconName = React.ComponentProps<typeof MaterialIcons>['name'];
const groups: { title: string; icon: IconName; items: string[] }[] = [
  { title: 'Services & Artisans', icon: 'content-cut', items: ['Hair Making & Salon', 'Makeup & Nails', 'Tailoring & Sewing', 'Phone & AC Repair', 'Dispatch & Logistics'] },
  { title: 'Tech & Gadgets', icon: 'devices', items: ['Electronics', 'Phones & Tablets', 'Laptops & Gear', 'Solar & Inverters', 'CCTV & Security'] },
  { title: 'Food, Agro & Catering', icon: 'local-grocery-store', items: ['Food & Groceries', 'Grains & Rice', 'Cooking Oils', 'Catering & Small Chops', 'Beverages & Water'] },
  { title: 'Fashion & Beauty', icon: 'checkroom', items: ['Fashion', 'Ankara & Fabrics', 'Footwear', 'Bags & Leather', 'Beauty & Skincare'] },
  { title: 'Home & Living', icon: 'chair', items: ['Home & Kitchen', 'Furniture', 'Cleaning & Laundry', 'Plumbing & Electrical', 'Baby & Kids'] },
  { title: 'Business & Hardware', icon: 'construction', items: ['Building Materials', 'Auto Spare Parts', 'Packaging & Cartons', 'POS & Shop Gear', 'Printing & Branding'] },
];

interface Props {
  selected: string[];
  location: string;
  onClose: () => void;
  onApply: (categories: string[]) => void;
}

export function FeedFiltersOverlay({ selected, location, onClose, onApply }: Props) {
  const c = useTradeFairColors();
  const light = c === lightColors;
  const [draft, setDraft] = useState(selected);
  const [search, setSearch] = useState('');
  const toggle = (item: string) => setDraft(previous => previous.includes(item) ? previous.filter(x => x !== item) : [...previous, item]);
  const q = search.trim().toLowerCase();
  const neutral = light ? c.subtle : c.surfaceContainerLow;
  const field = light ? c.field : c.surfaceContainerHigh;
  return <Modal visible transparent animationType="slide" onRequestClose={onClose}>
    <View style={s.backdrop}>
      <TouchableOpacity accessibilityLabel="Close filters" onPress={onClose} style={s.dismiss} />
      <SafeAreaView edges={['bottom', 'left', 'right']} style={[s.sheet, { backgroundColor: c.background }]}>
        <View style={[s.header, { backgroundColor: c.surface, borderColor: c.divider }]}>
          <View style={s.line}>
            <TouchableOpacity onPress={onClose} accessibilityLabel="Back to Feed" style={[s.back, { backgroundColor: field, borderColor: c.divider }]}>
              <MaterialIcons name="arrow-back" size={21} color={c.onSurface} />
            </TouchableOpacity>
            <View style={s.flex}><Text accessibilityRole="header" style={[typography.titleLg, { color: c.onSurface }]}>All 30 Categories</Text>
              <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>Multi-select to combine results</Text></View>
            <TouchableOpacity onPress={() => setDraft([])} accessibilityRole="button"><Text style={[typography.labelMd, { color: c.primary }]}>Reset all</Text></TouchableOpacity>
          </View>
          <View style={[s.search, { backgroundColor: field, borderColor: c.divider }]}>
            <MaterialIcons name="search" size={21} color={c.onSurfaceVariant} />
            <TextInput value={search} onChangeText={setSearch} placeholder="Search 30 categories (e.g. Solar, Ankara)…"
              placeholderTextColor={c.onSurfaceVariant} style={[typography.bodyMd, s.flex, { color: c.onSurface }]} />
          </View>
          {!!draft.length && <ScrollView style={{ maxHeight: 88 }} keyboardShouldPersistTaps="handled"><View style={s.wrap}>{draft.map(item => <TouchableOpacity key={item} onPress={() => toggle(item)}
            accessibilityLabel={'Remove ' + item} style={[s.pill, { backgroundColor: c.primaryContainer }]}>
            <Text style={[typography.labelSm, { color: c.onPrimaryContainer }]}>{item}</Text>
            <MaterialIcons name="close" size={15} color={c.onPrimaryContainer} />
          </TouchableOpacity>)}</View></ScrollView>}
        </View>
        <ScrollView style={s.flex} contentContainerStyle={s.groups} keyboardShouldPersistTaps="handled" showsVerticalScrollIndicator={false}>
          {groups.map(group => {
            const items = group.items.filter(item => !q || item.toLowerCase().includes(q) || group.title.toLowerCase().includes(q));
            if (!items.length) return null;
            return <View key={group.title} style={[s.group, { backgroundColor: neutral, borderColor: c.divider }]}>
              <View style={s.line}><MaterialIcons name={group.icon} size={22} color={c.primary} />
                <Text style={[typography.titleMd, s.flex, { color: c.onSurface }]}>{group.title}</Text>
                <Text style={[typography.labelSm, { color: c.onSurfaceVariant }]}>{items.length}</Text></View>
              <View style={s.wrap}>{items.map(item => {
                const active = draft.includes(item);
                return <TouchableOpacity key={item} accessibilityRole="button" accessibilityState={{ selected: active }} onPress={() => toggle(item)}
                  style={[s.pill, { backgroundColor: active ? c.primaryContainer : c.surface, borderColor: active ? c.primaryContainer : c.divider }]}>
                  {active && <MaterialIcons name="check" size={16} color={c.onPrimaryContainer} />}
                  <Text style={[typography.labelMd, { color: active ? c.onPrimaryContainer : c.onSurface }]}>{item}</Text>
                </TouchableOpacity>;
              })}</View>
            </View>;
          })}
        </ScrollView>
        <View style={[s.footer, { backgroundColor: c.surface, borderColor: c.divider }]}>
          <View style={s.flex}><Text style={[typography.labelMd, { color: c.onSurface }]}>{draft.length} selected</Text>
            <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>{location} · 15 km</Text></View>
          <TouchableOpacity onPress={() => onApply(draft)} style={[s.apply, { backgroundColor: c.primaryContainer }]}>
            <Text style={[typography.labelLg, { color: c.onPrimaryContainer }]}>{draft.length ? 'Show results' : 'Show all results'}</Text>
          </TouchableOpacity>
        </View>
      </SafeAreaView>
    </View>
  </Modal>;
}

const s = StyleSheet.create({
  backdrop: { flex: 1, justifyContent: 'flex-end', backgroundColor: 'rgba(0,0,0,0.45)' },
  dismiss: { flex: 0.07 },
  sheet: { flex: 0.93, borderTopLeftRadius: 20, borderTopRightRadius: 20, overflow: 'hidden' },
  header: { padding: 16, gap: 12, borderBottomWidth: StyleSheet.hairlineWidth },
  line: { flexDirection: 'row', alignItems: 'center', gap: 10 },
  flex: { flex: 1, minWidth: 0 },
  back: { width: 38, height: 38, borderRadius: 19, borderWidth: 1, alignItems: 'center', justifyContent: 'center' },
  search: { minHeight: 46, borderWidth: 1, borderRadius: 24, flexDirection: 'row', alignItems: 'center', gap: 8, paddingHorizontal: 14 },
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  pill: { flexDirection: 'row', alignItems: 'center', gap: 4, borderRadius: 24, borderWidth: 1, borderColor: 'transparent', paddingHorizontal: 12, paddingVertical: 7 },
  groups: { padding: 16, gap: 16 },
  group: { borderWidth: 1, borderRadius: 16, padding: 14, gap: 12 },
  footer: { borderTopWidth: StyleSheet.hairlineWidth, padding: 16, flexDirection: 'row', alignItems: 'center', gap: 12 },
  apply: { minHeight: 46, borderRadius: 12, paddingHorizontal: 18, justifyContent: 'center', alignItems: 'center' },
});

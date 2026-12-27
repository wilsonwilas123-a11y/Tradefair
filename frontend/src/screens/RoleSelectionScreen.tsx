import React, { useState } from 'react';
import { ScrollView, StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import type { ParamListBase } from '@react-navigation/native';
import type { NativeStackNavigationProp } from '@react-navigation/native-stack';
import { MaterialIcons } from '@expo/vector-icons';
import { typography, useTradeFairColors } from '@theme';
import { useAppLocale } from '../i18n';
import { TradeFairMark } from './auth/AuthShared';

type Role = 'business' | 'employee' | 'buyer';
interface Props {
  navigation: NativeStackNavigationProp<ParamListBase>;
  onRoleSelected?: (role: Role) => void;
}
const roles: {
  id: Role;
  titleKey: 'roleBuyerTitle' | 'roleBusinessTitle' | 'roleEmployeeTitle';
  badgeKey: 'roleBuyerBadge' | 'roleBusinessBadge' | 'roleEmployeeBadge';
  descKey: 'roleBuyerDesc' | 'roleBusinessDesc' | 'roleEmployeeDesc';
  icon: React.ComponentProps<typeof MaterialIcons>['name'];
}[] = [
  { id: 'buyer', titleKey: 'roleBuyerTitle', badgeKey: 'roleBuyerBadge', icon: 'shopping-bag', descKey: 'roleBuyerDesc' },
  { id: 'business', titleKey: 'roleBusinessTitle', badgeKey: 'roleBusinessBadge', icon: 'storefront', descKey: 'roleBusinessDesc' },
  { id: 'employee', titleKey: 'roleEmployeeTitle', badgeKey: 'roleEmployeeBadge', icon: 'badge', descKey: 'roleEmployeeDesc' },
];

export default function RoleSelectionScreen({ navigation, onRoleSelected }: Props) {
  const c = useTradeFairColors();
  const { t } = useAppLocale();
  const [selected, setSelected] = useState<Role>('buyer');
  const proceed = () => {
    onRoleSelected?.(selected);
    navigation.navigate(selected === 'buyer' ? 'BuyerSignup' : 'Signup');
  };
  return <SafeAreaView style={[s.safe, { backgroundColor: c.background }]}>
    <View style={[s.header, { borderColor: c.divider }]}>
      <TouchableOpacity onPress={() => navigation.goBack()} accessibilityRole="button" accessibilityLabel={t('goBackLabel')} style={[s.iconButton, { width: 44, alignItems: 'center' }]}>
        <MaterialIcons name="arrow-back" size={23} color={c.onSurface} />
      </TouchableOpacity>
      <TradeFairMark size={31} />
      <Text style={[typography.labelLg, s.flex, { color: c.onSurface }]}>{t('roleStepHeader')}</Text>
      <TouchableOpacity onPress={() => { onRoleSelected?.('business'); navigation.navigate('Login'); }} accessibilityRole="button" style={[s.iconButton, { paddingHorizontal: 8 }]}><Text style={[typography.labelMd, { color: c.primary }]}>{t('roleSignIn')}</Text></TouchableOpacity>
    </View>
    <ScrollView contentContainerStyle={s.content} showsVerticalScrollIndicator={false}>
      <Text accessibilityRole="header" style={[typography.headlineMd, { color: c.onSurface }]}>{t('roleTitle')}</Text>
      <Text style={[typography.bodyMd, { color: c.onSurfaceVariant }]}>{t('roleSubtitle')}</Text>
      <View style={s.cards} accessibilityRole="radiogroup">
        {roles.map(role => {
          const active = selected === role.id;
          return <TouchableOpacity key={role.id} accessibilityRole="radio" accessibilityState={{ checked: active }}
            onPress={() => setSelected(role.id)} style={[s.card, { borderColor: active ? c.primary : c.divider, backgroundColor: active ? c.surface : c.subtle }]}>
            <View style={[s.picture, { backgroundColor: active ? c.primaryContainer : c.surfaceContainer }]}>
              <MaterialIcons name={role.icon} size={27} color={active ? c.onPrimaryContainer : c.primary} />
            </View>
            <View style={s.flex}>
              <View style={s.row}><Text style={[typography.labelSm, { color: c.primary }]}>{active ? t('roleSelected') : t(role.badgeKey)}</Text></View>
              <Text style={[typography.titleMd, { color: c.onSurface }]}>{t(role.titleKey)}</Text>
              <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>{t(role.descKey)}</Text>
            </View>
            <View style={[s.radio, { borderColor: active ? c.primary : c.outlineVariant, backgroundColor: active ? c.primary : c.surface }]}>
              {active && <MaterialIcons name="check" size={13} color={c.onPrimary} />}
            </View>
          </TouchableOpacity>;
        })}
      </View>
    </ScrollView>
    <View style={[s.footer, { borderColor: c.divider, backgroundColor: c.surface }]}>
      <TouchableOpacity onPress={proceed} accessibilityRole="button" style={[s.button, { backgroundColor: c.primaryContainer }]}>
        <Text style={[typography.labelLg, { color: c.onPrimaryContainer }]}>{t('roleContinueSetup')}</Text>
      </TouchableOpacity>
    </View>
  </SafeAreaView>;
}
const s = StyleSheet.create({
  safe: { flex: 1 }, flex: { flex: 1, gap: 3 },
  header: { flexDirection: 'row', alignItems: 'center', gap: 10, paddingHorizontal: 16, minHeight: 58, borderBottomWidth: StyleSheet.hairlineWidth },
  iconButton: { minHeight: 44, justifyContent: 'center' },
  content: { padding: 16, paddingTop: 24, gap: 8, width: '100%', maxWidth: 620, alignSelf: 'center' },
  cards: { gap: 10, marginTop: 12 },   card: { flexDirection: 'row', alignItems: 'flex-start', gap: 12, borderWidth: 1.5, borderRadius: 14, padding: 16 },
  picture: { width: 42, height: 42, borderRadius: 9, alignItems: 'center', justifyContent: 'center' },
  row: { flexDirection: 'row' }, radio: { width: 22, height: 22, borderRadius: 11, borderWidth: 1.5, alignItems: 'center', justifyContent: 'center' },
  footer: { padding: 16, borderTopWidth: StyleSheet.hairlineWidth },
  button: { minHeight: 48, borderRadius: 12, justifyContent: 'center', alignItems: 'center' },
});

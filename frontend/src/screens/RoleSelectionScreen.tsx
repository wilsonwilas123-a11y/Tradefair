import React, { useState } from 'react';
import { ScrollView, StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import type { ParamListBase } from '@react-navigation/native';
import type { NativeStackNavigationProp } from '@react-navigation/native-stack';
import { MaterialIcons } from '@expo/vector-icons';
import { typography, useTradeFairColors } from '@theme';
import { useAppLocale } from '../i18n';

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

const selectedGreen = '#00D878';
const selectedYellow = '#F9E000';

export default function RoleSelectionScreen({ navigation, onRoleSelected }: Props) {
  const c = useTradeFairColors();
  const { t } = useAppLocale();
  const [selected, setSelected] = useState<Role>('buyer');
  const proceed = (role = selected) => {
    onRoleSelected?.(role);
    navigation.navigate(role === 'buyer' ? 'BuyerSignup' : 'Signup');
  };

  return <SafeAreaView style={[s.safe, { backgroundColor: c.background }]}>
    <View style={s.page}>
      <View style={s.top}>
        <TouchableOpacity onPress={() => navigation.goBack()} accessibilityRole="button"
          accessibilityLabel={t('goBackLabel')} style={[s.back, { backgroundColor: c.surfaceContainerLow, borderColor: c.divider }]}>
          <MaterialIcons name="arrow-back" size={21} color={c.onSurface} />
        </TouchableOpacity>
        <Text style={[typography.labelLg, s.step, { color: c.primary }]}>{t('roleStepHeader')}</Text>
        <TouchableOpacity onPress={() => proceed('buyer')} accessibilityRole="button" style={s.skip}>
          <Text style={[typography.labelLg, { color: c.onSurface }]}>{t('roleSkip')}</Text>
        </TouchableOpacity>
      </View>

      <View accessibilityLabel="Step 1 of 3" style={s.progress}>
        <View style={[s.progressSegment, { backgroundColor: selectedGreen }]} />
        <View style={[s.progressSegment, { backgroundColor: c.surfaceContainerHigh }]} />
        <View style={[s.progressSegment, { backgroundColor: c.surfaceContainerHigh }]} />
      </View>

      <ScrollView style={s.scroll} contentContainerStyle={s.content} showsVerticalScrollIndicator={false}>
        <View style={s.intro}>
          <Text accessibilityRole="header" style={[typography.headlineLg, { color: c.onSurface }]}>{t('roleTitle')}</Text>
          <Text style={[typography.bodyLg, { color: c.onSurfaceVariant }]}>{t('roleSubtitle')}</Text>
        </View>

        <View style={s.cards}>
          {roles.map(role => {
            const active = selected === role.id;
            return <TouchableOpacity key={role.id} accessibilityRole="radio" accessibilityState={{ checked: active }}
              onPress={() => setSelected(role.id)} style={[s.card, {
                borderColor: active ? selectedGreen : c.divider,
                borderWidth: active ? 1.5 : 1,
                backgroundColor: active ? c.surface : c.surfaceContainerLow,
              }]}>
              <View style={s.cardTop}>
                <View style={[s.picture, {
                  backgroundColor: active ? selectedGreen : c.surface,
                  borderColor: active ? selectedGreen : c.divider,
                }]}>
                  <MaterialIcons name={role.icon} size={23} color={role.id === 'employee' ? '#A57900' : c.primary} />
                </View>
                <View style={[s.badge, { backgroundColor: active ? selectedYellow : c.surfaceContainerHigh }]}>
                  <Text style={[typography.labelMd, { color: c.onSurface }]}>{active ? t('roleSelected') : t(role.badgeKey)}</Text>
                </View>
              </View>
              <Text style={[typography.titleLg, s.cardTitle, { color: c.onSurface }]}>{t(role.titleKey)}</Text>
              <Text style={[typography.bodyMd, { color: c.onSurfaceVariant }]}>{t(role.descKey)}</Text>
            </TouchableOpacity>;
          })}
        </View>
      </ScrollView>

      <View style={[s.footer, { borderTopColor: c.divider, backgroundColor: c.background }]}>
        <TouchableOpacity onPress={() => proceed()} accessibilityRole="button" style={s.continue}>
          <Text style={[typography.titleMd, { color: '#092215' }]}>{t('roleContinueSetup')}</Text>
          <MaterialIcons name="arrow-forward" size={20} color="#092215" />
        </TouchableOpacity>
      </View>
    </View>
  </SafeAreaView>;
}

const s = StyleSheet.create({
  safe: { flex: 1 },
  page: { flex: 1, width: '100%', maxWidth: 520, alignSelf: 'center' },
  top: { minHeight: 52, paddingHorizontal: 18, flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  back: { width: 40, height: 40, borderRadius: 20, borderWidth: 1, alignItems: 'center', justifyContent: 'center' },
  step: { letterSpacing: 1.1 },
  skip: { minWidth: 40, minHeight: 40, alignItems: 'flex-end', justifyContent: 'center' },
  progress: { flexDirection: 'row', gap: 8, marginHorizontal: 18, marginTop: 10 },
  progressSegment: { flex: 1, height: 6, borderRadius: 4 },
  scroll: { flex: 1 },
  content: { paddingHorizontal: 18, paddingTop: 52, paddingBottom: 20, gap: 18 },
  intro: { gap: 6 },
  cards: { gap: 14 },
  card: { minHeight: 154, borderRadius: 16, padding: 16, gap: 8 },
  cardTop: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  picture: { width: 44, height: 44, borderRadius: 12, borderWidth: 1, alignItems: 'center', justifyContent: 'center' },
  badge: { borderRadius: 16, paddingHorizontal: 11, paddingVertical: 4 },
  cardTitle: { marginTop: 3 },
  footer: { paddingHorizontal: 18, paddingTop: 16, paddingBottom: 12, borderTopWidth: StyleSheet.hairlineWidth },
  continue: { minHeight: 48, borderRadius: 11, backgroundColor: selectedGreen, flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 9 },
});

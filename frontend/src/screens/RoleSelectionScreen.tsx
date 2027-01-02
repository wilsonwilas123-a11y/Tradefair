// Role selector, matching the Android and web "Choose your role" design:
// top bar (round back button, brand, Sign in pill), three radio role cards, and a
// full-width "Continue as …" pill. Role ids, navigation and i18n keys are unchanged.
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

type RoleKeys = {
  id: Role;
  titleKey: 'roleBuyerTitle' | 'roleBusinessTitle' | 'roleEmployeeTitle';
  descKey: 'roleBuyerDesc' | 'roleBusinessDesc' | 'roleEmployeeDesc';
  ctaKey: 'roleBuyerCta' | 'roleBusinessCta' | 'roleEmployeeCta';
  icon: React.ComponentProps<typeof MaterialIcons>['name'];
};

const roles: RoleKeys[] = [
  { id: 'business', titleKey: 'roleBusinessTitle', descKey: 'roleBusinessDesc', ctaKey: 'roleBusinessCta', icon: 'storefront' },
  { id: 'buyer', titleKey: 'roleBuyerTitle', descKey: 'roleBuyerDesc', ctaKey: 'roleBuyerCta', icon: 'shopping-bag' },
  { id: 'employee', titleKey: 'roleEmployeeTitle', descKey: 'roleEmployeeDesc', ctaKey: 'roleEmployeeCta', icon: 'badge' },
];

export default function RoleSelectionScreen({ navigation, onRoleSelected }: Props) {
  const c = useTradeFairColors();
  const { t } = useAppLocale();
  const [selected, setSelected] = useState<Role>('business');
  const activeRole = roles.find(r => r.id === selected) ?? roles[0];

  const proceed = () => {
    onRoleSelected?.(selected);
    navigation.navigate(selected === 'buyer' ? 'BuyerSignup' : 'Signup');
  };

  return (
    <SafeAreaView style={[s.safe, { backgroundColor: c.background }]}>
      <View style={s.header}>
        <View style={s.brandRow}>
          <TouchableOpacity
            onPress={() => navigation.goBack()}
            accessibilityRole="button"
            accessibilityLabel={t('goBackLabel')}
            activeOpacity={0.7}
            hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}
            style={[s.backButton, { backgroundColor: c.surface, borderColor: c.divider }]}
          >
            <MaterialIcons name="arrow-back" size={20} color={c.onSurface} />
          </TouchableOpacity>
          <TradeFairMark size={31} />
          <Text style={[typography.labelLg, { color: c.onSurface }]}>TradeFair</Text>
        </View>
        <TouchableOpacity
          onPress={() => { onRoleSelected?.('business'); navigation.navigate('Login'); }}
          accessibilityRole="button"
          style={[s.signIn, { backgroundColor: c.surface, borderColor: c.divider }]}
        >
          <Text style={[typography.labelMd, { color: c.primary }]}>{t('roleSignIn')}</Text>
        </TouchableOpacity>
      </View>

      <ScrollView contentContainerStyle={s.content} showsVerticalScrollIndicator={false}>
        <View style={s.intro}>
          <Text accessibilityRole="header" style={[typography.headlineMd, { color: c.onSurface }]}>{t('roleHeading')}</Text>
          <Text style={[typography.bodyMd, { color: c.onSurfaceVariant }]}>{t('roleSubheading')}</Text>
        </View>

        <View style={s.cards} accessibilityRole="radiogroup">
          {roles.map(role => {
            const active = selected === role.id;
            return (
              <TouchableOpacity
                key={role.id}
                accessibilityRole="radio"
                accessibilityState={{ checked: active }}
                testID={`role_card_${role.id}`}
                onPress={() => setSelected(role.id)}
                activeOpacity={0.85}
                style={[
                  s.card,
                  { backgroundColor: c.surface, borderColor: active ? c.primary : c.outlineVariant, borderWidth: active ? 2 : 1 },
                ]}
              >
                <View style={[s.icon, { backgroundColor: active ? c.primaryContainer : c.surfaceContainerHigh }]}>
                  <MaterialIcons name={role.icon} size={22} color={active ? c.onPrimaryContainer : c.onSurfaceVariant} />
                </View>
                <View style={s.body}>
                  <Text style={[typography.titleMd, { color: c.onSurface, fontWeight: '700' }]}>{t(role.titleKey)}</Text>
                  <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>{t(role.descKey)}</Text>
                </View>
                <View style={[s.radio, { backgroundColor: active ? c.primary : c.surface, borderColor: active ? c.primary : c.outlineVariant }]}>
                  {active && <MaterialIcons name="check" size={14} color={c.onPrimary} />}
                </View>
              </TouchableOpacity>
            );
          })}
        </View>
      </ScrollView>

      <View style={[s.footer, { borderColor: c.divider, backgroundColor: c.background }]}>
        <TouchableOpacity
          onPress={proceed}
          accessibilityRole="button"
          testID="role_continue_button"
          activeOpacity={0.85}
          style={[s.button, { backgroundColor: c.primary }]}
        >
          <Text style={[typography.titleMd, { color: c.onPrimary, fontWeight: '700' }]}>{t(activeRole.ctaKey)}</Text>
        </TouchableOpacity>
      </View>
    </SafeAreaView>
  );
}

const s = StyleSheet.create({
  safe: { flex: 1 },
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 12, paddingHorizontal: 20, paddingTop: 16, paddingBottom: 12 },
  brandRow: { flexDirection: 'row', alignItems: 'center', gap: 12, flexShrink: 1 },
  backButton: { width: 44, height: 44, borderRadius: 22, borderWidth: 1, alignItems: 'center', justifyContent: 'center' },
  signIn: { minHeight: 40, paddingHorizontal: 16, paddingVertical: 8, borderRadius: 999, borderWidth: 1, alignItems: 'center', justifyContent: 'center' },
  content: { paddingHorizontal: 20, paddingTop: 24, paddingBottom: 24, gap: 24, width: '100%', maxWidth: 620, alignSelf: 'center' },
  intro: { gap: 8 },
  cards: { gap: 12 },
  card: { flexDirection: 'row', alignItems: 'center', gap: 16, borderRadius: 16, padding: 16 },
  icon: { width: 48, height: 48, borderRadius: 12, alignItems: 'center', justifyContent: 'center' },
  body: { flex: 1, minWidth: 0, gap: 2 },
  radio: { width: 22, height: 22, borderRadius: 11, borderWidth: 1, alignItems: 'center', justifyContent: 'center' },
  footer: { paddingHorizontal: 20, paddingTop: 12, paddingBottom: 24, borderTopWidth: StyleSheet.hairlineWidth },
  button: { height: 56, borderRadius: 999, paddingHorizontal: 24, alignItems: 'center', justifyContent: 'center' },
});

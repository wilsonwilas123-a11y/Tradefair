import React from 'react';
import { KeyboardAvoidingView, Platform, ScrollView, StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { MaterialIcons } from '@expo/vector-icons';
import type { NavigationProp } from '@react-navigation/native';
import { useTradeFairColors, typography } from '../theme';
import { supportedLocales, useAppLocale, type AppLocale } from '../i18n';
import { Header } from './market/common';

interface Props {
  navigation: NavigationProp<Record<string, object | undefined>>;
}

export function LanguageSettingsScreen({ navigation }: Props): React.JSX.Element {
  const c = useTradeFairColors();
  const { locale, setLocale, t } = useAppLocale();

  return (
    <SafeAreaView style={[s.safe, { backgroundColor: c.background }]} edges={['top', 'left', 'right']}>
      <KeyboardAvoidingView style={s.flex} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <Header title={t('languageSettings')} onBack={() => navigation.goBack()} />
        <ScrollView contentContainerStyle={s.content} keyboardShouldPersistTaps="handled">
          <Text maxFontSizeMultiplier={1.2} style={[typography.bodyMd, { color: c.onSurfaceVariant }]}>
            {t('chooseLanguage')}
          </Text>
          <View style={s.options}>
            {supportedLocales.map((item) => {
              const selected = locale === item.code;
              return (
                <TouchableOpacity
                  key={item.code}
                  accessibilityRole="radio"
                  accessibilityState={{ selected }}
                  onPress={() => setLocale(item.code as AppLocale)}
                  style={[s.option, { backgroundColor: selected ? c.primaryContainer : c.subtle, borderColor: selected ? c.primary : c.divider }]}
                >
                  <Text maxFontSizeMultiplier={1.2} style={[typography.bodyMd, s.flex, { color: selected ? c.onPrimaryContainer : c.onSurface }]}>
                    {item.name}
                  </Text>
                  {selected ? <MaterialIcons name="check-circle" size={22} color={c.primary} /> : null}
                </TouchableOpacity>
              );
            })}
          </View>
          <Text accessibilityLiveRegion="polite" maxFontSizeMultiplier={1.2}
            style={[typography.bodySm, { color: c.onSurfaceVariant }]}>{t('languageSaved')}</Text>
        </ScrollView>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

const s = StyleSheet.create({
  safe: { flex: 1 },
  flex: { flex: 1, minWidth: 0, minHeight: 0 },
  content: { flexGrow: 1, width: '100%', maxWidth: 640, alignSelf: 'center', gap: 16, padding: 16 },
  options: { gap: 8 },
  option: { minHeight: 48, flexDirection: 'row', alignItems: 'center', gap: 10, paddingHorizontal: 14, paddingVertical: 10, borderWidth: 1, borderRadius: 10 },
});

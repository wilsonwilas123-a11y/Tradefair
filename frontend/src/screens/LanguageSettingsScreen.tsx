import React from 'react';
import { KeyboardAvoidingView, Platform, ScrollView, StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { MaterialIcons } from '@expo/vector-icons';
import type { NavigationProp } from '@react-navigation/native';
import { useTradeFairColors, typography } from '../theme';
import { supportedLocales, useAppLocale, type AppLocale } from '../i18n';

interface Props {
  navigation: NavigationProp<Record<string, object | undefined>>;
}

export function LanguageSettingsScreen({ navigation }: Props): React.JSX.Element {
  const c = useTradeFairColors();
  const { locale, setLocale, t } = useAppLocale();

  return (
    <SafeAreaView style={[s.safe, { backgroundColor: c.background }]} edges={['top', 'left', 'right']}>
      <KeyboardAvoidingView style={s.flex} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <View style={[s.header, { borderBottomColor: c.divider }]}>
          <TouchableOpacity accessibilityRole="button" accessibilityLabel={t('back')} onPress={() => navigation.goBack()} style={s.back}>
            <MaterialIcons name="arrow-back" size={23} color={c.onSurface} />
          </TouchableOpacity>
          <Text accessibilityRole="header" maxFontSizeMultiplier={1.15}
            style={[typography.titleLg, s.flex, { color: c.onSurface }]}>{t('languageSettings')}</Text>
        </View>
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
  header: { flexDirection: 'row', alignItems: 'center', gap: 8, paddingHorizontal: 12, paddingVertical: 8, borderBottomWidth: StyleSheet.hairlineWidth },
  back: { width: 44, height: 44, alignItems: 'center', justifyContent: 'center' },
  content: { flexGrow: 1, width: '100%', maxWidth: 640, alignSelf: 'center', gap: 16, padding: 16 },
  options: { gap: 8 },
  option: { minHeight: 48, flexDirection: 'row', alignItems: 'center', gap: 10, paddingHorizontal: 14, paddingVertical: 10, borderWidth: 1, borderRadius: 10 },
});

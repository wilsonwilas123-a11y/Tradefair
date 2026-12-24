import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  ActivityIndicator,
  KeyboardAvoidingView,
  Platform,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
  useWindowDimensions,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { MaterialIcons } from '@expo/vector-icons';
import type { NavigationProp, ParamListBase, RouteProp } from '@react-navigation/native';
import { apiService } from '../services/api';
import { supportedLocales, useAppLocale, type AppLocale } from '../i18n';
import { typography, useTradeFairColors } from '../theme';
import type { AISettings } from '../types/ai';

interface RouteParams extends ParamListBase {
  AISettings: { returnToAssistant?: boolean } | undefined;
}

interface Props {
  navigation: NavigationProp<Record<string, object | undefined>>;
  route: RouteProp<RouteParams, 'AISettings'>;
}

export function AISettingsScreen({ navigation, route }: Props): React.JSX.Element {
  const c = useTradeFairColors();
  const { locale, t } = useAppLocale();
  const { width } = useWindowDimensions();
  const [settings, setSettings] = useState<AISettings | null>(null);
  const [consentGranted, setConsentGranted] = useState(false);
  const [assistantName, setAssistantName] = useState('');
  const [assistantLanguage, setAssistantLanguage] = useState<AppLocale>(locale);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [status, setStatus] = useState('');
  const allowAssistantReturn = useRef(false);

  const loadSettings = useCallback(async () => {
    setLoading(true);
    setStatus('');
    try {
      const response = await apiService.getAISettings();
      if (!response.success || !response.data) {
        setStatus(t('aiLoadError'));
        return;
      }
      const current = response.data;
      setSettings(current);
      setConsentGranted(current.consent?.granted === true);
      setAssistantName(current.assistant_name ?? '');
      setAssistantLanguage(current.language ?? locale);
    } catch {
      setStatus(t('aiLoadError'));
    } finally {
      setLoading(false);
    }
  }, [locale, t]);

  useEffect(() => {
    void loadSettings();
  }, [loadSettings]);

  useEffect(() => {
    if (!route.params?.returnToAssistant) return undefined;
    return navigation.addListener('beforeRemove', (event) => {
      if (allowAssistantReturn.current) return;
      event.preventDefault();
      allowAssistantReturn.current = true;
      navigation.navigate('Home');
    });
  }, [navigation, route.params?.returnToAssistant]);

  const leaveForWorkspace = (): void => {
    allowAssistantReturn.current = true;
    navigation.navigate('Home');
  };

  const consent = async (granted: boolean): Promise<void> => {
    if (saving) return;
    setSaving(true);
    setStatus('');
    try {
      const response = await apiService.setConsent('ai_assistant', granted, 'ai_v1');
      if (!response.success) {
        setStatus(t('aiSaveError'));
        return;
      }
      setConsentGranted(granted);
      setSettings((current) => current ? { ...current, enabled: false, consent: {
        granted,
        version: 'ai_v1',
        decided_at: new Date().toISOString(),
      } } : current);
      if (!granted && route.params?.returnToAssistant) leaveForWorkspace();
    } catch {
      setStatus(t('aiSaveError'));
    } finally {
      setSaving(false);
    }
  };

  const saveSettings = async (): Promise<void> => {
    const name = assistantName.trim();
    if (!name) {
      setStatus(t('aiNameRequired'));
      return;
    }
    if (name.length > 32) {
      setStatus(t('aiNameTooLong'));
      return;
    }
    if (!consentGranted || saving) return;

    setSaving(true);
    setStatus('');
    try {
      const response = await apiService.updateAISettings({
        assistant_name: name,
        language: assistantLanguage,
      });
      if (!response.success || !response.data) {
        setStatus(t('aiSaveError'));
        return;
      }
      setSettings(response.data);
      setAssistantName(response.data.assistant_name ?? name);
      setAssistantLanguage(response.data.language ?? assistantLanguage);
      setStatus(t('aiSettingsSaved'));
      if (route.params?.returnToAssistant && response.data.enabled && response.data.setup_complete) {
        allowAssistantReturn.current = true;
        navigation.goBack();
      }
    } catch {
      setStatus(t('aiSaveError'));
    } finally {
      setSaving(false);
    }
  };

  const padding = width < 360 ? 12 : 16;

  return (
    <SafeAreaView style={[s.safe, { backgroundColor: c.background }]} edges={['top', 'left', 'right']}>
      <KeyboardAvoidingView style={s.flex} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <View style={[s.header, { borderBottomColor: c.divider }]}>
          <TouchableOpacity
            accessibilityRole="button"
            accessibilityLabel={t('back')}
            onPress={() => route.params?.returnToAssistant ? leaveForWorkspace() : navigation.goBack()}
            style={s.back}
          >
            <MaterialIcons name="arrow-back" size={23} color={c.onSurface} />
          </TouchableOpacity>
          <Text accessibilityRole="header" maxFontSizeMultiplier={1.15}
            style={[typography.titleLg, s.flex, { color: c.onSurface }]}>{t('aiSettingsTitle')}</Text>
        </View>

        <ScrollView
          style={s.flex}
          contentContainerStyle={[s.content, { paddingHorizontal: padding }]}
          keyboardShouldPersistTaps="handled"
          showsVerticalScrollIndicator={false}
        >
          {loading ? (
            <ActivityIndicator accessibilityLabel={t('aiSettingsTitle')} color={c.primary} />
          ) : status === t('aiLoadError') ? (
            <>
              <Text accessibilityRole="alert" maxFontSizeMultiplier={1.2}
                style={[typography.bodyMd, { color: c.error }]}>{status}</Text>
              <TouchableOpacity accessibilityRole="button" onPress={() => { void loadSettings(); }}
                style={[s.secondaryButton, { borderColor: c.divider }]}>
                <Text maxFontSizeMultiplier={1.15} style={[typography.labelMd, { color: c.primary }]}>{t('aiRetry')}</Text>
              </TouchableOpacity>
            </>
          ) : !consentGranted ? (
            <>
              <Text accessibilityRole="header" maxFontSizeMultiplier={1.15}
                style={[typography.headlineMd, { color: c.onSurface }]}>{t('aiConsentTitle')}</Text>
              <View style={[s.notice, { backgroundColor: c.subtle, borderColor: c.divider }]}>
                <MaterialIcons name="info-outline" size={22} color={c.primary} />
                <Text maxFontSizeMultiplier={1.2} style={[typography.bodyMd, s.flex, { color: c.onSurface }]}>
                  {t('aiConsentProcessing')}
                </Text>
              </View>
              <Text maxFontSizeMultiplier={1.2} style={[typography.bodyMd, { color: c.onSurfaceVariant }]}>
                {t('aiConsentAccuracy')}
              </Text>
              <Text maxFontSizeMultiplier={1.2} style={[typography.bodyMd, { color: c.onSurfaceVariant }]}>
                {t('aiConsentSensitive')}
              </Text>
              <Text maxFontSizeMultiplier={1.2} style={[typography.bodyMd, { color: c.onSurfaceVariant }]}>
                {t('aiConsentDisable')}
              </Text>
              <TouchableOpacity
                accessibilityRole="button"
                accessibilityState={{ disabled: saving }}
                disabled={saving}
                onPress={() => { void consent(true); }}
                style={[s.primaryButton, { backgroundColor: c.primary }, saving && s.disabled]}
              >
                {saving ? <ActivityIndicator color={c.onPrimary} /> : null}
                <Text maxFontSizeMultiplier={1.15} style={[typography.labelLg, { color: c.onPrimary }]}>
                  {t('aiAccept')}
                </Text>
              </TouchableOpacity>
              <TouchableOpacity
                accessibilityRole="button"
                accessibilityState={{ disabled: saving }}
                disabled={saving}
                onPress={() => { void consent(false); }}
                style={[s.secondaryButton, { borderColor: c.divider }, saving && s.disabled]}
              >
                <Text maxFontSizeMultiplier={1.15} style={[typography.labelLg, { color: c.onSurface }]}>
                  {t('aiNotNow')}
                </Text>
              </TouchableOpacity>
            </>
          ) : (
            <>
              <View style={[s.notice, { backgroundColor: c.subtle, borderColor: c.divider }]}>
                <MaterialIcons name="verified-user" size={22} color={c.primary} />
                <Text maxFontSizeMultiplier={1.2} style={[typography.bodyMd, s.flex, { color: c.onSurface }]}>
                  {t('aiConsentProcessing')}
                </Text>
              </View>
              <Text maxFontSizeMultiplier={1.15} style={[typography.labelLg, { color: c.onSurface }]}>
                {t('aiNameLabel')}
              </Text>
              <TextInput
                accessibilityLabel={t('aiNameLabel')}
                value={assistantName}
                onChangeText={setAssistantName}
                placeholder={t('aiNamePlaceholder')}
                placeholderTextColor={c.onSurfaceVariant}
                maxLength={32}
                maxFontSizeMultiplier={1.2}
                returnKeyType="done"
                style={[s.input, typography.bodyMd, { color: c.onSurface, backgroundColor: c.field, borderColor: c.divider }]}
              />
              <Text maxFontSizeMultiplier={1.15} style={[typography.labelLg, { color: c.onSurface }]}>
                {t('aiLanguageLabel')}
              </Text>
              <View style={s.languages}>
                {supportedLocales.map((item) => {
                  const selected = assistantLanguage === item.code;
                  return (
                    <TouchableOpacity
                      key={item.code}
                      accessibilityRole="radio"
                      accessibilityState={{ selected }}
                      onPress={() => setAssistantLanguage(item.code)}
                      style={[s.language, {
                        backgroundColor: selected ? c.primaryContainer : c.subtle,
                        borderColor: selected ? c.primary : c.divider,
                      }]}
                    >
                      <Text maxFontSizeMultiplier={1.15}
                        style={[typography.labelMd, { color: selected ? c.onPrimaryContainer : c.onSurface }]}>
                        {item.name}
                      </Text>
                    </TouchableOpacity>
                  );
                })}
              </View>
              <TouchableOpacity
                accessibilityRole="button"
                accessibilityState={{ disabled: saving }}
                disabled={saving}
                onPress={() => { void saveSettings(); }}
                style={[s.primaryButton, { backgroundColor: c.primary }, saving && s.disabled]}
              >
                {saving ? <ActivityIndicator color={c.onPrimary} /> : null}
                <Text maxFontSizeMultiplier={1.15} style={[typography.labelLg, { color: c.onPrimary }]}>
                  {t('aiSaveSettings')}
                </Text>
              </TouchableOpacity>
              <TouchableOpacity
                accessibilityRole="button"
                accessibilityState={{ disabled: saving }}
                disabled={saving}
                onPress={() => { void consent(false); }}
                style={[s.secondaryButton, { borderColor: c.divider }, saving && s.disabled]}
              >
                <Text maxFontSizeMultiplier={1.15} style={[typography.labelMd, { color: c.error, textAlign: 'center' }]}>
                  {t('aiRevokeConsent')}
                </Text>
              </TouchableOpacity>
            </>
          )}
          {status && status !== t('aiLoadError') ? (
            <Text accessibilityRole="alert" accessibilityLiveRegion="assertive" maxFontSizeMultiplier={1.2}
              style={[typography.bodySm, { color: status === t('aiSettingsSaved') ? c.primary : c.error }]}>
              {status}
            </Text>
          ) : null}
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
  content: { flexGrow: 1, width: '100%', maxWidth: 560, alignSelf: 'center', gap: 16, paddingTop: 16, paddingBottom: 28 },
  notice: { flexDirection: 'row', alignItems: 'flex-start', gap: 10, padding: 14, borderWidth: 1, borderRadius: 12 },
  primaryButton: { minHeight: 48, flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 8, paddingHorizontal: 14, borderRadius: 12 },
  secondaryButton: { minHeight: 48, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 14, borderWidth: 1, borderRadius: 12 },
  input: { minHeight: 48, borderWidth: 1, borderRadius: 12, paddingHorizontal: 12, paddingVertical: 10 },
  languages: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  language: { minHeight: 44, maxWidth: '100%', justifyContent: 'center', paddingHorizontal: 12, paddingVertical: 8, borderWidth: 1, borderRadius: 20 },
  disabled: { opacity: 0.6 },
});

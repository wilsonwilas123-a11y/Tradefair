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
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { MaterialIcons } from '@expo/vector-icons';
import { useFocusEffect, type NavigationProp } from '@react-navigation/native';
import { useTradeFairColors, typography } from '../theme';
import { apiService } from '../services/api';
import { useAppLocale } from '../i18n';
import type { AISettings } from '../types/ai';

interface Props {
  navigation: NavigationProp<Record<string, object | undefined>>;
  businessId?: string;
}

interface ChatMessage {
  id: number;
  text: string;
  role: 'user' | 'assistant';
  languageFallback?: boolean;
}

export function AssistantScreen({ navigation, businessId }: Props): React.JSX.Element {
  const c = useTradeFairColors();
  const { locale, t } = useAppLocale();
  const [question, setQuestion] = useState('');
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [sending, setSending] = useState(false);
  const [status, setStatus] = useState('');
  const [assistantSettings, setAssistantSettings] = useState<AISettings | null>(null);
  const scrollRef = useRef<React.ComponentRef<typeof ScrollView>>(null);
  const nextId = useRef(0);

  useFocusEffect(useCallback(() => {
    let active = true;
    setAssistantSettings(null);
    setStatus('');
    apiService.getAISettings().then((response) => {
      if (!active) return;
      if (!response.success || !response.data) {
        setStatus(t('aiLoadError'));
        return;
      }
      if (!response.data.enabled || !response.data.setup_complete) {
        navigation.navigate('AISettings', { returnToAssistant: true });
        return;
      }
      setAssistantSettings(response.data);
    }).catch(() => {
      if (active) setStatus(t('aiLoadError'));
    });
    return () => { active = false; };
  }, [navigation, t]));

  useEffect(() => {
    scrollRef.current?.scrollToEnd({ animated: true });
  }, [messages, sending]);

  const send = async (): Promise<void> => {
    if (!assistantSettings?.enabled || !assistantSettings.setup_complete) return;
    const text = question.trim();
    if (!text || sending) {
      if (!text) setStatus(t('emptyQuestion'));
      return;
    }

    setStatus('');
    setQuestion('');
    setMessages((items) => [...items, { id: nextId.current++, text, role: 'user' }]);
    setSending(true);
    try {
      const result = await apiService.askAI({
        question: text,
        ...(businessId ? { business_id: businessId } : {}),
        language: assistantSettings.language ?? locale,
      });
      if (!result.success || !result.data) {
        setStatus(result.status === 429 ? t('rateLimit') : t('assistantError'));
        return;
      }
      setMessages((items) => [...items, {
        id: nextId.current++,
        text: result.data?.answer ?? t('assistantError'),
        role: 'assistant',
        languageFallback: result.data?.language_fallback === true,
      }]);
    } catch {
      setStatus(t('networkError'));
    } finally {
      setSending(false);
    }
  };

  return (
    <SafeAreaView style={[s.safe, { backgroundColor: c.background }]} edges={['top', 'left', 'right']}>
      <KeyboardAvoidingView
        style={s.flex}
        behavior={Platform.OS === 'ios' ? 'padding' : undefined}
        keyboardVerticalOffset={0}
      >
        <View style={[s.header, { borderBottomColor: c.divider }]}>
          <TouchableOpacity
            accessibilityRole="button"
            accessibilityLabel={t('back')}
            onPress={() => navigation.goBack()}
            style={s.back}
          >
            <MaterialIcons name="arrow-back" size={23} color={c.onSurface} />
          </TouchableOpacity>
          <View style={s.headerText}>
            <Text accessibilityRole="header" maxFontSizeMultiplier={1.15}
              style={[typography.titleLg, { color: c.onSurface }]}>{assistantSettings?.assistant_name || t('assistantTitle')}</Text>
            <Text maxFontSizeMultiplier={1.2}
              style={[typography.bodySm, { color: c.onSurfaceVariant }]}>{t('assistantSubtitle')}</Text>
          </View>
        </View>

        <ScrollView
          ref={scrollRef}
          style={s.flex}
          contentContainerStyle={s.messages}
          keyboardShouldPersistTaps="handled"
          showsVerticalScrollIndicator={false}
        >
          {!assistantSettings ? status ? (
            <View style={s.guardMessage}>
              <Text accessibilityRole="alert" maxFontSizeMultiplier={1.2}
                style={[typography.bodyMd, { color: c.error }]}>{status}</Text>
              <TouchableOpacity accessibilityRole="button" onPress={() => navigation.navigate('AISettings')}
                style={[s.retry, { borderColor: c.divider }]}>
                <Text maxFontSizeMultiplier={1.15} style={[typography.labelMd, { color: c.primary }]}>{t('aiSettingsTitle')}</Text>
              </TouchableOpacity>
            </View>
          ) : <View style={s.loading}><ActivityIndicator accessibilityLabel={t('aiSettingsTitle')} color={c.primary} /></View> : (
          <>
          <View style={[s.accessNote, { backgroundColor: c.subtle, borderColor: c.divider }]}>
            <MaterialIcons name="all-inclusive" size={20} color={c.primary} />
            <Text maxFontSizeMultiplier={1.2} style={[typography.bodySm, s.flex, { color: c.onSurfaceVariant }]}>
              {t('unlimitedAccess')}
            </Text>
          </View>
          {messages.length === 0 ? (
            <View style={[s.welcome, { backgroundColor: c.primaryContainer }]}>
              <Text maxFontSizeMultiplier={1.2} style={[typography.bodyLg, { color: c.onPrimaryContainer }]}>
                {t('assistantWelcome')}
              </Text>
              <Text maxFontSizeMultiplier={1.2} style={[typography.bodySm, { color: c.onPrimaryContainer }]}>
                {t('assistantPrompt')}
              </Text>
            </View>
          ) : null}
          {messages.map((message) => {
            const isUser = message.role === 'user';
            return (
              <View key={message.id} style={[s.messageRow, isUser && s.userRow]}>
                <View style={[
                  s.bubble,
                  { backgroundColor: isUser ? c.primary : c.subtle, borderColor: c.divider },
                  isUser && s.userBubble,
                ]}>
                  <Text maxFontSizeMultiplier={1.2}
                    style={[typography.bodyMd, { color: isUser ? c.onPrimary : c.onSurface }]}>
                    {message.text}
                  </Text>
                  {message.languageFallback ? (
                    <Text accessibilityLiveRegion="polite" maxFontSizeMultiplier={1.15}
                      style={[typography.bodySm, { color: c.onSurfaceVariant }]}>
                      {t('languageFallback')}
                    </Text>
                  ) : null}
                </View>
              </View>
            );
          })}
          {sending ? (
            <Text accessibilityLiveRegion="polite" maxFontSizeMultiplier={1.2}
              style={[typography.bodySm, { color: c.onSurfaceVariant }]}>{t('sending')}</Text>
          ) : null}
          {status ? (
            <Text accessibilityRole="alert" accessibilityLiveRegion="assertive" maxFontSizeMultiplier={1.2}
              style={[typography.bodySm, { color: c.error }]}>{status}</Text>
          ) : null}
          </>
          )}
        </ScrollView>

        {assistantSettings ? <View style={[s.composer, { backgroundColor: c.surface, borderTopColor: c.divider }]}>
          <TextInput
            accessibilityLabel={t('questionPlaceholder')}
            value={question}
            onChangeText={setQuestion}
            placeholder={t('questionPlaceholder')}
            placeholderTextColor={c.onSurfaceVariant}
            editable={!sending}
            multiline
            maxLength={4000}
            maxFontSizeMultiplier={1.2}
            returnKeyType="default"
            textAlign={locale === 'ar' ? 'right' : 'left'}
            style={[s.input, typography.bodyMd, { color: c.onSurface, backgroundColor: c.field, borderColor: c.divider }]}
          />
          <TouchableOpacity
            accessibilityRole="button"
            accessibilityLabel={sending ? t('sending') : t('send')}
            accessibilityState={{ disabled: sending || !question.trim(), busy: sending }}
            disabled={sending || !question.trim()}
            onPress={() => { void send(); }}
            style={[s.send, { backgroundColor: c.primary }, (sending || !question.trim()) && s.disabled]}
          >
            <MaterialIcons name="send" size={20} color={c.onPrimary} />
            <Text maxFontSizeMultiplier={1.15} style={[typography.labelMd, { color: c.onPrimary }]}>{t('send')}</Text>
          </TouchableOpacity>
        </View> : null}
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

const s = StyleSheet.create({
  safe: { flex: 1 },
  flex: { flex: 1, minWidth: 0, minHeight: 0 },
  header: { flexDirection: 'row', alignItems: 'center', gap: 10, paddingHorizontal: 12, paddingVertical: 8, borderBottomWidth: StyleSheet.hairlineWidth },
  back: { width: 44, height: 44, alignItems: 'center', justifyContent: 'center' },
  headerText: { flex: 1, minWidth: 0 },
  messages: { flexGrow: 1, gap: 14, padding: 16, width: '100%', maxWidth: 640, alignSelf: 'center' },
  loading: { flex: 1, minHeight: 100, alignItems: 'center', justifyContent: 'center' },
  guardMessage: { flex: 1, minHeight: 100, alignItems: 'center', justifyContent: 'center', gap: 14, padding: 16 },
  retry: { minHeight: 44, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 16, borderWidth: 1, borderRadius: 10 },
  accessNote: { minHeight: 44, flexDirection: 'row', alignItems: 'center', gap: 9, padding: 10, borderWidth: 1, borderRadius: 10 },
  welcome: { alignSelf: 'flex-start', maxWidth: '92%', gap: 6, padding: 14, borderRadius: 14 },
  messageRow: { width: '100%', flexDirection: 'row', justifyContent: 'flex-start' },
  userRow: { justifyContent: 'flex-end' },
  bubble: { maxWidth: '92%', minWidth: 0, borderWidth: 1, borderRadius: 14, padding: 12 },
  userBubble: { borderWidth: 0 },
  composer: { flexDirection: 'row', alignItems: 'flex-end', gap: 8, padding: 10, borderTopWidth: StyleSheet.hairlineWidth },
  input: { flex: 1, minWidth: 0, maxHeight: 120, minHeight: 48, borderWidth: 1, borderRadius: 12, paddingHorizontal: 12, paddingVertical: 11 },
  send: { minHeight: 48, minWidth: 68, flexShrink: 0, flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 5, paddingHorizontal: 10, borderRadius: 12 },
  disabled: { opacity: 0.55 },
});

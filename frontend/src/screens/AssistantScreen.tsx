/**
 * TradeFair AI assistant: a resting screen that wakes into conversation.
 *
 * Dormant (the design's resting state) shows the sparkle circle, a short promise and three things to
 * try. The microphone button collapses that into voice mode at once — the same circle, bigger, now
 * listening: hold the mic, speak, release. The recording goes to the backend's voice-ask route, which
 * transcribes it locally in the AI service and answers through the same pipeline as typed questions;
 * the reply is then spoken aloud while the circle shows its talking equaliser. "Type instead" drops
 * back to the ordinary chat, where the same exchange is already in the transcript.
 */
import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  ActivityIndicator,
  Alert,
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
import {
  RecordingPresets,
  requestRecordingPermissionsAsync,
  setAudioModeAsync,
  useAudioRecorder,
  useAudioRecorderState,
} from 'expo-audio';
import * as Speech from 'expo-speech';
import { useTradeFairColors, typography } from '../theme';
import { apiService } from '../services/api';
import { toIntlLocale, useAppLocale } from '../i18n';
import { formatDuration } from '../utils/duration';
import { VoiceOrb, type VoiceOrbState } from '../components/VoiceOrb';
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

type VoiceState = VoiceOrbState;

/** Matches the AI service's default transcription ceiling: longer than this is refused server-side. */
const MAX_ASSISTANT_VOICE_SECONDS = 25;
const MIN_ASSISTANT_VOICE_SECONDS = 1;

export function AssistantScreen({ navigation, businessId }: Props): React.JSX.Element {
  const c = useTradeFairColors();
  const { locale, t } = useAppLocale();
  const [question, setQuestion] = useState('');
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [sending, setSending] = useState(false);
  const [status, setStatus] = useState('');
  const [assistantSettings, setAssistantSettings] = useState<AISettings | null>(null);
  const [awake, setAwake] = useState(false);
  const [voiceOpen, setVoiceOpen] = useState(false);
  const [voiceState, setVoiceState] = useState<VoiceState>('ready');
  const [voiceNote, setVoiceNote] = useState('');
  const [lastExchange, setLastExchange] = useState<{ transcript: string; answer: string } | null>(null);
  const scrollRef = useRef<React.ComponentRef<typeof ScrollView>>(null);
  const nextId = useRef(0);
  const stoppingRecording = useRef(false);
  /** Bumped whenever voice mode is entered or left, so a late answer cannot start speaking into the chat. */
  const voiceSession = useRef(0);

  // Voice notes: 64 kbps AAC in an m4a, the same recipe the chat thread sends.
  const recorder = useAudioRecorder({ ...RecordingPresets.HIGH_QUALITY, bitRate: 64000 });
  const recState = useAudioRecorderState(recorder, 250);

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

  // Leaving the screen mid-answer or mid-recording must not leave the phone talking or recording.
  useEffect(() => () => {
    Speech.stop().catch(() => undefined);
    try { recorder.stop(); } catch { /* already stopped */ }
    setAudioModeAsync({ allowsRecording: false }).catch(() => undefined);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const submitQuestion = useCallback(async (raw: string): Promise<void> => {
    if (!assistantSettings?.enabled || !assistantSettings.setup_complete) return;
    const text = raw.trim();
    if (!text || sending) {
      if (!text) setStatus(t('emptyQuestion'));
      return;
    }

    setStatus('');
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
  }, [assistantSettings, businessId, locale, sending, t]);

  const sendTyped = () => {
    const text = question;
    setQuestion('');
    void submitQuestion(text);
  };

  const askSuggestion = (text: string) => {
    setAwake(true);
    void submitQuestion(text);
  };

  // --------------------------------------------------------------- voice

  const endSpeaking = useCallback(() => {
    setVoiceState((prev) => (prev === 'speaking' ? 'ready' : prev));
  }, []);

  const stopSpeaking = useCallback(() => {
    Speech.stop().catch(() => undefined);
    endSpeaking();
  }, [endSpeaking]);

  const openVoice = useCallback(() => {
    voiceSession.current += 1;
    setAwake(true);
    setVoiceOpen(true);
    setVoiceNote('');
    setVoiceState('ready');
  }, []);

  const startListening = useCallback(async () => {
    if (!assistantSettings?.enabled || !assistantSettings.setup_complete) return;
    if (voiceState === 'listening' || voiceState === 'thinking') return;
    stopSpeaking();
    const permission = await requestRecordingPermissionsAsync();
    if (!permission.granted) {
      Alert.alert(t('aiMicNeeded'), t('aiMicNeededBody'));
      return;
    }
    try {
      await setAudioModeAsync({ allowsRecording: true, playsInSilentMode: true });
      await recorder.prepareToRecordAsync();
      recorder.record();
      setVoiceNote('');
      setVoiceState('listening');
    } catch {
      setVoiceNote(t('assistantError'));
      setVoiceState('ready');
    }
  }, [assistantSettings, recorder, stopSpeaking, t, voiceState]);

  const finishListening = useCallback(async (sendIt: boolean) => {
    if (stoppingRecording.current) return;
    stoppingRecording.current = true;
    const seconds = recState.durationMillis / 1000;
    try {
      await recorder.stop();
      await setAudioModeAsync({ allowsRecording: false });
      const uri = recorder.uri;
      if (!sendIt) {
        setVoiceState('ready');
        return;
      }
      if (!uri || seconds < MIN_ASSISTANT_VOICE_SECONDS) {
        setVoiceNote(t('aiVoiceTooShort'));
        setVoiceState('ready');
        return;
      }
      if (!assistantSettings) {
        setVoiceState('ready');
        return;
      }
      const session = voiceSession.current;
      setVoiceState('thinking');
      const result = await apiService.voiceAsk(uri, {
        ...(businessId ? { businessId } : {}),
        language: assistantSettings.language ?? locale,
      });
      if (!result.success || !result.data) {
        setVoiceNote(result.error ?? t('assistantError'));
        setVoiceState('ready');
        return;
      }
      const transcript = result.data.transcript?.trim() ?? '';
      const answer = result.data.answer ?? t('assistantError');
      setMessages((items) => [
        ...items,
        { id: nextId.current++, text: transcript || t('aiVoiceYou'), role: 'user' },
        {
          id: nextId.current++,
          text: answer,
          role: 'assistant',
          languageFallback: result.data?.language_fallback === true,
        },
      ]);
      setLastExchange({ transcript, answer });
      // The trader may have dropped back to typing while the answer was on its way: the exchange is
      // already in the transcript above, but nothing should suddenly start talking at them.
      if (voiceSession.current !== session) return;
      setVoiceState('speaking');
      try {
        Speech.speak(answer, {
          language: toIntlLocale(assistantSettings.language ?? locale),
          onDone: endSpeaking,
          onStopped: endSpeaking,
          onError: endSpeaking,
        });
      } catch {
        endSpeaking();
      }
    } catch {
      setVoiceNote(t('networkError'));
      setVoiceState('ready');
    } finally {
      stoppingRecording.current = false;
    }
  }, [assistantSettings, businessId, endSpeaking, locale, recorder, recState.durationMillis, t]);

  const releaseListening = useCallback(() => {
    if (voiceState !== 'listening') return;
    void finishListening(true);
  }, [finishListening, voiceState]);

  // A held mic forgotten in a pocket stops itself at the transcription ceiling and sends.
  useEffect(() => {
    if (voiceState === 'listening' && recState.durationMillis / 1000 >= MAX_ASSISTANT_VOICE_SECONDS) {
      void finishListening(true);
    }
  }, [finishListening, recState.durationMillis, voiceState]);

  const closeVoice = useCallback(() => {
    voiceSession.current += 1;
    if (voiceState === 'listening') void finishListening(false);
    stopSpeaking();
    setVoiceOpen(false);
    setVoiceState('ready');
    setAwake(true);
  }, [finishListening, stopSpeaking, voiceState]);

  // --------------------------------------------------------------- render helpers

  const displayName = assistantSettings?.assistant_name || 'TradeFair AI';
  const dormant = !awake && messages.length === 0 && !voiceOpen;

  const pillState: { icon: 'bedtime' | 'mic' | 'volume-up' | 'auto-awesome'; label: string } = (() => {
    if (voiceOpen && voiceState === 'listening') return { icon: 'mic', label: t('aiListening') };
    if (voiceOpen && voiceState === 'thinking') return { icon: 'auto-awesome', label: t('aiThinking') };
    if (voiceOpen && voiceState === 'speaking') return { icon: 'volume-up', label: t('aiSpeaking') };
    if (dormant) return { icon: 'bedtime', label: t('aiDormant') };
    return { icon: 'auto-awesome', label: t('aiAwake') };
  })();

  const voiceHeadline = voiceState === 'listening'
    ? t('aiListening')
    : voiceState === 'thinking'
      ? t('aiThinking')
      : voiceState === 'speaking'
        ? t('aiSpeaking')
        : t('aiHoldToTalk');
  const voiceHint = voiceState === 'listening'
    ? `${formatDuration(recState.durationMillis / 1000)} / ${formatDuration(MAX_ASSISTANT_VOICE_SECONDS)} · ${t('aiReleaseToSend')}`
    : voiceState === 'ready'
      ? t('assistantPrompt')
      : '';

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
          <Text accessibilityRole="header" maxFontSizeMultiplier={1.15}
            style={[typography.titleLg, s.flex, { color: c.onSurface }]}>{assistantSettings?.assistant_name || t('assistantTitle')}</Text>
          <View style={[s.pill, { backgroundColor: c.subtle, borderColor: c.divider }]} accessibilityLabel={pillState.label}>
            <MaterialIcons name={pillState.icon} size={14} color={c.primary} />
            <Text maxFontSizeMultiplier={1.15} style={[typography.labelSm, { color: c.onSurfaceVariant }]}>{pillState.label}</Text>
          </View>
        </View>

        {!assistantSettings ? (
          status ? (
            <View style={s.guardMessage}>
              <Text accessibilityRole="alert" maxFontSizeMultiplier={1.2}
                style={[typography.bodyMd, { color: c.error }]}>{status}</Text>
              <TouchableOpacity accessibilityRole="button" onPress={() => navigation.navigate('AISettings')}
                style={[s.retry, { borderColor: c.divider }]}>
                <Text maxFontSizeMultiplier={1.15} style={[typography.labelMd, { color: c.primary }]}>{t('aiSettingsTitle')}</Text>
              </TouchableOpacity>
            </View>
          ) : <View style={s.loading}><ActivityIndicator accessibilityLabel={t('aiSettingsTitle')} color={c.primary} /></View>
        ) : voiceOpen ? (
          <View style={s.flex}>
            <View style={s.voiceHero}>
              <VoiceOrb state={voiceState} size={148} />
            </View>
            <Text accessibilityLiveRegion="polite" maxFontSizeMultiplier={1.2}
              style={[typography.titleLg, s.voiceHeadline, { color: c.onSurface }]}>{voiceHeadline}</Text>
            {!!voiceHint && (
              <Text maxFontSizeMultiplier={1.2}
                style={[typography.bodySm, s.voiceHint, { color: c.onSurfaceVariant }]}>{voiceHint}</Text>
            )}
            {!!voiceNote && (
              <Text accessibilityRole="alert" maxFontSizeMultiplier={1.2}
                style={[typography.bodySm, s.voiceNote, { color: c.error }]}>{voiceNote}</Text>
            )}
            <ScrollView style={s.flex} contentContainerStyle={s.voiceScroll} showsVerticalScrollIndicator={false}>
              {lastExchange ? (
                <View style={[s.exchange, { backgroundColor: c.subtle, borderColor: c.divider }]}>
                  {!!lastExchange.transcript && (
                    <Text maxFontSizeMultiplier={1.2} style={[typography.bodySm, { color: c.onSurfaceVariant }]}>
                      {t('aiVoiceYou')}: {lastExchange.transcript}
                    </Text>
                  )}
                  <Text maxFontSizeMultiplier={1.2} style={[typography.bodyMd, { color: c.onSurface }]}>
                    {lastExchange.answer}
                  </Text>
                </View>
              ) : null}
            </ScrollView>
            <View style={s.voiceFooter}>
              {voiceState === 'speaking' ? (
                <TouchableOpacity accessibilityRole="button" accessibilityLabel={t('aiStopSpeaking')}
                  onPress={stopSpeaking} style={[s.stopBtn, { borderColor: c.divider, backgroundColor: c.surface }]}>
                  <MaterialIcons name="stop" size={18} color={c.onSurface} />
                  <Text style={[typography.labelMd, { color: c.onSurface }]}>{t('aiStopSpeaking')}</Text>
                </TouchableOpacity>
              ) : null}
              <TouchableOpacity
                accessibilityRole="button"
                accessibilityLabel={t('aiHoldToTalk')}
                accessibilityState={{ disabled: voiceState === 'thinking' || voiceState === 'speaking', selected: voiceState === 'listening' }}
                disabled={voiceState === 'thinking' || voiceState === 'speaking'}
                onPressIn={() => { void startListening(); }}
                onPressOut={releaseListening}
                style={[
                  s.micHold,
                  {
                    backgroundColor: voiceState === 'listening' ? c.primary : c.primaryContainer,
                    transform: [{ scale: voiceState === 'listening' ? 1.12 : 1 }],
                  },
                  (voiceState === 'thinking' || voiceState === 'speaking') && s.disabled,
                ]}
              >
                <MaterialIcons name="mic" size={34} color={voiceState === 'listening' ? c.onPrimary : c.onPrimaryContainer} />
              </TouchableOpacity>
              <TouchableOpacity accessibilityRole="button" onPress={closeVoice} style={s.typeInstead}>
                <Text style={[typography.labelLg, { color: c.primary }]}>{t('aiTypeInstead')}</Text>
              </TouchableOpacity>
            </View>
          </View>
        ) : (
          <>
            <ScrollView
              ref={scrollRef}
              style={s.flex}
              contentContainerStyle={s.messages}
              keyboardShouldPersistTaps="handled"
              showsVerticalScrollIndicator={false}
            >
              {dormant ? (
                <View style={s.dormant}>
                  <VoiceOrb state="ready" size={116} />
                  <Text accessibilityRole="header" maxFontSizeMultiplier={1.2}
                    style={[typography.headlineMd, s.centerText, { color: c.onSurface }]}>
                    {t('aiRestingTitle', { name: displayName })}
                  </Text>
                  <Text maxFontSizeMultiplier={1.2}
                    style={[typography.bodyMd, s.centerText, s.dormantBody, { color: c.onSurfaceVariant }]}>
                    {t('aiRestingBody')}
                  </Text>
                  <TouchableOpacity accessibilityRole="button" onPress={() => setAwake(true)}
                    style={[s.wakeBtn, { backgroundColor: c.surfaceContainer }]}>
                    <MaterialIcons name="bolt" size={19} color={c.primary} />
                    <Text maxFontSizeMultiplier={1.15} style={[typography.labelLg, { color: c.onSurface }]}>
                      {t('aiWake', { name: displayName })}
                    </Text>
                  </TouchableOpacity>
                  <Text maxFontSizeMultiplier={1.2}
                    style={[typography.labelMd, s.suggestionsLabel, { color: c.onSurfaceVariant }]}>
                    {t('aiTryAsking')}
                  </Text>
                  <View style={s.chips}>
                    <TouchableOpacity accessibilityRole="button" disabled={sending}
                      onPress={() => askSuggestion(t('aiSuggestLowStock'))}
                      style={[s.chip, { borderColor: c.divider, backgroundColor: c.surface }]}>
                      <Text style={[typography.bodyMd, { color: c.onSurface }]}>{t('aiSuggestLowStock')}</Text>
                    </TouchableOpacity>
                    <TouchableOpacity accessibilityRole="button" disabled={sending}
                      onPress={() => askSuggestion(t('aiSuggestProfit'))}
                      style={[s.chip, { borderColor: c.divider, backgroundColor: c.surface }]}>
                      <Text style={[typography.bodyMd, { color: c.onSurface }]}>{t('aiSuggestProfit')}</Text>
                    </TouchableOpacity>
                    <TouchableOpacity accessibilityRole="button" disabled={sending}
                      onPress={() => askSuggestion(t('aiSuggestReply'))}
                      style={[s.chip, { borderColor: c.divider, backgroundColor: c.surface }]}>
                      <Text style={[typography.bodyMd, { color: c.onSurface }]}>{t('aiSuggestReply')}</Text>
                    </TouchableOpacity>
                  </View>
                </View>
              ) : (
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

            <View style={[s.composer, { backgroundColor: c.surface, borderTopColor: c.divider }]}>
              <TextInput
                accessibilityLabel={t('questionPlaceholder')}
                value={question}
                onChangeText={setQuestion}
                onFocus={() => setAwake(true)}
                placeholder={awake ? t('questionPlaceholder') : t('aiTapToWake')}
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
                accessibilityLabel={t('aiHoldToTalk')}
                onPress={openVoice}
                style={[s.roundBtn, { backgroundColor: c.surfaceContainer }]}
              >
                <MaterialIcons name="mic" size={21} color={c.onSurface} />
              </TouchableOpacity>
              <TouchableOpacity
                accessibilityRole="button"
                accessibilityLabel={sending ? t('sending') : t('send')}
                accessibilityState={{ disabled: sending || !question.trim(), busy: sending }}
                disabled={sending || !question.trim()}
                onPress={sendTyped}
                style={[
                  s.roundBtn,
                  { backgroundColor: question.trim() && !sending ? c.primary : c.surfaceContainer },
                  (sending || !question.trim()) && s.disabled,
                ]}
              >
                <MaterialIcons name="arrow-upward" size={21} color={question.trim() && !sending ? c.onPrimary : c.onSurfaceVariant} />
              </TouchableOpacity>
            </View>
          </>
        )}
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

const s = StyleSheet.create({
  safe: { flex: 1 },
  flex: { flex: 1, minWidth: 0, minHeight: 0 },
  header: { flexDirection: 'row', alignItems: 'center', gap: 10, paddingHorizontal: 12, paddingVertical: 8, borderBottomWidth: StyleSheet.hairlineWidth },
  back: { width: 44, height: 44, alignItems: 'center', justifyContent: 'center' },
  pill: { flexDirection: 'row', alignItems: 'center', gap: 5, borderWidth: 1, borderRadius: 999, paddingHorizontal: 11, paddingVertical: 6 },
  messages: { flexGrow: 1, gap: 14, padding: 16, width: '100%', maxWidth: 640, alignSelf: 'center' },
  loading: { flex: 1, minHeight: 100, alignItems: 'center', justifyContent: 'center' },
  guardMessage: { flex: 1, minHeight: 100, alignItems: 'center', justifyContent: 'center', gap: 14, padding: 16 },
  retry: { minHeight: 44, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 16, borderWidth: 1, borderRadius: 10 },
  centerText: { textAlign: 'center' },
  dormant: { flex: 1, alignItems: 'center', justifyContent: 'center', gap: 16, paddingVertical: 32 },
  dormantBody: { maxWidth: 320 },
  wakeBtn: { flexDirection: 'row', alignItems: 'center', gap: 8, borderRadius: 999, paddingHorizontal: 20, paddingVertical: 13, marginTop: 4 },
  suggestionsLabel: { marginTop: 18 },
  chips: { flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'center', gap: 10, maxWidth: 420 },
  chip: { borderWidth: 1, borderRadius: 999, paddingHorizontal: 16, paddingVertical: 10 },
  accessNote: { minHeight: 44, flexDirection: 'row', alignItems: 'center', gap: 9, padding: 10, borderWidth: 1, borderRadius: 10 },
  welcome: { alignSelf: 'flex-start', maxWidth: '92%', gap: 6, padding: 14, borderRadius: 14 },
  messageRow: { width: '100%', flexDirection: 'row', justifyContent: 'flex-start' },
  userRow: { justifyContent: 'flex-end' },
  bubble: { maxWidth: '92%', minWidth: 0, borderWidth: 1, borderRadius: 14, padding: 12 },
  userBubble: { borderWidth: 0 },
  composer: { flexDirection: 'row', alignItems: 'flex-end', gap: 8, padding: 10, borderTopWidth: StyleSheet.hairlineWidth },
  input: { flex: 1, minWidth: 0, maxHeight: 120, minHeight: 48, borderWidth: 1, borderRadius: 24, paddingHorizontal: 16, paddingVertical: 11 },
  roundBtn: { width: 48, height: 48, borderRadius: 24, alignItems: 'center', justifyContent: 'center', flexShrink: 0 },
  disabled: { opacity: 0.55 },
  voiceHero: { alignItems: 'center', paddingTop: 8 },
  voiceHeadline: { textAlign: 'center', marginTop: 2 },
  voiceHint: { textAlign: 'center', marginTop: 4, paddingHorizontal: 24 },
  voiceNote: { textAlign: 'center', marginTop: 8, paddingHorizontal: 24 },
  voiceScroll: { paddingHorizontal: 16, paddingVertical: 14, width: '100%', maxWidth: 640, alignSelf: 'center' },
  exchange: { borderWidth: 1, borderRadius: 14, padding: 14, gap: 6 },
  voiceFooter: { alignItems: 'center', gap: 12, paddingHorizontal: 16, paddingTop: 8, paddingBottom: 16 },
  micHold: { width: 78, height: 78, borderRadius: 39, alignItems: 'center', justifyContent: 'center' },
  stopBtn: { flexDirection: 'row', alignItems: 'center', gap: 6, borderWidth: 1, borderRadius: 999, paddingHorizontal: 16, paddingVertical: 9 },
  typeInstead: { minHeight: 44, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 16 },
});

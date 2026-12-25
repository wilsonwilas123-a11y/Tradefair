/**
 * TradeFair AI assistant: voice only, no chat screen.
 *
 * The design's resting state is the whole screen: the sparkle orb in the middle, a short promise
 * underneath, a Wake button and three things to try. Pressing Wake — or simply pressing and holding
 * the mic docked at the bottom-right — wakes it: the same circle now listens (travelling rings), thinks (orbiting
 * dot) and talks (equaliser, with the reply spoken aloud). There is no message thread and no text
 * box; what was heard and what was answered sit quietly under the orb until the next question.
 *
 * The recording goes to the backend's voice-ask route, which transcribes it locally in the AI
 * service and answers through the same pipeline as the suggestion chips use. Consent and setup gate
 * both paths identically before anything is recorded or sent.
 */
import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  ActivityIndicator,
  Alert,
  ScrollView,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { MaterialIcons } from '@expo/vector-icons';
import { useFocusEffect, type NavigationProp } from '@react-navigation/native';
import {
  RecordingPresets,
  setAudioModeAsync,
  useAudioRecorder,
  useAudioRecorderState,
} from 'expo-audio';
import { ensureMicrophonePermission } from '../utils/permissions';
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

type AssistantVoiceState = VoiceOrbState;

/** Matches the AI service's default transcription ceiling: longer than this is refused server-side. */
const MAX_ASSISTANT_VOICE_SECONDS = 25;
const MIN_ASSISTANT_VOICE_SECONDS = 1;

export function AssistantScreen({ navigation, businessId }: Props): React.JSX.Element {
  const c = useTradeFairColors();
  const { locale, t } = useAppLocale();
  const [status, setStatus] = useState('');
  const [assistantSettings, setAssistantSettings] = useState<AISettings | null>(null);
  const [awake, setAwake] = useState(false);
  const [voiceState, setVoiceState] = useState<AssistantVoiceState>('ready');
  const [voiceNote, setVoiceNote] = useState('');
  const [lastExchange, setLastExchange] = useState<{ transcript: string; answer: string } | null>(null);
  const stoppingRecording = useRef(false);
  const asking = useRef(false);
  /** Bumped whenever a question is superseded, so a late answer cannot start speaking uninvited. */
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

  // Leaving the screen mid-answer or mid-recording must not leave the phone talking or recording.
  useEffect(() => () => {
    Speech.stop().catch(() => undefined);
    try { recorder.stop(); } catch { /* already stopped */ }
    setAudioModeAsync({ allowsRecording: false }).catch(() => undefined);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const endSpeaking = useCallback(() => {
    setVoiceState((prev) => (prev === 'speaking' ? 'ready' : prev));
  }, []);

  const stopSpeaking = useCallback(() => {
    Speech.stop().catch(() => undefined);
    endSpeaking();
  }, [endSpeaking]);

  /** Show the answer under the orb and read it aloud. Shared by the chips and the microphone. */
  const deliverAnswer = useCallback((transcript: string, answer: string, session: number) => {
    setLastExchange({ transcript, answer });
    if (voiceSession.current !== session) return;
    setVoiceState('speaking');
    try {
      Speech.speak(answer, {
        language: toIntlLocale(assistantSettings?.language ?? locale),
        onDone: endSpeaking,
        onStopped: endSpeaking,
        onError: endSpeaking,
      });
    } catch {
      endSpeaking();
    }
  }, [assistantSettings, endSpeaking, locale]);

  /** The suggestion chips: typed words in, spoken answer out — same pipeline as the microphone. */
  const askSuggestion = useCallback(async (text: string) => {
    if (!assistantSettings?.enabled || !assistantSettings.setup_complete || asking.current) return;
    asking.current = true;
    voiceSession.current += 1;
    const session = voiceSession.current;
    setAwake(true);
    setVoiceNote('');
    setVoiceState('thinking');
    try {
      const result = await apiService.askAI({
        question: text,
        ...(businessId ? { business_id: businessId } : {}),
        language: assistantSettings.language ?? locale,
      });
      if (!result.success || !result.data) {
        if (voiceSession.current === session) {
          setVoiceNote(result.status === 429 ? t('rateLimit') : (result.error ?? t('assistantError')));
          setVoiceState('ready');
        }
        return;
      }
      deliverAnswer(text, result.data.answer ?? t('assistantError'), session);
    } catch {
      if (voiceSession.current === session) {
        setVoiceNote(t('networkError'));
        setVoiceState('ready');
      }
    } finally {
      asking.current = false;
    }
  }, [assistantSettings, businessId, deliverAnswer, locale, t]);

  // --------------------------------------------------------------- microphone

  const startListening = useCallback(async () => {
    if (!assistantSettings?.enabled || !assistantSettings.setup_complete) return;
    if (voiceState === 'listening' || voiceState === 'thinking') return;
    voiceSession.current += 1;
    stopSpeaking();
    setAwake(true);
    const granted = await ensureMicrophonePermission({
      title: t('aiMicNeeded'),
      message: t('aiMicNeededBody'),
    });
    if (!granted) return;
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
        if (voiceSession.current === session) {
          setVoiceNote(result.error ?? t('assistantError'));
          setVoiceState('ready');
        }
        return;
      }
      deliverAnswer(
        result.data.transcript?.trim() ?? '',
        result.data.answer ?? t('assistantError'),
        session,
      );
    } catch {
      setVoiceNote(t('networkError'));
      setVoiceState('ready');
    } finally {
      stoppingRecording.current = false;
    }
  }, [assistantSettings, businessId, deliverAnswer, locale, recorder, recState.durationMillis, t]);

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

  // --------------------------------------------------------------- presentation

  const displayName = assistantSettings?.assistant_name || 'TradeFair AI';
  const dormant = !awake;
  const orbState: AssistantVoiceState = dormant ? 'ready' : voiceState;

  const pillState: { icon: 'bedtime' | 'mic' | 'volume-up' | 'auto-awesome'; label: string } = (() => {
    if (!dormant && voiceState === 'listening') return { icon: 'mic', label: t('aiListening') };
    if (!dormant && voiceState === 'thinking') return { icon: 'auto-awesome', label: t('aiThinking') };
    if (!dormant && voiceState === 'speaking') return { icon: 'volume-up', label: t('aiSpeaking') };
    if (dormant) return { icon: 'bedtime', label: t('aiDormant') };
    return { icon: 'auto-awesome', label: t('aiAwake') };
  })();

  const headline = dormant
    ? t('aiRestingTitle', { name: displayName })
    : voiceState === 'listening'
      ? t('aiListening')
      : voiceState === 'thinking'
        ? t('aiThinking')
        : voiceState === 'speaking'
          ? t('aiSpeaking')
          : t('aiHoldToTalk');
  const subline = dormant
    ? t('aiRestingBody')
    : voiceState === 'listening'
      ? `${formatDuration(recState.durationMillis / 1000)} / ${formatDuration(MAX_ASSISTANT_VOICE_SECONDS)} · ${t('aiReleaseToSend')}`
      : voiceState === 'ready'
        ? t('assistantPrompt')
        : '';

  const micDisabled = voiceState === 'thinking' || voiceState === 'speaking';

  return (
    <SafeAreaView style={[s.safe, { backgroundColor: c.background }]} edges={['top', 'left', 'right']}>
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
      ) : (
        <View style={s.flex}>
          <View style={s.orbStage}>
            <VoiceOrb state={orbState} size={dormant ? 132 : 150} />
          </View>
          <Text accessibilityLiveRegion="polite" accessibilityRole="header" maxFontSizeMultiplier={1.2}
            style={[typography.headlineMd, s.headline, { color: c.onSurface }]}>{headline}</Text>
          {!!subline && (
            <Text maxFontSizeMultiplier={1.2}
              style={[typography.bodyMd, s.subline, { color: c.onSurfaceVariant }]}>{subline}</Text>
          )}
          {!!voiceNote && !dormant && (
            <Text accessibilityRole="alert" maxFontSizeMultiplier={1.2}
              style={[typography.bodySm, s.voiceNote, { color: c.error }]}>{voiceNote}</Text>
          )}

          {dormant ? (
            <View style={s.dormantActions}>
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
                <TouchableOpacity accessibilityRole="button" disabled={voiceState !== 'ready'}
                  onPress={() => { void askSuggestion(t('aiSuggestLowStock')); }}
                  style={[s.chip, { borderColor: c.divider, backgroundColor: c.surface }]}>
                  <Text style={[typography.bodyMd, { color: c.onSurface }]}>{t('aiSuggestLowStock')}</Text>
                </TouchableOpacity>
                <TouchableOpacity accessibilityRole="button" disabled={voiceState !== 'ready'}
                  onPress={() => { void askSuggestion(t('aiSuggestProfit')); }}
                  style={[s.chip, { borderColor: c.divider, backgroundColor: c.surface }]}>
                  <Text style={[typography.bodyMd, { color: c.onSurface }]}>{t('aiSuggestProfit')}</Text>
                </TouchableOpacity>
                <TouchableOpacity accessibilityRole="button" disabled={voiceState !== 'ready'}
                  onPress={() => { void askSuggestion(t('aiSuggestReply')); }}
                  style={[s.chip, { borderColor: c.divider, backgroundColor: c.surface }]}>
                  <Text style={[typography.bodyMd, { color: c.onSurface }]}>{t('aiSuggestReply')}</Text>
                </TouchableOpacity>
              </View>
            </View>
          ) : (
            <ScrollView style={s.flex} contentContainerStyle={s.answerScroll} showsVerticalScrollIndicator={false}>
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
          )}

          <View style={s.micDock}>
            {voiceState === 'speaking' && !dormant ? (
              <TouchableOpacity accessibilityRole="button" accessibilityLabel={t('aiStopSpeaking')}
                onPress={stopSpeaking} style={[s.stopBtn, { borderColor: c.divider, backgroundColor: c.surface }]}>
                <MaterialIcons name="stop" size={16} color={c.onSurface} />
                <Text style={[typography.labelMd, { color: c.onSurface }]}>{t('aiStopSpeaking')}</Text>
              </TouchableOpacity>
            ) : null}
            <Text maxFontSizeMultiplier={1.15} style={[typography.labelMd, { color: c.onSurfaceVariant }]}>
              {voiceState === 'listening' && !dormant
                ? `${formatDuration(recState.durationMillis / 1000)} / ${formatDuration(MAX_ASSISTANT_VOICE_SECONDS)}`
                : t('aiHoldToTalk')}
            </Text>
            <TouchableOpacity
              accessibilityRole="button"
              accessibilityLabel={t('aiHoldToTalk')}
              accessibilityState={{ disabled: micDisabled, selected: voiceState === 'listening' }}
              disabled={micDisabled}
              onPressIn={() => { void startListening(); }}
              onPressOut={releaseListening}
              style={[
                s.micHold,
                {
                  backgroundColor: voiceState === 'listening' && !dormant ? c.primary : c.primaryContainer,
                  transform: [{ scale: voiceState === 'listening' && !dormant ? 1.12 : 1 }],
                },
                micDisabled && s.disabled,
              ]}
            >
              <MaterialIcons
                name="mic"
                size={36}
                color={voiceState === 'listening' && !dormant ? c.onPrimary : c.onPrimaryContainer}
              />
            </TouchableOpacity>
          </View>
        </View>
      )}
    </SafeAreaView>
  );
}

const s = StyleSheet.create({
  safe: { flex: 1 },
  flex: { flex: 1, minWidth: 0, minHeight: 0 },
  header: { flexDirection: 'row', alignItems: 'center', gap: 10, paddingHorizontal: 12, paddingVertical: 8, borderBottomWidth: StyleSheet.hairlineWidth },
  back: { width: 44, height: 44, alignItems: 'center', justifyContent: 'center' },
  pill: { flexDirection: 'row', alignItems: 'center', gap: 5, borderWidth: 1, borderRadius: 999, paddingHorizontal: 11, paddingVertical: 6 },
  loading: { flex: 1, minHeight: 100, alignItems: 'center', justifyContent: 'center' },
  guardMessage: { flex: 1, minHeight: 100, alignItems: 'center', justifyContent: 'center', gap: 14, padding: 16 },
  retry: { minHeight: 44, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 16, borderWidth: 1, borderRadius: 10 },
  orbStage: { alignItems: 'center', paddingTop: 20 },
  headline: { textAlign: 'center', marginTop: 6, paddingHorizontal: 24 },
  subline: { textAlign: 'center', marginTop: 8, paddingHorizontal: 32 },
  voiceNote: { textAlign: 'center', marginTop: 8, paddingHorizontal: 24 },
  dormantActions: { alignItems: 'center', gap: 14, marginTop: 22, paddingHorizontal: 24 },
  wakeBtn: { flexDirection: 'row', alignItems: 'center', gap: 8, borderRadius: 999, paddingHorizontal: 20, paddingVertical: 13 },
  suggestionsLabel: { marginTop: 10 },
  chips: { flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'center', gap: 10, maxWidth: 420 },
  chip: { borderWidth: 1, borderRadius: 999, paddingHorizontal: 16, paddingVertical: 10 },
  answerScroll: { paddingHorizontal: 16, paddingTop: 16, paddingBottom: 150, width: '100%', maxWidth: 640, alignSelf: 'center' },
  exchange: { borderWidth: 1, borderRadius: 14, padding: 14, gap: 6 },
  micDock: { position: 'absolute', right: 20, bottom: 22, alignItems: 'flex-end', gap: 10 },
  micHold: { width: 80, height: 80, borderRadius: 40, alignItems: 'center', justifyContent: 'center', elevation: 4, shadowColor: '#000', shadowOpacity: 0.18, shadowRadius: 8, shadowOffset: { width: 0, height: 3 } },
  stopBtn: { flexDirection: 'row', alignItems: 'center', gap: 6, borderWidth: 1, borderRadius: 999, paddingHorizontal: 16, paddingVertical: 9 },
  disabled: { opacity: 0.55 },
});

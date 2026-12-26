import React, { createContext, useContext, useRef, useState } from 'react';
import { Alert, StyleSheet, Text, View } from 'react-native';
import { RecordingPresets, setAudioModeAsync, useAudioRecorder } from 'expo-audio';
import * as Speech from 'expo-speech';
import { ensureMicrophonePermission } from '../utils/permissions';
import { apiService } from '../services/api';
import { useTradeFairColors, typography } from '../theme';
import { useAppLocale, toIntlLocale } from '../i18n';
import { VoiceOrb, type VoiceOrbState } from './VoiceOrb';

interface DockControls {
  begin: (onSetup: () => void, businessId?: string) => void;
  end: () => void;
}
const DockContext = createContext<DockControls | null>(null);
export function useVoiceDock() {
  const dock = useContext(DockContext);
  if (!dock) throw new Error('VoiceDockProvider is required');
  return dock;
}

export function VoiceDockProvider({ children }: { children: React.ReactNode }) {
  const c = useTradeFairColors();
  const { locale, t } = useAppLocale();
  const recorder = useAudioRecorder({ ...RecordingPresets.HIGH_QUALITY, bitRate: 64000 });
  const held = useRef(false);
  const phase = useRef<'idle' | 'starting' | 'recording' | 'busy'>('idle');
  const started = useRef(0);
  const details = useRef<{ businessId?: string; language: ReturnType<typeof useAppLocale>['locale'] } | null>(null);
  const [orb, setOrb] = useState<VoiceOrbState | null>(null);
  const [caption, setCaption] = useState('');

  const reset = () => { phase.current = 'idle'; setOrb(null); setCaption(''); };
  const finish = async () => {
    if (phase.current !== 'recording') return;
    phase.current = 'busy';
    try {
      await recorder.stop();
      await setAudioModeAsync({ allowsRecording: false });
      const uri = recorder.uri;
      if (!uri || Date.now() - started.current < 1000 || !details.current) { reset(); return; }
      setOrb('thinking'); setCaption(t('aiThinking'));
      const { businessId, language } = details.current;
      const result = await apiService.voiceAsk(uri, { ...(businessId ? { businessId } : {}), language });
      if (!result.success || !result.data?.answer) {
        reset(); Alert.alert('TradeFair AI', result.error ?? t('assistantError')); return;
      }
      const answer = result.data.answer;
      setCaption(answer); setOrb('speaking');
      Speech.speak(answer, {
        language: toIntlLocale(language),
        onDone: reset, onStopped: reset, onError: reset,
      });
    } catch {
      reset(); Alert.alert('TradeFair AI', t('assistantError'));
    }
  };

  const begin: DockControls['begin'] = (onSetup, businessId) => {
    if (phase.current !== 'idle') return;
    held.current = true; phase.current = 'starting';
    void (async () => {
      try {
        const settings = await apiService.getAISettings();
        if (!held.current) { reset(); return; }
        if (!settings.success || !settings.data) { reset(); Alert.alert('TradeFair AI', t('aiLoadError')); return; }
        if (!settings.data.enabled || !settings.data.setup_complete) { held.current = false; reset(); onSetup(); return; }
        const granted = await ensureMicrophonePermission({ title: t('aiMicNeeded'), message: t('aiMicNeededBody') });
        if (!granted || !held.current) { reset(); return; }
        await Speech.stop();
        await setAudioModeAsync({ allowsRecording: true, playsInSilentMode: true });
        await recorder.prepareToRecordAsync();
        if (!held.current) {
          await recorder.stop(); await setAudioModeAsync({ allowsRecording: false }); reset(); return;
        }
        details.current = { businessId, language: settings.data.language ?? locale };
        recorder.record(); started.current = Date.now(); phase.current = 'recording';
        setCaption(t('aiListening')); setOrb('listening');
      } catch { reset(); Alert.alert('TradeFair AI', t('assistantError')); }
    })();
  };
  const end = () => { held.current = false; if (phase.current === 'recording') void finish(); };
  React.useEffect(() => {
    if (orb !== 'listening') return;
    const timer = setTimeout(() => { held.current = false; void finish(); }, 25000);
    return () => clearTimeout(timer);
    // The active recording owns the timer until it stops.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [orb]);

  return <DockContext.Provider value={{ begin, end }}>
    {children}
    {orb && <View pointerEvents="none" style={s.overlay}>
      <View style={[s.panel, { backgroundColor: c.surface, borderColor: c.divider }]}>
        <VoiceOrb state={orb} size={132} />
        <Text accessibilityLiveRegion="polite" style={[typography.titleLg, { color: c.onSurface, textAlign: 'center' }]} numberOfLines={4}>{caption}</Text>
      </View>
    </View>}
  </DockContext.Provider>;
}

const s = StyleSheet.create({
  overlay: { position: 'absolute', top: 0, left: 0, right: 0, bottom: 0, alignItems: 'center', justifyContent: 'center', zIndex: 1000, elevation: 16 },
  panel: { width: '75%', maxWidth: 340, padding: 20, borderRadius: 24, borderWidth: 1, alignItems: 'center', gap: 8, elevation: 8 },
});

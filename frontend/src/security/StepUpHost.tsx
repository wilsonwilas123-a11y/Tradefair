/**
 * Step-up code prompt (app, native and web). Shown when a sensitive route refuses a
 * session that has not yet proven a second factor. It sends an SMS code, checks what the
 * user types, and resolves true so the API layer replays the original request.
 *
 * Factor-agnostic on purpose: `apiService.requestSessionStepUp` / `verifySessionStepUp`
 * are the only calls here, so SMS can later be swapped for email or TOTP behind them.
 */
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Modal, Pressable, SafeAreaView, StyleSheet, Text, TextInput, View } from 'react-native';
import { apiService } from '../services/api';
import { describeStepUpError, registerStepUpProvider } from './stepUpBroker';

type Phase = 'sending' | 'ready' | 'verifying' | 'blocked';

function formatRemaining(seconds: number): string {
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return `${m}:${s.toString().padStart(2, '0')}`;
}

export function StepUpHost(): React.JSX.Element | null {
  const [open, setOpen] = useState(false);
  const [phase, setPhase] = useState<Phase>('sending');
  const [code, setCode] = useState('');
  const [message, setMessage] = useState<string | null>(null);
  const [messageIsError, setMessageIsError] = useState(false);
  const [expiresAt, setExpiresAt] = useState<number | null>(null);
  const [now, setNow] = useState(Date.now());
  const resolverRef = useRef<((passed: boolean) => void) | null>(null);
  const pendingRef = useRef<Promise<boolean> | null>(null);

  const finish = useCallback((passed: boolean) => {
    const resolve = resolverRef.current;
    resolverRef.current = null;
    pendingRef.current = null;
    setOpen(false);
    setCode('');
    setMessage(null);
    setMessageIsError(false);
    setExpiresAt(null);
    resolve?.(passed);
  }, []);

  const sendCode = useCallback(async () => {
    setPhase('sending');
    setMessage(null);
    setMessageIsError(false);
    setCode('');
    try {
      const { data } = await apiService.requestSessionStepUp();
      setExpiresAt(Date.now() + data.expires_in_seconds * 1000);
      setPhase('ready');
      setMessage('We sent a 6-digit code by SMS to the phone on your account.');
    } catch (error) {
      const failure = describeStepUpError(error);
      if (failure.status === 409) {
        // The session is already trusted (for example, another request just stepped it up).
        // Replay the original request.
        finish(true);
        return;
      }
      setExpiresAt(null);
      setPhase('blocked');
      setMessageIsError(true);
      setMessage(failure.message);
    }
  }, [finish]);

  useEffect(() => {
    registerStepUpProvider(() => {
      // One prompt at a time: concurrent refusals wait for the same answer.
      if (pendingRef.current) return pendingRef.current;
      pendingRef.current = new Promise<boolean>((resolve) => {
        resolverRef.current = resolve;
        setOpen(true);
      });
      return pendingRef.current;
    });
    return () => registerStepUpProvider(null);
  }, []);

  useEffect(() => {
    if (open) void sendCode();
  }, [open, sendCode]);

  // Countdown: ticks once a second while a code is pending.
  useEffect(() => {
    if (!open || expiresAt === null) return undefined;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [open, expiresAt]);

  const remaining = expiresAt === null ? null : Math.max(0, Math.ceil((expiresAt - now) / 1000));
  const expired = remaining === 0;

  const verify = async () => {
    if (!/^\d{6}$/.test(code)) {
      setMessage('Enter the 6-digit code from the SMS.');
      return;
    }
    setPhase('verifying');
    setMessage(null);
    setMessageIsError(false);
    try {
      await apiService.verifySessionStepUp(code);
      finish(true);
    } catch (error) {
      const failure = describeStepUpError(error);
      setMessageIsError(true);
      setMessage(failure.message);
      if (failure.code === 'wrong_code') {
        // Same code, retype it: the server counts the attempt.
        setPhase('ready');
        setCode('');
      } else {
        // expired, too_many_attempts, no_code: the only way forward is a new code.
        setExpiresAt(null);
        setPhase('blocked');
      }
    }
  };

  if (!open) return null;

  const canVerify = phase === 'ready' && code.length === 6 && !expired;

  return (
    <Modal visible animationType="slide" onRequestClose={() => finish(false)}>
      <SafeAreaView style={styles.root}>
        <View style={styles.header}>
          <Text style={styles.title}>Confirm it's you</Text>
          <Pressable onPress={() => finish(false)} accessibilityRole="button">
            <Text style={styles.cancel}>Cancel</Text>
          </Pressable>
        </View>

        <View style={styles.body}>
          <Text style={styles.lead}>
            This action needs a one-time code. Enter the code we text to your phone.
          </Text>

          {phase === 'sending' ? <Text style={styles.info}>Sending your code…</Text> : null}

          {message ? (
            <Text style={messageIsError ? styles.error : styles.info} accessibilityRole="alert">
              {message}
            </Text>
          ) : null}

          {phase === 'ready' || phase === 'verifying' ? (
            <>
              <Text style={styles.info}>
                {expired
                  ? 'This code has expired. Request a new one.'
                  : remaining !== null ? `Code expires in ${formatRemaining(remaining)}` : ''}
              </Text>
              <TextInput
                value={code}
                onChangeText={(next) => setCode(next.replace(/\D/g, '').slice(0, 6))}
                keyboardType="number-pad"
                textContentType="oneTimeCode"
                autoComplete="sms-otp"
                maxLength={6}
                placeholder="000000"
                accessibilityLabel="Six-digit SMS code"
                editable={phase === 'ready' && !expired}
                style={styles.input}
              />
              <Pressable
                onPress={verify}
                disabled={!canVerify}
                accessibilityRole="button"
                accessibilityState={{ disabled: !canVerify }}
                style={[styles.primary, !canVerify && styles.disabled]}
              >
                <Text style={styles.primaryText}>
                  {phase === 'verifying' ? 'Checking…' : 'Confirm'}
                </Text>
              </Pressable>
            </>
          ) : null}

          {phase === 'ready' || phase === 'blocked' ? (
            <Pressable onPress={sendCode} accessibilityRole="button" style={styles.secondary}>
              <Text style={styles.secondaryText}>Send a new code</Text>
            </Pressable>
          ) : null}
        </View>
      </SafeAreaView>
    </Modal>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: '#ffffff' },
  header: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    paddingHorizontal: 16,
    paddingVertical: 12,
  },
  title: { fontSize: 16, fontWeight: '600', color: '#111111' },
  cancel: { fontSize: 15, color: '#111111' },
  body: { paddingHorizontal: 20, gap: 12 },
  lead: { fontSize: 15, color: '#111111' },
  info: { fontSize: 14, color: '#444444' },
  error: { fontSize: 14, color: '#b00020' },
  input: {
    borderWidth: 1,
    borderColor: '#111111',
    borderRadius: 8,
    paddingVertical: 12,
    paddingHorizontal: 14,
    fontSize: 22,
    letterSpacing: 6,
    color: '#111111',
  },
  primary: {
    backgroundColor: '#111111',
    borderRadius: 8,
    paddingVertical: 14,
    alignItems: 'center',
  },
  primaryText: { color: '#ffffff', fontSize: 15, fontWeight: '600' },
  secondary: { paddingVertical: 12, alignItems: 'center' },
  secondaryText: { color: '#111111', fontSize: 15, textDecorationLine: 'underline' },
  disabled: { opacity: 0.4 },
});

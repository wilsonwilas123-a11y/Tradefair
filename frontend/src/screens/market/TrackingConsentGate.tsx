/**
 * The "I consent" gate. Full TradeFair features unlock when the account
 * accepts tracking (ads/analytics) — the server enforces it per request, and
 * until consent is given the account is `limited` and feature calls answer
 * with the reason. This sheet appears once per session for a signed-in
 * limited account; "Not now" parks it until the app is reopened, and the
 * backend keeps refusing meanwhile (the refusal message says the same thing).
 *
 * Mounted once at the app root, outside any navigator, so it covers every
 * stage. It re-checks when the app returns to the foreground and briefly
 * after mount (login completes without a remount).
 */
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { ActivityIndicator, AppState, StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { MaterialIcons } from '@expo/vector-icons';
import { typography, useTradeFairColors } from '@theme';
import { apiService } from '../../services/api';
import { invalidateEntitlements, loadEntitlements } from '../../utils/entitlements';

export const TrackingConsentGate: React.FC = () => {
  const c = useTradeFairColors();
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const dismissed = useRef(false);
  const decided = useRef(false);

  const check = useCallback(async () => {
    if (dismissed.current || decided.current) return;
    const view = await loadEntitlements();
    if (!view) return; // signed out (or offline): nothing to gate yet
    if (view.access_tier === 'full') {
      decided.current = true;
      setShow(false);
      return;
    }
    if (view.reasons.includes('tracking_consent_missing')) {
      decided.current = true;
      setShow(true);
    }
  }, []);

  useEffect(() => {
    check();
    const subscription = AppState.addEventListener('change', (state) => {
      if (state !== 'active') return;
      invalidateEntitlements();
      decided.current = false;
      check();
    });
    // Login finishes without a remount or an AppState transition; a short
    // retry window catches the account becoming signed-in.
    const retry = setInterval(() => {
      if (decided.current) clearInterval(retry);
      else check();
    }, 4000);
    const stopRetry = setTimeout(() => clearInterval(retry), 60000);
    return () => {
      subscription.remove();
      clearInterval(retry);
      clearTimeout(stopRetry);
    };
  }, [check]);

  const consent = async () => {
    setBusy(true);
    setError('');
    const res = await apiService.setTrackingConsent(true);
    setBusy(false);
    if (res.success) {
      invalidateEntitlements();
      decided.current = true;
      setShow(false);
    } else {
      setError(res.error ?? 'Could not save your choice. Try again.');
    }
  };

  if (!show) return null;

  return (
    <View style={styles.overlay} accessibilityViewIsModal>
      <View style={[styles.sheet, { backgroundColor: c.surface, borderColor: c.divider }]}>
        <View style={[styles.iconWrap, { backgroundColor: c.primaryContainer }]}>
          <MaterialIcons name="privacy-tip" size={30} color={c.onPrimaryContainer} />
        </View>
        <Text style={[typography.titleLg, { color: c.onSurface, textAlign: 'center' }]}>
          One tap to unlock TradeFair
        </Text>
        <Text style={[typography.bodyMd, { color: c.onSurfaceVariant, textAlign: 'center' }]}>
          TradeFair uses tracking to show ads, understand what works, and keep core features free.
          Press “I consent” to unlock selling, messaging and AI features.
        </Text>
        {!!error ? <Text style={[typography.bodySm, { color: c.error, textAlign: 'center' }]}>{error}</Text> : null}
        <TouchableOpacity disabled={busy} onPress={consent} style={[styles.primary, { backgroundColor: c.primaryContainer }]} accessibilityRole="button">
          {busy ? (
            <ActivityIndicator color={c.onPrimaryContainer} />
          ) : (
            <Text style={[typography.labelLg, { color: c.onPrimaryContainer }]}>I consent</Text>
          )}
        </TouchableOpacity>
        <TouchableOpacity
          disabled={busy}
          onPress={() => {
            dismissed.current = true;
            setShow(false);
          }}
          style={styles.later}
          accessibilityRole="button"
        >
          <Text style={[typography.labelLg, { color: c.onSurfaceVariant }]}>Not now</Text>
        </TouchableOpacity>
      </View>
    </View>
  );
};

const styles = StyleSheet.create({
  overlay: {
    position: 'absolute',
    top: 0,
    left: 0,
    right: 0,
    bottom: 0,
    backgroundColor: 'rgba(0,0,0,0.45)',
    justifyContent: 'flex-end',
  },
  sheet: {
    borderTopLeftRadius: 24,
    borderTopRightRadius: 24,
    borderWidth: 1,
    borderBottomWidth: 0,
    padding: 24,
    paddingBottom: 36,
    gap: 14,
    alignItems: 'center',
  },
  iconWrap: { width: 60, height: 60, borderRadius: 30, alignItems: 'center', justifyContent: 'center' },
  primary: { borderRadius: 12, paddingVertical: 14, paddingHorizontal: 24, alignItems: 'center', alignSelf: 'stretch' },
  later: { paddingVertical: 8, paddingHorizontal: 16 },
});

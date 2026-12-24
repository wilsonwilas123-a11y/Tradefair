/**
 * Bandwidth and data consent.
 *
 * The brief's rule is an upfront, transparent choice with equal weight on both answers, and an
 * opt-out that is as easy as the opt-in. So neither button is styled as the "correct" one, the
 * decline path is one tap, and this same screen is where a choice is reversed later.
 *
 * Copy is deliberately narrow: the app's own bandwidth service is not installed yet (it needs the
 * provider's account and native module), so nothing here claims sharing is currently happening.
 * What the toggle controls is recorded, versioned and auditable on the server.
 */
import React, { useEffect, useState } from 'react';
import { ActivityIndicator, ScrollView, StyleSheet, Switch, Text, TouchableOpacity, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import type { NavigationProp } from '@react-navigation/native';
import { typography, useTradeFairColors } from '@theme';
import { useAppLocale } from '../i18n';
import { apiService } from '../services/api';
import { setBandwidthConsent } from '../services/bandwidth';

/** Bump when the wording changes: the server stores which version a person agreed to. */
export const CONSENT_VERSION = 'v1';

type Props = { navigation: NavigationProp<any>; onDone?: () => void };

function Panel(props: Props) {
  const c = useTradeFairColors();
  const { t } = useAppLocale();
  const s = makeStyles(c);
  const [loading, setLoading] = useState(true);
  const [sharing, setSharing] = useState(false);
  const [marketing, setMarketing] = useState(false);
  const [status, setStatus] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    apiService.getConsents().then((res) => {
      if (res.success && res.data) {
        setSharing(res.data.bandwidth_sharing?.granted === true);
        setMarketing(res.data.marketing?.granted === true);
        setBandwidthConsent(res.data.bandwidth_sharing?.granted === true);
      }
      setLoading(false);
    });
  }, []);

  const save = async (kind: 'bandwidth_sharing' | 'marketing', granted: boolean) => {
    setBusy(true);
    setStatus(null);
    const res = await apiService.setConsent(kind, granted, CONSENT_VERSION);
    setBusy(false);
    if (!res.success) {
      // Roll the switch back rather than showing a choice the server refused.
      if (kind === 'bandwidth_sharing') setSharing(!granted);
      else setMarketing(!granted);
      setStatus(res.error ?? t('consentSaveError'));
      return;
    }
    if (kind === 'bandwidth_sharing') setBandwidthConsent(granted);
    setStatus(granted ? t('consentSavedOn') : t('consentSavedOff'));
  };

  const choose = async (granted: boolean) => {
    setSharing(granted);
    await save('bandwidth_sharing', granted);
  };

  if (loading) {
    return (
      <View style={s.center}>
        <ActivityIndicator color={c.primary} />
      </View>
    );
  }

  return (
    <SafeAreaView style={s.safe}>
      <ScrollView contentContainerStyle={s.body} keyboardShouldPersistTaps="handled">
        <Text accessibilityRole="header" style={[typography.headlineMd, { color: c.onSurface }]}>
          {t('consentTitle')}
        </Text>
        <Text style={[typography.bodyMd, { color: c.onSurfaceVariant }]}>
          {t('consentIntro')}
        </Text>

        {!sharing && (
          <View style={s.card}>
            <Text style={[typography.titleMd, { color: c.onSurface }]}>{t('consentYourChoice')}</Text>
            <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>
              {t('consentChoiceNote')}
            </Text>
            <View style={s.choiceRow}>
              <TouchableOpacity style={s.choice} onPress={() => choose(true)} accessibilityRole="button">
                <Text style={[typography.labelLg, { color: c.primary }]}>{t('consentYesTitle')}</Text>
                <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>
                  {t('consentYesSub')}
                </Text>
              </TouchableOpacity>
              <TouchableOpacity style={s.choice} onPress={() => choose(false)} accessibilityRole="button">
                <Text style={[typography.labelLg, { color: c.onSurface }]}>{t('consentNoTitle')}</Text>
                <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>
                  {t('consentNoSub')}
                </Text>
              </TouchableOpacity>
            </View>
          </View>
        )}

        {sharing && (
          <View style={s.card}>
            <Text style={[typography.titleMd, { color: c.onSurface }]}>{t('consentInsightsTitle')}</Text>
            <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>
              {t('consentInsightsDesc')}
            </Text>
            <TouchableOpacity
              style={s.primaryBtn}
              onPress={() => props.navigation.navigate('Insights')}
              accessibilityRole="button"
            >
              <Text style={[typography.labelLg, { color: c.onPrimary }]}>{t('consentOpenInsights')}</Text>
            </TouchableOpacity>
          </View>
        )}

        <View style={s.row}>
          <View style={s.rowText}>
            <Text style={[typography.titleMd, { color: c.onSurface }]}>{t('consentShareTitle')}</Text>
            <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>
              {t('consentShareSub')}
            </Text>
          </View>
          <Switch
            value={sharing}
            disabled={busy}
            onValueChange={(v) => save('bandwidth_sharing', v)}
            accessibilityRole="switch"
            accessibilityLabel={t('consentShareA11y')}
            accessibilityState={{ checked: sharing, disabled: busy }}
          />
        </View>

        <View style={s.row}>
          <View style={s.rowText}>
            <Text style={[typography.titleMd, { color: c.onSurface }]}>{t('consentMarketingTitle')}</Text>
            <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>
              {t('consentMarketingSub')}
            </Text>
          </View>
          <Switch
            value={marketing}
            disabled={busy}
            onValueChange={(v) => save('marketing', v)}
            accessibilityRole="switch"
            accessibilityLabel={t('consentMarketingTitle')}
            accessibilityState={{ checked: marketing, disabled: busy }}
          />
        </View>

        {status && (
          <Text accessibilityLiveRegion="polite" style={[typography.bodySm, { color: c.primary }]}>
            {status}
          </Text>
        )}

        <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>
          {t('consentVersionNote', { version: CONSENT_VERSION })}
        </Text>
        <TouchableOpacity style={s.done} onPress={() => (props.onDone ? props.onDone() : props.navigation.goBack())}>
          <Text style={[typography.labelLg, { color: c.primary }]}>{t('consentDone')}</Text>
        </TouchableOpacity>
      </ScrollView>
    </SafeAreaView>
  );
}

export const ConsentScreen: React.FC<Props> = (props) => <Panel {...props} />;

const makeStyles = (c: ReturnType<typeof useTradeFairColors>) =>
  StyleSheet.create({
    safe: { flex: 1, backgroundColor: c.background },
    center: { flex: 1, alignItems: 'center', justifyContent: 'center' },
    body: { padding: 20, gap: 16 },
    card: { gap: 10, padding: 16, borderRadius: 12, backgroundColor: c.subtle, borderWidth: 1, borderColor: c.divider },
    choiceRow: { gap: 10 },
    choice: { gap: 3, padding: 14, borderRadius: 10, borderWidth: 1, borderColor: c.divider, backgroundColor: c.surface },
    primaryBtn: { alignItems: 'center', paddingVertical: 12, borderRadius: 10, backgroundColor: c.primary },
    row: { flexDirection: 'row', alignItems: 'center', gap: 12, paddingVertical: 12, borderTopWidth: 1, borderTopColor: c.divider },
    rowText: { flex: 1, gap: 2 },
    done: { alignSelf: 'center', paddingVertical: 10 },
  });

/**
 * Quick Password Unlock — mockup "7c", for a device that already knows this trader.
 *
 * It replaces the phone-number login when two things are true: the app remembers who signed in last on
 * this handset, and they opened it within the last twenty days. The password is checked against the
 * device's salted PBKDF2 verifier, so it works with no signal at all — which is the point: a trader in
 * a dead zone still has to be able to open their own books.
 *
 * What this screen must not do is leak. It shows a name, a business and the last four digits of a number,
 * and nothing else: no takings, no unsynced totals, no order list. A lock screen is read over a shoulder
 * in a market. A wrong password costs progressively more time, and when the device has no verifier to
 * check against, it says so and sends the person to the real login rather than accepting them quietly.
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { ActivityIndicator, StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { StackActions, useNavigation } from '@react-navigation/native';
import type { NavigationProp, ParamListBase } from '@react-navigation/native';
import { AnimatedInput } from '@components/common';
import { useAuthTokens } from '@theme/auth-tokens';
import { useResponsive } from '@utils/scaling';
import {
  attemptState, firstNameOf, initialsOf, maskPhone, waitMinutes,
} from '@utils/session-lock';
import {
  clearLock, decideEntryPath, offlineUnlock, readAttemptState, readIdentity,
} from '@services/sessionLock';
import type { LockIdentity } from '@utils/session-lock';
import { AuthLayout } from './AuthLayout';
import { mockupPalette } from './AuthShared';
import { useAppLocale } from '../../i18n';

/**
 * `navigation` comes from the hook, not props: this screen is rendered by the container in `App.tsx`
 * as soon as the lock is decided, which is before the auth stack below it is mounted. `useNavigation`
 * resolves against whichever container is active; the explicit `NavigationProp` typing keeps the
 * `StackActions.replace` calls checked the same way `LoginScreen` types them.
 */
interface QuickUnlockScreenProps {
  onUnlocked: (password: string, locallyVerified: boolean) => Promise<{ ok: boolean; error?: string }>;
}

export const QuickUnlockScreen: React.FC<QuickUnlockScreenProps> = ({ onUnlocked }) => {
  const authTokens = useAuthTokens();
  const { t } = useAppLocale();
  const { windowWidth } = useResponsive();
  const isWide = windowWidth >= 700;
  const navigation = useNavigation<NavigationProp<ParamListBase>>();
  // `replace`, not `navigate`: the lock screen must not stay on the stack behind the login form, or
  // signing in and back out lands the trader on a screen whose verifier the app has already discarded.
  const toLogin = useCallback(() => navigation.dispatch(StackActions.replace('Login')), [navigation]);

  const [identity, setIdentity] = useState<LockIdentity | null | undefined>(undefined);
  const [password, setPassword] = useState('');
  const [revealed, setRevealed] = useState(false);
  const [checking, setChecking] = useState(false);
  const [error, setError] = useState<string | undefined>();
  const [offlineHint, setOfflineHint] = useState(false);
  const [nowMs, setNowMs] = useState(() => Date.now());
  const [attempts, setAttempts] = useState<{ failures: number; lockedUntilMs: number | null }>({
    failures: 0, lockedUntilMs: null,
  });

  const refreshAttempts = useCallback(async (at: number) => {
    const stored = await readAttemptState();
    setAttempts(stored);
    setNowMs(at);
  }, []);

  useEffect(() => {
    let mounted = true;
    (async () => {
      // Re-decide on mount, not just on cold start: leaving the app open past the twenty-day boundary
      // must not keep a lock screen alive that the spec says has expired.
      const path = await decideEntryPath();
      if (!mounted) return;
      if (path !== 'quick-unlock') {
        setIdentity(null);
        toLogin();
        return;
      }
      setIdentity(await readIdentity());
      await refreshAttempts(Date.now());
    })();
    return () => { mounted = false; };
  }, [navigation, refreshAttempts, toLogin]);

  const gate = attemptState({ ...attempts, nowMs });

  // Tick only while a lockout is live, so an idle lock screen burns nothing.
  useEffect(() => {
    if (!gate.locked) return undefined;
    const timer = setInterval(() => setNowMs(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [gate.locked]);

  const maskedPhone = useMemo(
    () => (identity ? maskPhone(identity.phone, identity.countryCode) : ''),
    [identity],
  );

  const submit = async () => {
    if (checking || gate.locked) return;
    if (!password) { setError(t('unlockEnterPasswordError')); return; }
    setChecking(true);
    setError(undefined);
    const at = Date.now();
    const result = await offlineUnlock(password, at);
    await refreshAttempts(at);
    if (result.outcome === 'unlocked' || result.outcome === 'needs-online') {
      try {
        const outcome = await onUnlocked(password, result.outcome === 'unlocked');
        if (!outcome.ok) {
          setError(outcome.error ?? 'Could not refresh your session. Try again.');
          setPassword('');
          setChecking(false);
          return;
        }
      } catch {
        setError('Could not refresh your session. Check your connection and try again.');
        setPassword('');
        setChecking(false);
        return;
      }
      setPassword('');
      setChecking(false);
      return;
    }
    setChecking(false);
    setPassword('');
    setOfflineHint(false);
    if (result.outcome === 'locked') {
      setError(t('unlockLockedError', { minutes: waitMinutes(result.waitMs) }));
      return;
    }
    setError(result.lockedForMs > 0
      ? t('unlockLockedForError', { minutes: waitMinutes(result.lockedForMs) })
      : t('unlockWrongPasswordError', {
          tries: result.triesLeft,
          unit: result.triesLeft === 1 ? t('unlockTrySingular') : t('unlockTryPlural'),
        }));
  };

  const useAnotherAccount = async () => {
    // Clears the lock only. The unsynced queue is a trader's record of money already taken, so it stays
    // on the device and stays tagged to whoever wrote it — the next account can neither send nor delete it.
    await clearLock();
    toLogin();
  };

  if (identity === undefined) {
    return (
      <View style={[styles.loading, { backgroundColor: authTokens.colors.background }]}>
        <ActivityIndicator color={authTokens.colors.green} />
      </View>
    );
  }

  const lockedLabel = t('unlockLockedBadge', { minutes: waitMinutes(gate.waitMs) });

  return (
    <AuthLayout
      title={t('unlockWelcomeTitle', { name: identity ? firstNameOf(identity.fullName) : t('unlockFallbackName') })}
      subtitle={gate.locked
        ? t('unlockSubtitleLocked', { minutes: waitMinutes(gate.waitMs) })
        : t('unlockSubtitleDefault')}
      footer={
        <TouchableOpacity onPress={useAnotherAccount} hitSlop={8} accessibilityRole="link">
          <Text style={[styles.another, { color: authTokens.colors.textSecondary }]}>
            {t('unlockUseAnother')}
          </Text>
        </TouchableOpacity>
      }
    >
      {identity ? (
        <>
          <View style={[styles.identity, { backgroundColor: authTokens.colors.field, borderColor: authTokens.colors.border }]}>
            <View style={[styles.avatar, { borderColor: authTokens.colors.green }]}>
              <Text style={[styles.avatarText, { color: authTokens.colors.green }]}>{initialsOf(identity.fullName)}</Text>
            </View>
            <View style={styles.identityBody}>
              <Text style={[styles.identityName, { color: authTokens.colors.textPrimary }]} numberOfLines={1}>
                {identity.fullName}
              </Text>
              <Text style={[styles.identityMeta, { color: authTokens.colors.textHint }]} numberOfLines={1}>
                {identity.businessName ? `${identity.businessName} · ` : ''}{maskedPhone}
              </Text>
            </View>
          </View>

          <AnimatedInput
            label={t('unlockPasswordLabel')}
            value={password}
            onChangeText={(text: string) => { setPassword(text); setError(undefined); }}
            onSubmitEditing={submit}
            secureTextEntry={!revealed}
            autoCapitalize="none"
            autoCorrect={false}
            autoComplete="password"
            editable={!gate.locked && !checking}
            error={error}
            placeholder={t('unlockPasswordPlaceholder')}
            returnKeyType="done"
            testID="unlock-password"
            labelAction={
              <TouchableOpacity onPress={() => navigation.navigate('ForgotPassword')} hitSlop={8} accessibilityRole="link">
                <Text style={[styles.link, { color: authTokens.colors.textLink }]}>{t('unlockForgotPassword')}</Text>
              </TouchableOpacity>
            }
            leftAdornment={
              <View style={styles.adornment}>
                <Ionicons name="lock-closed-outline" size={19} color={authTokens.colors.icon} />
              </View>
            }
            rightAdornment={
              <TouchableOpacity onPress={() => setRevealed((v) => !v)} hitSlop={10} accessibilityRole="button"
                accessibilityLabel={revealed ? t('unlockHidePassword') : t('unlockShowPassword')} style={styles.adornment}>
                <Ionicons name={revealed ? 'eye-off-outline' : 'eye-outline'} size={19} color={authTokens.colors.icon} />
              </TouchableOpacity>
            }
          />

          <TouchableOpacity
            onPress={submit}
            disabled={gate.locked || checking || !password}
            activeOpacity={0.95}
            testID="unlock-button"
            style={[
              styles.button,
              isWide && styles.buttonTablet,
              (gate.locked || checking || !password) && styles.buttonDisabled,
              { backgroundColor: mockupPalette.primaryContainer },
            ]}
          >
            <Text style={[styles.buttonText, { color: mockupPalette.onPrimaryContainer }]}>
              {checking ? t('unlockChecking') : gate.locked ? lockedLabel : t('unlockButton')}
            </Text>
            {!checking && !gate.locked ? (
              <Ionicons name="arrow-forward" size={16} color={mockupPalette.onPrimaryContainer} style={styles.buttonIcon} />
            ) : null}
          </TouchableOpacity>

          {offlineHint ? (
            <Text style={[styles.offline, { color: authTokens.colors.textSecondary }]}>
              {t('unlockOfflineHint')}
            </Text>
          ) : null}
        </>
      ) : (
        <Text style={[styles.offline, { color: authTokens.colors.textSecondary }]}>
          {t('unlockNoIdentityFallback')}
        </Text>
      )}
    </AuthLayout>
  );
};

const styles = StyleSheet.create({
  loading: { flex: 1, alignItems: 'center', justifyContent: 'center' },
  identity: {
    flexDirection: 'row', alignItems: 'center', gap: 12,
    borderRadius: 16, borderWidth: StyleSheet.hairlineWidth, padding: 12, marginBottom: 22,
  },
  avatar: {
    width: 42, height: 42, borderRadius: 21, borderWidth: 1.5,
    alignItems: 'center', justifyContent: 'center',
  },
  avatarText: { fontSize: 16, fontWeight: '700' },
  identityBody: { flex: 1 },
  identityName: { fontSize: 15, fontWeight: '700' },
  identityMeta: { fontSize: 12.5, marginTop: 2, letterSpacing: 0.3 },
  adornment: { paddingHorizontal: 6, height: 44, justifyContent: 'center' },
  link: { fontSize: 12.5, fontWeight: '600' },
  button: {
    minHeight: 54, borderRadius: 999, flexDirection: 'row',
    alignItems: 'center', justifyContent: 'center', gap: 8, marginTop: 22,
  },
  buttonTablet: { minHeight: 58, alignSelf: 'flex-start', minWidth: 320 },
  buttonDisabled: { opacity: 0.55 },
  buttonText: { fontSize: 15, fontWeight: '700' },
  buttonIcon: { marginLeft: 2 },
  offline: { fontSize: 12.5, marginTop: 12, lineHeight: 18 },
  another: { fontSize: 13, textDecorationLine: 'underline' },
});

export default QuickUnlockScreen;

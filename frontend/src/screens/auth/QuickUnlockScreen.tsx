import React, { useCallback, useEffect, useState } from 'react';
import { StyleSheet, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { StackActions, useNavigation } from '@react-navigation/native';
import type { NavigationProp, ParamListBase } from '@react-navigation/native';
import { mockupPalette, WhiteAuthLayout } from './AuthShared';
import {
  attemptState, waitMinutes,
} from '@utils/session-lock';
import {
  clearLock, decideEntryPath, offlineUnlock, readAttemptState, readIdentity,
} from '@services/sessionLock';

/**
 * Quick Password Unlock — the "White" `QuickUnlockWhite` design, password-only.
 *
 * Same visual family as LoginScreen (shared WhiteAuthLayout, social row,
 * divider, full-pill Sign In button) but without the email field: a device that
 * already knows this trader types a password to open their books, checked
 * against the device's salted PBKDF2 verifier so it works with no signal.
 *
 * What this screen must not do is leak. It shows the form and nothing else — no
 * takings, no unsynced totals, no order list. A wrong password costs progressively
 * more time, and when the device has no verifier to check against, it says so and
 * sends the person to the real login rather than accepting them quietly.
 */
interface QuickUnlockScreenProps {
  onUnlocked: (password: string, locallyVerified: boolean) => Promise<{ ok: boolean; error?: string }>;
}

export const QuickUnlockScreen: React.FC<QuickUnlockScreenProps> = ({ onUnlocked }) => {
  const navigation = useNavigation<NavigationProp<ParamListBase>>();
  // `replace`, not `navigate`: the lock screen must not stay on the stack behind
  // the login form, or signing in and back out lands the trader on a screen whose
  // verifier the app has already discarded.
  const toLogin = useCallback(() => navigation.dispatch(StackActions.replace('Login')), [navigation]);

  const [password, setPassword] = useState('');
  const [revealed, setRevealed] = useState(false);
  const [checking, setChecking] = useState(false);
  const [error, setError] = useState<string | undefined>();
  const [passwordFocused, setPasswordFocused] = useState(false);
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
      // Re-decide on mount, not just on cold start: leaving the app open past the
      // twenty-day boundary must not keep a lock screen alive that the spec says
      // has expired.
      const path = await decideEntryPath();
      if (!mounted) return;
      if (path !== 'quick-unlock') {
        toLogin();
        return;
      }
      await readIdentity();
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

  const submit = async () => {
    if (checking || gate.locked) return;
    if (!password) { setError('Enter your password.'); return; }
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
    if (result.outcome === 'locked') {
      setError(`Too many wrong tries. You can try again in ${waitMinutes(result.waitMs)} minute(s).`);
      return;
    }
    setError(result.lockedForMs > 0
      ? `Locked for ${waitMinutes(result.lockedForMs)} minute(s) after too many wrong tries.`
      : `Wrong password. ${result.triesLeft} try(ies) left before a wait.`);
  };

  const useAnotherAccount = async () => {
    // Clears the lock only. The unsynced queue is a trader's record of money already
    // taken, so it stays on the device and stays tagged to whoever wrote it — the
    // next account can neither send nor delete it.
    await clearLock();
    toLogin();
  };

  const m = mockupPalette;
  const fieldBorder = passwordFocused ? m.fieldBorderFocus : m.fieldBorder;

  const footer = (
    <>
      <Text style={styles.footerText}>Don&apos;t have an account? </Text>
      <TouchableOpacity
        onPress={() => navigation.dispatch(StackActions.replace('Signup'))}
        hitSlop={{ top: 10, bottom: 10, left: 8, right: 8 }}
      >
        <Text style={styles.footerLink}>Sign Up</Text>
      </TouchableOpacity>
    </>
  );

  return (
    <WhiteAuthLayout
      title="Welcome Back"
      subtitle="Enter your password to continue to your store."
      footer={footer}
      onBack={useAnotherAccount}
    >
      {/* Social Auth Row */}
      <View style={styles.socialRow}>
        <View style={[styles.socialButton, { opacity: 0.5 }]}>
          <Ionicons name="logo-google" size={16} color={m.onSurface} />
          <Text style={styles.socialText}>Google</Text>
        </View>
        <View style={[styles.socialButton, { opacity: 0.5 }]}>
          <Ionicons name="logo-apple" size={16} color={m.onSurface} />
          <Text style={styles.socialText}>Apple</Text>
        </View>
      </View>

      {/* Minimal Or Separator */}
      <View style={styles.divider}>
        <View style={styles.dividerRule} />
        <Text style={styles.dividerLabel}>or</Text>
        <View style={styles.dividerRule} />
      </View>

      {/* Password-only form */}
      <View style={styles.form}>
        <View style={styles.formGroup}>
          <Text style={styles.fieldLabel}>Password</Text>
          <View style={styles.passwordWrapper}>
            <TextInput
              style={[
                styles.field,
                styles.passwordInput,
                { borderColor: fieldBorder },
              ]}
              value={password}
              onChangeText={(text) => { setPassword(text); setError(undefined); }}
              onFocus={() => setPasswordFocused(true)}
              onBlur={() => setPasswordFocused(false)}
              onSubmitEditing={submit}
              placeholder="Enter your password"
              placeholderTextColor={m.onSurfaceVariant}
              secureTextEntry={!revealed}
              autoCapitalize="none"
              autoCorrect={false}
              autoComplete="password"
              returnKeyType="done"
              testID="unlock-password"
            />
            <TouchableOpacity
              style={styles.eyeButton}
              onPress={() => setRevealed((v) => !v)}
              accessibilityRole="button"
              accessibilityLabel={revealed ? 'Hide password' : 'Show password'}
              hitSlop={10}
            >
              <Ionicons
                name={revealed ? 'eye-off-outline' : 'eye-outline'}
                size={18}
                color={m.onSurfaceVariant}
              />
            </TouchableOpacity>
          </View>
          {error ? <Text style={styles.errorText}>{error}</Text> : null}
        </View>

        {/* Forgot Password link */}
        <View style={styles.formOptions}>
          <View />
          <TouchableOpacity
            onPress={() => navigation.navigate('ForgotPassword')}
            accessibilityRole="button"
            hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}
          >
            <Text style={styles.forgotText}>Forgot Password?</Text>
          </TouchableOpacity>
        </View>

        {/* Primary Unlock Pill */}
        <TouchableOpacity
          style={[styles.signInButton, (gate.locked || checking || !password) && styles.disabled]}
          onPress={submit}
          disabled={gate.locked || checking || !password}
          activeOpacity={0.95}
          testID="unlock-button"
        >
          <Text style={styles.signInText}>
            {checking ? 'Checking…' : gate.locked ? `Locked · ${waitMinutes(gate.waitMs)} min` : 'Unlock'}
          </Text>
          <Ionicons name="arrow-forward" size={18} color={m.onPrimaryContainer} />
        </TouchableOpacity>
      </View>
    </WhiteAuthLayout>
  );
};

const styles = StyleSheet.create({
  socialRow: {
    flexDirection: 'row',
    gap: 12,
  },
  socialButton: {
    flex: 1,
    minHeight: 48,
    borderRadius: 9999,
    borderWidth: 1,
    borderColor: mockupPalette.gray200,
    backgroundColor: mockupPalette.gray50,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 8,
  },
  socialText: {
    color: mockupPalette.onSurface,
    fontSize: 13,
    fontWeight: '600',
  },
  divider: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
  },
  dividerRule: {
    flex: 1,
    height: 1,
    backgroundColor: mockupPalette.gray200,
  },
  dividerLabel: {
    color: mockupPalette.onSurfaceVariant,
    fontSize: 13,
  },
  form: {
    gap: 16,
  },
  formGroup: {
    gap: 8,
  },
  fieldLabel: {
    color: mockupPalette.onSurfaceVariant,
    fontSize: 13,
    fontWeight: '600',
  },
  field: {
    width: '100%',
    height: 52,
    borderRadius: 9999,
    backgroundColor: mockupPalette.fieldBg,
    borderWidth: 1,
    borderColor: mockupPalette.fieldBorder,
    paddingHorizontal: 20,
    fontSize: 15,
    lineHeight: 22,
    color: mockupPalette.onSurface,
  },
  passwordWrapper: {
    position: 'relative',
  },
  passwordInput: {
    paddingRight: 48,
  },
  eyeButton: {
    position: 'absolute',
    right: 16,
    top: 0,
    bottom: 0,
    justifyContent: 'center',
    alignItems: 'center',
  },
  errorText: {
    color: mockupPalette.error,
    fontSize: 12,
    fontWeight: '600',
    paddingHorizontal: 8,
    marginTop: -2,
  },
  formOptions: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: 12,
    marginTop: -2,
  },
  forgotText: {
    color: mockupPalette.primary,
    fontSize: 13,
    fontWeight: '600',
  },
  signInButton: {
    width: '100%',
    height: 48,
    borderRadius: 9999,
    backgroundColor: mockupPalette.primaryContainer,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 8,
  },
  signInText: {
    color: mockupPalette.onPrimaryContainer,
    fontSize: 15,
    fontWeight: '600',
    lineHeight: 20,
  },
  disabled: {
    opacity: 0.6,
  },
  footerText: {
    color: mockupPalette.onSurfaceVariant,
    fontSize: 13,
  },
  footerLink: {
    color: mockupPalette.primary,
    fontSize: 13,
    fontWeight: '600',
  },
});

export default QuickUnlockScreen;

import React, { useEffect, useState } from 'react';
import {
  Alert,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from 'react-native';
import { getItemAsync as secureGetItem, setItemAsync as secureSetItem } from '../../services/secureStorage';
import { Ionicons } from '@expo/vector-icons';
import { StackActions } from '@react-navigation/native';
import type { NavigationProp, ParamListBase } from '@react-navigation/native';
import type { LoginCredentials } from '@services/api';
import { GoogleLogo, mockupPalette, WhiteAuthLayout } from './AuthShared';
import { goBackSafe } from './authBack';

interface LoginScreenProps {
  navigation: NavigationProp<ParamListBase>;
  onLogin: (credentials: LoginCredentials) => Promise<void>;
  onGoogleLogin?: () => Promise<void>;
  onAppleLogin?: () => Promise<void>;
  role?: 'business' | 'buyer';
}

/**
 * Sign-in screen — the "White" `QuickUnlockWhite` design.
 *
 * Email + password form with social sign-in, a Remember me toggle, a Forgot
 * Password link, and a bright-green full-pill Sign In button. The same visual
 * language as QuickUnlockScreen (which omits the email field) so the two screens
 * read as one family.
 */
export const LoginScreen: React.FC<LoginScreenProps> = ({
  navigation,
  onLogin,
  onGoogleLogin,
  onAppleLogin,
  role = 'business',
}) => {
  const isBuyer = role === 'buyer';
  const m = mockupPalette;

  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [emailError, setEmailError] = useState<string | undefined>(undefined);
  const [passwordError, setPasswordError] = useState<string | undefined>(undefined);
  const [showPassword, setShowPassword] = useState(false);
  const [remember, setRemember] = useState(true);
  const [loading, setLoading] = useState(false);
  const [oauthLoading, setOauthLoading] = useState<'google' | 'apple' | null>(null);
  const [emailFocused, setEmailFocused] = useState(false);
  const [passwordFocused, setPasswordFocused] = useState(false);

  // "Remember me" persists on the device so a returning trader is not forced to
  // re-tick it every sign-in. SecureStore on native, localStorage on web.
  useEffect(() => {
    (async () => {
      try {
        const stored = await secureGetItem('login_remember_me');
        if (stored !== null) setRemember(stored === '1');
      } catch {
        // Default on if the value cannot be read.
      }
    })();
  }, []);

  const toggleRemember = () => {
    setRemember((prev) => {
      const next = !prev;
      secureSetItem('login_remember_me', next ? '1' : '0').catch(() => {});
      return next;
    });
  };

  const validate = (): boolean => {
    let ok = true;
    const raw = email.trim();
    if (!raw) {
      setEmailError('Enter your email address.');
      ok = false;
    } else if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(raw)) {
      setEmailError('Enter a valid email address.');
      ok = false;
    } else {
      setEmailError(undefined);
    }
    if (!password) {
      setPasswordError('Enter your password.');
      ok = false;
    } else {
      setPasswordError(undefined);
    }
    return ok;
  };

  const handleLogin = async () => {
    // === LOGIN DETECTOR: log every stage so the browser console (F12)
    // shows exactly where the flow reaches and where it stops. ===
    console.log('[LOGIN] 1. Button pressed');
    if (loading) {
      console.log('[LOGIN] 2. SKIPPED — already loading');
      return;
    }
    console.log('[LOGIN] 2. Validation running');
    if (!validate()) {
      console.log('[LOGIN] 3. VALIDATION FAILED');
      return;
    }
    console.log('[LOGIN] 3. Validation PASSED — calling onLogin');
    setLoading(true);
    console.log('[LOGIN] 4. onLogin started (loading=true)');
    try {
      await onLogin({
        identifier: email.trim(),
        password,
        identifierType: 'email',
        countryCode: '234',
      });
      console.log('[LOGIN] 5. onLogin RESOLVED successfully');
    } catch (error: unknown) {
      const message = error instanceof Error ? error.message : 'Check your details and try again.';
      console.log('[LOGIN] 5. onLogin REJECTED — error:', error, '| message:', message);
      Alert.alert('Login failed', message);
    } finally {
      console.log('[LOGIN] 6. Loading reset (loading=false)');
      setLoading(false);
    }
  };

  const runOAuth = async (provider: 'google' | 'apple') => {
    const action = provider === 'google' ? onGoogleLogin : onAppleLogin;
    if (!action) {
      Alert.alert(
        'Coming soon',
        `${provider === 'google' ? 'Google' : 'Apple'} sign-in is not configured yet.`,
      );
      return;
    }
    setOauthLoading(provider);
    try {
      await action();
    } catch (error: unknown) {
      const message = error instanceof Error ? error.message : 'Please try again.';
      Alert.alert(`${provider === 'google' ? 'Google' : 'Apple'} sign-in failed`, message);
    } finally {
      setOauthLoading(null);
    }
  };

  const footer = (
    <>
      <Text style={styles.footerText}>Don&apos;t have an account? </Text>
      <TouchableOpacity
        onPress={() =>
          navigation.dispatch(StackActions.replace(isBuyer ? 'BuyerSignup' : 'Signup'))
        }
        hitSlop={{ top: 10, bottom: 10, left: 8, right: 8 }}
      >
        <Text style={styles.footerLink}>Sign Up</Text>
      </TouchableOpacity>
    </>
  );

  const fieldBorder = (focused: boolean) =>
    focused ? m.fieldBorderFocus : m.fieldBorder;

  return (
    <WhiteAuthLayout
      title="Welcome Back"
      subtitle="Stay connected by signing in with your email and password to access your store."
      footer={footer}
      onBack={() => goBackSafe(navigation, 'RoleSelection')}
    >
      {/* Social Auth Row */}
      <View style={styles.socialRow}>
        <TouchableOpacity
          style={styles.socialButton}
          onPress={() => runOAuth('google')}
          disabled={oauthLoading !== null}
          activeOpacity={0.8}
        >
          <GoogleLogo size={16} />
          <Text style={styles.socialText}>
            {oauthLoading === 'google' ? 'Connecting…' : 'Google'}
          </Text>
        </TouchableOpacity>
        <TouchableOpacity
          style={styles.socialButton}
          onPress={() => runOAuth('apple')}
          disabled={oauthLoading !== null}
          activeOpacity={0.8}
        >
          <Ionicons name="logo-apple" size={16} color={m.onSurface} />
          <Text style={styles.socialText}>
            {oauthLoading === 'apple' ? 'Connecting…' : 'Apple'}
          </Text>
        </TouchableOpacity>
      </View>

      {/* Minimal Or Separator */}
      <View style={styles.divider}>
        <View style={styles.dividerRule} />
        <Text style={styles.dividerLabel}>or</Text>
        <View style={styles.dividerRule} />
      </View>

      {/* Email & Password Form */}
      <View style={styles.form}>
        <View style={styles.formGroup}>
          <Text style={styles.fieldLabel}>Email Address</Text>
          <TextInput
            style={[styles.field, { borderColor: fieldBorder(emailFocused) }]}
            value={email}
            onChangeText={(text) => {
              setEmail(text);
              setEmailError(undefined);
            }}
            onFocus={() => setEmailFocused(true)}
            onBlur={() => setEmailFocused(false)}
            placeholder="Enter your email address"
            placeholderTextColor={m.onSurfaceVariant}
            keyboardType="email-address"
            autoCapitalize="none"
            autoCorrect={false}
            autoComplete="email"
            textContentType="emailAddress"
            testID="login-email"
          />
          {emailError ? <Text style={styles.errorText}>{emailError}</Text> : null}
        </View>

        <View style={styles.formGroup}>
          <Text style={styles.fieldLabel}>Password</Text>
          <View style={styles.passwordWrapper}>
            <TextInput
              style={[
                styles.field,
                styles.passwordInput,
                { borderColor: fieldBorder(passwordFocused) },
              ]}
              value={password}
              onChangeText={(text) => {
                setPassword(text);
                setPasswordError(undefined);
              }}
              onFocus={() => setPasswordFocused(true)}
              onBlur={() => setPasswordFocused(false)}
              placeholder="Enter your password"
              placeholderTextColor={m.onSurfaceVariant}
              secureTextEntry={!showPassword}
              autoCapitalize="none"
              autoComplete="current-password"
              textContentType="password"
              testID="login-password"
            />
            <TouchableOpacity
              style={styles.eyeButton}
              onPress={() => setShowPassword((v) => !v)}
              accessibilityRole="button"
              accessibilityLabel={showPassword ? 'Hide password' : 'Show password'}
              hitSlop={10}
            >
              <Ionicons
                name={showPassword ? 'eye-off-outline' : 'eye-outline'}
                size={18}
                color={m.onSurfaceVariant}
              />
            </TouchableOpacity>
          </View>
          {passwordError ? <Text style={styles.errorText}>{passwordError}</Text> : null}
        </View>

        {/* Remember Me & Forgot Password Row */}
        <View style={styles.formOptions}>
          <TouchableOpacity
            onPress={toggleRemember}
            accessibilityRole="switch"
            accessibilityState={{ checked: remember }}
            accessibilityLabel="Remember me"
            hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}
          >
            <View style={[styles.toggleTrack, remember && styles.toggleTrackOn]}>
              <View style={[styles.toggleThumb, remember && styles.toggleThumbOn]} />
            </View>
            <Text style={styles.rememberLabel}>Remember me</Text>
          </TouchableOpacity>
          <TouchableOpacity
            onPress={() => navigation.navigate('ForgotPassword')}
            accessibilityRole="button"
            hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}
          >
            <Text style={styles.forgotText}>Forgot Password?</Text>
          </TouchableOpacity>
        </View>

        {/* Primary Sign In Pill */}
        <TouchableOpacity
          style={[styles.signInButton, loading && styles.disabled]}
          onPress={handleLogin}
          disabled={loading}
          activeOpacity={0.95}
          testID="signin-button"
        >
          <Text style={styles.signInText}>
            {loading ? 'Signing in…' : 'Sign In'}
          </Text>
          <Ionicons name="arrow-forward" size={18} color={m.onPrimaryContainer} />
        </TouchableOpacity>
      </View>
    </WhiteAuthLayout>
  );
};

const m = mockupPalette;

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
      borderColor: m.gray200,
      backgroundColor: m.gray50,
      flexDirection: 'row',
      alignItems: 'center',
      justifyContent: 'center',
      gap: 8,
    },
    socialText: {
      color: m.onSurface,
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
      backgroundColor: m.gray200,
    },
    dividerLabel: {
      color: m.onSurfaceVariant,
      fontSize: 13,
    },
    form: {
      gap: 16,
    },
    formGroup: {
      gap: 8,
    },
    fieldLabel: {
      color: m.onSurfaceVariant,
      fontSize: 13,
      fontWeight: '600',
    },
    field: {
      width: '100%',
      height: 52,
      borderRadius: 9999,
      backgroundColor: m.fieldBg,
      borderWidth: 1,
      borderColor: m.fieldBorder,
      paddingHorizontal: 20,
      fontSize: 15,
      lineHeight: 22,
      color: m.onSurface,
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
      color: m.error,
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
    toggleTrack: {
      width: 40,
      height: 24,
      borderRadius: 9999,
      backgroundColor: m.toggleOff,
      padding: 2,
      justifyContent: 'center',
    },
    toggleTrackOn: {
      backgroundColor: m.primaryContainer,
    },
    toggleThumb: {
      width: 20,
      height: 20,
      borderRadius: 9999,
      backgroundColor: m.white,
      transform: [{ translateX: 0 }],
    },
    toggleThumbOn: {
      transform: [{ translateX: 16 }],
    },
    rememberLabel: {
      color: m.onSurfaceVariant,
      fontSize: 13,
      marginLeft: 10,
    },
    forgotText: {
      color: m.primary,
      fontSize: 13,
      fontWeight: '600',
    },
    signInButton: {
      width: '100%',
      height: 48,
      borderRadius: 9999,
      backgroundColor: m.primaryContainer,
      flexDirection: 'row',
      alignItems: 'center',
      justifyContent: 'center',
      gap: 8,
    },
    signInText: {
      color: m.onPrimaryContainer,
      fontSize: 15,
      fontWeight: '600',
      lineHeight: 20,
    },
    disabled: {
      opacity: 0.6,
    },
    footerText: {
      color: m.onSurfaceVariant,
      fontSize: 13,
    },
    footerLink: {
      color: m.primary,
      fontSize: 13,
      fontWeight: '600',
    },
});

export default LoginScreen;

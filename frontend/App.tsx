/**
 * TradeFair Mobile App Entry Point
 */

import React, { useRef, useState, useEffect } from 'react';
import { NavigationContainer } from '@react-navigation/native';
import type { NavigationContainerRef, NavigationProp, ParamListBase } from '@react-navigation/native';
import { createNativeStackNavigator } from '@react-navigation/native-stack';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import { MazeChallengeHost } from './src/security/MazeChallengeHost';
import { StepUpHost } from './src/security/StepUpHost';
import { ActivityIndicator, Alert, AppState, BackHandler, Platform, StatusBar, StyleSheet, ToastAndroid, View } from 'react-native';
import { darkColors, useTradeFairColors, ThemePreferenceProvider } from './src/theme';
import { useFonts } from 'expo-font';
import * as SecureStore from 'expo-secure-store';
import {
  PlusJakartaSans_400Regular,
  PlusJakartaSans_600SemiBold,
  PlusJakartaSans_700Bold,
} from '@expo-google-fonts/plus-jakarta-sans';
import {
  Rubik_600SemiBold,
  Rubik_700Bold,
} from '@expo-google-fonts/rubik';
import { FiraCode_500Medium } from '@expo-google-fonts/fira-code';
import { BusinessSetupScreen } from './src/screens/BusinessSetupScreen';
import { default as RoleSelectionScreen } from './src/screens/RoleSelectionScreen';
import { LinkPhoneScreen } from './src/screens/auth';
import { LoginScreen } from './src/screens/auth';
import { SignupScreen } from './src/screens/auth';
import { ForgotPasswordScreen } from './src/screens/auth';
import { QuickUnlockScreen } from './src/screens/auth/QuickUnlockScreen';
import {
  clearLock, decideEntryPath, forgetVerifier, offlineUserFromIdentity, patchIdentity, readIdentity,
  rememberSession, touchLastOpened,
} from './src/services/sessionLock';
import { setSyncScope } from './src/services/outbox';
import { AppLaunchIntroScreen } from './src/screens/AppLaunchIntroScreen';
import { HomeWorkspaceScreen } from './src/screens/HomeWorkspaceScreen';
import { MarketplaceScreen } from './src/screens/MarketplaceScreen';
import { BuyerProfileSetupScreen } from './src/screens/BuyerProfileSetupScreen';
import { BuyerAccountSettingsScreen, BuyerBillingScreen, BuyerProfileScreen } from './src/screens/market/BuyerProfileScreens';
import { RecordSaleScreen } from './src/screens/RecordSaleScreen';
import { BusinessListScreen } from './src/screens/BusinessListScreen';
import { ChatInboxScreen, ChatThreadScreen } from './src/screens/ChatScreens';
import { MarketHomeScreen } from './src/screens/market/MarketHomeScreen';
import { ListingDetailScreen } from './src/screens/market/ListingDetailScreen';
import { TrackingConsentGate } from './src/screens/market/TrackingConsentGate';
import { SellerPageScreen } from './src/screens/market/SellerPageScreen';
import { OrderDetailScreen, OrderListScreen } from './src/screens/market/OrderScreens';
import { ListingEditorScreen, MyListingsScreen } from './src/screens/market/MyListingsScreen';
import { PayoutAccountScreen, PerksScreen } from './src/screens/market/PerksAndPayoutScreens';
import InvitationInboxScreen from './src/screens/InvitationInboxScreen';
import StorefrontScreen from './src/screens/StorefrontScreen';
import TeamInviteScreen from './src/screens/TeamInviteScreen';
import InvitationCodeScreen from './src/screens/InvitationCodeScreen';
import { rootStage } from './src/navigation/rootStage';
import { ConsentScreen } from './src/screens/ConsentScreen';
import { AgePolicyGateScreen } from './src/screens/AgePolicyGateScreen';
import { ParentConsentScreen } from './src/screens/ParentConsentScreen';
import { resolveServerIsUnder18 } from './src/ads/adConfig';
import { resolveBackAction } from './src/utils/hardwareBack';
import { PolicyScreen } from './src/screens/PolicyScreen';
import { DeliveryScreen } from './src/screens/market/DeliveryScreen';
import { InsightsScreen } from './src/screens/market/InsightsScreen';
import { MarketIntelScreen } from './src/screens/market/MarketIntelScreen';
import { CalculatorScreen } from './src/screens/CalculatorScreen';
import { AssistantScreen } from './src/screens/AssistantScreen';
import { VoiceDockProvider } from './src/components/VoiceDock';
import { AISettingsScreen } from './src/screens/AISettingsScreen';
import { LanguageSettingsScreen } from './src/screens/LanguageSettingsScreen';
import { LocaleProvider, useAppLocale } from './src/i18n';
import { setBandwidthForeground } from './src/services/bandwidth';
import { flush, listOps, resetOutbox } from './src/services/outbox';
import { countUnsynced } from './src/utils/outbox';

/** How often to retry while something is unsynced. Backoff inside the queue does the fine-grained timing. */
const OUTBOX_POLL_MS = 60_000;

/** Bump past backoff and send, scoped to one business. Never throws: a failed flush just retries. */
function flushOutbox(businessId?: string): Promise<unknown> {
  return flush(businessId).catch(() => undefined);
}
import { apiService, buyerScopeFor } from './src/services/api';
import { POW_TIMEOUT_CODE } from './src/utils/proofOfWork';
import { responseError } from './src/services/apiErrors';
import { getAppleCredential, getGoogleCredential, signOutGoogle } from './src/services/socialAuth';
import type { BusinessSetupFormData } from './src/types/design-system.types';
import type {
  AgePolicyFields,
  AgePolicyStatus,
  LoginCredentials,
  OAuthLoginData,
  SignupData,
  User,
} from './src/services/api';

const Stack = createNativeStackNavigator();

function TradeFairStatusBar() {
  const colors = useTradeFairColors();
  // React Native 0.88's generated `StatusBarProps` is `StatusBarPropsIOS &
  // StatusBarBaseProps` -- the Android-only tint props (`backgroundColor`,
  // `translucent`) are no longer in the type, so passing one is a type error,
  // not just a no-op. `barStyle` is what still applies.
  return <StatusBar barStyle={colors === darkColors ? 'light-content' : 'dark-content'} />;
}



function AppContent(): React.JSX.Element {
  const [isAuthenticated, setIsAuthenticated] = useState(false);
  const [agePolicyComplete, setAgePolicyComplete] = useState(false);
  // True only right after a DOB completion that lands a teen below their
  // country's consent age: the gate flow then continues to ParentConsent
  // (request now, verify later) instead of dropping them into the app.
  const [parentalConsentStep, setParentalConsentStep] = useState(false);
  // Unknown is treated as teen-safe until the server confirms the account's status.
  const [serverIsUnder18, setServerIsUnder18] = useState(true);
  const [isRestoringSession, setIsRestoringSession] = useState(true);
  const [hasCompletedLaunchIntro, setHasCompletedLaunchIntro] = useState(false);
  // Driven by the server's `is_phone_verified`, not by a local "we showed the
  // screen" flag, so a cold start lands here again until the number is confirmed.
  const [phoneVerified, setPhoneVerified] = useState(false);
  const [currentBusiness, setCurrentBusiness] = useState<{
    id: string;
    name: string;
  } | null>(null);
  const [buyerMode, setBuyerModeState] = useState(false);
  const [buyerUser, setBuyerUser] = useState<User | null>(null);
  const [showBuyerSetup, setShowBuyerSetup] = useState(false);
  const [showBuyerBusinessSetup, setShowBuyerBusinessSetup] = useState(false);
  const setBuyerMode = (value: boolean) => {
    setBuyerModeState(value);
    SecureStore.setItemAsync('tradefair_buyer_view', value ? '1' : '0').catch(() => {});
  };
  const [pendingBusiness, setPendingBusiness] = useState<{
    id: string;
    name: string;
  } | null>(null);

  // True when the person chose "Work at a business". Persisted, so restarting the
  // app before joining still opens the code screen.
  const [joinIntent, setJoinIntentState] = useState(false);
  const setJoinIntent = (value: boolean) => {
    setJoinIntentState(value);
    SecureStore.setItemAsync('tradefair_join_intent', value ? '1' : '0').catch(() => {});
  };

  // True when the person chose "Buy from businesses": they go to the marketplace, not business setup.
  const [buyerIntent, setBuyerIntentState] = useState(false);
  const setBuyerIntent = (value: boolean) => {
    setBuyerIntentState(value);
    SecureStore.setItemAsync('tradefair_buyer_intent', value ? '1' : '0').catch(() => {});
  };

  const [fontsLoaded, fontError] = useFonts({
    PlusJakartaSans_400Regular,
    PlusJakartaSans_600SemiBold,
    PlusJakartaSans_700Bold,
    // The Stitch faces: Rubik headlines/titles and Fira Code money/SKUs.
    // Loaded alongside Jakarta so a font failure still falls back to body text.
    Rubik_600SemiBold,
    Rubik_700Bold,
    FiraCode_500Medium,
  });

  // An owner or member signing in on a new phone (or restarting the app) already has a
  // business; without this they were sent to business setup again. A 403 only means the
  // account has no full access yet, which is the same as having no business.
  const loadBusiness = async (): Promise<{ id: string; name: string } | null> => {
    const res = await apiService.listMyBusinesses();
    if (res.success && res.data) {
      return res.data[0] ? { id: res.data[0].id, name: res.data[0].name } : null;
    }
    if (res.status === 403) return null;
    throw new Error(res.error || 'Could not load your business. Check your connection.');
  };

  // A plain string, so the effects below depend on the scope itself rather than on a user object that
  // is rebuilt on every render - the difference between a listener that re-subscribes once per sign-in
  // and one that re-subscribes 40 times a minute.
  const buyerScope = buyerUser ? buyerScopeFor(buyerUser.id) : null;

  const refreshAgePolicyStatus = async (justCompleted = false): Promise<AgePolicyStatus> => {
    const response = await apiService.getAgePolicyStatus();
    if (response.success && response.data) {
      const needsParentStep =
        justCompleted &&
        Boolean(response.data.needs_parental_consent) &&
        !response.data.parental_consent_verified;
      setParentalConsentStep(needsParentStep);
      setAgePolicyComplete(response.data.complete && !needsParentStep);
      setServerIsUnder18(response.data.is_under_18);
      return response.data;
    }
    setParentalConsentStep(false);
    setAgePolicyComplete(false);
    setServerIsUnder18(true);
    return { complete: false, is_under_18: true };
  };

  // Lock-screen state. `lockDue` is decided once per launch from what the device remembers;
  // `offlineSession` marks a session that was opened by the stored verifier rather than by the server,
  // which is the difference between showing a stale-data notice and pretending everything is live.
  const [lockDue, setLockDue] = useState(false);
  const [offlineSession, setOfflineSession] = useState(false);

  // Foreground-only rule for bandwidth sharing: React Navigation cannot stop the service, so the
  // app state does. Backgrounding the app calls provider.stop() immediately.
  useEffect(() => {
    const sync = () => setBandwidthForeground(AppState.currentState === 'active');
    const sub = AppState.addEventListener('change', (state) => {
      setBandwidthForeground(state === 'active');
      // Coming back to the app is the moment a trader expects their sales to have gone up already.
      if (state === 'active') {
        flushOutbox(currentBusiness?.id);
        if (buyerScope) flushOutbox(buyerScope);
      }
    });
    sync();
    return () => sub.remove();
  }, [currentBusiness?.id, buyerScope]);

  // The outbox holds two kinds of entry under two different owners: a shop's own writes are scoped
  // to its business id, a buyer's orders to the account. Both must be drained, or a queued order is
  // unreachable forever; neither may be drained under the wrong session.
  useEffect(() => {
    apiService.setActor(buyerUser);
  }, [buyerUser]);

  useEffect(() => {
    // 'buyer:anonymous' is drained alongside the real scope: if a purchase was queued in the window
    // before the session user was known, it must not be stranded under a key nobody reads.
    const scopes = [currentBusiness?.id, buyerScope, buyerScope ? 'buyer:anonymous' : null].filter(Boolean) as string[];
    if (!scopes.length) return undefined;
    scopes.forEach(flushOutbox);
    const timer = setInterval(() => {
      Promise.all(scopes.map((scope) => listOps(scope))).then((lists) => {
        if (lists.some((ops) => countUnsynced(ops).pending > 0)) scopes.forEach(flushOutbox);
      });
    }, OUTBOX_POLL_MS);
    return () => clearInterval(timer);
  }, [currentBusiness?.id, buyerScope]);

  useEffect(() => {
    let mounted = true;
    (async () => {
      const launchPath = await decideEntryPath();
      const [restoredUser, intent, buyerView, buyer] = await Promise.all([
        launchPath === 'quick-unlock'
          ? Promise.resolve(null)
          : apiService.restoreSession({ requirePasswordUnlock: true }).catch(() => null),
        SecureStore.getItemAsync('tradefair_join_intent').catch(() => null),
        SecureStore.getItemAsync('tradefair_buyer_view').catch(() => null),
        SecureStore.getItemAsync('tradefair_buyer_intent').catch(() => null),
      ]);
      setBuyerModeState(buyerView === '1');
      setJoinIntentState(intent === '1');
      setBuyerIntentState(buyer === '1');
      if (!mounted) {
        return;
      }
      setBuyerUser(restoredUser);
      if (restoredUser) await refreshAgePolicyStatus();
      const business =
        restoredUser !== null ? await loadBusiness().catch(() => null) : null;
      if (!mounted) {
        return;
      }
      if (business) {
        setCurrentBusiness(business);
        setJoinIntentState(false);
      }
      setIsAuthenticated(restoredUser !== null);
      setPhoneVerified(restoredUser !== null && restoredUser.is_phone_verified === true);
      await applyLaunchLock(restoredUser, business);
      setIsRestoringSession(false);
    })();
    return () => {
      mounted = false;
    };
  }, []);

  useEffect(() => {
    let mounted = true;
    apiService.setSessionExpiredHandler(() => {
      if (!isAuthenticated) return;
      setSyncScope(null);
      setOfflineSession(false);
      void decideEntryPath().then(async (path) => {
        if (!mounted) return;
        setIsAuthenticated(false);
        if (path === 'quick-unlock') {
          setLockDue(true);
          return;
        }
        setLockDue(false);
        await apiService.logout();
        await clearLock();
        if (!mounted) return;
        setBuyerUser(null);
        setCurrentBusiness(null);
      });
    });
    return () => {
      mounted = false;
      apiService.setSessionExpiredHandler(null);
    };
  }, [isAuthenticated]);

  /**
   * Decide what this launch looks like, and enforce the twenty-day rule.
   *
   * Order matters. `touchLastOpened` records this launch *before* the window is measured, otherwise the
   * timestamp being compared is the previous launch's and the count drifts by a day each time the app is
   * opened. Then an expired session is discarded on the spot — tokens and the offline verifier, never the
   * unsynced queue — and only then is it decided whether a returning trader should see the lock screen.
   */
  const applyLaunchLock = async (
    restoredUser: { id: string; full_name: string; phone: string | null; is_phone_verified: boolean } | null,
    business: { id: string; name: string } | null,
  ) => {
    const path = await decideEntryPath();
    if (path === 'expired') {
      // Twenty days of silence: full logout. The queue survives this on purpose; a person's unsynced
      // sales are not session state.
      setSyncScope(null);
      await apiService.logout();
      await clearLock();
      setLockDue(false);
      setOfflineSession(false);
      return;
    }
    await touchLastOpened();
    if (restoredUser) {
      setSyncScope({ userId: restoredUser.id, businessId: business?.id ?? null });
      setLockDue(false);
      return;
    }
    // No live session. A device that remembers a recent trader gets the lock screen; nobody else is
    // changed, so a first run still lands on the marketplace preview as before.
    const identity = path === 'quick-unlock' ? await readIdentity() : null;
    setLockDue(identity !== null);
  };

  /**
   * Unlock with the stored verifier. Tries the server first: if a session is still valid, that is the
   * real thing and this is just the password gate. With no answer, the app opens on what the device
   * holds and says so, rather than pretending the data is live.
   */
  const handleOfflineUnlock = async (password: string, locallyVerified: boolean): Promise<{ ok: boolean; error?: string }> => {
    const identity = await readIdentity();
    if (!identity) return { ok: false, error: 'This device no longer has a saved account. Sign in to continue.' };
    const fresh = locallyVerified ? await apiService.restoreSession().catch(() => null) : null;
    if (fresh) {
      await refreshAgePolicyStatus();
      setBuyerUser(fresh);
      setIsAuthenticated(true);
      setPhoneVerified(fresh.is_phone_verified === true);
      setOfflineSession(false);
      const business = await loadBusiness().catch(() => null);
      setCurrentBusiness(business);
      setSyncScope({ userId: fresh.id, businessId: business?.id ?? null });
      await patchIdentity({ businessId: business?.id, businessName: business?.name });
      setLockDue(false);
      return { ok: true };
    }

    const identifierType = identity.phone.includes('@') ? 'email' : 'phone';
    const relogin = await apiService.login({
      identifier: identity.phone,
      identifierType,
      countryCode: identity.countryCode,
      password,
    });
    if (relogin.success && relogin.data) {
      const user = relogin.data.user;
      await refreshAgePolicyStatus();
      setBuyerUser(user);
      setIsAuthenticated(true);
      setPhoneVerified(user.is_phone_verified === true);
      setOfflineSession(false);
      const business = await loadBusiness().catch(() => null);
      setCurrentBusiness(business);
      setSyncScope({ userId: user.id, businessId: business?.id ?? null });
      await rememberSession({
        fullName: user.full_name,
        phone: user.phone ?? identity.phone,
        countryCode: identity.countryCode,
        userId: user.id,
        businessId: business?.id,
        businessName: business?.name,
        phoneVerified: user.is_phone_verified,
        password,
      });
      setLockDue(false);
      return { ok: true };
    }
    if (relogin.status !== undefined && relogin.status < 500) {
      if (relogin.status === 401) await forgetVerifier();
      return { ok: false, error: relogin.error ?? 'The server did not accept that password. Try again or sign in.' };
    }

    if (!locallyVerified) {
      return { ok: false, error: 'Connect to the internet so TradeFair can verify this password.' };
    }
    const local = offlineUserFromIdentity(identity);
    setOfflineSession(true);
    setBuyerUser(local as never);
    setIsAuthenticated(true);
    setPhoneVerified(local.is_phone_verified);
    if (identity.businessId && identity.businessName) {
      setCurrentBusiness({ id: identity.businessId, name: identity.businessName });
    }
    setLockDue(false);
    return { ok: true };
  };

  const handleLogin = async (credentials: LoginCredentials) => {
    const response = await apiService.login(credentials);
    if (response.success && response.data) {
      await refreshAgePolicyStatus();
      setBuyerUser(response.data.user);
      // The queue belongs to this account from now on, and the device gets a fresh verifier: the password
      // that just worked at the server is the one worth checking offline.
      setSyncScope({ userId: response.data.user.id, businessId: null });
      if (credentials.password) {
        await rememberSession({
          fullName: response.data.user.full_name,
          phone: response.data.user.phone ?? credentials.identifier,
          countryCode: credentials.countryCode ?? '234',
          userId: response.data.user.id,
          phoneVerified: response.data.user.is_phone_verified,
          password: credentials.password,
        });
      }
      setLockDue(false);
      setOfflineSession(false);
      // A new employee is shown the code screen first; everyone else resumes their business.
      const business = joinIntent ? null : await loadBusiness().catch(() => null);
      if (business) setCurrentBusiness(business);
      setSyncScope({ userId: response.data.user.id, businessId: business?.id ?? null });
      // The shop name is what the mockup shows on the lock screen, and the business id is what the queue
      // is scoped by, so both are attached here rather than waiting for the next sign-in.
      await patchIdentity({ businessId: business?.id, businessName: business?.name });
      setIsAuthenticated(true);
      setPhoneVerified(response.data.user.is_phone_verified === true);
    } else {
      // This device could not finish its security check in time. The password was never judged, so the
      // stored verifier stays and the screen offers a retry.
      if (response.code === POW_TIMEOUT_CODE) throw responseError(response, 'Login failed');
      // The server said no. Whatever this device remembered about that password is now wrong, so it goes:
      // keeping it would let someone open the app offline with a password the account no longer uses.
      await forgetVerifier();
      // Keep the server's code (invalid_password, account_locked) so the screen can show the right message.
      const detailCode = (response.detail as { code?: string } | undefined)?.code;
      throw Object.assign(new Error(response.error || 'Login failed'), { code: detailCode });
    }
  };

  const finishSocialLogin = async (
    credential: OAuthLoginData | null,
    policy?: AgePolicyFields,
  ) => {
    if (!credential) return; // The person closed the sheet.
    const response = await apiService.oauthLogin(policy ? { ...credential, ...policy } : credential);
    if (!response.success || !response.data) {
      throw new Error(response.error || 'Sign-in failed');
    }
    const user = response.data.user;
    await refreshAgePolicyStatus();
    // There is no password to verify offline, and another trader's lock must not carry over.
    await clearLock();
    setBuyerUser(user);
    setSyncScope({ userId: user.id, businessId: null });
    const business = joinIntent ? null : await loadBusiness().catch(() => null);
    if (business) setCurrentBusiness(business);
    setSyncScope({ userId: user.id, businessId: business?.id ?? null });
    setLockDue(false);
    setOfflineSession(false);
    setIsAuthenticated(true);
    setPhoneVerified(user.is_phone_verified === true);
  };

  const handleGoogleLogin = async () => finishSocialLogin(await getGoogleCredential());
  const handleAppleLogin = async () => finishSocialLogin(await getAppleCredential());
  const handleGoogleSignup = async (policy: AgePolicyFields) =>
    finishSocialLogin(await getGoogleCredential(), policy);
  const handleAppleSignup = async (policy: AgePolicyFields) =>
    finishSocialLogin(await getAppleCredential(), policy);

  const handleSignup = async (data: SignupData) => {
    const response = await apiService.signup(data);
    if (response.success && response.data) {
      // Registration cannot succeed without all policy fields; this is the server's derived age.
      setAgePolicyComplete(true);
      // Fail-closed ad treatment: unknown age ⇒ teen-safe (non-personalised) ads.
      setServerIsUnder18(resolveServerIsUnder18(response.data.user));
      setBuyerUser(response.data.user);
      if (buyerMode) setShowBuyerSetup(true);
      setIsAuthenticated(true);
      setPhoneVerified(response.data.user.is_phone_verified === true);
    } else {
      throw responseError(response, 'Signup failed');
    }
  };

  const handleAgePolicyComplete = async (fields: AgePolicyFields) => {
    const response = await apiService.setAgePolicy(fields);
    if (!response.success) {
      throw new Error(response.error || 'Could not save your age and policy choices.');
    }
    const status = await refreshAgePolicyStatus(true);
    if (!status.complete) {
      throw new Error('Age details are still unconfirmed. Please try again or contact support.');
    }
  };

  const handleForgotPassword = async (identifier: string, identifierType: 'phone' | 'email', countryCode?: string) => {
    const response = await apiService.requestPasswordReset(identifier, identifierType, countryCode);
    if (!response.success) {
      throw new Error(response.error || 'Could not send reset link. Please try again.');
    }
  };

  const handleConfirmReset = async (
    identifier: string,
    identifierType: 'phone' | 'email',
    code: string,
    newPassword: string,
    countryCode?: string,
  ) => {
    const response = await apiService.confirmPasswordReset(
      identifier, identifierType, code, newPassword, countryCode,
    );
    if (!response.success) {
      throw new Error(response.error || 'Could not reset the password.');
    }
  };

  const handleBusinessSetupContinue = async (data: BusinessSetupFormData) => {
    const response = await apiService.createBusinessProfile(data);
    if (response.success && response.data) {
      setPendingBusiness({
        id: response.data.id,
        name: response.data.name,
      });
    } else {
      throw new Error(response.error || 'Failed to create business profile');
    }
  };

  const handleBusinessSetupComplete = () => {
    if (pendingBusiness) {
      setCurrentBusiness(pendingBusiness);
      setPendingBusiness(null);
      setBuyerMode(false);
      setShowBuyerBusinessSetup(false);
    }
  };

  const handleBusinessSetupSkip = () => {
    Alert.alert(
      'Skip business setup?',
      'You can add your business details later from your profile.',
      [
        { text: 'Keep setting up', style: 'cancel' },
        {
          text: 'Skip for now',
          onPress: () => setBuyerMode(true),
        },
      ]
    );
  };

  const openMerchantWorkspace = async () => {
    const result = await apiService.listMyBusinesses();
    if (!result.success) {
      Alert.alert('Could not open business workspace', result.error ?? 'Please try again.');
      return;
    }
    const business = result.data?.[0];
    if (business) {
      setCurrentBusiness({ id: business.id, name: business.name });
      setBuyerMode(false);
    } else setShowBuyerBusinessSetup(true);
  };

  const openBuyerMarketplace = () => {
    setCurrentBusiness(null);
    setBuyerMode(true);
  };

  const handleJoinedBusiness = (business: { id: string; name: string }) => {
    setCurrentBusiness(business);
    setJoinIntent(false);
  };

  const handleLogout = async () => {
    // Drop the in-memory queue mirror before anything else. The entries stay on the device for the
    // trader who recorded them, but this session must not be able to send them.
    setSyncScope(null);
    await resetOutbox();
    // "Sign out only if someone else will use this phone" (mockup 7c): the next person gets the normal
    // login, and they still cannot reach the previous trader's queued entries, which are tagged and kept.
    await clearLock();
    setLockDue(false);
    setOfflineSession(false);
    await apiService.logout();
    await signOutGoogle();
    setIsAuthenticated(false);
    setAgePolicyComplete(false);
    setServerIsUnder18(true);
    setPhoneVerified(false);
    setCurrentBusiness(null);
    setJoinIntent(false);
    setBuyerMode(false);
    setShowBuyerBusinessSetup(false);
    setShowBuyerSetup(false);
    setBuyerUser(null);
    setBuyerIntent(false);
  };

  const handlePhoneLinked = () => {
    setPhoneVerified(true);
    // The tier flips server-side with the verification, so re-read the profile
    // rather than guessing what the session can now do.
    apiService
      .restoreSession()
      .then((fresh) => {
        if (fresh) {
          setBuyerUser(fresh);
        }
      })
      .catch(() => {});
  };

  // "Already have an account? Sign in" on the verification gate: sign out, then
  // land on Login instead of the marketplace preview the signed-out stage opens
  // with. The container has to be mounted and its screens registered before
  // navigate() does anything, hence the bounded retry.
  const navRef = useRef<NavigationContainerRef<ParamListBase> | null>(null);
  const [openLoginAfterSignOut, setOpenLoginAfterSignOut] = useState(false);

  // Android hardware back, listened to app-wide: navigate back when there
  // is somewhere to go; at a root screen require a second press within
  // the window before exiting (one accidental press never dumps the user
  // out). Screen-level handlers (preview close, search exit) and Modal
  // onRequestClose register later and therefore win over this one.
  // iOS has no hardware button — its swipe-back gesture is already on.
  const lastRootBackPressAt = useRef<number | null>(null);
  useEffect(() => {
    const subscription = BackHandler.addEventListener('hardwareBackPress', () => {
      const nav = navRef.current;
      const { action, lastRootPressAt } = resolveBackAction({
        canGoBack: Boolean(nav?.canGoBack()),
        now: Date.now(),
        lastRootPressAt: lastRootBackPressAt.current,
      });
      lastRootBackPressAt.current = lastRootPressAt;
      if (action === 'go_back') {
        nav?.goBack();
        return true;
      }
      if (action === 'confirm_exit') {
        if (Platform.OS === 'android') {
          ToastAndroid.show('Press back again to exit', ToastAndroid.SHORT);
        }
        return true;
      }
      return false;
    });
    return () => subscription.remove();
  }, []);

  const handleSignInInstead = async () => {
    setOpenLoginAfterSignOut(true);
    await handleLogout();
  };

  useEffect(() => {
    if (!openLoginAfterSignOut || isAuthenticated) {
      return;
    }
    let attempts = 0;
    let timer: ReturnType<typeof setTimeout>;
    const tryNavigate = () => {
      const nav = navRef.current;
      if (nav?.isReady()) {
        if (nav.getCurrentRoute()?.name === 'Login') {
          setOpenLoginAfterSignOut(false);
          return;
        }
        nav.navigate('Login');
      }
      attempts += 1;
      if (attempts < 20) {
        timer = setTimeout(tryNavigate, 50);
      } else {
        setOpenLoginAfterSignOut(false);
      }
    };
    timer = setTimeout(tryNavigate, 0);
    return () => clearTimeout(timer);
  }, [openLoginAfterSignOut, isAuthenticated]);

  // Block only while fonts are still loading (fall back to system font on error)
  const isLoading =
    isRestoringSession || (!fontsLoaded && !fontError);

  if (isLoading) {
    return (
      <View style={styles.loadingScreen}>
        <ActivityIndicator size="large" color="#005641" />
      </View>
    );
  }

  if (!hasCompletedLaunchIntro) {
    return (
      <SafeAreaProvider>
        <TradeFairStatusBar />
        <AppLaunchIntroScreen onDone={() => setHasCompletedLaunchIntro(true)} />
      </SafeAreaProvider>
    );
  }

  if (isAuthenticated && !agePolicyComplete) {
    return (
      <SafeAreaProvider>
        <TradeFairStatusBar />
        <NavigationContainer>
          <Stack.Navigator
            key={parentalConsentStep ? 'parental-consent-step' : 'age-policy-step'}
            screenOptions={{
              headerShown: false,
              gestureEnabled: true,
              animation: 'slide_from_right',
            }}
          >
            {parentalConsentStep ? (
              <Stack.Screen name="ParentConsent">
                {(props) => (
                  <ParentConsentScreen
                    {...props}
                    onDone={() => {
                      setParentalConsentStep(false);
                      setAgePolicyComplete(true);
                    }}
                  />
                )}
              </Stack.Screen>
            ) : (
              <Stack.Screen name="AgePolicy">
                {(props) => (
                  <AgePolicyGateScreen
                    {...props}
                    onComplete={handleAgePolicyComplete}
                    onLogout={handleLogout}
                  />
                )}
              </Stack.Screen>
            )}
            <Stack.Screen name="Policy" component={PolicyScreen as never} />
          </Stack.Navigator>
        </NavigationContainer>
      </SafeAreaProvider>
    );
  }

  const baseStage = rootStage({
    isAuthenticated,
    hasBusiness: currentBusiness !== null,
    joinIntent,
    phoneVerified,
    buyerIntent,
  });

  // A buyer who was told the marketplace is their destination gets the real market
  // screens, not the legacy preview; the preview and the profile step stay registered
  // for accounts that entered buyer mode before that choice was persisted.
  const stage = isAuthenticated && buyerMode && !currentBusiness && !joinIntent && !showBuyerBusinessSetup
    ? (showBuyerSetup ? 'buyerSetup' : baseStage === 'shopping' ? 'shopping' : 'buyer') : baseStage;

  // baseStage, not stage: the buyer-mode override must not let someone reach the
  // marketplace or the buyer profile with an unverified number. The code-joining
  // exemption already lives inside rootStage, so employees still skip this gate.
  if (baseStage === 'verifying') {
    return (
      <SafeAreaProvider>
        <TradeFairStatusBar />
        <LinkPhoneScreen
          onLinked={handlePhoneLinked}
          onLogout={handleLogout}
          onSignIn={handleSignInInstead}
          initialPhone={buyerUser?.phone}
        />
      </SafeAreaProvider>
    );
  }

  // Screens shared by the buyer-only area and the business workspace.
  const marketScreens = (onLogout?: () => void) => [
    <Stack.Screen key="MarketHome" name="MarketHome">
      {(props) => (
        <MarketHomeScreen
          {...props}
          onLogout={onLogout}
          serverIsUnder18={serverIsUnder18}
        />
      )}
    </Stack.Screen>,
    <Stack.Screen key="ListingDetail" name="ListingDetail" component={ListingDetailScreen as never} />,
    <Stack.Screen key="SellerPage" name="SellerPage" component={SellerPageScreen as never} />,
    <Stack.Screen key="MyOrders" name="MyOrders">
      {(props) => <OrderListScreen {...props} />}
    </Stack.Screen>,
    <Stack.Screen key="OrderDetail" name="OrderDetail" component={OrderDetailScreen as never} />,
    <Stack.Screen key="Messages" name="Messages" component={ChatInboxScreen} />,
    <Stack.Screen key="ChatThread" name="ChatThread" component={ChatThreadScreen as never} />,
    <Stack.Screen key="LanguageSettings" name="LanguageSettings" component={LanguageSettingsScreen as never} />,
    <Stack.Screen key="AISettings" name="AISettings" component={AISettingsScreen as never} />,
    <Stack.Screen key="BuyerProfile" name="BuyerProfile">
      {(props) => <BuyerProfileScreen {...props} user={buyerUser} onUserChange={setBuyerUser} />}
    </Stack.Screen>,
    <Stack.Screen key="BuyerAccountSettings" name="BuyerAccountSettings">
      {(props) => <BuyerAccountSettingsScreen {...props} user={buyerUser}
        onOpenAISettings={() => props.navigation.navigate('AISettings')}
        onOpenLanguage={() => props.navigation.navigate('LanguageSettings')}
        onSignOut={onLogout} />}
    </Stack.Screen>,
    <Stack.Screen key="BuyerBilling" name="BuyerBilling" component={BuyerBillingScreen as never} />,
    <Stack.Screen key="ForgotPassword" name="ForgotPassword">
      {(props) => <ForgotPasswordScreen {...props} onForgotPassword={handleForgotPassword} onConfirmReset={handleConfirmReset} />}
    </Stack.Screen>,
    <Stack.Screen key="ParentConsent" name="ParentConsent" component={ParentConsentScreen as never} />,
  ];

  return (
    <SafeAreaProvider>
      <TradeFairStatusBar />
      <NavigationContainer ref={navRef}>
        <Stack.Navigator
          screenOptions={{
            headerShown: false,
            gestureEnabled: true,
            animation: 'slide_from_right',
          }}
        >
          {stage === 'signedOut' ? (
            <>
              {lockDue ? (
                /* First child, so it is the initial route: a signed-out trader on a recognised device
                   types a password before the app shows them anything. The rest of the stack stays
                   registered, because "Not you?" and "Forgot password?" both leave it. */
                <Stack.Screen name="QuickUnlock">
                  {() => <QuickUnlockScreen onUnlocked={handleOfflineUnlock} />}
                </Stack.Screen>
              ) : null}
              <Stack.Screen name="Marketplace">
                {(props) => <MarketplaceScreen {...props} onBuyerSelected={() => setBuyerMode(true)} />}
              </Stack.Screen>
              {/* The signed-out browser shows real public listings; tapping one opens
                  its detail (buying/chatting there is what prompts sign-in). */}
              <Stack.Screen name="ListingDetail" component={ListingDetailScreen as never} />
              <Stack.Screen name="LanguageSettings" component={LanguageSettingsScreen as never} />
              <Stack.Screen name="RoleSelection">
                {(props) => (
                  <RoleSelectionScreen
                    {...props}
                    onRoleSelected={(role) => {
                      setJoinIntent(role === 'employee');
                      setBuyerMode(role === 'buyer');
                      setBuyerIntent(role === 'buyer');
                    }}
                  />
                )}
              </Stack.Screen>
              <Stack.Screen name="Login">
                {(props) => (
                  <LoginScreen
                    {...props}
                    role="business"
                    onLogin={handleLogin}
                    onGoogleLogin={handleGoogleLogin}
                    onAppleLogin={handleAppleLogin}
                  />
                )}
              </Stack.Screen>
              <Stack.Screen name="Signup">
                {(props) => (
                  <SignupScreen
                    {...props}
                    role="business"
                    onSignup={handleSignup}
                    onGoogleSignup={handleGoogleSignup}
                    onAppleSignup={handleAppleSignup}
                  />
                )}
              </Stack.Screen>
              <Stack.Screen name="ForgotPassword">
                {(props) => (
                  <ForgotPasswordScreen
                    {...props}
                    onForgotPassword={handleForgotPassword}
                    onConfirmReset={handleConfirmReset}
                  />
                )}
              </Stack.Screen>
              <Stack.Screen name="BuyerLogin">
                {(props) => (
                  <LoginScreen
                    {...props}
                    role="buyer"
                    onLogin={handleLogin}
                    onGoogleLogin={handleGoogleLogin}
                    onAppleLogin={handleAppleLogin}
                  />
                )}
              </Stack.Screen>
              <Stack.Screen name="BuyerSignup">
                {(props) => (
                  <SignupScreen
                    {...props}
                    role="buyer"
                    onSignup={handleSignup}
                    onGoogleSignup={handleGoogleSignup}
                    onAppleSignup={handleAppleSignup}
                  />
                )}
              </Stack.Screen>
              <Stack.Screen name="Policy" component={PolicyScreen as never} />
            </>
          ) : stage === 'buyerSetup' ? (
            <Stack.Screen name="BuyerProfileSetup">
              {() => <BuyerProfileSetupScreen user={buyerUser} onComplete={() => setShowBuyerSetup(false)}
                onNameChange={name => setBuyerUser(prev => prev ? { ...prev, full_name: name } : prev)}
                onBusiness={() => { setShowBuyerSetup(false); openMerchantWorkspace(); }} />}
            </Stack.Screen>
          ) : stage === 'buyer' ? (
            <>
              <Stack.Screen name="BuyerMarket">
                {(props) => <MarketplaceScreen {...props} buyer user={buyerUser} onLogout={handleLogout} onBusiness={openMerchantWorkspace} onEditProfile={() => setShowBuyerSetup(true)} />}
              </Stack.Screen>
              <Stack.Screen name="LanguageSettings" component={LanguageSettingsScreen as never} />
              <Stack.Screen name="AISettings" component={AISettingsScreen as never} />
              <Stack.Screen name="Assistant" component={AssistantScreen as never} />
              <Stack.Screen name="BuyerProfile">
                {(props) => <BuyerProfileScreen {...props} user={buyerUser} onUserChange={setBuyerUser} />}
              </Stack.Screen>
              <Stack.Screen name="BuyerAccountSettings">
                {(props) => <BuyerAccountSettingsScreen {...props} user={buyerUser}
                  onOpenAISettings={() => props.navigation.navigate('AISettings')}
                  onOpenLanguage={() => props.navigation.navigate('LanguageSettings')}
                  onSignOut={handleLogout} />}
              </Stack.Screen>
              <Stack.Screen name="BuyerBilling" component={BuyerBillingScreen as never} />
              <Stack.Screen name="ForgotPassword">
                {(props) => <ForgotPasswordScreen {...props} onForgotPassword={handleForgotPassword} onConfirmReset={handleConfirmReset} />}
              </Stack.Screen>
              <Stack.Screen name="ParentConsent" component={ParentConsentScreen as never} />
              <Stack.Screen name="ListingDetail" component={ListingDetailScreen as never} />
              <Stack.Screen name="OrderDetail" component={OrderDetailScreen as never} />
              <Stack.Screen name="SellerPage" component={SellerPageScreen as never} />
              <Stack.Screen name="Messages" component={ChatInboxScreen} />
              <Stack.Screen name="ChatThread" component={ChatThreadScreen as never} />
              <Stack.Screen name="MyOrders">
                {(props) => <OrderListScreen {...props} />}
              </Stack.Screen>
            </>
          ) : stage === 'joining' ? (
            <Stack.Screen name="InvitationCode">
              {() => (
                <InvitationCodeScreen onJoined={handleJoinedBusiness} onLogout={handleLogout} />
              )}
            </Stack.Screen>
          ) : stage === 'shopping' ? (
            <>{marketScreens(handleLogout)}</>
          ) : stage === 'setup' ? (
            <Stack.Screen name="BusinessSetup">
              {(props) => (
                <BusinessSetupScreen
                  {...props}
                  country={buyerUser?.country_code ?? 'NG'}
                  onContinue={handleBusinessSetupContinue}
                  onComplete={handleBusinessSetupComplete}
                  onSkip={buyerMode ? () => setShowBuyerBusinessSetup(false) : handleBusinessSetupSkip}
                />
              )}
            </Stack.Screen>
          ) : currentBusiness ? (
            <>
              <Stack.Screen name="Home">
                {(props) => (
                  <HomeWorkspaceScreen
                    {...props}
                    businessName={currentBusiness.name}
                    businessId={currentBusiness.id}
                  />
                )}
              </Stack.Screen>
              <Stack.Screen name="Assistant">
                {(props) => <AssistantScreen {...props} businessId={currentBusiness.id} />}
              </Stack.Screen>
              <Stack.Screen name="WorkspaceMarket">
                {(props) => <MarketplaceScreen {...props} workspace onLogout={handleLogout} onBuyerMode={openBuyerMarketplace} />}
              </Stack.Screen>
              <Stack.Screen name="RecordSale">
                {(props) => <RecordSaleScreen {...props} businessId={currentBusiness.id} />}
              </Stack.Screen>
              <Stack.Screen name="Inventory">
                {(props) => (
                  <BusinessListScreen {...props} businessId={currentBusiness.id} kind="inventory" />
                )}
              </Stack.Screen>
              {marketScreens()}
              <Stack.Screen name="Perks" component={PerksScreen as never} />
              <Stack.Screen name="Consent" component={ConsentScreen as never} />
              <Stack.Screen name="Insights">
                {(props) => <InsightsScreen {...props} businessId={currentBusiness.id} />}
              </Stack.Screen>
              <Stack.Screen name="MarketIntel">
                {(props) => <MarketIntelScreen {...props} businessId={currentBusiness.id} />}
              </Stack.Screen>
              <Stack.Screen name="Calculator" component={CalculatorScreen as never} />
              <Stack.Screen name="Delivery">
                {({
                  navigation,
                  params,
                }: {
                  navigation: NavigationProp<any>;
                  params?: { orderId?: string; orderTotalMinor?: number };
                }) => (
                  <DeliveryScreen
                    navigation={navigation}
                    businessId={currentBusiness.id}
                    orderId={params?.orderId}
                    orderTotalMinor={params?.orderTotalMinor ?? 0}
                  />
                )}
              </Stack.Screen>
              <Stack.Screen name="PayoutAccount">
                {(props) => <PayoutAccountScreen {...props} businessId={currentBusiness.id} />}
              </Stack.Screen>
              <Stack.Screen name="SellerOrders">
                {(props) => <OrderListScreen {...props} businessId={currentBusiness.id} />}
              </Stack.Screen>
              <Stack.Screen name="MyListings">
                {(props) => <MyListingsScreen {...props} businessId={currentBusiness.id} />}
              </Stack.Screen>
              <Stack.Screen name="ListingEditor">
                {(props) => <ListingEditorScreen navigation={props.navigation} route={props.route as never} businessId={currentBusiness.id} />}
              </Stack.Screen>
              <Stack.Screen name="DebtBook">
                {(props) => (
                  <BusinessListScreen {...props} businessId={currentBusiness.id} kind="debts" />
                )}
              </Stack.Screen>
              <Stack.Screen name="Invitations">
                {(props) => (
                  <InvitationInboxScreen {...props} onAccepted={handleJoinedBusiness} />
                )}
              </Stack.Screen>
              <Stack.Screen name="Storefront">
                {(props) => (
                  <StorefrontScreen
                    {...props}
                    businessId={currentBusiness.id}
                    onBack={() => props.navigation.goBack()}
                  />
                )}
              </Stack.Screen>
              <Stack.Screen name="TeamInvite">
                {(props) => (
                  <TeamInviteScreen
                    {...props}
                    businessId={currentBusiness.id}
                    onBack={() => props.navigation.goBack()}
                  />
                )}
              </Stack.Screen>
            </>
          ) : null}
        </Stack.Navigator>
      </NavigationContainer>
      <TrackingConsentGate />
    </SafeAreaProvider>
  );
}

function LocaleDirectionRoot(): React.JSX.Element {
  const { isRTL } = useAppLocale();
  return <View style={[styles.appLocaleRoot, { direction: isRTL ? 'rtl' : 'ltr' }]}><AppContent /></View>;
}

export default function App(): React.JSX.Element {
  return (
    <ThemePreferenceProvider>
      <LocaleProvider><VoiceDockProvider><LocaleDirectionRoot /></VoiceDockProvider></LocaleProvider>
      <MazeChallengeHost />
      <StepUpHost />
    </ThemePreferenceProvider>
  );
}

const styles = StyleSheet.create({
  appLocaleRoot: { flex: 1 },
  loadingScreen: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: '#F5F8F3',
  },
});

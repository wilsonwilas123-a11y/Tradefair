/**
 * TradeFair Mobile App Entry Point
 */

import React, { useRef, useState, useEffect } from 'react';
import { NavigationContainer } from '@react-navigation/native';
import type { NavigationContainerRef, ParamListBase } from '@react-navigation/native';
import { createNativeStackNavigator } from '@react-navigation/native-stack';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import { ActivityIndicator, Alert, StatusBar, StyleSheet, View } from 'react-native';
import { darkColors, useTradeFairColors } from './src/theme';
import { useFonts } from 'expo-font';
import * as SecureStore from 'expo-secure-store';
import {
  PlusJakartaSans_400Regular,
  PlusJakartaSans_600SemiBold,
  PlusJakartaSans_700Bold,
} from '@expo-google-fonts/plus-jakarta-sans';
import { BusinessSetupScreen } from './src/screens/BusinessSetupScreen';
import { default as RoleSelectionScreen } from './src/screens/RoleSelectionScreen';
import { LinkPhoneScreen } from './src/screens/auth';
import { LoginScreen } from './src/screens/auth';
import { SignupScreen } from './src/screens/auth';
import { ForgotPasswordScreen } from './src/screens/auth';
import { VerificationScreen } from './src/screens/auth';
import { AppLaunchIntroScreen } from './src/screens/AppLaunchIntroScreen';
import { HomeWorkspaceScreen } from './src/screens/HomeWorkspaceScreen';
import { MarketplaceScreen } from './src/screens/MarketplaceScreen';
import { BuyerProfileSetupScreen } from './src/screens/BuyerProfileSetupScreen';
import { RecordSaleScreen } from './src/screens/RecordSaleScreen';
import { BusinessListScreen } from './src/screens/BusinessListScreen';
import InvitationInboxScreen from './src/screens/InvitationInboxScreen';
import StorefrontScreen from './src/screens/StorefrontScreen';
import TeamInviteScreen from './src/screens/TeamInviteScreen';
import InvitationCodeScreen from './src/screens/InvitationCodeScreen';
import { rootStage } from './src/navigation/rootStage';
import { apiService } from './src/services/api';
import type { BusinessSetupFormData } from './src/types/design-system.types';
import type { LoginCredentials, SignupData, User } from './src/services/api';

const Stack = createNativeStackNavigator();

function TradeFairStatusBar() {
  const colors = useTradeFairColors();
  // React Native 0.88's generated `StatusBarProps` is `StatusBarPropsIOS &
  // StatusBarBaseProps` -- the Android-only tint props (`backgroundColor`,
  // `translucent`) are no longer in the type, so passing one is a type error,
  // not just a no-op. `barStyle` is what still applies.
  return <StatusBar barStyle={colors === darkColors ? 'light-content' : 'dark-content'} />;
}

function App(): React.JSX.Element {
  const [isAuthenticated, setIsAuthenticated] = useState(false);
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

  const [fontsLoaded, fontError] = useFonts({
    PlusJakartaSans_400Regular,
    PlusJakartaSans_600SemiBold,
    PlusJakartaSans_700Bold,
  });

  useEffect(() => {
    let mounted = true;
    Promise.all([
      apiService.restoreSession().catch(() => null),
      SecureStore.getItemAsync('tradefair_join_intent').catch(() => null),
      SecureStore.getItemAsync('tradefair_buyer_view').catch(() => null),
    ]).then(([restoredUser, intent, buyerView]) => {
      setBuyerModeState(buyerView === '1');
      setJoinIntentState(intent === '1');
      if (!mounted) {
        return;
      }
      setBuyerUser(restoredUser);
      setIsAuthenticated(restoredUser !== null);
      setPhoneVerified(restoredUser !== null && restoredUser.is_phone_verified === true);
      setIsRestoringSession(false);
    });
    return () => {
      mounted = false;
    };
  }, []);

  const handleLogin = async (credentials: LoginCredentials) => {
    const response = await apiService.login(credentials);
    if (response.success && response.data) {
      setBuyerUser(response.data.user);
      setIsAuthenticated(true);
      setPhoneVerified(response.data.user.is_phone_verified === true);
    } else {
      throw new Error(response.error || 'Login failed');
    }
  };

  const handleGoogleLogin = async () => {
    Alert.alert('Coming soon', 'Google Sign-In is unavailable in the Expo Go preview.');
  };

  const handleAppleLogin = async () => {
    Alert.alert('Coming soon', 'Apple Sign-In is unavailable in the Expo Go preview.');
  };

  const handleSignup = async (data: SignupData) => {
    const response = await apiService.signup(data);
    if (response.success && response.data) {
      setBuyerUser(response.data.user);
      if (buyerMode) setShowBuyerSetup(true);
      setIsAuthenticated(true);
      setPhoneVerified(response.data.user.is_phone_verified === true);
    } else {
      throw new Error(response.error || 'Signup failed');
    }
  };

  const handleForgotPassword = async (identifier: string, identifierType: 'phone' | 'email', countryCode?: string) => {
    const response = await apiService.requestPasswordReset(identifier, identifierType, countryCode);
    if (!response.success) {
      throw new Error(response.error || 'Could not send reset link. Please try again.');
    }
  };

  const handleVerifyCode = async (code: string, phone?: string) => {
    const response = await apiService.verifyPhoneOtp(phone || '+2348000000000', code);
    if (!response.success) {
      throw new Error(response.error || 'Invalid code.');
    }
  };

  const handleResendCode = async () => {
    const response = await apiService.requestPhoneOtp('+2348000000000');
    if (!response.success) {
      throw new Error(response.error || 'Could not resend code.');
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
    await apiService.logout();
    setIsAuthenticated(false);
    setPhoneVerified(false);
    setCurrentBusiness(null);
    setJoinIntent(false);
    setBuyerMode(false);
    setShowBuyerBusinessSetup(false);
    setShowBuyerSetup(false);
    setBuyerUser(null);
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

  const baseStage = rootStage({
    isAuthenticated,
    hasBusiness: currentBusiness !== null,
    joinIntent,
    phoneVerified,
  });

  const stage = isAuthenticated && buyerMode && !currentBusiness && !joinIntent && !showBuyerBusinessSetup
    ? (showBuyerSetup ? 'buyerSetup' : 'buyer') : baseStage;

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
              <Stack.Screen name="Marketplace">
                {(props) => <MarketplaceScreen {...props} onBuyerSelected={() => setBuyerMode(true)} />}
              </Stack.Screen>
              <Stack.Screen name="RoleSelection">
                {(props) => (
                  <RoleSelectionScreen
                    {...props}
                    onRoleSelected={(role) => { setJoinIntent(role === 'employee'); setBuyerMode(role === 'buyer'); }}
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
                  />
                )}
              </Stack.Screen>
              <Stack.Screen name="ForgotPassword">
                {(props) => (
                  <ForgotPasswordScreen
                    {...props}
                    onForgotPassword={handleForgotPassword}
                  />
                )}
              </Stack.Screen>
              <Stack.Screen name="Verification">
                {(props) => (
                  <VerificationScreen
                    {...props}
                    onVerify={handleVerifyCode}
                    onResend={handleResendCode}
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
                  />
                )}
              </Stack.Screen>
            </>
          ) : stage === 'buyerSetup' ? (
            <Stack.Screen name="BuyerProfileSetup">
              {() => <BuyerProfileSetupScreen user={buyerUser} onComplete={() => setShowBuyerSetup(false)}
                onNameChange={name => setBuyerUser(prev => prev ? { ...prev, full_name: name } : prev)}
                onBusiness={() => { setShowBuyerSetup(false); openMerchantWorkspace(); }} />}
            </Stack.Screen>
          ) : stage === 'buyer' ? (
            <Stack.Screen name="BuyerMarket">
              {(props) => <MarketplaceScreen {...props} buyer user={buyerUser} onLogout={handleLogout} onBusiness={openMerchantWorkspace} onEditProfile={() => setShowBuyerSetup(true)} />}
            </Stack.Screen>
          ) : stage === 'joining' ? (
            <Stack.Screen name="InvitationCode">
              {() => (
                <InvitationCodeScreen onJoined={handleJoinedBusiness} onLogout={handleLogout} />
              )}
            </Stack.Screen>
          ) : stage === 'setup' ? (
            <Stack.Screen name="BusinessSetup">
              {(props) => (
                <BusinessSetupScreen
                  {...props}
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
              <Stack.Screen name="WorkspaceMarket">
                {(props) => <MarketplaceScreen {...props} workspace onLogout={handleLogout} onBuyerMode={openBuyerMarketplace} />}
              </Stack.Screen>
              <Stack.Screen name="RecordSale">
                {(props) => <RecordSaleScreen {...props} businessId={currentBusiness.id} />}
              </Stack.Screen>
              <Stack.Screen name="Inventory">
                {(props) => <BusinessListScreen {...props} businessId={currentBusiness.id} kind="inventory" />}
              </Stack.Screen>
              <Stack.Screen name="DebtBook">
                {(props) => <BusinessListScreen {...props} businessId={currentBusiness.id} kind="debts" />}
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
    </SafeAreaProvider>
  );
}

export default App;

const styles = StyleSheet.create({
  loadingScreen: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: '#F5F8F3',
  },
});

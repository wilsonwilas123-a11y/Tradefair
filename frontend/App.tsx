/**
 * TradeFair Mobile App Entry Point
 */

import React, { useState, useEffect } from 'react';
import { NavigationContainer } from '@react-navigation/native';
import { createNativeStackNavigator } from '@react-navigation/native-stack';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import { ActivityIndicator, Alert, StyleSheet, View } from 'react-native';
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
import { RecordSaleScreen } from './src/screens/RecordSaleScreen';
import InvitationInboxScreen from './src/screens/InvitationInboxScreen';
import StorefrontScreen from './src/screens/StorefrontScreen';
import TeamInviteScreen from './src/screens/TeamInviteScreen';
import InvitationCodeScreen from './src/screens/InvitationCodeScreen';
import { rootStage } from './src/navigation/rootStage';
import { apiService } from './src/services/api';
import type { BusinessSetupFormData } from './src/types/design-system.types';
import type { LoginCredentials, SignupData } from './src/services/api';

const Stack = createNativeStackNavigator();

function App(): React.JSX.Element {
  const [isAuthenticated, setIsAuthenticated] = useState(false);
  const [isRestoringSession, setIsRestoringSession] = useState(true);
  const [hasCompletedLaunchIntro, setHasCompletedLaunchIntro] = useState(false);
  const [needsPhoneLink, setNeedsPhoneLink] = useState(false);
  const [currentBusiness, setCurrentBusiness] = useState<{
    id: string;
    name: string;
  } | null>(null);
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
    ]).then(([restoredUser, intent]) => {
      setJoinIntentState(intent === '1');
      if (!mounted) {
        return;
      }
      setIsAuthenticated(restoredUser !== null);
      setNeedsPhoneLink(restoredUser !== null && restoredUser.phone === null);
      setIsRestoringSession(false);
    });
    return () => {
      mounted = false;
    };
  }, []);

  const handleLogin = async (credentials: LoginCredentials) => {
    const response = await apiService.login(credentials);
    if (response.success && response.data) {
      setIsAuthenticated(true);
      setNeedsPhoneLink(response.data.user.phone === null);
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
      setIsAuthenticated(true);
      setNeedsPhoneLink(response.data.user.phone === null);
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
          onPress: () => setCurrentBusiness({ id: '', name: 'Your business' }),
        },
      ]
    );
  };

  const handleJoinedBusiness = (business: { id: string; name: string }) => {
    setCurrentBusiness(business);
    setJoinIntent(false);
  };

  const handleLogout = async () => {
    await apiService.logout();
    setIsAuthenticated(false);
    setNeedsPhoneLink(false);
    setCurrentBusiness(null);
    setJoinIntent(false);
  };

  const handlePhoneLinked = () => {
    setNeedsPhoneLink(false);
  };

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
        <AppLaunchIntroScreen onDone={() => setHasCompletedLaunchIntro(true)} />
      </SafeAreaProvider>
    );
  }

  const stage = rootStage({
    isAuthenticated,
    hasBusiness: currentBusiness !== null,
    joinIntent,
  });

  // Joining by code must not depend on SMS, so employees skip the phone gate.
  if (needsPhoneLink && !joinIntent) {
    return <LinkPhoneScreen onLinked={handlePhoneLinked} onLogout={handleLogout} />;
  }

  return (
    <SafeAreaProvider>
      <NavigationContainer>
        <Stack.Navigator
          screenOptions={{
            headerShown: false,
          }}
        >
          {stage === 'signedOut' ? (
            <>
              <Stack.Screen name="RoleSelection">
                {(props) => (
                  <RoleSelectionScreen
                    {...props}
                    onRoleSelected={(role) => setJoinIntent(role === 'employee')}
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
                  onSkip={handleBusinessSetupSkip}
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
              <Stack.Screen name="RecordSale" component={RecordSaleScreen} />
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

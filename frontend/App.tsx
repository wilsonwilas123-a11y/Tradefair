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
import {
  BusinessSetupScreen,
  LinkPhoneScreen,
  LoginScreen,
  OnboardingScreen,
  SignupScreen,
  HomeWorkspaceScreen,
  RecordSaleScreen,
} from './src/screens';
import { apiService } from './src/services/api';
import type { BusinessSetupFormData } from './src/types/design-system.types';
import type { LoginCredentials, SignupData } from './src/services/api';

const Stack = createNativeStackNavigator();

function App(): React.JSX.Element {
  const [isAuthenticated, setIsAuthenticated] = useState(false);
  const [isRestoringSession, setIsRestoringSession] = useState(true);
  const [hasSeenOnboarding, setHasSeenOnboarding] = useState<boolean | null>(null);
  const [needsPhoneLink, setNeedsPhoneLink] = useState(false);
  const [currentBusiness, setCurrentBusiness] = useState<{
    id: string;
    name: string;
  } | null>(null);

  const [fontsLoaded, fontError] = useFonts({
    PlusJakartaSans_400Regular,
    PlusJakartaSans_600SemiBold,
    PlusJakartaSans_700Bold,
  });

  useEffect(() => {
    let mounted = true;
    Promise.all([
      apiService.restoreSession().catch(() => null),
      SecureStore.getItemAsync('tradefair_onboarding_seen').catch(() => null),
    ]).then(([restoredUser, seenFlag]) => {
      if (!mounted) {
        return;
      }
      setIsAuthenticated(restoredUser !== null);
      setNeedsPhoneLink(restoredUser !== null && restoredUser.phone === null);
      setHasSeenOnboarding(seenFlag === '1');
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

  const handleBusinessSetupContinue = async (data: BusinessSetupFormData) => {
    const response = await apiService.createBusinessProfile(data);
    if (response.success && response.data) {
      setCurrentBusiness({
        id: response.data.id,
        name: response.data.name,
      });
      Alert.alert('Success', 'Business profile created successfully!');
    } else {
      Alert.alert('Error', response.error || 'Failed to create business profile');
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

  const handleLogout = async () => {
    await apiService.logout();
    setIsAuthenticated(false);
    setNeedsPhoneLink(false);
    setCurrentBusiness(null);
  };

  const handlePhoneLinked = () => {
    setNeedsPhoneLink(false);
  };

  const handleOnboardingDone = () => {
    setHasSeenOnboarding(true);
    void SecureStore.setItemAsync('tradefair_onboarding_seen', '1');
  };

  // Block only while fonts are still loading (fall back to system font on error)
  const isLoading =
    isRestoringSession || hasSeenOnboarding === null || (!fontsLoaded && !fontError);

  if (isLoading) {
    return (
      <View style={styles.loadingScreen}>
        <ActivityIndicator size="large" color="#005641" />
      </View>
    );
  }

  if (!hasSeenOnboarding) {
    return <OnboardingScreen onDone={handleOnboardingDone} />;
  }

  if (isAuthenticated && needsPhoneLink) {
    return <LinkPhoneScreen onLinked={handlePhoneLinked} onLogout={handleLogout} />;
  }

  return (
    <SafeAreaProvider>
      <NavigationContainer>
        <Stack.Navigator
          initialRouteName={isAuthenticated ? 'Home' : 'Login'}
          screenOptions={{
            headerShown: false,
          }}
        >
          {!isAuthenticated ? (
            <>
              <Stack.Screen name="Login">
                {(props) => (
                  <LoginScreen
                    {...props}
                    onLogin={handleLogin}
                    onGoogleLogin={handleGoogleLogin}
                    onAppleLogin={handleAppleLogin}
                  />
                )}
              </Stack.Screen>
              <Stack.Screen name="Signup">
                {(props) => <SignupScreen {...props} onSignup={handleSignup} />}
              </Stack.Screen>
            </>
          ) : (
            <>
              {!currentBusiness ? (
                <Stack.Screen name="BusinessSetup">
                  {(props) => (
                    <BusinessSetupScreen
                      {...props}
                      onContinue={handleBusinessSetupContinue}
                      onSkip={handleBusinessSetupSkip}
                    />
                  )}
                </Stack.Screen>
              ) : (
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
                </>
              )}
            </>
          )}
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

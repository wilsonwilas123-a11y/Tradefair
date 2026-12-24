/** Google and Apple sign-in. Each returns the ID token that the backend verifies. */
import { Platform } from 'react-native';
import Constants, { ExecutionEnvironment } from 'expo-constants';
import type { OAuthLoginData } from './api';

const WEB_CLIENT_ID = process.env.EXPO_PUBLIC_GOOGLE_WEB_CLIENT_ID;
const inExpoGo = () => Constants.executionEnvironment === ExecutionEnvironment.StoreClient;

/** Required lazily: the native module does not exist in Expo Go. */
function google() {
  if (inExpoGo()) throw new Error('Google sign-in needs a development build, not Expo Go.');
  return (require('@react-native-google-signin/google-signin') as typeof import('@react-native-google-signin/google-signin'))
    .GoogleSignin;
}

/** Resolves to null when the person closes the Google sheet. */
export async function getGoogleCredential(): Promise<OAuthLoginData | null> {
  if (!WEB_CLIENT_ID) throw new Error('Google sign-in is not set up yet.');
  const client = google();
  client.configure({ webClientId: WEB_CLIENT_ID });
  if (Platform.OS === 'android') await client.hasPlayServices({ showPlayServicesUpdateDialog: true });
  const result = await client.signIn();
  if (result.type !== 'success') return null;
  if (!result.data.idToken) throw new Error('Google did not return a sign-in token.');
  return { provider: 'google', idToken: result.data.idToken };
}

/** iOS only. Resolves to null when the person cancels. */
export async function getAppleCredential(): Promise<OAuthLoginData | null> {
  const apple = require('expo-apple-authentication') as typeof import('expo-apple-authentication');
  try {
    const result = await apple.signInAsync({
      requestedScopes: [
        apple.AppleAuthenticationScope.FULL_NAME,
        apple.AppleAuthenticationScope.EMAIL,
      ],
    });
    if (!result.identityToken) throw new Error('Apple did not return a sign-in token.');
    // Apple sends the name on the very first sign-in only.
    const name = [result.fullName?.givenName, result.fullName?.familyName].filter(Boolean).join(' ').trim();
    return { provider: 'apple', idToken: result.identityToken, fullName: name.length >= 2 ? name : undefined };
  } catch (error) {
    if ((error as { code?: string }).code === 'ERR_REQUEST_CANCELED') return null;
    throw error;
  }
}

/** So the next person on this phone gets the account picker, not the last account. */
export async function signOutGoogle(): Promise<void> {
  try {
    if (!WEB_CLIENT_ID) return;
    const client = google();
    client.configure({ webClientId: WEB_CLIENT_ID });
    await client.signOut();
  } catch {
    // Expo Go or never signed in: nothing to do.
  }
}

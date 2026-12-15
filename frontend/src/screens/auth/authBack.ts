import type { NavigationProp, ParamListBase } from '@react-navigation/native';

/**
 * Go back if there is a previous screen, otherwise go to a fallback route.
 * Prevents "The action 'GO_BACK' was not handled by any navigator".
 */
export const goBackSafe = (
  navigation: NavigationProp<ParamListBase>,
  fallbackRoute?: string,
) => {
  if (navigation.canGoBack()) {
    navigation.goBack();
  } else if (fallbackRoute) {
    navigation.navigate(fallbackRoute);
  }
};
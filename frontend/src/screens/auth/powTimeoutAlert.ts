import { Alert } from 'react-native';
import { POW_TIMEOUT_CODE } from '../../utils/proofOfWork';
import { POW_TIMEOUT_MESSAGE } from '../../services/api';

/** True when a sign-in or sign-up failed only because this device ran out of time on the
 *  security check. The password was never judged, so the user can simply try again. */
export function isPowTimeoutFailure(error: unknown): boolean {
  return (error as { code?: unknown } | null)?.code === POW_TIMEOUT_CODE;
}

/** The specific message and a retry action, instead of a dead-end "update the app" message. */
export function showPowTimeoutAlert(retry: () => void): void {
  Alert.alert('Taking longer than expected', POW_TIMEOUT_MESSAGE, [
    { text: 'Cancel', style: 'cancel' },
    { text: 'Try again', onPress: retry },
  ]);
}

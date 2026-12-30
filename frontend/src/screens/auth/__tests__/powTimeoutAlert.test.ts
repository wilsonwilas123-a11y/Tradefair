/**
 * The sign-in timeout path, tested at the helper level. Screen-level rendering of LoginScreen is
 * not run here: React Native's native layer cannot load under this jest config (no jest-expo, no
 * bridge mocks), so the screen's wiring is covered by its typed callers and by the helper's contract.
 */
import { Alert } from 'react-native';
import { isPowTimeoutFailure, showPowTimeoutAlert } from '../powTimeoutAlert';
import { POW_TIMEOUT_MESSAGE } from '../../../services/api';
import { POW_TIMEOUT_CODE } from '../../../utils/proofOfWork';

jest.mock('react-native', () => ({
  Alert: { alert: jest.fn() },
  Platform: { OS: 'ios', select: (o: Record<string, unknown>) => o.ios ?? o.default },
}));
jest.mock('@react-native-async-storage/async-storage', () => ({
  __esModule: true,
  default: { getItem: async () => null, setItem: async () => {}, removeItem: async () => {} },
}));
jest.mock('expo-secure-store', () => ({
  __esModule: true,
  default: {},
  getItemAsync: async () => null,
  setItemAsync: async () => {},
  deleteItemAsync: async () => {},
}));
jest.mock('expo-constants', () => ({ __esModule: true, default: { deviceName: 'Test Phone' } }));
jest.mock('../../../utils/deviceId', () => ({ stableDeviceId: async () => 'tf-device-abcdef12' }));

describe('isPowTimeoutFailure', () => {
  it('recognises the solver timeout by its code', () => {
    expect(isPowTimeoutFailure({ code: POW_TIMEOUT_CODE })).toBe(true);
    expect(isPowTimeoutFailure({ code: 'pow_timeout' })).toBe(true);
  });

  it('does not treat other failures as a timeout', () => {
    expect(isPowTimeoutFailure(new Error('Invalid password'))).toBe(false);
    expect(isPowTimeoutFailure({ code: 'invalid_credentials' })).toBe(false);
    expect(isPowTimeoutFailure(null)).toBe(false);
    expect(isPowTimeoutFailure(undefined)).toBe(false);
  });
});

describe('showPowTimeoutAlert', () => {
  const alert = Alert.alert as any;

  beforeEach(() => alert.mockClear());

  it('shows the specific title and message, not a generic update prompt', () => {
    showPowTimeoutAlert(() => {});
    expect(alert).toHaveBeenCalledTimes(1);
    const [title, message] = alert.mock.calls[0];
    expect(title).toBe('Taking longer than expected');
    expect(message).toBe(POW_TIMEOUT_MESSAGE);
    expect(message).not.toMatch(/update the app/i);
  });

  it('offers Cancel and Try again, with Cancel as the cancel style', () => {
    showPowTimeoutAlert(() => {});
    const buttons = alert.mock.calls[0][2] as { text: string; style?: string }[];
    expect(buttons.map((b) => b.text)).toEqual(['Cancel', 'Try again']);
    expect(buttons[0].style).toBe('cancel');
  });

  it('Try again calls the retry callback, and Cancel does not', () => {
    const retry = jest.fn();
    showPowTimeoutAlert(retry);
    const buttons = alert.mock.calls[0][2] as { text: string; onPress?: () => void }[];
    buttons[0].onPress?.();
    expect(retry).not.toHaveBeenCalled();
    buttons[1].onPress?.();
    expect(retry).toHaveBeenCalledTimes(1);
  });
});

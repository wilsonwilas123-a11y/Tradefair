/**
 * Sign-in shows the maze only when the server asks for it (challenge_required).
 * A person's first attempt carries no maze; the app retries with the solved token only on that refusal.
 * A wrong password shows the server's "tries left" message and never opens the maze.
 */
jest.mock('@react-native-async-storage/async-storage', () => ({
  __esModule: true,
  default: { getItem: async () => null, setItem: async () => {}, removeItem: async () => {} },
}));
jest.mock('expo-secure-store', () => ({
  __esModule: true,
  getItemAsync: async () => null,
  setItemAsync: async () => {},
  deleteItemAsync: async () => {},
}));
jest.mock('../../utils/deviceId', () => ({ stableDeviceId: async () => 'tf-device-abcdef12' }));
jest.mock('../../utils/proofOfWork', () => ({
  solvePowChallenge: async () => '42',
  buildPowHeader: (c: { nonce: string; difficulty: number; expires_at: number; mac: string }, counter: string) =>
    [c.nonce, counter, c.difficulty, c.expires_at, c.mac].join(':'),
  isPowSolveTimeout: () => false,
  POW_HEADER: 'X-TF-PoW',
  POW_TIMEOUT_CODE: 'pow_timeout',
  POW_SLOW_HINT_MS: 15000,
}));
jest.mock('../../utils/powTelemetry', () => ({ logPowTimeout: () => {} }));

// A stand-in server for /auth/login. The test sets `mode` to choose how it answers.
jest.mock('axios', () => {
  const requests: { url: string; data?: any }[] = [];
  const server = { mode: 'open' as 'open' | 'maze' | 'wrong' };
  const challenge = { nonce: 'n0nce', difficulty: 18, expires_at: 4102444800, mac: 'm'.repeat(64) };
  const fail = (status: number, detail: unknown) =>
    Promise.reject({ isAxiosError: true, response: { status, data: { detail } } });
  const client = {
    interceptors: { request: { use: () => undefined }, response: { use: () => undefined } },
    post: (url: string, data?: any) => {
      requests.push({ url, data });
      if (url === '/auth/pow-challenge') return Promise.resolve({ data: challenge });
      if (url !== '/auth/login') return Promise.resolve({ data: {} });
      if (server.mode === 'wrong') {
        return fail(401, { code: 'invalid_password', message: 'Incorrect password. 4 tries left.' });
      }
      if (server.mode === 'maze' && !data?.challenge_token) {
        return fail(403, { code: 'challenge_required', message: 'Complete the security check to continue.' });
      }
      return Promise.resolve({ data: { access_token: 'a', user: { id: 'u' } }, status: 200 });
    },
    get: () => Promise.resolve({ data: {} }),
    put: () => Promise.resolve({ data: {} }),
    patch: () => Promise.resolve({ data: {} }),
    delete: () => Promise.resolve({ data: {} }),
    request: () => Promise.resolve({ data: {} }),
  };
  return {
    __esModule: true,
    default: {
      create: () => client,
      isAxiosError: (e: unknown) => Boolean((e as { isAxiosError?: boolean })?.isAxiosError),
    },
    __test: { requests, server, reset: () => { requests.length = 0; server.mode = 'open'; } },
  };
});

import { apiService } from '../api';
import { registerChallengeProvider } from '../../security/challengeBroker';

const http = require('axios').__test as {
  requests: { url: string; data?: any }[];
  server: { mode: 'open' | 'maze' | 'wrong' };
  reset: () => void;
};

const credentials = {
  identifier: 'ada@example.ng',
  password: 'StrongPassword123',
  identifierType: 'email' as const,
  countryCode: 'NG',
};

describe('sign-in and the maze check', () => {
  beforeEach(() => {
    http.reset();
    registerChallengeProvider(null);
  });

  it('a person signs in without any maze when the server does not ask for one', async () => {
    const provider = jest.fn(async () => ({ challenge_token: 'tok', fingerprint_id: 'fp' }));
    registerChallengeProvider(provider);
    const result = await apiService.login(credentials);
    expect(result.success).toBe(true);
    expect(provider).not.toHaveBeenCalled();
    const logins = http.requests.filter((r) => r.url === '/auth/login');
    expect(logins.length).toBe(1);
    expect(logins[0].data).not.toHaveProperty('challenge_token');
  });

  it('shows the maze only on challenge_required, then retries once with the solved token', async () => {
    http.server.mode = 'maze';
    const provider = jest.fn(async () => ({ challenge_token: 'tok', fingerprint_id: 'fp' }));
    registerChallengeProvider(provider);
    const result = await apiService.login(credentials);
    expect(result.success).toBe(true);
    expect(provider).toHaveBeenCalledTimes(1);
    const logins = http.requests.filter((r) => r.url === '/auth/login');
    expect(logins.length).toBe(2);
    expect(logins[0].data).not.toHaveProperty('challenge_token');
    expect(logins[1].data.challenge_token).toBe('tok');
    expect(logins[1].data.fingerprint_id).toBe('fp');
  });

  it('a wrong password shows the tries-left message and never opens the maze', async () => {
    http.server.mode = 'wrong';
    const provider = jest.fn(async () => ({ challenge_token: 'tok', fingerprint_id: 'fp' }));
    registerChallengeProvider(provider);
    const result = await apiService.login({ ...credentials, password: 'nope' });
    expect(result.success).toBe(false);
    expect(result.error).toBe('Incorrect password. 4 tries left.');
    expect(provider).not.toHaveBeenCalled();
  });
});

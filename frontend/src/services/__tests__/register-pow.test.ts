/**
 * Register sends a proof-of-work claim the server will verify. The challenge is requested for
 * the register purpose with no identifier (so it does not reveal whether an account exists) and
 * carries the per-install device id, and the claim is attached as X-TF-PoW on the register call.
 */
jest.mock('@react-native-async-storage/async-storage', () => ({
  __esModule: true,
  default: { getItem: async () => null, setItem: async () => {}, removeItem: async () => {} },
}));
// Dynamic import() is not available under this jest setup, so the device id module is mocked
// directly. The real module is covered by the app's own bundling.
jest.mock('expo-secure-store', () => ({
  __esModule: true,
  getItemAsync: async () => null,
  setItemAsync: async () => {},
  deleteItemAsync: async () => {},
}));
jest.mock('../../utils/deviceId', () => ({ stableDeviceId: async () => 'tf-device-abcdef12' }));
const mockSolve = { timeout: false, fail: false };
jest.mock('../../utils/proofOfWork', () => ({
  solvePowChallenge: async () => {
    if (mockSolve.timeout) throw { code: 'pow_timeout', difficulty: 18, budgetMs: 20000, elapsedMs: 20001 };
    if (mockSolve.fail) throw new Error('worker crashed');
    return '42';
  },
  buildPowHeader: (c: { nonce: string; difficulty: number; expires_at: number; mac: string }, counter: string) =>
    [c.nonce, counter, c.difficulty, c.expires_at, c.mac].join(':'),
  isPowSolveTimeout: (e: { code?: string } | null) => e?.code === 'pow_timeout',
  POW_HEADER: 'X-TF-PoW',
  POW_TIMEOUT_CODE: 'pow_timeout',
  POW_SLOW_HINT_MS: 15000,
}));
const mockTelemetry: unknown[] = [];
jest.mock('../../utils/powTelemetry', () => ({
  logPowTimeout: (event: unknown) => { mockTelemetry.push(event); },
}));
jest.mock('axios', () => {
  const requests: { method: string; url: string; data?: any; headers?: any }[] = [];
  const challenge = { nonce: 'n0nce', difficulty: 18, expires_at: 4102444800, mac: 'm'.repeat(64) };
  const client = {
    interceptors: {
      request: { use: () => undefined },
      response: { use: () => undefined },
    },
    get: (url: string, cfg?: any) => client.request({ ...cfg, method: 'get', url }),
    post: (url: string, data?: unknown, cfg?: any) => client.request({ ...cfg, method: 'post', url, data }),
    put: (url: string, data?: unknown, cfg?: any) => client.request({ ...cfg, method: 'put', url, data }),
    patch: (url: string, data?: unknown, cfg?: any) => client.request({ ...cfg, method: 'patch', url, data }),
    delete: (url: string, cfg?: any) => client.request({ ...cfg, method: 'delete', url }),
    request: (cfg: { method: string; url: string; data?: any; headers?: any }) => {
      requests.push(cfg);
      if (cfg.url === '/auth/pow-challenge') return Promise.resolve({ data: challenge });
      return Promise.resolve({ data: { access_token: 'a', user: { id: 'u' } }, status: 201 });
    },
  };
  return {
    __esModule: true,
    default: {
      create: () => client,
      isAxiosError: (e: unknown) => Boolean((e as { isAxiosError?: boolean })?.isAxiosError),
    },
    __test: { requests, reset: () => { requests.length = 0; } },
  };
});

import { apiService } from '../api';

const http = require('axios').__test as {
  requests: { method: string; url: string; data?: any; headers?: any }[];
  reset: () => void;
};

describe('register proof-of-work', () => {
  beforeEach(() => http.reset());

  it('asks for a register-purpose challenge with no identifier and the device id', async () => {
    await apiService.signup({
      fullName: 'Ada Okafor',
      email: 'ada@example.ng',
      phone: '08031234567',
      password: 'StrongPassword123',
      countryCode: 'NG',
      date_of_birth: '1990-01-01',
      terms_accepted: true,
      privacy_accepted: true,
    });
    const challenge = http.requests.find((r) => r.url === '/auth/pow-challenge');
    expect(challenge).toBeTruthy();
    expect(challenge!.data).toEqual({
      country_code: 'NG',
      purpose: 'register',
      device_id: 'tf-device-abcdef12',
    });
    expect(challenge!.data).not.toHaveProperty('identifier');
  });

  it('attaches the solved claim as X-TF-PoW on the register request', async () => {
    await apiService.signup({
      fullName: 'Ada Okafor',
      email: 'ada@example.ng',
      phone: '08031234567',
      password: 'StrongPassword123',
      countryCode: 'NG',
      date_of_birth: '1990-01-01',
      terms_accepted: true,
      privacy_accepted: true,
    });
    const register = http.requests.find((r) => r.url === '/auth/register');
    expect(register).toBeTruthy();
    expect(register!.headers?.['X-TF-PoW']).toBe('n0nce:42:18:4102444800:' + 'm'.repeat(64));
  });

  it('a solve that runs out of budget ends in a typed retry, with no sign-in request sent', async () => {
    mockSolve.timeout = true;
    mockTelemetry.length = 0;
    http.reset();
    try {
      const result = await apiService.signup({
        fullName: 'Ada Okafor',
        email: 'ada@example.ng',
        phone: '08031234567',
        password: 'StrongPassword123',
        countryCode: 'NG',
        date_of_birth: '1990-01-01',
        terms_accepted: true,
        privacy_accepted: true,
      });
      expect(result.success).toBe(false);
      expect(result.code).toBe('pow_timeout');
      expect(result.error).toContain('taking longer than expected');
      expect(http.requests.find((r) => r.url === '/auth/register')).toBeUndefined();
      expect(http.requests.find((r) => r.url === '/auth/pow-client-event')).toBeTruthy();
      expect(mockTelemetry.length).toBe(1);
      const logged = mockTelemetry[0] as { event?: string; purpose?: string; difficulty?: number };
      expect(logged.event).toBe('pow_solve_timeout');
      expect(logged.purpose).toBe('register');
      expect(logged.difficulty).toBe(18);
    } finally {
      mockSolve.timeout = false;
    }
  });

  it('refuses to submit register when the PoW claim cannot be built, and never posts /auth/register', async () => {
    mockSolve.fail = true;
    http.reset();
    try {
      const result = await apiService.signup({
        fullName: 'Ada Okafor',
        email: 'ada@example.ng',
        phone: '08031234567',
        password: 'StrongPassword123',
        countryCode: 'NG',
        date_of_birth: '1990-01-01',
        terms_accepted: true,
        privacy_accepted: true,
      });
      expect(result.success).toBe(false);
      expect(result.code).toBe('pow_unavailable');
      expect(http.requests.find((r) => r.url === '/auth/register')).toBeUndefined();
    } finally {
      mockSolve.fail = false;
    }
  });

  it('a login that runs out of budget is typed the same way and sends no login request', async () => {
    mockSolve.timeout = true;
    http.reset();
    try {
      const result = await apiService.login({
        identifier: '08031234567',
        password: 'StrongPassword123',
        identifierType: 'phone',
        countryCode: 'NG',
        challenge: { challenge_token: 'tok', fingerprint_id: 'fp' } as never,
      });
      expect(result.success).toBe(false);
      expect(result.code).toBe('pow_timeout');
      expect(http.requests.find((r) => r.url === '/auth/login')).toBeUndefined();
    } finally {
      mockSolve.timeout = false;
    }
  });
});

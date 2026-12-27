/**
 * `recordSale` end to end, through a faked HTTP client.
 *
 * This is the seam that decides whether a trader's sale is in their books, on the device, or nowhere
 * — so it is tested against the real `recordOfflineFirst`, not a copy of its logic. Everything below
 * it (the decision table, the queue) has its own suites; what is unique here is the *branching*:
 * which outcomes hit the network, which get queued, and which are shown as a refusal.
 *
 * The axios mock also captures the response interceptor, because "a 200 clears the offline hint" is
 * precisely the behaviour that was broken and is invisible to every other test in this folder.
 */
jest.mock('@react-native-async-storage/async-storage', () => ({
  __esModule: true,
  default: { getItem: async () => null, setItem: async () => {}, removeItem: async () => {} },
}));
jest.mock('expo-secure-store', () => ({
  getItemAsync: async () => null,
  setItemAsync: async () => {},
  deleteItemAsync: async () => {},
}));
jest.mock('axios', () => {
  const requests: { method: string; url: string; data?: unknown }[] = [];
  let handler: (cfg: { method: string; url: string; data?: unknown }) => Promise<any> = () =>
    Promise.resolve({ data: {} });
  const captured: { onOk?: (r: any) => any; onErr?: (e: any) => any } = {};
  const client = {
    interceptors: {
      request: { use: () => undefined },
      response: { use: (onOk: (r: any) => any, onErr: (e: any) => any) => { captured.onOk = onOk; captured.onErr = onErr; } },
    },
    get: (url: string, cfg?: any) => client.request({ ...cfg, method: 'get', url }),
    post: (url: string, data?: unknown, cfg?: any) => client.request({ ...cfg, method: 'post', url, data }),
    put: (url: string, data?: unknown, cfg?: any) => client.request({ ...cfg, method: 'put', url, data }),
    patch: (url: string, data?: unknown, cfg?: any) => client.request({ ...cfg, method: 'patch', url, data }),
    delete: (url: string, cfg?: any) => client.request({ ...cfg, method: 'delete', url }),
    request: (cfg: { method: string; url: string; data?: unknown }) => {
      requests.push(cfg);
      return handler(cfg);
    },
  };
  return {
    __esModule: true,
    default: {
      create: () => client,
      isAxiosError: (e: unknown) => Boolean((e as { isAxiosError?: boolean })?.isAxiosError),
    },
    __test: {
      requests,
      setHandler: (h: typeof handler) => { handler = h; },
      reset: () => { requests.length = 0; },
      respond: (r: unknown) => captured.onOk?.(r),
    },
  };
});

import { apiService } from '../api';
import { isLikelyOffline, listOps, resetOutbox } from '../outbox';
import { setKeyValueStore } from '../storage';

const http = require('axios').__test as {
  requests: { method: string; url: string; data?: unknown }[];
  setHandler: (h: (cfg: { method: string; url: string; data?: unknown }) => Promise<any>) => void;
  reset: () => void;
  respond: (r: unknown) => void;
};

class FakeStore {
  data = new Map<string, string>();
  async getItem(k: string) { return this.data.has(k) ? (this.data.get(k) as string) : null; }
  async setItem(k: string, v: string) { this.data.set(k, v); }
  async removeItem(k: string) { this.data.delete(k); }
}

const noAnswer = () => {
  const err: Error & { isAxiosError: boolean; request: {}; response?: unknown } =
    Object.assign(new Error('Network Error'), { isAxiosError: true, request: {} });
  return Promise.reject(err);
};
const refused = (status: number, detail: unknown) => {
  const err: Error & { isAxiosError: boolean; request: {}; response: { status: number; data: unknown } } =
    Object.assign(new Error('Request failed'), { isAxiosError: true, request: {}, response: { status, data: { detail } } });
  return Promise.reject(err);
};

const body = (client_reference: string) => ({
  lines: [{ product_id: 'p1', quantity: 2, unit_price_minor: 5000 }],
  payments: [{ amount_minor: 10000, method: 'cash' as const }],
  client_reference,
});

beforeEach(async () => {
  http.reset();
  setKeyValueStore(new FakeStore());
  await resetOutbox();
  // A sale that never got a response leaves the hint set; start every case from a clean network.
  http.respond({ status: 200, data: {} });
});

describe('recordSale on a working network', () => {
  it('returns synced and queues nothing', async () => {
    http.setHandler(() => Promise.resolve({ data: { id: 's1' } }));
    const outcome = await apiService.recordSale('biz-1', body('ref-ok'), 'Rice x2');
    expect(outcome.state).toBe('synced');
    expect(http.requests.length).toBe(1);
    expect(http.requests[0].url).toBe('/businesses/biz-1/sales');
    expect((await listOps()).length).toBe(0);
  });

  it('treats a 409 that names our existing row as recorded, not as an error', async () => {
    http.setHandler(() => refused(409, { message: 'This sale was already recorded.', sale_id: 'server-1' }));
    const outcome = await apiService.recordSale('biz-1', body('ref-409'), 'Rice x2');
    expect(outcome.state).toBe('already');
    expect((await listOps()).length).toBe(0);
  });

  it('shows a stock refusal instead of queueing it', async () => {
    // The trader is standing at the counter with the bag of rice in front of them. Telling them the
    // sale is "saved on this device" and letting it fail again in four hours is the worse outcome.
    http.setHandler(() => refused(409, 'Not enough stock for Rice 50kg: 0.0 bag on hand, 2.0 requested.'));
    const outcome = await apiService.recordSale('biz-1', body('ref-stock'), 'Rice x2');
    expect(outcome.state).toBe('rejected');
    if (outcome.state === 'rejected') expect(outcome.error).toContain('Not enough stock');
    expect((await listOps()).length).toBe(0);
  });
});

describe('recordProduct (Stage 6b: the widened write set)', () => {
  const productBody = (client_reference: string) => ({
    name: 'Yam Tubers',
    sale_price_minor: 250000,
    track_stock: true,
    client_reference,
  });

  it('returns synced with the created row and queues nothing', async () => {
    http.setHandler(() => Promise.resolve({ data: { id: 'p9', name: 'Yam Tubers' } }));
    const outcome = await apiService.recordProduct('biz-1', productBody('prod-ok'), 'Yam Tubers');
    expect(outcome.state).toBe('synced');
    if (outcome.state === 'synced') expect((outcome.data as { id: string }).id).toBe('p9');
    expect(http.requests.length).toBe(1);
    expect(http.requests[0].url).toBe('/businesses/biz-1/products');
    expect((await listOps()).length).toBe(0);
  });

  it('queues under the product kind when the network cannot be reached', async () => {
    http.setHandler(noAnswer);
    const outcome = await apiService.recordProduct('biz-1', productBody('prod-offline'), 'Yam Tubers');
    expect(outcome.state).toBe('queued');
    const ops = await listOps();
    expect(ops.length).toBe(1);
    expect(ops[0].kind).toBe('product');
    expect(ops[0].clientReference).toBe('prod-offline');
  });

  it('treats a 409 naming the existing product as recorded, carrying its id', async () => {
    http.setHandler(() => refused(409, { message: 'This product was already recorded.', product_id: 'p9' }));
    const outcome = await apiService.recordProduct('biz-1', productBody('prod-409'), 'Yam Tubers');
    expect(outcome.state).toBe('already');
    if (outcome.state === 'already') expect(outcome.id).toBe('p9');
    expect((await listOps()).length).toBe(0);
  });

  it('shows a genuine SKU clash instead of adopting it as a replay', async () => {
    http.setHandler(() => refused(409, 'A product with this SKU exists.'));
    const outcome = await apiService.recordProduct('biz-1', productBody('prod-sku'), 'Yam Tubers');
    expect(outcome.state).toBe('rejected');
    if (outcome.state === 'rejected') expect(outcome.error).toContain('SKU');
    expect((await listOps()).length).toBe(0);
  });

  it('adopts a stock-receive replay by its first movement id', async () => {
    http.setHandler(() => refused(409, { message: 'This stock receive was already recorded.', movement_ids: ['m1', 'm2'] }));
    const outcome = await apiService.recordStockReceive('biz-1', {
      lines: [{ product_id: 'p1', quantity: 5 }],
      client_reference: 'recv-409',
    }, 'Receive · Rice x5');
    expect(outcome.state).toBe('already');
    if (outcome.state === 'already') expect(outcome.id).toBe('m1');
    expect((await listOps()).length).toBe(0);
  });
});

describe('the in-app assistant API client', () => {
  it('sends the documented request through the backend API client', async () => {
    http.setHandler(() => Promise.resolve({
      data: {
        answer: 'Your stock is ready.',
        tool: 'stock',
        source: 'backend',
        confidence: 1,
        ask_options: [],
        unmatched: false,
        cached: false,
        language: 'pcm',
        requested_language: 'pcm',
        language_fallback: true,
        business: { id: 'biz-1', name: 'My Shop', role: 'owner' },
      },
    }));

    const response = await apiService.askAI({
      question: 'How much rice is left?',
      business_id: 'biz-1',
      language: 'pcm',
    });

    expect(response.success).toBe(true);
    expect(response.data?.requested_language).toBe('pcm');
    expect(response.data?.language_fallback).toBe(true);
    expect(http.requests.length).toBe(1);
    expect(http.requests[0].method).toBe('post');
    expect(http.requests[0].url).toBe('/ai/ask');
    expect(http.requests[0].data).toEqual({
      question: 'How much rice is left?',
      business_id: 'biz-1',
      language: 'pcm',
    });
  });

  it('sends a recording to the voice-ask route and keeps the transcript with the answer', async () => {
    http.setHandler(() => Promise.resolve({
      data: {
        answer: 'You have three debtors.',
        transcript: 'who dey owe me?',
        voice: { seconds: 2.1, duration: 2.1, detected_language: 'en', model: 'tiny' },
      },
    }));

    const response = await apiService.voiceAsk('file:///recordings/question.m4a', {
      businessId: 'biz-1',
      language: 'pcm',
    });

    expect(response.success).toBe(true);
    expect(response.data?.transcript).toBe('who dey owe me?');
    expect(http.requests.length).toBe(1);
    expect(http.requests[0].method).toBe('post');
    expect(http.requests[0].url).toBe('/ai/voice-ask');
    // Transcription can queue on the shop box; the plug must not give up at the text route's timeout.
    expect((http.requests[0] as { timeout?: number }).timeout).toBe(120_000);
    expect(http.requests[0].data instanceof FormData).toBe(true);
  });

  it('surfaces the AI service’s own sentence when a recording cannot be heard', async () => {
    http.setHandler(() => Promise.reject({
      isAxiosError: true,
      response: {
        status: 422,
        data: { answer: 'I could not hear anything in that recording. Try again, closer to the phone.', code: 'audio_unusable' },
      },
    }));

    const response = await apiService.voiceAsk('file:///recordings/question.m4a');

    expect(response.success).toBe(false);
    expect(response.error).toBe('I could not hear anything in that recording. Try again, closer to the phone.');
  });

  it('serializes the documented AI settings read and update contract', async () => {
    const settings = {
      enabled: true,
      assistant_name: 'Nia',
      language: 'yo',
      setup_complete: true,
      consent: { granted: true, version: 'ai_v1', decided_at: '2026-01-01T00:00:00Z' },
    };
    http.setHandler(() => Promise.resolve({ data: settings }));

    const current = await apiService.getAISettings();
    const updated = await apiService.updateAISettings({ assistant_name: 'Nia', language: 'yo' });

    expect(current.data).toEqual(settings);
    expect(updated.data).toEqual(settings);
    expect(http.requests.map(({ method, url }) => ({ method, url }))).toEqual([
      { method: 'get', url: '/ai/settings' },
      { method: 'put', url: '/ai/settings' },
    ]);
    expect(http.requests[1].data).toEqual({ assistant_name: 'Nia', language: 'yo' });
  });

  it('sends explicit AI consent acceptance and decline with the consent version', async () => {
    http.setHandler(() => Promise.resolve({ data: { granted: true, version: 'ai_v1' } }));

    await apiService.setConsent('ai_assistant', true, 'ai_v1');
    await apiService.setConsent('ai_assistant', false, 'ai_v1');

    expect(http.requests.map(({ method, url, data }) => ({ method, url, data }))).toEqual([
      { method: 'put', url: '/me/consents/ai_assistant', data: { granted: true, version: 'ai_v1' } },
      { method: 'put', url: '/me/consents/ai_assistant', data: { granted: false, version: 'ai_v1' } },
    ]);
  });
});

describe('recordSale with no network', () => {
  it('queues the sale and says so', async () => {
    http.setHandler(noAnswer);
    const outcome = await apiService.recordSale('biz-1', body('ref-off'), 'Rice x2');
    expect(outcome.state).toBe('queued');
    const ops = await listOps();
    expect(ops.length).toBe(1);
    expect(ops[0].clientReference).toBe('ref-off');
    // The reference must travel with the entry, or the replay could not be deduped by the server.
    expect((ops[0].body as { client_reference: string }).client_reference).toBe('ref-off');
  });

  it('does not keep knocking on a dead network', async () => {
    http.setHandler(noAnswer);
    await apiService.recordSale('biz-1', body('ref-1'), 'first');
    const afterFirst = http.requests.length;
    const second = await apiService.recordSale('biz-1', body('ref-2'), 'second');
    expect(second.state).toBe('queued');
    // With the 30s timeout, the second trader would have watched a spinner for nothing.
    expect(http.requests.length).toBe(afterFirst);
  });

  it('reports a retry of the same basket as queued, never as "not saved"', async () => {
    http.setHandler(noAnswer);
    await apiService.recordSale('biz-1', body('ref-same'), 'Rice x2');
    const again = await apiService.recordSale('biz-1', body('ref-same'), 'Rice x2');
    expect(again.state).toBe('queued');
    expect((await listOps()).length).toBe(1);
  });

  it('tries the network again after the hint expires instead of queueing forever', async () => {
    http.setHandler(noAnswer);
    await apiService.recordSale('biz-1', body('ref-aging'), 'Rice x2');
    expect(isLikelyOffline()).toBe(true);
    expect(isLikelyOffline(0)).toBe(false); // an expired window means: probe again
  });
});

describe('a buyer with no signal', () => {
  it('queues the order under the account that made it, not under an empty scope', async () => {
    // The bug this pins: orders were stored with businessId '' , so every scoped read and every
    // scoped replay ignored them - the app said "sent automatically when you are back online" and
    // the order sat on the device until it was manually deleted.
    http.setHandler(noAnswer);
    const outcome = await apiService.submitOrder(
      { lines: [{ listing_id: 'l1', quantity: 3 }], client_reference: 'ord-1' },
      'Garri 50kg x3',
    );
    expect(outcome.state).toBe('queued');
    const ops = await listOps();
    expect(ops.length).toBe(1);
    expect(ops[0].businessId).toBe('buyer:anonymous');
    expect(ops[0].businessId).not.toBe('');
  });

  it('moves the order to the signed-in account once the session is known', async () => {
    apiService.setActor({ id: 'user-77' });
    expect(apiService.buyerScope()).toBe('buyer:user-77');
    http.setHandler(noAnswer);
    await apiService.submitOrder({ lines: [{ listing_id: 'l1', quantity: 1 }], client_reference: 'ord-2' }, 'One item');
    expect((await listOps())[0].businessId).toBe('buyer:user-77');
    // A shop's queue is a different owner: the seller's strip must not show a buyer's order...
    expect((await listOps('biz-1')).length).toBe(0);
    // ...and the buyer's scope must be the one that drains it.
    expect((await listOps(apiService.buyerScope())).length).toBe(1);
    apiService.setActor(null);
  });
});

describe('the offline hint', () => {
  it('is cleared by a successful response, not only by an error response', async () => {
    // Regression: only handleError used to clear it, so a 200 left the app queueing sales while the
    // shop had full signal.
    http.setHandler(noAnswer);
    await apiService.recordSale('biz-1', body('ref-hint'), 'Rice x2');
    expect(isLikelyOffline()).toBe(true);
    http.respond({ status: 200, data: [] });
    expect(isLikelyOffline()).toBe(false);
  });
});

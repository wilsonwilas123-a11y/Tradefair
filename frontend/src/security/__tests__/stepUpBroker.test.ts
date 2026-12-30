import {
  describeStepUpError,
  registerStepUpProvider,
  requestStepUp,
} from '../stepUpBroker';

describe('step-up broker', () => {
  afterEach(() => registerStepUpProvider(null));

  it('declines when no prompt is mounted, so the original 403 is surfaced', async () => {
    expect(await requestStepUp()).toBe(false);
  });

  it('returns the prompt answer to the API layer', async () => {
    registerStepUpProvider(async () => true);
    expect(await requestStepUp()).toBe(true);
    registerStepUpProvider(async () => false);
    expect(await requestStepUp()).toBe(false);
  });
});

describe('describeStepUpError', () => {
  it('reads the machine code and message from a verify failure', () => {
    const error = {
      response: {
        status: 403,
        data: { detail: { code: 'wrong_code', message: 'That code is not right. Check the SMS and try again.' } },
      },
    };
    expect(describeStepUpError(error)).toEqual({
      status: 403,
      code: 'wrong_code',
      message: 'That code is not right. Check the SMS and try again.',
    });
  });

  it('reads a plain detail string from rate limits and SMS outages', () => {
    const error = { response: { status: 429, data: { detail: 'Too many confirmation requests.' } } };
    expect(describeStepUpError(error)).toEqual({
      status: 429,
      code: null,
      message: 'Too many confirmation requests.',
    });
  });

  it('reports a network failure without a status', () => {
    const failure = describeStepUpError(new Error('Network Error'));
    expect(failure.status).toBeNull();
    expect(/network/i.test(failure.message)).toBe(true);
  });

  it('falls back to a generic message for an unexpected body', () => {
    expect(describeStepUpError({ response: { status: 500, data: {} } }).message)
      .toBe('Something went wrong. Please try again.');
  });
});

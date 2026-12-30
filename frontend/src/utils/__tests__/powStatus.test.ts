import {
  getPowSolveStatus,
  POW_SLOW_MESSAGE,
  subscribePowSolveStatus,
  trackPowSolve,
} from '../powStatus';

describe('trackPowSolve interim status', () => {
  beforeEach(() => {
    jest.useFakeTimers();
  });
  afterEach(() => {
    jest.useRealTimers();
  });

  it('is verifying during the solve and not yet slow before 15 s', async () => {
    let resolveSolve: (value: string) => void = () => {};
    const run = trackPowSolve(() => new Promise<string>((resolve) => { resolveSolve = resolve; }));
    expect(getPowSolveStatus()).toBe('verifying');
    jest.advanceTimersByTime(14_999);
    expect(getPowSolveStatus()).toBe('verifying');
    resolveSolve('42');
    await run;
  });

  it('turns slow at 15 s while the solve is still running', async () => {
    const run = trackPowSolve(() => new Promise<string>(() => {}));
    jest.advanceTimersByTime(15_000);
    expect(getPowSolveStatus()).toBe('slow');
    void run;
  });

  it('clears to idle when the solve succeeds, so the message disappears', async () => {
    let resolveSolve: (value: string) => void = () => {};
    const run = trackPowSolve(() => new Promise<string>((resolve) => { resolveSolve = resolve; }));
    jest.advanceTimersByTime(20_000);
    expect(getPowSolveStatus()).toBe('slow');
    resolveSolve('42');
    await run;
    expect(getPowSolveStatus()).toBe('idle');
  });

  it('clears to idle on a final timeout or failure too', async () => {
    const run = trackPowSolve(() => Promise.reject(new Error('pow_timeout')));
    jest.advanceTimersByTime(15_000);
    await expect(run).rejects.toThrow('pow_timeout');
    expect(getPowSolveStatus()).toBe('idle');
  });

  it('notifies subscribers on each change and stops after unsubscribe', async () => {
    const seen: string[] = [];
    const unsubscribe = subscribePowSolveStatus(() => seen.push(getPowSolveStatus()));
    await trackPowSolve(async () => '42');
    unsubscribe();
    expect(seen).toEqual(['verifying', 'idle']);
  });

  it('uses the interim wording agreed with the product', () => {
    expect(POW_SLOW_MESSAGE).toBe('Still verifying — this can take a bit longer on some devices.');
  });
});

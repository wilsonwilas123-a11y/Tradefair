import { resolveBackAction, DOUBLE_BACK_EXIT_WINDOW_MS } from '../hardwareBack';

describe('hardware back policy', () => {
  it('navigates back when there is somewhere to go', () => {
    const r = resolveBackAction({ canGoBack: true, now: 1000, lastRootPressAt: null });
    expect(r.action).toBe('go_back');
    expect(r.lastRootPressAt).toBeNull();
  });

  it('warns first at a root screen instead of exiting', () => {
    const r = resolveBackAction({ canGoBack: false, now: 1000, lastRootPressAt: null });
    expect(r.action).toBe('confirm_exit');
    expect(r.lastRootPressAt).toBe(1000);
  });

  it('exits on a second press inside the window', () => {
    const r = resolveBackAction({
      canGoBack: false,
      now: 1000 + DOUBLE_BACK_EXIT_WINDOW_MS - 1,
      lastRootPressAt: 1000,
    });
    expect(r.action).toBe('exit');
  });

  it('warns again once the window has lapsed', () => {
    const r = resolveBackAction({
      canGoBack: false,
      now: 1000 + DOUBLE_BACK_EXIT_WINDOW_MS + 1,
      lastRootPressAt: 1000,
    });
    expect(r.action).toBe('confirm_exit');
    expect(r.lastRootPressAt).toBe(1000 + DOUBLE_BACK_EXIT_WINDOW_MS + 1);
  });

  it('honours a custom window', () => {
    const r = resolveBackAction({
      canGoBack: false,
      now: 1500,
      lastRootPressAt: 1000,
      windowMs: 400,
    });
    expect(r.action).toBe('confirm_exit');
  });
});

/**
 * The foreground-only rule is the promise the consent screen makes, so it is tested here rather
 * than assumed. `apply()` runs synchronously, which is what lets these assertions be plain `toBe`.
 */
import { bandwidthStatus, hasBandwidthProvider, setBandwidthConsent, setBandwidthForeground, setBandwidthProvider } from '../bandwidth';
import type { BandwidthProvider } from '../bandwidth';

function fakeProvider(): BandwidthProvider & { starts: number; stops: number } {
  const p = {
    name: 'fake',
    starts: 0,
    stops: 0,
    start() {
      p.starts += 1;
      return Promise.resolve();
    },
    stop() {
      p.stops += 1;
      return Promise.resolve();
    },
  };
  return p;
}

describe('bandwidth service seam', () => {
  // The module holds one real seam (that is the point of it), so every case starts from
  // "no provider, no consent, app in the foreground" rather than from whatever ran before.
  beforeEach(() => {
    setBandwidthProvider(null);
    setBandwidthConsent(false);
    setBandwidthForeground(true);
  });

  it('does nothing without a provider installed', () => {
    setBandwidthConsent(true);
    setBandwidthForeground(true);
    expect(hasBandwidthProvider()).toBe(false);
    expect(bandwidthStatus().running).toBe(false);
  });

  it('runs only when consent, foreground and a provider all agree', () => {
    const p = fakeProvider();
    setBandwidthProvider(p);
    setBandwidthConsent(false);
    setBandwidthForeground(true);
    expect(bandwidthStatus().running).toBe(false);
    setBandwidthConsent(true);
    expect(bandwidthStatus().running).toBe(true);
    expect(p.starts).toBe(1);
  });

  it('stops the moment the app leaves the foreground', () => {
    const p = fakeProvider();
    setBandwidthProvider(p);
    setBandwidthConsent(true);
    setBandwidthForeground(true);
    setBandwidthForeground(false);
    expect(bandwidthStatus().inForeground).toBe(false);
    expect(bandwidthStatus().running).toBe(false);
    expect(p.stops).toBe(1);
  });

  it('stops on withdrawal of consent, without waiting for the app state', () => {
    const p = fakeProvider();
    setBandwidthProvider(p);
    setBandwidthConsent(true);
    setBandwidthForeground(true);
    setBandwidthConsent(false);
    expect(bandwidthStatus().running).toBe(false);
    expect(p.stops).toBe(1);
  });

  it('hands the job over when a provider is swapped in', () => {
    const stale = fakeProvider();
    const fresh = fakeProvider();
    setBandwidthProvider(stale);
    setBandwidthConsent(true);
    setBandwidthForeground(true);
    expect(bandwidthStatus().running).toBe(true);
    setBandwidthProvider(fresh);
    expect(stale.stops).toBe(1);
    expect(fresh.starts).toBe(1);
    expect(bandwidthStatus().running).toBe(true);
  });

  it('does not resume sharing when a provider is uninstalled', () => {
    const p = fakeProvider();
    setBandwidthProvider(p);
    setBandwidthConsent(true);
    expect(bandwidthStatus().running).toBe(true);
    setBandwidthProvider(null);
    expect(bandwidthStatus().provider).toBe(null);
    expect(bandwidthStatus().running).toBe(false);
    expect(p.stops).toBe(1);
    setBandwidthConsent(true); // re-asserting consent must not resurrect a provider that is gone
    expect(bandwidthStatus().running).toBe(false);
  });
});

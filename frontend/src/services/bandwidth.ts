/**
 * The bandwidth-sharing seam.
 *
 * The consent record and the server gate are real (`PUT /me/consents/bandwidth_sharing`), and the
 * app enforces the foreground-only rule from React Navigation's state: `onForegroundChange` is
 * wired to AppState, so "stop immediately when the app closes" is not a promise handed to a
 * third-party SDK to keep on its own honour.
 *
 * What is NOT here yet: the anyIP / PacketSDK native modules. Both need a publisher account, an
 * approved app id and their own SDK initialiser, none of which exist in this repo. Drop the
 * provider implementation into `provider` and this module starts driving it — nothing else in the
 * app has to change, and the consent check stays in front of it either way.
 */

export type BandwidthProvider = {
  readonly name: string;
  start(): Promise<void>;
  stop(): Promise<void>;
};

/** Set when a provider is signed in and its native module is installed. */
let provider: BandwidthProvider | null = null;
let sharing = false;
let allowed = false;
let inForeground = true;

export function setBandwidthProvider(next: BandwidthProvider | null): void {
  const previous = provider;
  provider = next;
  // Swapping providers has to hand the job over, not leave the old one running and the new one idle.
  if (sharing && previous !== next) {
    sharing = false;
    previous?.stop().catch(() => {});
  }
  apply();
}

export function hasBandwidthProvider(): boolean {
  return provider !== null;
}

function apply(): void {
  const shouldRun = allowed && inForeground && provider !== null;
  if (shouldRun && !sharing) {
    sharing = true;
    provider?.start().catch(() => {
      sharing = false;
    });
  } else if (!shouldRun && sharing) {
    sharing = false;
    provider?.stop().catch(() => {});
  }
}

/** Called with the answer from `/me/consents`. A missing record is treated as "not granted". */
export function setBandwidthConsent(granted: boolean): void {
  allowed = granted;
  apply();
}

export function setBandwidthForeground(active: boolean): void {
  inForeground = active;
  apply();
}

export function bandwidthStatus(): { running: boolean; allowed: boolean; inForeground: boolean; provider: string | null } {
  return { running: sharing, allowed, inForeground, provider: provider?.name ?? null };
}

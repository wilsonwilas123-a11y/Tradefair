import { useEffect, useState } from 'react';
import { Platform } from 'react-native';
import Constants, { ExecutionEnvironment } from 'expo-constants';
import type { NativeAd } from 'react-native-google-mobile-ads';
import { adPrivacyMode, PRODUCTION_NATIVE_UNIT_ID } from './adConfig';

type AdsModule = typeof import('react-native-google-mobile-ads');

/** Required lazily: the native module does not exist in Expo Go and importing it there crashes. */
export function adsModule(): AdsModule | null {
  if (Constants.executionEnvironment === ExecutionEnvironment.StoreClient) return null;
  try {
    return require('react-native-google-mobile-ads') as AdsModule;
  } catch {
    return null;
  }
}

const readyByAge = new Map<boolean, Promise<boolean>>();

/** Consent first, then SDK start-up. Runs once; a failure is retried on the next screen visit. */
function prepareAds(ads: AdsModule, serverIsUnder18: boolean): Promise<boolean> {
  const cached = readyByAge.get(serverIsUnder18);
  if (cached) return cached;

  const pending = (async () => {
    // Fails when offline; the consent saved from an earlier launch still applies.
    await ads.AdsConsent.gatherConsent({
      tagForUnderAgeOfConsent: serverIsUnder18,
    }).catch(() => undefined);
    const { canRequestAds } = await ads.AdsConsent.getConsentInfo();
    // Debug builds only ever load test ads, and the test app ID may have no consent form.
    if (!canRequestAds && !__DEV__) return false;
    await ads.default().setRequestConfiguration({
      maxAdContentRating: ads.MaxAdContentRating.PG,
      ageRestrictedTreatment: serverIsUnder18
        ? ads.AgeRestrictedTreatment.TEEN
        : ads.AgeRestrictedTreatment.UNSPECIFIED,
      tagForUnderAgeOfConsent: serverIsUnder18,
    });
    await ads.default().initialize();
    return true;
  })()
    .then((ok) => {
      if (!ok) readyByAge.delete(serverIsUnder18);
      return ok;
    })
    .catch(() => {
      readyByAge.delete(serverIsUnder18);
      return false;
    });
  readyByAge.set(serverIsUnder18, pending);
  return pending;
}

/** Loads at most one native ad for the screen that calls it. Returns null until (and unless) it loads. */
export function useFeedAd(enabled: boolean, serverIsUnder18: boolean = true): NativeAd | null {
  const [ad, setAd] = useState<NativeAd | null>(null);
  const [wanted, setWanted] = useState(false);
  // Single fail-closed rule (adConfig): teens and unknown-age viewers get
  // non-personalised ads only — never personalised, whatever the feed says.
  const teenSafe = adPrivacyMode(serverIsUnder18) === 'teen_safe';

  // Latches on, so filtering or refreshing the feed does not request another ad.
  useEffect(() => {
    if (enabled) setWanted(true);
  }, [enabled]);

  useEffect(() => {
    const ads = wanted ? adsModule() : null;
    if (!ads) return undefined;
    const unitId = __DEV__
      ? ads.TestIds.NATIVE
      : Platform.select(PRODUCTION_NATIVE_UNIT_ID);
    if (!unitId) return undefined;

    let gone = false;
    let loaded: NativeAd | null = null;
    (async () => {
      if (!(await prepareAds(ads, teenSafe)) || gone) return;
      const next = await ads.NativeAd.createForAdRequest(unitId, {
        requestNonPersonalizedAdsOnly: teenSafe,
      });
      if (gone) {
        next.destroy();
        return;
      }
      loaded = next;
      setAd(next);
    })().catch(() => undefined); // No fill or no network: the box simply never appears.

    return () => {
      gone = true;
      loaded?.destroy();
    };
  }, [wanted, teenSafe]);

  return ad;
}

import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { useColorScheme } from 'react-native';
import {
  DEFAULT_THEME_PREFERENCE,
  isThemePreference,
  lightColors,
  resolveColors,
  type ThemePreference,
  type TradeFairColors,
} from './colors';
import { readJson, writeJson } from '../services/storage';

const STORAGE_KEY = 'tradefair_theme_preference';

export interface ThemePreferenceValue {
  preference: ThemePreference;
  setPreference: (next: ThemePreference) => void;
  colors: TradeFairColors;
}

/** Default context is the white theme, so a screen rendered outside the
 *  provider (tests, previews) still gets the product default, never OS dark. */
const ThemePreferenceContext = createContext<ThemePreferenceValue>({
  preference: DEFAULT_THEME_PREFERENCE,
  setPreference: () => undefined,
  colors: lightColors,
});

export function ThemePreferenceProvider({ children }: { children: React.ReactNode }) {
  const systemScheme = useColorScheme();
  const [preference, setPreferenceState] = useState<ThemePreference>(DEFAULT_THEME_PREFERENCE);

  useEffect(() => {
    let active = true;
    readJson<unknown>(STORAGE_KEY, DEFAULT_THEME_PREFERENCE).then(({ value }) => {
      if (active && isThemePreference(value)) setPreferenceState(value);
    });
    return () => {
      active = false;
    };
  }, []);

  const setPreference = useCallback((next: ThemePreference) => {
    setPreferenceState(next);
    void writeJson(STORAGE_KEY, next);
  }, []);

  const value = useMemo<ThemePreferenceValue>(() => ({
    preference,
    setPreference,
    colors: resolveColors(preference, systemScheme === 'dark'),
  }), [preference, setPreference, systemScheme]);

  return <ThemePreferenceContext.Provider value={value}>{children}</ThemePreferenceContext.Provider>;
}

export function useThemePreference(): ThemePreferenceValue {
  return useContext(ThemePreferenceContext);
}

/** The active palette. White unless the trader chose Dark/System in settings. */
export function useTradeFairColors(): TradeFairColors {
  return useContext(ThemePreferenceContext).colors;
}

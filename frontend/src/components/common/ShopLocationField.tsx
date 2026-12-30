/**
 * ShopLocationField — a location box that completes from places TradeFair already knows.
 *
 * Built for the business setup screen, and for anywhere else a market, street or area is typed. The
 * reason it exists at all: most Nigerian markets and streets are in no mapping service, so a map pin
 * would fail more often than it helps. Instead the field completes from what other traders already
 * entered (`GET /locations/suggest`), which improves every time somebody uses the app, and always
 * accepts a name nobody has typed before.
 *
 * Behaviour that is deliberate:
 * - Suggestions are prefix matches, so "Ike" offers Ikeja and never a name that merely contains it.
 * - While the network is away the field still works: no list appears, and no error is claimed about
 *   the name itself. A location box that reports "not found" for a real market would be a lie.
 * - Selecting a suggestion fills the field; nothing here invents a street, an LGA or coordinates.
 */
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { KeyboardAvoidingView, Platform, StyleSheet, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { MaterialIcons } from '@expo/vector-icons';
import { typography, useTradeFairColors } from '@theme';
import { apiService } from '../../services/api';
import type { LocationSuggestion } from '../../services/api';
import { filterSuggestions, shouldQuery, suggestionKey } from '../../utils/locations';
import { TradeFairMark } from '../../screens/auth/AuthShared';

export interface ShopLocationFieldProps {
  label: string;
  value: string;
  onChangeText: (value: string) => void;
  /** Which source to complete from. The setup screen maps shop position onto this. */
  kind: 'market' | 'street' | 'area';
  /**
   * Names the app already holds locally (the curated LGA list). They appear instantly, before and
   * without any request, and with no text typed at all — which is what makes the LGA box behave like
   * the dropdown the design asks for, while still accepting an area nobody has entered.
   */
  localOptions?: string[];
  placeholder?: string;
  helper?: string;
  state?: string;
  required?: boolean;
  error?: string;
  onSubmitEditing?: () => void;
}

/** Long enough not to fire per keystroke, short enough that the list feels immediate. */
const DEBOUNCE_MS = 220;

// Markets carry the TradeFair mark rather than a generic shop glyph (see `renderKindIcon`).
const KIND_ICON: Record<Exclude<LocationSuggestion['kind'], 'market'>, React.ComponentProps<typeof MaterialIcons>['name']> = {
  street: 'route', area: 'location-city',
};

export const ShopLocationField: React.FC<ShopLocationFieldProps> = ({
  label, value, onChangeText, kind, placeholder, helper, state, required, error, onSubmitEditing,
  localOptions,
}) => {
  const c = useTradeFairColors();
  const s = useMemo(() => makeStyles(c), [c]);
  const [suggestions, setSuggestions] = useState<LocationSuggestion[]>([]);
  const [searched, setSearched] = useState(false);
  const [focused, setFocused] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const live = useRef(true);

  useEffect(() => () => { live.current = false; }, []);

  // Debounced lookup. Every keystroke would mean a request each time a thumb rests on a keyboard.
  useEffect(() => {
    if (timer.current) clearTimeout(timer.current);
    const term = value.trim();
    if (!shouldQuery(term)) {
      setSuggestions([]);
      setSearched(false);
      return undefined;
    }
    timer.current = setTimeout(async () => {
      const res = await apiService.suggestLocations({ q: term, kind, ...(state ? { state } : {}) });
      if (!live.current) return;
      // Only a successful answer updates the list. A failure leaves the field silent: nothing here may
      // tell a trader their market is unknown because a request did not land.
      if (res.success) {
        setSuggestions(filterSuggestions(res.data ?? [], term));
        setSearched(true);
      } else {
        setSuggestions([]);
        setSearched(false);
      }
    }, DEBOUNCE_MS);
    return () => { if (timer.current) clearTimeout(timer.current); };
  }, [value, kind, state]);

  const choose = useCallback((row: LocationSuggestion) => {
    onChangeText(row.label);
    setSuggestions([]);
    setSearched(false);
  }, [onChangeText]);

  const local = useMemo<LocationSuggestion[]>(() => (localOptions ?? []).map((label2) => ({
    kind, label: label2, state: state ?? null, city: null, uses: 1,
  })), [localOptions, kind, state]);
  // With nothing typed, only the curated names are offered; there is no sensible "everything" query.
  const visible = value.trim()
    ? filterSuggestions([...local, ...suggestions], value)
    : local.slice(0, 8);
  const open = focused && (visible.length > 0 || (searched && shouldQuery(value)));

  return (
    <View style={s.field}>
      <Text style={s.label}>{label}{required ? ' *' : ''}</Text>
      <View style={[s.box, focused && !error && s.boxFocused, !!error && s.boxError]}>
        <MaterialIcons name="location-on" size={20} color={c.onSurfaceVariant} />
        <TextInput
          style={s.input}
          value={value}
          onChangeText={onChangeText}
          onFocus={() => setFocused(true)}
          onBlur={() => setFocused(false)}
          onSubmitEditing={onSubmitEditing}
          placeholder={placeholder}
          placeholderTextColor={c.outline}
          accessibilityLabel={label}
          autoCapitalize="words"
          returnKeyType="done"
        />
      </View>
      {!!helper && <Text style={s.helper}>{helper}</Text>}
      {!!error && <Text accessibilityLiveRegion="polite" style={s.error}>{error}</Text>}

      {open && (
        <KeyboardAvoidingView behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
          <View style={s.list}>
            {visible.map((row) => (
              <TouchableOpacity key={suggestionKey(row)} onPress={() => choose(row)} accessibilityRole="button"
                accessibilityLabel={`Use ${row.label}`} style={s.item}>
                {row.kind === 'market'
                  ? <TradeFairMark size={18} />
                  : <MaterialIcons name={KIND_ICON[row.kind]} size={17} color={c.primary} />}
                <Text style={s.itemLabel} numberOfLines={1}>{row.label}</Text>
                {!!row.state && <Text style={s.itemMeta}>{row.state}</Text>}
                {row.uses > 0 && <Text style={s.itemMeta}>{row.uses}</Text>}
              </TouchableOpacity>
            ))}
            {visible.length === 0 && (
              <Text style={s.itemEmpty}>
                No existing match yet. Type the full name and save it — that is how the next trader
                finds it here.
              </Text>
            )}
          </View>
        </KeyboardAvoidingView>
      )}
    </View>
  );
};

type Colors = ReturnType<typeof useTradeFairColors>;

function makeStyles(c: Colors) {
  return StyleSheet.create({
    field: { gap: 6 },
    label: { ...typography.labelLg, color: c.onSurface },
    box: {
      minHeight: 48, borderRadius: 10, borderWidth: 1, borderColor: c.divider, backgroundColor: c.field,
      flexDirection: 'row', alignItems: 'center', gap: 8, paddingHorizontal: 12,
    },
    boxError: { borderColor: c.error },
    boxFocused: { borderColor: c.primary },
    // Transparent: Android draws a thick default box inside `box` otherwise.
    input: { flex: 1, fontSize: 15, paddingVertical: 10, color: c.onSurface, backgroundColor: 'transparent' },
    helper: { ...typography.labelSm, color: c.onSurfaceVariant },
    error: { ...typography.labelSm, color: c.error },
    list: {
      borderWidth: 1, borderColor: c.divider, borderRadius: 10, backgroundColor: c.surface,
      overflow: 'hidden', marginTop: 2,
    },
    item: { flexDirection: 'row', alignItems: 'center', gap: 8, paddingHorizontal: 12, paddingVertical: 11 },
    itemLabel: { ...typography.bodyMd, color: c.onSurface, flexShrink: 1 },
    itemMeta: { ...typography.labelSm, color: c.onSurfaceVariant },
    itemEmpty: { ...typography.labelSm, color: c.onSurfaceVariant, padding: 12 },
  });
}

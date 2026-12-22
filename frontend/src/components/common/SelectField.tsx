/**
 * TradeFair SelectField
 *
 * Dropdown trigger + bottom-sheet option list.
 * `card` variant: compact Android-style field with a floating label.
 * `row` variant: iOS inset-grouped row (label left, value + chevron right).
 *
 * Themed through `useTradeFairColors()` rather than the static `colors` export. `colors` is
 * `lightColors` (`theme/colors.ts:53`), so the previous version rendered a white field and a white
 * sheet on a dark background — visible in the dark mockups for business setup, and invisible in a
 * light-only screenshot, which is how it survived. `useTradeFairColors` is a hook, so the stylesheet
 * is now built per render from the active scheme.
 */

import React, { useMemo, useState } from 'react';
import {
  FlatList,
  Modal,
  Pressable,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
  ViewStyle,
} from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { typography, spacing, borderRadius, maxFontSizeMultipliers, useTradeFairColors } from '@theme';

export interface SelectOption {
  label: string;
  value: string;
}

export interface SelectFieldProps {
  label: string;
  value: string;
  options: SelectOption[];
  onValueChange: (value: string) => void;
  sheetTitle?: string;
  placeholder?: string;
  variant?: 'card' | 'row';
  style?: ViewStyle;
  /** Shown under the trigger, in the same voice as the field label. */
  helper?: string;
  /** Marks the field as required for assistive technology; validation itself stays with the caller. */
  required?: boolean;
}

export const SelectField: React.FC<SelectFieldProps> = ({
  label,
  value,
  options,
  onValueChange,
  sheetTitle,
  placeholder = 'Select',
  variant = 'card',
  style,
  helper,
  required,
}) => {
  const c = useTradeFairColors();
  const styles = useMemo(() => makeStyles(c), [c]);
  const [isOpen, setIsOpen] = useState(false);
  const selected = options.find((option) => option.value === value);
  const isRow = variant === 'row';

  const handleSelect = (nextValue: string) => {
    onValueChange(nextValue);
    setIsOpen(false);
  };

  return (
    <View style={style}>
      <TouchableOpacity
        style={isRow ? styles.rowTrigger : styles.cardTrigger}
        onPress={() => setIsOpen(true)}
        activeOpacity={0.75}
        accessibilityRole="button"
        accessibilityState={{ expanded: isOpen, selected: !!selected }}
        accessibilityLabel={`${label}: ${selected?.label ?? placeholder}. Tap to change.`}
      >
        {isRow ? (
          <>
            <Text style={styles.rowLabel} maxFontSizeMultiplier={maxFontSizeMultipliers.labelMd}>
              {label}
            </Text>
            <View style={styles.rowValueGroup}>
              <Text style={styles.rowValue} numberOfLines={1} maxFontSizeMultiplier={maxFontSizeMultipliers.bodyMd}>
                {selected?.label ?? placeholder}
              </Text>
              <Ionicons name="chevron-forward" size={18} color={c.onSurfaceVariant} />
            </View>
          </>
        ) : (
          <>
            <View style={styles.cardCopy}>
              <Text style={styles.cardLabel} maxFontSizeMultiplier={maxFontSizeMultipliers.labelSm}>
                {label}
                {required ? ' *' : ''}
              </Text>
              <Text
                style={selected ? styles.cardValue : styles.cardPlaceholder}
                numberOfLines={1}
                maxFontSizeMultiplier={maxFontSizeMultipliers.bodyMd}
              >
                {selected?.label ?? placeholder}
              </Text>
            </View>
            <Ionicons name="chevron-down" size={18} color={c.onSurfaceVariant} />
          </>
        )}
      </TouchableOpacity>
      {!!helper && <Text style={styles.helper}>{helper}</Text>}

      <Modal visible={isOpen} transparent animationType="fade" onRequestClose={() => setIsOpen(false)}>
        <View style={styles.modalRoot}>
          <Pressable
            style={StyleSheet.absoluteFill}
            onPress={() => setIsOpen(false)}
            accessibilityRole="button"
            accessibilityLabel="Close list"
          />
          <View style={styles.sheet}>
            <View style={styles.sheetHeader}>
              <Text style={styles.sheetTitle}>{sheetTitle ?? label}</Text>
              <TouchableOpacity
                onPress={() => setIsOpen(false)}
                accessibilityRole="button"
                accessibilityLabel="Close"
                hitSlop={10}
              >
                <Ionicons name="close" size={22} color={c.onSurfaceVariant} />
              </TouchableOpacity>
            </View>
            <FlatList
              data={options}
              keyExtractor={(option) => option.value}
              keyboardShouldPersistTaps="handled"
              ListEmptyComponent={<Text style={styles.emptyOption}>Nothing to pick yet — type it instead.</Text>}
              renderItem={({ item }) => {
                const isSelected = item.value === value;
                return (
                  <TouchableOpacity
                    style={[styles.option, isSelected && styles.optionSelected]}
                    onPress={() => handleSelect(item.value)}
                    activeOpacity={0.75}
                    accessibilityRole="button"
                    accessibilityState={{ selected: isSelected }}
                  >
                    <Text style={styles.optionLabel} maxFontSizeMultiplier={maxFontSizeMultipliers.bodyMd}>
                      {item.label}
                    </Text>
                    {isSelected && <Ionicons name="checkmark" size={18} color={c.primary} />}
                  </TouchableOpacity>
                );
              }}
              ItemSeparatorComponent={() => <View style={styles.separator} />}
            />
          </View>
        </View>
      </Modal>
    </View>
  );
};

type Colors = ReturnType<typeof useTradeFairColors>;

function makeStyles(c: Colors) {
  return StyleSheet.create({
    cardTrigger: {
      minHeight: 52,
      flexDirection: 'row',
      alignItems: 'center',
      gap: spacing.gutterSm,
      borderWidth: 1,
      borderColor: c.divider,
      borderRadius: borderRadius.sm,
      backgroundColor: c.field,
      paddingHorizontal: spacing.gutterMd,
      paddingVertical: spacing.gutterSm,
    },
    cardCopy: { flex: 1, gap: 2 },
    cardLabel: { ...typography.labelSm, color: c.onSurfaceVariant },
    cardValue: { ...typography.bodyMd, color: c.onSurface },
    cardPlaceholder: { ...typography.bodyMd, color: c.outline },
    helper: { ...typography.labelSm, color: c.onSurfaceVariant, marginTop: 4 },
    rowTrigger: {
      minHeight: 48,
      flexDirection: 'row',
      alignItems: 'center',
      justifyContent: 'space-between',
      paddingHorizontal: spacing.gutterLg,
      paddingVertical: spacing.gutterMd,
    },
    rowLabel: { ...typography.bodyMd, color: c.onSurface },
    rowValueGroup: { flexDirection: 'row', alignItems: 'center', gap: spacing.gutterXs },
    rowValue: { ...typography.bodyMd, color: c.onSurfaceVariant },
    modalRoot: { flex: 1, justifyContent: 'flex-end', backgroundColor: 'rgba(0, 0, 0, 0.45)' },
    sheet: {
      maxHeight: '72%',
      backgroundColor: c.surface,
      borderTopLeftRadius: 22,
      borderTopRightRadius: 22,
      paddingTop: 18,
      paddingBottom: 24,
    },
    sheetHeader: {
      flexDirection: 'row',
      alignItems: 'center',
      justifyContent: 'space-between',
      paddingHorizontal: spacing.gutterXl,
      paddingBottom: spacing.gutterMd,
      borderBottomWidth: 1,
      borderBottomColor: c.divider,
    },
    sheetTitle: { ...typography.titleMd, color: c.onSurface },
    option: {
      flexDirection: 'row',
      alignItems: 'center',
      justifyContent: 'space-between',
      paddingHorizontal: spacing.gutterXl,
      paddingVertical: 14,
    },
    optionSelected: { backgroundColor: c.primaryContainer },
    optionLabel: { ...typography.bodyMd, color: c.onSurface },
    emptyOption: { ...typography.bodyMd, color: c.onSurfaceVariant, paddingHorizontal: spacing.gutterXl, paddingVertical: 16 },
    separator: { height: 1, marginLeft: spacing.gutterXl, backgroundColor: c.divider },
  });
}

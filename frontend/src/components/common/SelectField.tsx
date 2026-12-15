/**
 * TradeFair SelectField
 *
 * Dropdown trigger + bottom-sheet option list.
 * `card` variant: compact Android-style field with a floating label.
 * `row` variant: iOS inset-grouped row (label left, value + chevron right).
 */

import React, { useState } from 'react';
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
import { colors, typography, spacing, borderRadius, maxFontSizeMultipliers } from '@theme';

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
}) => {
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
        accessibilityLabel={`${label}: ${selected?.label ?? placeholder}. Tap to change.`}
      >
        {isRow ? (
          <>
            <Text style={styles.rowLabel} maxFontSizeMultiplier={maxFontSizeMultipliers.labelMd}>
              {label}
            </Text>
            <View style={styles.rowValueGroup}>
              <Text style={styles.rowValue} maxFontSizeMultiplier={maxFontSizeMultipliers.bodyMd}>
                {selected?.label ?? placeholder}
              </Text>
              <Ionicons name="chevron-forward" size={18} color={colors.onSurfaceVariant} />
            </View>
          </>
        ) : (
          <>
            <View style={styles.cardCopy}>
              <Text style={styles.cardLabel} maxFontSizeMultiplier={maxFontSizeMultipliers.labelSm}>
                {label}
              </Text>
              <Text style={styles.cardValue} numberOfLines={1} maxFontSizeMultiplier={maxFontSizeMultipliers.bodyMd}>
                {selected?.label ?? placeholder}
              </Text>
            </View>
            <Ionicons name="chevron-down" size={18} color={colors.onSurfaceVariant} />
          </>
        )}
      </TouchableOpacity>

      <Modal
        visible={isOpen}
        transparent
        animationType="fade"
        onRequestClose={() => setIsOpen(false)}
      >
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
                <Ionicons name="close" size={22} color={colors.onSurfaceVariant} />
              </TouchableOpacity>
            </View>
            <FlatList
              data={options}
              keyExtractor={(option) => option.value}
              keyboardShouldPersistTaps="handled"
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
                    {isSelected && (
                      <Ionicons name="checkmark" size={18} color={colors.primary} />
                    )}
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

const styles = StyleSheet.create({
  cardTrigger: {
    minHeight: 52,
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.gutterSm,
    borderWidth: 1,
    borderColor: '#94A3B8',
    borderRadius: borderRadius.sm,
    backgroundColor: colors.surface,
    paddingHorizontal: spacing.gutterMd,
    paddingVertical: spacing.gutterSm,
  },
  cardCopy: {
    flex: 1,
    gap: 2,
  },
  cardLabel: {
    ...typography.labelSm,
    color: colors.onSurfaceVariant,
  },
  cardValue: {
    ...typography.bodyMd,
    color: colors.onSurface,
  },
  rowTrigger: {
    minHeight: 48,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingHorizontal: spacing.gutterLg,
    paddingVertical: spacing.gutterMd,
  },
  rowLabel: {
    ...typography.bodyMd,
    color: colors.onSurface,
  },
  rowValueGroup: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.gutterXs,
  },
  rowValue: {
    ...typography.bodyMd,
    color: colors.onSurfaceVariant,
  },
  modalRoot: {
    flex: 1,
    justifyContent: 'flex-end',
    backgroundColor: 'rgba(16, 34, 31, 0.45)',
  },
  sheet: {
    maxHeight: '72%',
    backgroundColor: colors.surface,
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
    borderBottomColor: colors.outlineVariant,
  },
  sheetTitle: {
    ...typography.titleMd,
    color: colors.onSurface,
  },
  option: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingHorizontal: spacing.gutterXl,
    paddingVertical: 14,
  },
  optionSelected: {
    backgroundColor: colors.primaryContainer,
  },
  optionLabel: {
    ...typography.bodyMd,
    color: colors.onSurface,
  },
  separator: {
    height: 1,
    marginLeft: spacing.gutterXl,
    backgroundColor: colors.outlineVariant,
  },
});

/**
 * TradeFair Picker Component
 *
 * Platform-aware dropdown/picker
 */

import React, { useMemo } from 'react';
import { View, Text, StyleSheet, ViewStyle, Platform } from 'react-native';
import { Picker as RNPicker } from '@react-native-picker/picker';
import { typography, spacing, borderRadius, useTradeFairColors, type TradeFairColors } from '@theme';
import { isIOS, platformSelect } from '@utils/platform';

export interface PickerOption {
  label: string;
  value: string;
}

export interface PickerProps {
  label: string;
  value: string;
  options: PickerOption[];
  onValueChange: (value: string) => void;
  containerStyle?: ViewStyle;
}

export const Picker: React.FC<PickerProps> = ({
  label,
  value,
  options,
  onValueChange,
  containerStyle,
}) => {
  const colors = useTradeFairColors();
  const styles = useMemo(() => makeStyles(colors), [colors]);
  const isIOSPlatform = isIOS();

  return (
    <View style={[styles.container, containerStyle]}>
      <Text style={styles.label}>{label}</Text>
      <View style={[styles.pickerWrapper, isIOSPlatform && styles.pickerWrapperIOS]}>
        <RNPicker
          selectedValue={value}
          onValueChange={onValueChange}
          style={styles.picker}
          itemStyle={isIOSPlatform ? styles.pickerItemIOS : undefined}
        >
          {options.map((option) => (
            <RNPicker.Item
              key={option.value}
              label={option.label}
              value={option.value}
            />
          ))}
        </RNPicker>
      </View>
    </View>
  );
};

function makeStyles(colors: TradeFairColors) {
  return StyleSheet.create({
  container: {
    flex: 1,
  },
  label: {
    ...typography.labelLg,
    color: colors.onSurface,
    marginBottom: spacing.gutterXs,
  },
  pickerWrapper: {
    minHeight: 48,
    borderRadius: platformSelect({
      android: borderRadius.sm,
      ios: 0,
    }),
    backgroundColor: platformSelect({
      android: colors.surface,
      ios: 'transparent',
    }),
    borderWidth: platformSelect({
      android: 1,
      ios: 0,
    }),
    borderColor: colors.outline,
    justifyContent: 'center',
  },
  pickerWrapperIOS: {
    backgroundColor: 'transparent',
    borderWidth: 0,
  },
  picker: {
    ...typography.bodyMd,
    color: colors.onSurface,
  },
  pickerItemIOS: {
    ...typography.bodyMd,
    color: colors.primary,
  },
  });
}

/**
 * A calculator you can reach in one tap.
 *
 * `BusinessCalculator` is a trigger row plus a modal, which is right where your user embedded it on the
 * workspace and inventory screens. From the dashboard's quick-actions grid a tile has to navigate
 * somewhere, and a route that lands on another button would be two taps to do one thing — so this
 * screen mounts the same component already open, and nothing else.
 *
 * "Use in Sale" still goes to Record Sale with the figure prefilled, exactly as it does from Home.
 */
import React, { useMemo } from 'react';
import { ScrollView, StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { MaterialIcons } from '@expo/vector-icons';
import type { NavigationProp } from '@react-navigation/native';
import { typography, useTradeFairColors } from '@theme';
import { BusinessCalculator } from '../components/common/BusinessCalculator';

interface Props { navigation: NavigationProp<any>; businessId?: string }

export const CalculatorScreen: React.FC<Props> = ({ navigation }) => {
  const c = useTradeFairColors();
  const s = useMemo(() => makeStyles(c), [c]);
  return (
    <SafeAreaView style={s.safe}>
      <View style={[s.topBar, { borderColor: c.outlineVariant, backgroundColor: c.surface }]}>
        <TouchableOpacity onPress={() => navigation.goBack()} accessibilityLabel="Go back" style={[s.roundBtn, { borderColor: c.outlineVariant, backgroundColor: c.surface }]}>
          <MaterialIcons name="arrow-back" size={22} color={c.onSurface} />
        </TouchableOpacity>
        <Text style={[typography.titleLg, s.flex, { color: c.onSurface }]}>Calculator</Text>
        <View style={{ width: 36 }} />
      </View>
      <ScrollView contentContainerStyle={s.body} keyboardShouldPersistTaps="handled">
        <BusinessCalculator initiallyOpen
          applyLabel="Use as sale price"
          onApply={(value) => navigation.navigate('RecordSale', { calculatorPrice: value })}
        />
        <View style={s.note}>
          <Text style={[typography.bodySm, { color: c.onSurfaceVariant }]}>
            Applying a figure opens Record Sale with that amount in the unit-price field. The calculator
            does not save anything by itself — nothing is recorded until the sale is saved.
          </Text>
        </View>
      </ScrollView>
    </SafeAreaView>
  );
};

type Colors = ReturnType<typeof useTradeFairColors>;

function makeStyles(c: Colors) {
  return StyleSheet.create({
    safe: { flex: 1, backgroundColor: c.background },
    flex: { flex: 1 },
    body: { padding: 16, gap: 12 },
    topBar: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 8, paddingHorizontal: 16, paddingVertical: 10, borderBottomWidth: StyleSheet.hairlineWidth },
    roundBtn: { width: 36, height: 36, borderRadius: 18, borderWidth: 1, alignItems: 'center', justifyContent: 'center' },
    note: {
      borderWidth: 1, borderColor: c.divider, borderRadius: 12, padding: 12, backgroundColor: c.subtle,
    },
  });
}

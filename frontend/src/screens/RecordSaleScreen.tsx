/**
 * TradeFair Record Sale Screen
 *
 * Quick sale recording with product search, quantity, price, and payment method
 */

import React, { useState } from 'react';
import {
  View,
  Text,
  StyleSheet,
  ScrollView,
  TouchableOpacity,
  SafeAreaView,
  Alert,
  Platform,
  useWindowDimensions,
} from 'react-native';
import { KeyboardAwareScrollView } from 'react-native-keyboard-aware-scroll-view';
import { Button, Input, Chip } from '@components/common';
import { colors, typography, spacing, borderRadius } from '@theme';
import { formatNaira, parseNaira } from '@utils/format';
import { isIOS } from '@utils/platform';
import { createShadow } from '@utils/shadow';
import { MaterialIcons as Icon } from '@expo/vector-icons';
import type { NavigationProp } from '@react-navigation/native';

interface RecordSaleScreenProps {
  navigation: NavigationProp<any>;
}

interface SaleItem {
  productName: string;
  quantity: number;
  unitPrice: number;
  total: number;
}

const paymentMethods = ['Cash', 'Bank Transfer', 'POS', 'Credit'];

export const RecordSaleScreen: React.FC<RecordSaleScreenProps> = ({ navigation }) => {
  const { width: windowWidth } = useWindowDimensions();
  const horizontalInset = windowWidth < 360 ? 16 : windowWidth >= 700 ? 32 : spacing.pageMargin;
  const contentMaxWidth = windowWidth >= 700 ? 640 : 560;
  const stackInputs = windowWidth < 380;
  const [productName, setProductName] = useState('');
  const [quantity, setQuantity] = useState('1');
  const [unitPrice, setUnitPrice] = useState('');
  const [paymentMethod, setPaymentMethod] = useState('Cash');
  const [items, setItems] = useState<SaleItem[]>([]);
  const [loading, setLoading] = useState(false);

  const calculateTotal = () => {
    return items.reduce((sum, item) => sum + item.total, 0);
  };

  const handleAddItem = () => {
    if (!productName || !quantity || !unitPrice) {
      Alert.alert('Error', 'Please fill in product name, quantity, and price');
      return;
    }

    const qty = parseInt(quantity, 10);
    const price = parseNaira(unitPrice);

    if (qty <= 0 || price <= 0) {
      Alert.alert('Error', 'Quantity and price must be greater than zero');
      return;
    }

    const newItem: SaleItem = {
      productName: productName.trim(),
      quantity: qty,
      unitPrice: price,
      total: qty * price,
    };

    setItems([...items, newItem]);
    setProductName('');
    setQuantity('1');
    setUnitPrice('');
  };

  const handleRemoveItem = (index: number) => {
    setItems(items.filter((_, i) => i !== index));
  };

  const handleCompleteSale = async () => {
    if (items.length === 0) {
      Alert.alert('Error', 'Please add at least one item to the sale');
      return;
    }

    setLoading(true);
    try {
      // TODO: Send to backend API
      await new Promise<void>((resolve) => setTimeout(resolve, 1000));

      Alert.alert('Success', `Sale recorded: ${formatNaira(calculateTotal())}`, [
        {
          text: 'OK',
          onPress: () => {
            setItems([]);
            setPaymentMethod('Cash');
            navigation.goBack();
          },
        },
      ]);
    } catch (error: any) {
      Alert.alert('Error', error.message || 'Failed to record sale');
    } finally {
      setLoading(false);
    }
  };

  return (
    <SafeAreaView style={styles.safeArea}>
      {/* Header */}
      <View style={[styles.header, { paddingHorizontal: horizontalInset }]}>
        <TouchableOpacity onPress={() => navigation.goBack()} style={styles.backButton}>
          <Icon name="arrow-back" size={24} color={colors.onSurface} />
        </TouchableOpacity>
        <Text style={styles.headerTitle}>Record Sale</Text>
        <View style={{ width: 24 }} />
      </View>

      <KeyboardAwareScrollView
        style={styles.scrollView}
        contentContainerStyle={[styles.scrollContent, { paddingHorizontal: horizontalInset, width: '100%', maxWidth: contentMaxWidth + horizontalInset * 2, alignSelf: 'center' }]}
        keyboardShouldPersistTaps="handled"
        showsVerticalScrollIndicator={false}
      >
        {/* Add Item Form */}
        <View style={styles.card}>
          <Text style={styles.cardTitle}>Add Item</Text>

          <Input
            label="Product Name"
            value={productName}
            onChangeText={setProductName}
            placeholder="e.g. Rice (50kg bag)"
            containerStyle={styles.input}
          />

          <View style={[styles.row, stackInputs && styles.rowStacked]}>
            <Input
              label="Quantity"
              value={quantity}
              onChangeText={setQuantity}
              placeholder="1"
              keyboardType="number-pad"
              containerStyle={styles.halfInput}
            />
            <Input
              label="Unit Price (₦)"
              value={unitPrice}
              onChangeText={setUnitPrice}
              placeholder="0"
              keyboardType="numeric"
              containerStyle={styles.halfInput}
            />
          </View>

          <Button
            title="Add to Sale"
            onPress={handleAddItem}
            variant="secondary"
            fullWidth
          />
        </View>

        {/* Items List */}
        {items.length > 0 && (
          <View style={styles.card}>
            <Text style={styles.cardTitle}>Sale Items ({items.length})</Text>
            {items.map((item, index) => (
              <View key={index} style={styles.itemRow}>
                <View style={styles.itemContent}>
                  <Text style={styles.itemName}>{item.productName}</Text>
                  <Text style={styles.itemDetails}>
                    {item.quantity} × {formatNaira(item.unitPrice)} = {formatNaira(item.total)}
                  </Text>
                </View>
                <TouchableOpacity
                  onPress={() => handleRemoveItem(index)}
                  style={styles.removeButton}
                >
                  <Icon name="close" size={20} color={colors.error} />
                </TouchableOpacity>
              </View>
            ))}
          </View>
        )}

        {/* Payment Method */}
        {items.length > 0 && (
          <View style={styles.card}>
            <Text style={styles.cardTitle}>Payment Method</Text>
            <View style={styles.chipsContainer}>
              {paymentMethods.map((method) => (
                <Chip
                  key={method}
                  label={method}
                  selected={paymentMethod === method}
                  onPress={() => setPaymentMethod(method)}
                />
              ))}
            </View>
          </View>
        )}

        <View style={styles.bottomSpacer} />
      </KeyboardAwareScrollView>

      {/* Footer with Total */}
      {items.length > 0 && (
        <View style={[styles.footer, { paddingHorizontal: horizontalInset }]}>
          <View style={styles.totalRow}>
            <Text style={styles.totalLabel}>Total</Text>
            <Text style={styles.totalAmount}>{formatNaira(calculateTotal())}</Text>
          </View>
          <Button
            title="Complete Sale & Receipt"
            onPress={handleCompleteSale}
            loading={loading}
            fullWidth
          />
        </View>
      )}
    </SafeAreaView>
  );
};

const styles = StyleSheet.create({
  safeArea: {
    flex: 1,
    backgroundColor: colors.surfaceContainerLow,
  },
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingHorizontal: spacing.pageMargin,
    paddingVertical: spacing.gutterLg,
    backgroundColor: colors.surface,
    borderBottomWidth: 1,
    borderBottomColor: colors.outlineVariant,
  },
  backButton: {
    padding: spacing.gutterXs,
  },
  headerTitle: {
    ...typography.titleLg,
    color: colors.onSurface,
  },
  scrollView: {
    flex: 1,
  },
  scrollContent: {
    padding: spacing.pageMargin,
    gap: spacing.gutterLg,
  },
  card: {
    backgroundColor: colors.surface,
    borderRadius: borderRadius.lg,
    padding: spacing.gutterLg,
    gap: spacing.gutterMd,
    ...createShadow(1),
  },
  cardTitle: {
    ...typography.titleMd,
    color: colors.onSurface,
  },
  input: {
    marginBottom: 0,
  },
  row: {
    flexDirection: 'row',
    gap: spacing.gutterMd,
  },
  rowStacked: {
    flexDirection: 'column',
  },
  halfInput: {
    flex: 1,
  },
  chipsContainer: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: spacing.gutterSm,
  },
  itemRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingVertical: spacing.gutterSm,
    borderBottomWidth: 1,
    borderBottomColor: colors.outlineVariant,
  },
  itemContent: {
    flex: 1,
    gap: spacing.gutterXs,
  },
  itemName: {
    ...typography.labelLg,
    color: colors.onSurface,
  },
  itemDetails: {
    ...typography.labelSm,
    color: colors.onSurfaceVariant,
    fontVariant: ['tabular-nums'],
  },
  removeButton: {
    padding: spacing.gutterXs,
  },
  footer: {
    backgroundColor: colors.surface,
    borderTopWidth: 1,
    borderTopColor: colors.outlineVariant,
    paddingHorizontal: spacing.pageMargin,
    paddingVertical: spacing.gutterLg,
    gap: spacing.gutterMd,
    ...createShadow(2),
  },
  totalRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
  },
  totalLabel: {
    ...typography.titleMd,
    color: colors.onSurface,
  },
  totalAmount: {
    ...typography.headlineMd,
    color: colors.primary,
    fontVariant: ['tabular-nums'],
  },
  bottomSpacer: {
    height: 120,
  },
});

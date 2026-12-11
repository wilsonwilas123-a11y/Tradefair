/**
 * TradeFair Onboarding Illustrations
 *
 * Flat, geometric compositions built from views and outline icons so they
 * render identically on Android and iOS without image assets.
 */

import React, { useEffect, useRef } from 'react';
import {
  Animated,
  Easing,
  StyleProp,
  StyleSheet,
  Text,
  View,
  ViewStyle,
} from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { fontFamily } from '@theme';

const palette = {
  ink: '#10221F',
  muted: '#5D6E68',
  green: '#005641',
  mint: '#A7F3D0',
  mintSoft: '#D5EEE4',
  pale: '#E9F2EC',
  paleDeep: '#DCEDE3',
  warm: '#FCF1D6',
  amberText: '#B45309',
  line: '#E6EDE8',
  white: '#FFFFFF',
} as const;

const CANVAS = { width: 300, height: 320 } as const;

const cardShadow = {
  shadowColor: '#10221F',
  shadowOpacity: 0.08,
  shadowRadius: 10,
  shadowOffset: { width: 0, height: 4 },
  elevation: 3,
} as const;

/** Gentle vertical bob used by the small floating cards. */
const useFloat = (amplitude: number, duration: number, delay: number) => {
  const progress = useRef(new Animated.Value(0)).current;

  useEffect(() => {
    const loop = Animated.loop(
      Animated.sequence([
        Animated.delay(delay),
        Animated.timing(progress, {
          toValue: 1,
          duration,
          easing: Easing.inOut(Easing.sin),
          useNativeDriver: true,
        }),
        Animated.timing(progress, {
          toValue: 0,
          duration,
          easing: Easing.inOut(Easing.sin),
          useNativeDriver: true,
        }),
      ])
    );
    loop.start();
    return () => loop.stop();
  }, [delay, duration, progress]);

  return {
    transform: [
      {
        translateY: progress.interpolate({
          inputRange: [0, 1],
          outputRange: [0, -amplitude],
        }),
      },
    ],
  };
};

/** Slow 3D tilt that gives the main cards depth without WebGL. */
const useTilt = (rotate: number, duration: number) => {
  const progress = useRef(new Animated.Value(0)).current;

  useEffect(() => {
    const loop = Animated.loop(
      Animated.sequence([
        Animated.timing(progress, {
          toValue: 1,
          duration,
          easing: Easing.inOut(Easing.sin),
          useNativeDriver: true,
        }),
        Animated.timing(progress, {
          toValue: 0,
          duration,
          easing: Easing.inOut(Easing.sin),
          useNativeDriver: true,
        }),
      ])
    );
    loop.start();
    return () => loop.stop();
  }, [duration, progress]);

  return {
    transform: [
      { perspective: 900 },
      {
        rotateX: progress.interpolate({
          inputRange: [0, 1],
          outputRange: [`${rotate * 0.4}deg`, `${-rotate * 0.4}deg`],
        }),
      },
      {
        rotateY: progress.interpolate({
          inputRange: [0, 1],
          outputRange: [`${-rotate}deg`, `${rotate}deg`],
        }),
      },
    ],
  };
};

interface FloatProps {
  children: React.ReactNode;
  style: StyleProp<ViewStyle>;
  amplitude?: number;
  duration?: number;
  delay?: number;
}

const Float: React.FC<FloatProps> = ({
  children,
  style,
  amplitude = 6,
  duration = 2800,
  delay = 0,
}) => {
  const float = useFloat(amplitude, duration, delay);
  return <Animated.View style={[style, float]}>{children}</Animated.View>;
};

interface TiltCardProps {
  children: React.ReactNode;
  style: StyleProp<ViewStyle>;
  rotate?: number;
  duration?: number;
}

const TiltCard: React.FC<TiltCardProps> = ({
  children,
  style,
  rotate = 4,
  duration = 4200,
}) => {
  const tilt = useTilt(rotate, duration);
  return <Animated.View style={[style, tilt]}>{children}</Animated.View>;
};

const useDrift = (duration = 9000) => {
  const progress = useRef(new Animated.Value(0)).current;

  useEffect(() => {
    const loop = Animated.loop(
      Animated.sequence([
        Animated.timing(progress, {
          toValue: 1,
          duration,
          easing: Easing.inOut(Easing.sin),
          useNativeDriver: true,
        }),
        Animated.timing(progress, {
          toValue: 0,
          duration,
          easing: Easing.inOut(Easing.sin),
          useNativeDriver: true,
        }),
      ])
    );
    loop.start();
    return () => loop.stop();
  }, [duration, progress]);

  return {
    transform: [
      {
        translateY: progress.interpolate({
          inputRange: [0, 1],
          outputRange: [0, -10],
        }),
      },
      {
        scale: progress.interpolate({
          inputRange: [0, 1],
          outputRange: [1, 1.04],
        }),
      },
    ],
  };
};

const Backdrop: React.FC = () => {
  const drift = useDrift();
  return (
    <Animated.View
      style={[StyleSheet.absoluteFill, drift]}
      pointerEvents="none"
    >
      <View style={styles.blobLarge} />
      <View style={styles.blobSmall} />
      <View style={styles.blobWarm} />
    </Animated.View>
  );
};

export const SellIllustration: React.FC = () => (
  <View style={styles.canvas}>
    <Backdrop />

    {/* Cash / Transfer toggle */}
    <Float style={styles.toggleCard} amplitude={5}>
      <View style={styles.toggleActive}>
        <Text style={styles.toggleActiveText}>Cash</Text>
      </View>
      <Text style={styles.toggleText}>Transfer</Text>
    </Float>

    {/* Phone sale card */}
    <TiltCard style={styles.saleCard} rotate={3.5}>
      <View style={styles.saleHeader}>
        <Text style={styles.saleLabel}>Record Sale</Text>
        <View style={styles.posPill}>
          <Text style={styles.posText}>POS</Text>
        </View>
      </View>
      <Text style={styles.saleAmount}>₦12,500</Text>
      <View style={styles.cashRow}>
        <View style={styles.greenDot} />
        <Text style={styles.cashText}>Cash · Transfer</Text>
      </View>
      <View style={styles.recordedPill}>
        <Ionicons name="checkmark-circle" size={12} color={palette.white} />
        <Text style={styles.recordedText}>Sale recorded</Text>
      </View>
      <View style={styles.ghostLineWide} />
      <View style={styles.ghostLineShort} />
    </TiltCard>

    {/* Receipt confirmation */}
    <Float style={styles.receiptCard} amplitude={7} delay={250}>
      <Ionicons name="receipt-outline" size={14} color={palette.green} />
      <Text style={styles.receiptText}>Receipt sent</Text>
    </Float>

    {/* Floating check */}
    <Float style={styles.checkBadge} amplitude={4} delay={500}>
      <Ionicons name="checkmark" size={18} color={palette.white} />
    </Float>
  </View>
);

export const MoneyIllustration: React.FC = () => (
  <View style={styles.canvas}>
    <Backdrop />

    {/* Low stock alert */}
    <Float style={styles.lowStockPill} amplitude={5} delay={150}>
      <Ionicons name="alert-circle" size={11} color={palette.amberText} />
      <Text style={styles.lowStockText}>Low stock</Text>
    </Float>

    {/* Sales card */}
    <TiltCard style={styles.salesCard} rotate={3} duration={4800}>
      <View style={styles.salesHeader}>
        <Text style={styles.saleLabel}>Today&apos;s sales</Text>
        <View style={styles.growthPill}>
          <Text style={styles.growthText}>+18%</Text>
        </View>
      </View>
      <Text style={styles.salesAmount}>₦48,200</Text>
      <View style={styles.chart}>
        {[18, 26, 34, 20, 44, 28, 46].map((height, index) => (
          <View
            key={index}
            style={[
              styles.bar,
              { height },
              index === 4 ? styles.barActive : styles.barIdle,
            ]}
          />
        ))}
      </View>
      <View style={styles.chartDays}>
        {['M', 'T', 'W', 'T', 'F', 'S', 'S'].map((day, index) => (
          <Text key={`${day}-${index}`} style={styles.chartDay}>
            {day}
          </Text>
        ))}
      </View>
    </TiltCard>

    {/* Debt row */}
    <Float style={styles.debtCard} amplitude={6} delay={350}>
      <View style={styles.avatar}>
        <Text style={styles.avatarText}>M</Text>
      </View>
      <View style={styles.debtCopy}>
        <Text style={styles.debtName}>Mama Ngozi</Text>
        <Text style={styles.debtAmount}>₦8,000 due Friday</Text>
      </View>
      <View style={styles.duePill}>
        <Text style={styles.dueText}>Due</Text>
      </View>
    </Float>
  </View>
);

export const GrowIllustration: React.FC = () => (
  <View style={styles.canvas}>
    <Backdrop />

    {/* Store card */}
    <TiltCard style={styles.storeCard} rotate={3.5}>
      <View style={styles.storeHeader}>
        <View style={styles.storeLogo}>
          <Ionicons name="storefront-outline" size={14} color={palette.green} />
        </View>
        <View style={styles.storeCopy}>
          <Text style={styles.storeName}>Adaeze Store</Text>
          <View style={styles.verifiedPill}>
            <Ionicons name="checkmark-circle" size={8} color={palette.green} />
            <Text style={styles.verifiedText}>Verified</Text>
          </View>
        </View>
      </View>

      <View style={styles.productRow}>
        {[
          { icon: 'cube-outline', price: '₦4,500' },
          { icon: 'bag-outline', price: '₦6,200' },
          { icon: 'pricetag-outline', price: '₦3,900' },
        ].map((product) => (
          <View key={product.price} style={styles.productTile}>
            <Ionicons
              name={product.icon as React.ComponentProps<typeof Ionicons>['name']}
              size={17}
              color={palette.green}
            />
            <Text style={styles.productPrice}>{product.price}</Text>
          </View>
        ))}
      </View>

      <View style={styles.orderRow}>
        <Ionicons name="checkmark-circle" size={11} color={palette.green} />
        <Text style={styles.orderText}>Order received</Text>
      </View>
    </TiltCard>

    {/* Buyer chat bubble */}
    <Float style={styles.chatBubble} amplitude={7} delay={300}>
      <Text style={styles.chatText}>Can I order 4 packs?</Text>
      <Text style={styles.chatMeta}>Verified buyer · Just now</Text>
    </Float>
  </View>
);

const styles = StyleSheet.create({
  canvas: {
    width: CANVAS.width,
    height: CANVAS.height,
    alignSelf: 'center',
  },
  blobLarge: {
    position: 'absolute',
    width: 236,
    height: 236,
    borderRadius: 118,
    left: 26,
    top: 34,
    backgroundColor: palette.pale,
  },
  blobSmall: {
    position: 'absolute',
    width: 112,
    height: 112,
    borderRadius: 56,
    right: -8,
    top: 186,
    backgroundColor: palette.paleDeep,
  },
  blobWarm: {
    position: 'absolute',
    width: 62,
    height: 62,
    borderRadius: 31,
    right: 38,
    top: 38,
    backgroundColor: palette.warm,
  },

  // Slide 1
  toggleCard: {
    position: 'absolute',
    left: 0,
    top: 62,
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
    backgroundColor: palette.white,
    borderRadius: 10,
    paddingHorizontal: 8,
    paddingVertical: 7,
    ...cardShadow,
  },
  toggleActive: {
    backgroundColor: palette.green,
    borderRadius: 6,
    paddingHorizontal: 8,
    paddingVertical: 3,
  },
  toggleActiveText: {
    fontFamily: fontFamily.label,
    fontSize: 9,
    color: palette.white,
  },
  toggleText: {
    fontFamily: fontFamily.body,
    fontSize: 9,
    color: palette.muted,
    marginRight: 2,
  },
  saleCard: {
    position: 'absolute',
    left: 62,
    top: 44,
    width: 186,
    borderRadius: 18,
    backgroundColor: palette.white,
    padding: 13,
    gap: 7,
    ...cardShadow,
  },
  saleHeader: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
  },
  saleLabel: {
    fontFamily: fontFamily.label,
    fontSize: 10,
    color: palette.muted,
  },
  posPill: {
    backgroundColor: palette.mintSoft,
    borderRadius: 5,
    paddingHorizontal: 6,
    paddingVertical: 2,
  },
  posText: {
    fontFamily: fontFamily.label,
    fontSize: 8,
    color: palette.green,
  },
  saleAmount: {
    fontFamily: fontFamily.display,
    fontSize: 25,
    fontWeight: '700',
    color: palette.ink,
    letterSpacing: -0.4,
  },
  cashRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 5,
  },
  greenDot: {
    width: 6,
    height: 6,
    borderRadius: 3,
    backgroundColor: palette.green,
  },
  cashText: {
    fontFamily: fontFamily.body,
    fontSize: 9,
    color: palette.muted,
  },
  recordedPill: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 4,
    alignSelf: 'flex-start',
    backgroundColor: palette.green,
    borderRadius: 6,
    paddingHorizontal: 8,
    paddingVertical: 5,
  },
  recordedText: {
    fontFamily: fontFamily.label,
    fontSize: 9,
    color: palette.white,
  },
  ghostLineWide: {
    height: 5,
    borderRadius: 3,
    backgroundColor: palette.line,
    marginTop: 3,
  },
  ghostLineShort: {
    height: 5,
    width: '55%',
    borderRadius: 3,
    backgroundColor: palette.line,
  },
  receiptCard: {
    position: 'absolute',
    right: 0,
    top: 152,
    flexDirection: 'row',
    alignItems: 'center',
    gap: 5,
    backgroundColor: palette.white,
    borderRadius: 10,
    paddingHorizontal: 9,
    paddingVertical: 8,
    ...cardShadow,
  },
  receiptText: {
    fontFamily: fontFamily.label,
    fontSize: 9,
    color: palette.ink,
  },
  checkBadge: {
    position: 'absolute',
    left: 44,
    top: 214,
    width: 34,
    height: 34,
    borderRadius: 17,
    backgroundColor: palette.green,
    alignItems: 'center',
    justifyContent: 'center',
    ...cardShadow,
  },

  // Slide 2
  lowStockPill: {
    position: 'absolute',
    right: 2,
    top: 42,
    flexDirection: 'row',
    alignItems: 'center',
    gap: 4,
    backgroundColor: '#FEF3C7',
    borderRadius: 999,
    paddingHorizontal: 8,
    paddingVertical: 5,
    ...cardShadow,
  },
  lowStockText: {
    fontFamily: fontFamily.label,
    fontSize: 9,
    color: palette.amberText,
  },
  salesCard: {
    position: 'absolute',
    left: 28,
    top: 66,
    width: 244,
    borderRadius: 18,
    backgroundColor: palette.white,
    padding: 14,
    gap: 8,
    ...cardShadow,
  },
  salesHeader: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
  },
  growthPill: {
    backgroundColor: palette.mintSoft,
    borderRadius: 999,
    paddingHorizontal: 7,
    paddingVertical: 2,
  },
  growthText: {
    fontFamily: fontFamily.label,
    fontSize: 8,
    color: palette.green,
  },
  salesAmount: {
    fontFamily: fontFamily.display,
    fontSize: 23,
    fontWeight: '700',
    color: palette.ink,
    letterSpacing: -0.4,
  },
  chart: {
    height: 48,
    flexDirection: 'row',
    alignItems: 'flex-end',
    justifyContent: 'space-between',
    paddingHorizontal: 2,
  },
  bar: {
    width: 18,
    borderRadius: 4,
  },
  barIdle: {
    backgroundColor: palette.mintSoft,
  },
  barActive: {
    backgroundColor: palette.green,
  },
  chartDays: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    paddingHorizontal: 2,
  },
  chartDay: {
    fontFamily: fontFamily.body,
    fontSize: 7,
    color: palette.muted,
    width: 18,
    textAlign: 'center',
  },
  debtCard: {
    position: 'absolute',
    left: 6,
    top: 214,
    width: 186,
    flexDirection: 'row',
    alignItems: 'center',
    gap: 7,
    backgroundColor: palette.white,
    borderRadius: 12,
    paddingHorizontal: 9,
    paddingVertical: 8,
    ...cardShadow,
  },
  avatar: {
    width: 26,
    height: 26,
    borderRadius: 13,
    backgroundColor: palette.mintSoft,
    alignItems: 'center',
    justifyContent: 'center',
  },
  avatarText: {
    fontFamily: fontFamily.label,
    fontSize: 10,
    color: palette.green,
  },
  debtCopy: {
    flex: 1,
    gap: 1,
  },
  debtName: {
    fontFamily: fontFamily.label,
    fontSize: 10,
    color: palette.ink,
  },
  debtAmount: {
    fontFamily: fontFamily.body,
    fontSize: 8,
    color: palette.muted,
  },
  duePill: {
    backgroundColor: '#FEF3C7',
    borderRadius: 5,
    paddingHorizontal: 6,
    paddingVertical: 2,
  },
  dueText: {
    fontFamily: fontFamily.label,
    fontSize: 7,
    color: palette.amberText,
  },

  // Slide 3
  storeCard: {
    position: 'absolute',
    left: 34,
    top: 52,
    width: 224,
    borderRadius: 18,
    backgroundColor: palette.white,
    padding: 12,
    gap: 10,
    ...cardShadow,
  },
  storeHeader: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
  },
  storeLogo: {
    width: 28,
    height: 28,
    borderRadius: 8,
    backgroundColor: palette.mintSoft,
    alignItems: 'center',
    justifyContent: 'center',
  },
  storeCopy: {
    gap: 2,
  },
  storeName: {
    fontFamily: fontFamily.label,
    fontSize: 11,
    color: palette.ink,
  },
  verifiedPill: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 3,
    alignSelf: 'flex-start',
    backgroundColor: palette.mintSoft,
    borderRadius: 999,
    paddingHorizontal: 5,
    paddingVertical: 1,
  },
  verifiedText: {
    fontFamily: fontFamily.label,
    fontSize: 7,
    color: palette.green,
  },
  productRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
  },
  productTile: {
    width: 62,
    height: 62,
    borderRadius: 9,
    backgroundColor: '#F1F7F3',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 5,
  },
  productPrice: {
    fontFamily: fontFamily.label,
    fontSize: 8,
    color: palette.ink,
  },
  orderRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 4,
  },
  orderText: {
    fontFamily: fontFamily.label,
    fontSize: 8,
    color: palette.green,
  },
  chatBubble: {
    position: 'absolute',
    right: 0,
    top: 176,
    width: 126,
    backgroundColor: palette.white,
    borderRadius: 12,
    borderBottomLeftRadius: 4,
    paddingHorizontal: 10,
    paddingVertical: 9,
    gap: 3,
    ...cardShadow,
  },
  chatText: {
    fontFamily: fontFamily.label,
    fontSize: 10,
    color: palette.ink,
  },
  chatMeta: {
    fontFamily: fontFamily.body,
    fontSize: 7,
    color: palette.muted,
  },
});

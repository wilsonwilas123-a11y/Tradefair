/**
 * TradeFair Onboarding Screen
 *
 * First-launch carousel shown before authentication.
 */

import React, { useEffect, useRef, useState } from 'react';
import {
  Animated,
  Easing,
  SafeAreaView,
  ScrollView,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from 'react-native';
import { fontFamily } from '@theme';
import { authPalette, TradeFairMark } from './auth/AuthShared';
import {
  GrowIllustration,
  MoneyIllustration,
  SellIllustration,
} from './onboarding/OnboardingIllustrations';

interface OnboardingScreenProps {
  onDone: () => void;
}

const SLIDES = [
  {
    id: 'sell',
    title: 'Sell in seconds',
    body: 'Record a sale, split cash from transfer, and send a receipt before your customer leaves the counter.',
    Illustration: SellIllustration,
  },
  {
    id: 'money',
    title: 'Know your money',
    body: 'Track stock, debts and daily profit in one place — no notebook, no guessing at closing time.',
    Illustration: MoneyIllustration,
  },
  {
    id: 'grow',
    title: 'Grow on TradeFair',
    body: 'Open your shop to verified buyers, take orders, and get paid — all from the same app you use to sell.',
    Illustration: GrowIllustration,
  },
] as const;

export const OnboardingScreen: React.FC<OnboardingScreenProps> = ({ onDone }) => {
  const [index, setIndex] = useState(0);
  const enter = useRef(new Animated.Value(0)).current;
  const brandMark = useRef(new Animated.Value(0)).current;
  const brandCopy = useRef(new Animated.Value(0)).current;
  const titleEnter = useRef(new Animated.Value(0)).current;
  const bodyEnter = useRef(new Animated.Value(0)).current;
  const slide = SLIDES[index];
  const isLast = index === SLIDES.length - 1;
  const Illustration = slide.Illustration;

  // Brand entrance runs once when the screen mounts, never between slides.
  useEffect(() => {
    Animated.parallel([
      Animated.timing(brandMark, {
        toValue: 1,
        duration: 320,
        easing: Easing.out(Easing.cubic),
        useNativeDriver: true,
      }),
      Animated.timing(brandCopy, {
        toValue: 1,
        duration: 320,
        delay: 120,
        easing: Easing.out(Easing.cubic),
        useNativeDriver: true,
      }),
    ]).start();
  }, [brandCopy, brandMark]);

  // Slide content: 3D flip for the illustration, staggered text reveal.
  useEffect(() => {
    enter.setValue(0);
    titleEnter.setValue(0);
    bodyEnter.setValue(0);
    Animated.parallel([
      Animated.timing(enter, {
        toValue: 1,
        duration: 420,
        easing: Easing.out(Easing.cubic),
        useNativeDriver: true,
      }),
      Animated.timing(titleEnter, {
        toValue: 1,
        duration: 360,
        delay: 60,
        easing: Easing.out(Easing.cubic),
        useNativeDriver: true,
      }),
      Animated.timing(bodyEnter, {
        toValue: 1,
        duration: 360,
        delay: 140,
        easing: Easing.out(Easing.cubic),
        useNativeDriver: true,
      }),
    ]).start();
  }, [bodyEnter, enter, index, titleEnter]);

  const illustrationEnter = {
    opacity: enter,
    transform: [
      { perspective: 1000 },
      {
        rotateY: enter.interpolate({
          inputRange: [0, 1],
          outputRange: ['16deg', '0deg'],
        }),
      },
      {
        rotateX: enter.interpolate({
          inputRange: [0, 1],
          outputRange: ['5deg', '0deg'],
        }),
      },
      {
        translateY: enter.interpolate({
          inputRange: [0, 1],
          outputRange: [26, 0],
        }),
      },
      {
        scale: enter.interpolate({
          inputRange: [0, 1],
          outputRange: [0.95, 1],
        }),
      },
    ],
  };

  const brandMarkStyle = {
    opacity: brandMark,
    transform: [
      {
        scale: brandMark.interpolate({
          inputRange: [0, 1],
          outputRange: [0.9, 1],
        }),
      },
    ],
  };

  const brandCopyStyle = {
    opacity: brandCopy,
    transform: [
      {
        translateY: brandCopy.interpolate({
          inputRange: [0, 1],
          outputRange: [6, 0],
        }),
      },
    ],
  };

  const titleStyle = {
    opacity: titleEnter,
    transform: [
      {
        translateY: titleEnter.interpolate({
          inputRange: [0, 1],
          outputRange: [12, 0],
        }),
      },
    ],
  };

  const bodyStyle = {
    opacity: bodyEnter,
    transform: [
      {
        translateY: bodyEnter.interpolate({
          inputRange: [0, 1],
          outputRange: [10, 0],
        }),
      },
    ],
  };

  const handleNext = () => {
    if (isLast) {
      onDone();
      return;
    }
    setIndex((current) => current + 1);
  };

  return (
    <SafeAreaView style={styles.safeArea}>
      <View style={styles.topBar}>
        <View style={styles.brandRow}>
          <Animated.View style={brandMarkStyle}>
            <TradeFairMark size={36} />
          </Animated.View>
          <Animated.View style={[styles.brandCopy, brandCopyStyle]}>
            <Text style={styles.brandName}>TradeFair</Text>
            <Text style={styles.brandTagline}>Business made simple</Text>
          </Animated.View>
        </View>
        <TouchableOpacity
          onPress={onDone}
          hitSlop={{ top: 12, bottom: 12, left: 12, right: 12 }}
          activeOpacity={0.6}
          accessibilityRole="button"
          accessibilityLabel="Skip onboarding"
        >
          <Text style={styles.skip}>Skip</Text>
        </TouchableOpacity>
      </View>

      <ScrollView
        contentContainerStyle={styles.content}
        showsVerticalScrollIndicator={false}
      >
        <Animated.View style={[styles.illustration, illustrationEnter]}>
          <Illustration />
        </Animated.View>
        <Animated.View style={titleStyle}>
          <Text style={styles.title}>{slide.title}</Text>
        </Animated.View>
        <Animated.View style={bodyStyle}>
          <Text style={styles.body}>{slide.body}</Text>
        </Animated.View>
      </ScrollView>

      <View style={styles.bottom}>
        <View style={styles.dotsRow}>
          {index > 0 ? (
            <TouchableOpacity
              onPress={() => setIndex((current) => current - 1)}
              style={styles.backButton}
              activeOpacity={0.6}
              accessibilityRole="button"
              accessibilityLabel="Previous slide"
            >
              <Text style={styles.backText}>Back</Text>
            </TouchableOpacity>
          ) : (
            <View style={styles.backSpacer} />
          )}

          <View style={styles.dots} accessibilityRole="tablist">
            {SLIDES.map((item, dotIndex) => (
              <View
                key={item.id}
                style={[styles.dot, dotIndex === index ? styles.dotActive : styles.dotInactive]}
              />
            ))}
          </View>

          <View style={styles.backSpacer} />
        </View>

        <TouchableOpacity
          style={styles.cta}
          onPress={handleNext}
          activeOpacity={0.82}
          accessibilityRole="button"
        >
          <Text style={styles.ctaText}>{isLast ? 'Get started' : 'Next'}</Text>
        </TouchableOpacity>

        {isLast && (
          <Text style={styles.helper}>
            Free full access for Nigerian (+234) numbers. Other numbers can unlock everything with a
            subscription.
          </Text>
        )}
      </View>
    </SafeAreaView>
  );
};

const styles = StyleSheet.create({
  safeArea: {
    flex: 1,
    backgroundColor: authPalette.pale,
  },
  topBar: {
    minHeight: 64,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingHorizontal: 24,
    paddingVertical: 12,
  },
  brandRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 10,
  },
  brandCopy: {
    gap: 1,
  },
  brandName: {
    fontFamily: fontFamily.display,
    color: authPalette.ink,
    fontSize: 19,
    lineHeight: 23,
    fontWeight: '700',
    letterSpacing: -0.2,
  },
  brandTagline: {
    fontFamily: fontFamily.body,
    color: authPalette.muted,
    fontSize: 11,
    lineHeight: 14,
  },
  skip: {
    fontFamily: fontFamily.label,
    color: authPalette.muted,
    fontSize: 15,
    fontWeight: '600',
  },
  content: {
    flexGrow: 1,
    justifyContent: 'center',
    paddingHorizontal: 24,
    paddingBottom: 8,
  },
  illustration: {
    marginBottom: 8,
  },
  title: {
    fontFamily: fontFamily.display,
    color: authPalette.ink,
    fontSize: 34,
    lineHeight: 42,
    fontWeight: '700',
    letterSpacing: -0.6,
    textAlign: 'center',
  },
  body: {
    fontFamily: fontFamily.body,
    color: authPalette.muted,
    fontSize: 16,
    lineHeight: 24,
    textAlign: 'center',
    marginTop: 10,
    paddingHorizontal: 8,
  },
  bottom: {
    paddingHorizontal: 24,
    paddingTop: 8,
    paddingBottom: 16,
    gap: 12,
  },
  dotsRow: {
    flexDirection: 'row',
    alignItems: 'center',
  },
  backButton: {
    flex: 1,
    paddingVertical: 6,
  },
  backText: {
    fontFamily: fontFamily.label,
    color: authPalette.muted,
    fontSize: 15,
    fontWeight: '600',
  },
  backSpacer: {
    flex: 1,
  },
  dots: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
  },
  dot: {
    height: 8,
    borderRadius: 999,
  },
  dotActive: {
    width: 24,
    backgroundColor: authPalette.green,
  },
  dotInactive: {
    width: 8,
    backgroundColor: '#D3DDD6',
  },
  cta: {
    minHeight: 56,
    borderRadius: 12,
    backgroundColor: authPalette.green,
    alignItems: 'center',
    justifyContent: 'center',
  },
  ctaText: {
    fontFamily: fontFamily.headline,
    color: authPalette.white,
    fontSize: 18,
    fontWeight: '700',
  },
  helper: {
    fontFamily: fontFamily.body,
    color: authPalette.muted,
    fontSize: 13,
    lineHeight: 19,
    textAlign: 'center',
    paddingHorizontal: 6,
  },
});

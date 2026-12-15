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
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { fontFamily, maxFontSizeMultipliers } from '@theme';
import { useResponsive } from '@utils/scaling';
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
  const { scale, verticalScale, scaleFont, artworkScale } = useResponsive();
  const insets = useSafeAreaInsets();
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

  const styles = makeStyles();

  return (
    <SafeAreaView style={styles.safeArea}>
      <View style={[styles.topBar, { paddingTop: Math.max(verticalScale(40), insets.top + verticalScale(16)) }]}>
        <View style={styles.brandRow}>
          <Animated.View style={brandMarkStyle}>
            <TradeFairMark size={scaleFont(36)} />
          </Animated.View>
          <Animated.View style={[styles.brandCopy, brandCopyStyle]}>
            <Text style={styles.brandName} maxFontSizeMultiplier={maxFontSizeMultipliers.headlineMd}>
              TradeFair
            </Text>
            <Text style={styles.brandTagline} maxFontSizeMultiplier={maxFontSizeMultipliers.labelSm}>
              Business made simple
            </Text>
          </Animated.View>
        </View>
        <TouchableOpacity
          onPress={onDone}
          hitSlop={{ top: 12, bottom: 12, left: 12, right: 12 }}
          activeOpacity={0.6}
          accessibilityRole="button"
          accessibilityLabel="Skip onboarding"
        >
          <Text style={styles.skip} maxFontSizeMultiplier={maxFontSizeMultipliers.labelMd}>
            Skip
          </Text>
        </TouchableOpacity>
      </View>

      <ScrollView
        contentContainerStyle={styles.content}
        showsVerticalScrollIndicator={false}
      >
        <Animated.View style={[styles.illustration, illustrationEnter]}>
          <View style={[styles.illustrationScale, { transform: [{ scale: artworkScale() }] }]}>
            <Illustration />
          </View>
        </Animated.View>
        <Animated.View style={titleStyle}>
          <Text style={styles.title} maxFontSizeMultiplier={maxFontSizeMultipliers.headlineLg}>
            {slide.title}
          </Text>
        </Animated.View>
        <Animated.View style={bodyStyle}>
          <Text style={styles.body} maxFontSizeMultiplier={maxFontSizeMultipliers.bodyMd}>
            {slide.body}
          </Text>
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
              <Text style={styles.backText} maxFontSizeMultiplier={maxFontSizeMultipliers.labelMd}>
                Back
              </Text>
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
          <Text style={styles.ctaText} maxFontSizeMultiplier={maxFontSizeMultipliers.titleMd}>
            {isLast ? 'Get started' : 'Next'}
          </Text>
        </TouchableOpacity>
      </View>
    </SafeAreaView>
  );
};

function makeStyles() {
  const { scale, verticalScale, scaleFont, artworkScale } = useResponsive();
  return StyleSheet.create({
    safeArea: {
      flex: 1,
      backgroundColor: authPalette.pale,
    },
    topBar: {
      minHeight: verticalScale(72),
      flexDirection: 'row',
      alignItems: 'center',
      justifyContent: 'space-between',
      paddingHorizontal: scale(24),
      paddingTop: verticalScale(40),
      paddingBottom: verticalScale(12),
    },
    brandRow: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: scale(10),
    },
    brandCopy: {
      gap: 1,
    },
    brandName: {
      fontFamily: fontFamily.display,
      color: authPalette.ink,
      fontSize: scaleFont(19),
      lineHeight: scaleFont(23),
      fontWeight: '700',
      letterSpacing: -0.2,
    },
    brandTagline: {
      fontFamily: fontFamily.body,
      color: authPalette.muted,
      fontSize: scaleFont(11),
      lineHeight: scaleFont(14),
    },
    skip: {
      fontFamily: fontFamily.label,
      color: authPalette.muted,
      fontSize: scaleFont(15),
      fontWeight: '600',
    },
    content: {
      flexGrow: 1,
      justifyContent: 'center',
      paddingHorizontal: scale(24),
      paddingBottom: verticalScale(8),
    },
    illustration: {
      marginBottom: verticalScale(8),
    },
    illustrationScale: {
      alignSelf: 'center',
    },
    title: {
      fontFamily: fontFamily.display,
      color: authPalette.ink,
      fontSize: scaleFont(34),
      lineHeight: scaleFont(42),
      fontWeight: '700',
      letterSpacing: -0.6,
      textAlign: 'center',
    },
    body: {
      fontFamily: fontFamily.body,
      color: authPalette.muted,
      fontSize: scaleFont(16),
      lineHeight: scaleFont(24),
      textAlign: 'center',
      marginTop: verticalScale(10),
      paddingHorizontal: scale(8),
    },
    bottom: {
      paddingHorizontal: scale(24),
      paddingTop: verticalScale(8),
      paddingBottom: verticalScale(16),
      gap: verticalScale(12),
    },
    dotsRow: {
      flexDirection: 'row',
      alignItems: 'center',
    },
    backButton: {
      flex: 1,
      paddingVertical: verticalScale(6),
    },
    backText: {
      fontFamily: fontFamily.label,
      color: authPalette.muted,
      fontSize: scaleFont(15),
      fontWeight: '600',
    },
    backSpacer: {
      flex: 1,
    },
    dots: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: scale(6),
    },
    dot: {
      height: verticalScale(8),
      borderRadius: 999,
    },
    dotActive: {
      width: scale(24),
      backgroundColor: authPalette.green,
    },
    dotInactive: {
      width: scale(8),
      backgroundColor: '#D3DDD6',
    },
    cta: {
      minHeight: verticalScale(56),
      borderRadius: scale(12),
      backgroundColor: authPalette.green,
      alignItems: 'center',
      justifyContent: 'center',
    },
    ctaText: {
      fontFamily: fontFamily.headline,
      color: authPalette.white,
      fontSize: scaleFont(18),
      fontWeight: '700',
    },
  });
}

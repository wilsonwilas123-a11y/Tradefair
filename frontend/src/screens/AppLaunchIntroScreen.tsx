import React, { useCallback, useEffect, useRef } from 'react';
import {
  Animated,
  Easing,
  SafeAreaView,
  StyleSheet,
  Text,
  View,
} from 'react-native';
import Svg, { Circle, Polygon, Rect } from 'react-native-svg';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { fontFamily } from '@theme';
import { useResponsive } from '@utils/scaling';

const C = {
  green: '#005F37',
  brightGreen: '#0F7A4A',
  mint: '#7CD9A0',
  amber: '#B45309',
  amberSoft: '#FEF3C7',
  ink: '#181D19',
  muted: '#4B544D',
  line: '#D5DDD6',
  track: '#EAEFE8',
  soft: '#F3F8F4',
  white: '#FFFFFF',
};

interface AppLaunchIntroScreenProps {
  onDone: () => void;
}

export const AppLaunchIntroScreen: React.FC<AppLaunchIntroScreenProps> = ({ onDone }) => {
  const { scale, verticalScale, scaleFont, windowWidth, windowHeight } = useResponsive();
  const insets = useSafeAreaInsets();
  const logo = useRef(new Animated.Value(0.72)).current;
  const logoOpacity = useRef(new Animated.Value(0)).current;
  const leftEcho = useRef(new Animated.Value(0)).current;
  const rightEcho = useRef(new Animated.Value(0)).current;
  const wordmark = useRef(new Animated.Value(0)).current;
  const tagline = useRef(new Animated.Value(0)).current;
  const progress = useRef(new Animated.Value(0)).current;
  const timeout = useRef<ReturnType<typeof setTimeout> | null>(null);
  const finished = useRef(false);

  const finish = useCallback(() => {
    if (finished.current) return;
    finished.current = true;
    if (timeout.current) clearTimeout(timeout.current);
    onDone();
  }, [onDone]);

  const play = useCallback(() => {
    if (timeout.current) clearTimeout(timeout.current);
    finished.current = false;
    logo.setValue(0.72);
    logoOpacity.setValue(0);
    leftEcho.setValue(0);
    rightEcho.setValue(0);
    wordmark.setValue(0);
    tagline.setValue(0);
    progress.setValue(0);

    Animated.parallel([
      Animated.spring(logo, { toValue: 1, friction: 5, tension: 95, useNativeDriver: true }),
      Animated.timing(logoOpacity, { toValue: 1, duration: 280, useNativeDriver: true }),
      Animated.sequence([
        Animated.delay(70),
        Animated.timing(leftEcho, { toValue: 1, duration: 680, easing: Easing.out(Easing.cubic), useNativeDriver: true }),
      ]),
      Animated.sequence([
        Animated.delay(70),
        Animated.timing(rightEcho, { toValue: 1, duration: 680, easing: Easing.out(Easing.cubic), useNativeDriver: true }),
      ]),
      Animated.sequence([
        Animated.delay(120),
        Animated.timing(wordmark, { toValue: 1, duration: 300, easing: Easing.out(Easing.cubic), useNativeDriver: true }),
      ]),
      Animated.sequence([
        Animated.delay(160),
        Animated.timing(tagline, { toValue: 1, duration: 260, easing: Easing.out(Easing.cubic), useNativeDriver: true }),
      ]),
      Animated.timing(progress, { toValue: 1, duration: 1900, easing: Easing.inOut(Easing.ease), useNativeDriver: true }),
    ]).start();

    timeout.current = setTimeout(finish, 2100);
  }, [finish, leftEcho, logo, logoOpacity, progress, rightEcho, tagline, wordmark]);

  useEffect(() => {
    play();
    return () => {
      if (timeout.current) clearTimeout(timeout.current);
    };
  }, [play]);

  const markSize = Math.min(scale(112), Math.max(72, windowHeight * 0.17));
  const horizontalPadding = windowWidth < 360 ? scale(20) : scale(24);
  const stageWidth = Math.min(windowWidth, 448);
  const echoTransform = (value: Animated.Value, x: number, y: number) => ({
    opacity: value.interpolate({ inputRange: [0, 0.45, 1], outputRange: [0, 0.85, 0] }),
    transform: [
      { translateX: value.interpolate({ inputRange: [0, 0.45, 1], outputRange: [x, x / 2, 0] }) },
      { translateY: value.interpolate({ inputRange: [0, 0.45, 1], outputRange: [y, y / 2, 0] }) },
      { scale: value.interpolate({ inputRange: [0, 0.45, 1], outputRange: [0.85, 1.04, 1] }) },
    ],
  });

  return (
    <SafeAreaView style={styles.safeArea}>
      <View style={[styles.stage, { maxWidth: stageWidth, paddingHorizontal: horizontalPadding, paddingTop: Math.max(verticalScale(24), insets.top), paddingBottom: Math.max(verticalScale(28), insets.bottom) }]}>
        <View style={styles.versionWrap}>
          <View style={styles.versionBadge}><View style={styles.liveDot} /><Text style={[styles.version, { fontSize: scaleFont(11), lineHeight: scaleFont(14) }]}>v2.4 · Nigeria &amp; Global</Text></View>
        </View>

        <View style={[styles.centerpiece, { paddingVertical: windowHeight < 620 ? verticalScale(20) : verticalScale(48) }]} accessibilityLabel="TradeFair launch animation">
          <View style={{ width: markSize, height: markSize, marginBottom: verticalScale(24) }}>
            <Animated.View style={[StyleSheet.absoluteFill, echoTransform(leftEcho, -14, -8)]} pointerEvents="none">
              <PavilionMark size={markSize} color={C.mint} crownColor={C.mint} />
            </Animated.View>
            <Animated.View style={[StyleSheet.absoluteFill, echoTransform(rightEcho, 14, 8)]} pointerEvents="none">
              <PavilionMark size={markSize} color={C.brightGreen} crownColor={C.brightGreen} />
            </Animated.View>
            <Animated.View style={[styles.mainMark, { opacity: logoOpacity, transform: [{ scale: logo }] }]}>
              <PavilionMark size={markSize} color={C.green} crownColor={C.brightGreen} />
            </Animated.View>
          </View>

          <Animated.Text style={[styles.wordmark, { fontSize: scaleFont(28), lineHeight: scaleFont(34), opacity: wordmark, transform: [{ translateY: wordmark.interpolate({ inputRange: [0, 1], outputRange: [14, 0] }) }] }]}>
            TradeFair
          </Animated.Text>
          <Animated.Text style={[styles.tagline, { fontSize: scaleFont(12), lineHeight: scaleFont(16), opacity: tagline, transform: [{ translateY: tagline.interpolate({ inputRange: [0, 1], outputRange: [8, 0] }) }] }]}>
            Commerce · Direct · Trusted
          </Animated.Text>
        </View>

        <View style={styles.footer}>
          <View style={[styles.progressTrack, { width: scale(112), height: Math.max(3, verticalScale(4)) }]} accessibilityRole="progressbar" accessibilityLabel="Launching TradeFair">
            <Animated.View style={[styles.progressFill, { width: scale(64), height: '100%', transform: [{ translateX: progress.interpolate({ inputRange: [0, 0.5, 1], outputRange: [-scale(64), 0, scale(112)] }) }] }]} />
          </View>
        </View>
      </View>
    </SafeAreaView>
  );
};

function PavilionMark({ size, color, crownColor }: { size: number; color: string; crownColor: string }) {
  return (
    <Svg width={size} height={size} viewBox="0 0 36 36" fill="none" accessibilityLabel="TradeFair logo">
      <Circle cx="18" cy="7.5" r="2.3" fill={crownColor} />
      <Polygon points="18,11 7.5,17.5 28.5,17.5" fill={color} />
      <Rect x="8.5" y="19.5" width="19" height="2.4" rx="1" fill={color} />
      <Rect x="11" y="22.5" width="2.8" height="6.5" rx="0.8" fill={color} />
      <Rect x="22.2" y="22.5" width="2.8" height="6.5" rx="0.8" fill={color} />
    </Svg>
  );
}

const styles = StyleSheet.create({
  safeArea: { flex: 1, backgroundColor: C.white },
  stage: { flex: 1, width: '100%', alignSelf: 'center', justifyContent: 'space-between', borderLeftWidth: 1, borderRightWidth: 1, borderColor: C.line },
  versionWrap: { alignItems: 'center' },
  versionBadge: { flexDirection: 'row', alignItems: 'center', gap: 7, borderRadius: 999, paddingHorizontal: 10, paddingVertical: 6, backgroundColor: C.amberSoft },
  liveDot: { width: 6, height: 6, borderRadius: 3, backgroundColor: C.amber },
  version: { color: C.muted, fontFamily: fontFamily.label, letterSpacing: 0.15 },
  centerpiece: { flexGrow: 1, alignItems: 'center', justifyContent: 'center', textAlign: 'center' },
  mainMark: { ...StyleSheet.absoluteFill, alignItems: 'center', justifyContent: 'center' },
  wordmark: { color: C.ink, fontFamily: fontFamily.headline, fontWeight: '700', letterSpacing: -0.25, textAlign: 'center' },
  tagline: { color: C.green, fontFamily: fontFamily.label, fontWeight: '600', letterSpacing: 0.2, marginTop: 8, textAlign: 'center' },
  footer: { alignItems: 'center' },
  progressTrack: { overflow: 'hidden', borderRadius: 99, backgroundColor: C.track },
  progressFill: { borderRadius: 99, backgroundColor: C.green },
});

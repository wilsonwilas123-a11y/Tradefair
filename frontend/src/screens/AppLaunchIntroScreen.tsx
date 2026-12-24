import React, { useEffect, useRef } from 'react';
import { AccessibilityInfo, Animated, Easing, StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import Svg, { Circle, Polygon, Rect } from 'react-native-svg';
import { Ionicons } from '@expo/vector-icons';
import { borderRadius, spacing, typography, useTradeFairColors } from '@theme';
import { useAppLocale } from '../i18n';

export function AppLaunchIntroScreen({ onDone }: { onDone: () => void }) {
  const c = useTradeFairColors();
  const { t } = useAppLocale();
  const reveal = useRef(new Animated.Value(0)).current;
  useEffect(() => {
    let active = true;
    AccessibilityInfo.isReduceMotionEnabled().then((reduced) => {
      if (!active) return;
      if (reduced) reveal.setValue(1);
      else Animated.timing(reveal, { toValue: 1, duration: 500, easing: Easing.out(Easing.cubic), useNativeDriver: true }).start();
    }).catch(() => { if (active) reveal.setValue(1); });
    return () => { active = false; reveal.stopAnimation(); };
  }, [reveal]);

  return (
    <SafeAreaView style={[s.safe, { backgroundColor: c.surface }]}>
      <View style={s.stage}>
        <View style={s.top}>
          <View style={[s.pill, { backgroundColor: c.primaryContainer }]}>
            <Ionicons name="flash" size={15} color={c.onPrimaryContainer} />
            <Text style={[typography.labelSm, { color: c.onPrimaryContainer }]}>{t('launchBadge')}</Text>
          </View>
          <Text style={[typography.monoSm, { color: c.onSurfaceVariant }]}>v3.0</Text>
        </View>
        <Animated.View style={[s.center, { opacity: reveal, transform: [{ scale: reveal.interpolate({ inputRange: [0, 1], outputRange: [0.92, 1] }) }] }]}>
          <View style={[s.mark, { backgroundColor: c.primaryContainer }]}>
            <Svg width={68} height={68} viewBox="0 0 48 48">
              <Circle cx={24} cy={10} r={3} fill={c.secondaryContainer} />
              <Polygon points="24,15 10,23.5 38,23.5" fill={c.onPrimaryContainer} />
              <Rect x={11} y={26} width={26} height={3.2} rx={1.4} fill={c.onPrimaryContainer} />
              <Rect x={14.5} y={30.5} width={3.8} height={8.5} rx={1} fill={c.onPrimaryContainer} />
              <Rect x={29.7} y={30.5} width={3.8} height={8.5} rx={1} fill={c.onPrimaryContainer} />
            </Svg>
          </View>
          <Text style={[typography.displayLgMobile, { color: c.onSurface }]}>TradeFair</Text>
          <Text style={[typography.bodyMd, s.copy, { color: c.onSurfaceVariant }]}>
            {t('launchTagline')}
          </Text>
        </Animated.View>
        <TouchableOpacity accessibilityRole="button" onPress={onDone} style={[s.enter, { backgroundColor: c.primaryContainer }]}>
          <Text style={[typography.labelLg, { color: c.onPrimaryContainer }]}>{t('launchEnterMarketplace')}</Text>
        </TouchableOpacity>
      </View>
    </SafeAreaView>
  );
}

const s = StyleSheet.create({
  safe: { flex: 1 },
  stage: { flex: 1, paddingHorizontal: spacing.gutterXl, paddingVertical: spacing.gutterLg, justifyContent: 'space-between', width: '100%', maxWidth: 448, alignSelf: 'center' },
  top: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  pill: { flexDirection: 'row', alignItems: 'center', gap: 5, borderRadius: borderRadius.full, paddingHorizontal: 12, paddingVertical: 6 },
  center: { alignItems: 'center', gap: 12 },
  mark: { width: 96, height: 96, borderRadius: borderRadius.xl, alignItems: 'center', justifyContent: 'center', marginBottom: 8 },
  copy: { textAlign: 'center', maxWidth: 300 },
  enter: { minHeight: 50, borderRadius: 10, alignItems: 'center', justifyContent: 'center' },
  track: { height: 4, borderRadius: 4, overflow: 'hidden', alignSelf: 'center', width: 112 },
  fill: { height: '100%', width: '100%' },
});

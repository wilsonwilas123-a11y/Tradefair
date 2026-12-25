/**
 * The assistant's circle. One element, four behaviours, so the screen reads as the same presence
 * waking up rather than four different widgets:
 *
 * - `ready`     — a slow breath. This is the resting sparkle circle, gently pulsing.
 * - `listening` — rings travel outward from the core while the core pulses quickly.
 * - `thinking`  — a dot orbits the core while it turns the question (and the transcript) over.
 * - `speaking`  — an equaliser dances under the core in time with the spoken reply.
 *
 * Reduced-motion settings freeze every loop at the resting look: the state is still carried by the
 * heading text next to the orb, so nothing is lost, it just stops moving.
 */
import React, { useEffect, useRef, useState } from 'react';
import { AccessibilityInfo, Animated, Easing, StyleSheet, View } from 'react-native';
import { MaterialIcons } from '@expo/vector-icons';
import { useTradeFairColors } from '../theme';

export type VoiceOrbState = 'ready' | 'listening' | 'thinking' | 'speaking';

const BAR_COUNT = 5;

export const VoiceOrb: React.FC<{ state: VoiceOrbState; size?: number }> = ({ state, size = 150 }) => {
  const c = useTradeFairColors();
  const [reduceMotion, setReduceMotion] = useState(false);
  const pulse = useRef(new Animated.Value(1)).current;
  const ringOuter = useRef(new Animated.Value(0)).current;
  const ringInner = useRef(new Animated.Value(0)).current;
  const spin = useRef(new Animated.Value(0)).current;
  const bars = useRef(Array.from({ length: BAR_COUNT }, () => new Animated.Value(0))).current;

  useEffect(() => {
    let cancelled = false;
    AccessibilityInfo.isReduceMotionEnabled().then((enabled) => {
      if (!cancelled) setReduceMotion(enabled);
    }).catch(() => undefined);
    return () => { cancelled = true; };
  }, []);

  useEffect(() => {
    const running: Animated.CompositeAnimation[] = [];
    const loop = (animation: Animated.CompositeAnimation) => {
      running.push(animation);
      animation.start();
    };
    const breathe = (toScale: number, halfPeriodMs: number) => {
      loop(Animated.loop(Animated.sequence([
        Animated.timing(pulse, { toValue: toScale, duration: halfPeriodMs, easing: Easing.inOut(Easing.ease), useNativeDriver: true }),
        Animated.timing(pulse, { toValue: 1, duration: halfPeriodMs, easing: Easing.inOut(Easing.ease), useNativeDriver: true }),
      ])));
    };

    if (!reduceMotion) {
      if (state === 'listening') {
        breathe(1.1, 420);
        const travelling = (value: Animated.Value, duration: number) => (
          Animated.loop(Animated.sequence([
            Animated.timing(value, { toValue: 1, duration, easing: Easing.out(Easing.cubic), useNativeDriver: true }),
            Animated.timing(value, { toValue: 0, duration: 0, useNativeDriver: true }),
          ]))
        );
        loop(travelling(ringInner, 1400));
        loop(travelling(ringOuter, 2100));
      } else if (state === 'speaking') {
        breathe(1.06, 620);
        bars.forEach((bar, i) => {
          const half = 300 + i * 70;
          loop(Animated.loop(Animated.sequence([
            Animated.delay(i * 90),
            Animated.timing(bar, { toValue: 1, duration: half, easing: Easing.inOut(Easing.ease), useNativeDriver: true }),
            Animated.timing(bar, { toValue: 0, duration: half, easing: Easing.inOut(Easing.ease), useNativeDriver: true }),
          ])));
        });
      } else if (state === 'thinking') {
        breathe(1.04, 900);
        loop(Animated.loop(Animated.timing(spin, {
          toValue: 1, duration: 2600, easing: Easing.linear, useNativeDriver: true,
        })));
      } else {
        breathe(1.03, 1500);
      }
    }

    return () => {
      running.forEach((animation) => animation.stop());
      pulse.setValue(1);
      ringInner.setValue(0);
      ringOuter.setValue(0);
      spin.setValue(0);
      bars.forEach((bar) => bar.setValue(0));
    };
  }, [state, reduceMotion, pulse, ringInner, ringOuter, spin, bars]);

  const active = state !== 'ready';
  const coreBackground = active ? c.primaryContainer : c.surfaceContainer;
  const iconColor = active ? c.onPrimaryContainer : c.onSurfaceVariant;
  const ringStyle = (value: Animated.Value) => ({
    opacity: value.interpolate({ inputRange: [0, 1], outputRange: [0.55, 0] }),
    transform: [{ scale: value.interpolate({ inputRange: [0, 1], outputRange: [0.62, 1.5] }) }],
  });
  const orbitSize = size + 44;
  const containerSize = size * 1.8;

  return (
    <View
      accessibilityElementsHidden
      importantForAccessibility="no-hide-descendants"
      style={{ width: containerSize, height: containerSize, alignItems: 'center', justifyContent: 'center' }}
    >
      {state === 'listening' && !reduceMotion ? (
        <>
          <Animated.View style={[s.ring, { width: size, height: size, borderRadius: size / 2, borderColor: c.primary }, ringStyle(ringInner)]} />
          <Animated.View style={[s.ring, { width: size, height: size, borderRadius: size / 2, borderColor: c.primary }, ringStyle(ringOuter)]} />
        </>
      ) : null}

      {state === 'thinking' && !reduceMotion ? (
        <Animated.View
          style={[
            s.orbit,
            {
              width: orbitSize, height: orbitSize, borderRadius: orbitSize / 2,
              transform: [{ rotate: spin.interpolate({ inputRange: [0, 1], outputRange: ['0deg', '360deg'] }) }],
            },
          ]}
        >
          <View style={[s.orbitDot, { backgroundColor: c.primary }]} />
        </Animated.View>
      ) : null}

      <Animated.View
        style={[
          s.core,
          {
            width: size, height: size, borderRadius: size / 2,
            backgroundColor: coreBackground,
            transform: [{ scale: pulse }],
          },
        ]}
      >
        <MaterialIcons name="auto-awesome" size={Math.round(size * 0.36)} color={iconColor} />
      </Animated.View>

      {state === 'speaking' ? (
        <View style={[s.bars, { bottom: size * 0.06 }]}>
          {bars.map((bar, i) => (
            <Animated.View
              key={i}
              style={[
                s.bar,
                {
                  backgroundColor: c.primary,
                  height: bar.interpolate({ inputRange: [0, 1], outputRange: [8, 30] }),
                },
              ]}
            />
          ))}
        </View>
      ) : null}
    </View>
  );
};

const s = StyleSheet.create({
  ring: { position: 'absolute', borderWidth: 2 },
  orbit: { position: 'absolute', alignItems: 'center' },
  orbitDot: { width: 12, height: 12, borderRadius: 6, marginTop: 6 },
  core: { alignItems: 'center', justifyContent: 'center' },
  bars: { position: 'absolute', flexDirection: 'row', alignItems: 'flex-end', gap: 6, height: 34 },
  bar: { width: 6, borderRadius: 3 },
});

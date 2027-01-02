/** Auto-sliding strip of listings under the feed banner. Swipe or wait; it pauses while a finger is on it. */
import React, { useEffect, useRef, useState, type ComponentRef } from 'react';
import { Image, ImageSourcePropType, ScrollView, StyleSheet, Text, TouchableOpacity, View, useWindowDimensions } from 'react-native';
import { MaterialIcons } from '@expo/vector-icons';
import { typography, useTradeFairColors } from '@theme';

export type CarouselSlide = {
  id: string;
  title: string;
  subtitle: string;
  price: string;
  photo?: ImageSourcePropType;
  onPress: () => void;
};

const AUTO_MS = 3500;
const GAP = 12;
const PAD = 16;

export function FeaturedCarousel({ slides }: { slides: CarouselSlide[] }) {
  const c = useTradeFairColors();
  const { width } = useWindowDimensions();
  const slideWidth = width - PAD * 2;
  const step = slideWidth + GAP;
  const count = slides.length;
  const scrollRef = useRef<ComponentRef<typeof ScrollView>>(null);
  const indexRef = useRef(0);
  const pausedRef = useRef(false);
  const [index, setIndex] = useState(0);

  useEffect(() => {
    if (indexRef.current >= count) { indexRef.current = 0; setIndex(0); }
    if (count < 2) return undefined;
    const timer = setInterval(() => {
      if (pausedRef.current) return;
      const next = (indexRef.current + 1) % count;
      indexRef.current = next;
      setIndex(next);
      scrollRef.current?.scrollTo({ x: next * step, animated: true });
    }, AUTO_MS);
    return () => clearInterval(timer);
  }, [count, step]);

  if (count === 0) return null;
  return (
    <View>
      <ScrollView
        ref={scrollRef}
        horizontal
        showsHorizontalScrollIndicator={false}
        snapToInterval={step}
        decelerationRate="fast"
        contentContainerStyle={{ paddingHorizontal: PAD }}
        onScrollBeginDrag={() => { pausedRef.current = true; }}
        onMomentumScrollEnd={(e) => {
          const next = Math.min(count - 1, Math.max(0, Math.round(e.nativeEvent.contentOffset.x / step)));
          indexRef.current = next;
          setIndex(next);
          pausedRef.current = false;
        }}
      >
        {slides.map((slide, i) => (
          <TouchableOpacity
            key={slide.id}
            onPress={slide.onPress}
            accessibilityRole="button"
            accessibilityLabel={slide.title}
            activeOpacity={0.85}
            style={[styles.card, { width: slideWidth, marginRight: i === count - 1 ? 0 : GAP, backgroundColor: c.surface, borderColor: c.divider }]}
          >
            {slide.photo ? (
              <Image source={slide.photo} style={styles.photo} resizeMode="cover" />
            ) : (
              <View style={[styles.photo, { backgroundColor: c.field, alignItems: 'center', justifyContent: 'center' }]}>
                <MaterialIcons name="inventory-2" size={22} color={c.primary} />
              </View>
            )}
            <View style={styles.copy}>
              <Text numberOfLines={1} style={[typography.labelMd, { color: c.onSurface }]}>{slide.title}</Text>
              <Text numberOfLines={1} style={[typography.bodySm, { color: c.onSurfaceVariant }]}>{slide.subtitle}</Text>
            </View>
            <Text style={[typography.monoSm, { color: c.primary }]}>{slide.price}</Text>
          </TouchableOpacity>
        ))}
      </ScrollView>
      {count > 1 && (
        <View style={styles.dots} accessibilityLabel={`Listing ${index + 1} of ${count}`}>
          {slides.map((slide, i) => (
            <View key={slide.id} style={[styles.dot, { width: i === index ? 16 : 6, backgroundColor: i === index ? c.primary : c.divider }]} />
          ))}
        </View>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  card: { flexDirection: 'row', alignItems: 'center', gap: 10, padding: 10, borderRadius: 16, borderWidth: 1 },
  photo: { width: 64, height: 64, borderRadius: 12 },
  copy: { flex: 1, minWidth: 0, gap: 2 },
  dots: { flexDirection: 'row', justifyContent: 'center', alignItems: 'center', gap: 6, marginTop: 10 },
  dot: { height: 6, borderRadius: 3 },
});

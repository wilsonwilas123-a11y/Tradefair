import React, { useRef, useState, type ComponentRef } from 'react';
import {
  Image,
  ImageSourcePropType,
  ScrollView,
  StyleSheet,
  Text,
  TouchableOpacity,
  useWindowDimensions,
  View,
  NativeSyntheticEvent,
  NativeScrollEvent,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { LinearGradient } from 'expo-linear-gradient';
import Svg, { Circle, Polygon, Rect } from 'react-native-svg';

/*
 * First-run intro, matching the Android LaunchIntroScreen: three full-bleed
 * photo slides with a tag, a title and a body, a dot indicator, a gold
 * "Next / Get started free" button, a Skip pill, and a text link that enters
 * the marketplace without an account. The copy is the same English text as
 * the Android app.
 */

const EMERALD_DEEP = '#003B21';
const CITRUS_GOLD = '#FDE400';
const ON_CITRUS_GOLD = '#201C00';

const SLIDES: { image: ImageSourcePropType; tag: string; title: string; body: string }[] = [
  {
    image: require('../assets/intro/img_market_hero.jpg'),
    tag: 'COUNTER POS & RECEIPTS',
    title: 'Sell in seconds.\nEvery kobo accounted.',
    body: 'Record cash or bank transfer sales, issue instant receipts, and run your shop counter without paper books.',
  },
  {
    image: require('../assets/intro/img_product_pantry.jpg'),
    tag: 'INVENTORY & DEBT BOOK',
    title: 'Know your stock\nbefore it runs dry.',
    body: "Catch low stock early, track customer credit with due dates, and see today's real profit at closing.",
  },
  {
    image: require('../assets/intro/img_product_tote.jpg'),
    tag: 'VERIFIED MARKETPLACE',
    title: 'Reach wholesale\nbuyers nationwide.',
    body: 'Open your digital TradeFair storefront with bulk price tiers and direct buyer chat across Nigeria.',
  },
];

export function AppLaunchIntroScreen({ onDone }: { onDone: () => void }) {
  const { width } = useWindowDimensions();
  const scrollRef = useRef<ComponentRef<typeof ScrollView>>(null);
  const [page, setPage] = useState(0);
  const isLast = page === SLIDES.length - 1;
  const current = SLIDES[page];

  const goTo = (index: number) => {
    scrollRef.current?.scrollTo({ x: index * width, animated: true });
    setPage(index);
  };

  const onMomentumEnd = (e: NativeSyntheticEvent<NativeScrollEvent>) => {
    setPage(Math.round(e.nativeEvent.contentOffset.x / width));
  };

  return (
    <View style={s.root}>
      {/* Full-bleed photo stage, one slide per page */}
      <ScrollView
        ref={scrollRef}
        horizontal
        pagingEnabled
        showsHorizontalScrollIndicator={false}
        onMomentumScrollEnd={onMomentumEnd}
        style={StyleSheet.absoluteFill}
      >
        {SLIDES.map((slide, index) => (
          <View key={index} style={[s.slide, { width }]}>
            <Image source={slide.image} style={s.photo} resizeMode="cover" accessibilityLabel={slide.title} />
          </View>
        ))}
      </ScrollView>

      {/* Scrim that fades the photo into the deep emerald canvas */}
      <LinearGradient
        pointerEvents="none"
        colors={[
          'rgba(0,59,33,0.56)',
          'rgba(0,59,33,0)',
          'rgba(0,59,33,0.72)',
          EMERALD_DEEP,
          EMERALD_DEEP,
        ]}
        locations={[0, 0.28, 0.46, 0.6, 1]}
        style={StyleSheet.absoluteFill}
      />

      <SafeAreaView style={s.foreground} edges={['top', 'bottom']}>
        {/* Header: brand on the left, Skip pill on the right */}
        <View style={s.header}>
          <View style={s.brand}>
            <View style={s.mark}>
              <Svg width={22} height={22} viewBox="0 0 48 48">
                <Circle cx={24} cy={10} r={3.5} fill={CITRUS_GOLD} />
                <Polygon points="24,15 10,23.5 38,23.5" fill="#FFFFFF" />
                <Rect x={11} y={26} width={26} height={3.2} rx={1.4} fill="#FFFFFF" />
                <Rect x={14.5} y={30.5} width={3.8} height={8.5} rx={1} fill="#FFFFFF" />
                <Rect x={29.7} y={30.5} width={3.8} height={8.5} rx={1} fill="#FFFFFF" />
              </Svg>
            </View>
            <Text style={s.brandText}>TradeFair</Text>
          </View>
          <TouchableOpacity accessibilityRole="button" onPress={onDone} style={s.skip}>
            <Text style={s.skipText}>Skip</Text>
          </TouchableOpacity>
        </View>

        {/* Copy + indicator + actions */}
        <View style={s.bottom}>
          <View style={s.tagChip}>
            <Text style={s.tagText}>{current.tag}</Text>
          </View>
          <Text style={s.title}>{current.title}</Text>
          <Text style={s.body}>{current.body}</Text>

          <View style={s.indicatorRow}>
            <View style={s.dots}>
              {SLIDES.map((_, index) => (
                <TouchableOpacity
                  key={index}
                  accessibilityRole="button"
                  accessibilityLabel={`Slide ${index + 1}`}
                  onPress={() => goTo(index)}
                  hitSlop={{ top: 10, bottom: 10, left: 4, right: 4 }}
                >
                  <View
                    style={[s.dot, index === page ? s.dotActive : s.dotIdle]}
                  />
                </TouchableOpacity>
              ))}
            </View>
            {page > 0 ? (
              <TouchableOpacity accessibilityRole="button" onPress={() => goTo(page - 1)} style={s.prev}>
                <Text style={s.prevText}>Previous</Text>
              </TouchableOpacity>
            ) : (
              <Text style={s.swipeHint}>Swipe to explore →</Text>
            )}
          </View>

          <TouchableOpacity
            accessibilityRole="button"
            testID="launch_setup_button"
            onPress={() => (isLast ? onDone() : goTo(page + 1))}
            style={s.cta}
          >
            <Text style={s.ctaText}>{isLast ? 'Get started free' : 'Next'}</Text>
          </TouchableOpacity>

          <TouchableOpacity accessibilityRole="button" testID="launch_enter_button" onPress={onDone} style={s.browse}>
            <Text style={s.browseText}>Browse marketplace without an account</Text>
          </TouchableOpacity>
        </View>
      </SafeAreaView>
    </View>
  );
}

const s = StyleSheet.create({
  root: { flex: 1, backgroundColor: EMERALD_DEEP },
  photo: { width: '100%', height: '64%' },
  slide: { height: '100%' },
  foreground: { flex: 1, paddingHorizontal: 24, paddingVertical: 14, justifyContent: 'space-between', maxWidth: 520, width: '100%', alignSelf: 'center' },
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  brand: { flexDirection: 'row', alignItems: 'center', gap: 10 },
  mark: { width: 38, height: 38, borderRadius: 12, backgroundColor: 'rgba(255,255,255,0.16)', alignItems: 'center', justifyContent: 'center' },
  brandText: { color: '#FFFFFF', fontSize: 17, fontWeight: '700', letterSpacing: -0.2 },
  skip: { minHeight: 44, paddingHorizontal: 16, borderRadius: 999, justifyContent: 'center', backgroundColor: 'rgba(0,0,0,0.3)', borderWidth: 1, borderColor: 'rgba(255,255,255,0.22)' },
  skipText: { color: '#FFFFFF', fontSize: 15, fontWeight: '600' },
  bottom: { gap: 14 },
  tagChip: { alignSelf: 'flex-start', borderRadius: 999, paddingHorizontal: 12, paddingVertical: 5, backgroundColor: 'rgba(253,228,0,0.16)', borderWidth: 1, borderColor: 'rgba(253,228,0,0.45)' },
  tagText: { color: CITRUS_GOLD, fontSize: 11, fontWeight: '700', letterSpacing: 0.9 },
  title: { color: '#FFFFFF', fontSize: 31, lineHeight: 36, fontWeight: '800', letterSpacing: -0.6 },
  body: { color: 'rgba(255,255,255,0.8)', fontSize: 15, lineHeight: 22 },
  indicatorRow: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingTop: 2 },
  dots: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  dot: { height: 8, borderRadius: 4 },
  dotActive: { width: 28, backgroundColor: CITRUS_GOLD },
  dotIdle: { width: 8, backgroundColor: 'rgba(255,255,255,0.3)' },
  prev: { minHeight: 48, justifyContent: 'center' },
  prevText: { color: 'rgba(255,255,255,0.78)', fontSize: 16, fontWeight: '600' },
  swipeHint: { color: 'rgba(255,255,255,0.62)', fontSize: 12 },
  cta: { height: 54, borderRadius: 14, backgroundColor: CITRUS_GOLD, alignItems: 'center', justifyContent: 'center' },
  ctaText: { color: ON_CITRUS_GOLD, fontSize: 16, fontWeight: '700' },
  browse: { minHeight: 48, alignItems: 'center', justifyContent: 'center' },
  browseText: { color: 'rgba(255,255,255,0.88)', fontSize: 15, fontWeight: '600' },
});

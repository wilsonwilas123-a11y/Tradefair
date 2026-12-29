/**
 * Where to buy: the market-intelligence screen.
 *
 * This is the UI for the market endpoints: `GET /markets`, `GET /markets/{id}/prices`,
 * `GET /markets/price-history` and
 * `GET /businesses/{id}/market-intel/recommendations`. The service already returns a median rather
 * than a mean — one wild report cannot move it — plus a `reports` count, a confidence label, and the
 * assumptions behind any distance in the ranking. This screen's job is to carry all of that through,
 * instead of rendering a tidy price list that implies more certainty than the data holds.
 *
 * Two honesty rules shape it:
 * - Distances and fuel appear only when the trader types their own shop coordinates. Nothing here
 *   guesses where a business is, because a wrong location silently changes every ranking on the list.
 * - Every row states how many reports it rests on and how old the newest is. `confidence: low` alone
 *   is not actionable; "1 report, yesterday" is.
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  ActivityIndicator, KeyboardAvoidingView, Platform, ScrollView, StyleSheet, Text as NativeText,
  TextInput, type TextProps, TouchableOpacity, View, useWindowDimensions,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import type { NavigationProp } from '@react-navigation/native';
import { MaterialIcons } from '@expo/vector-icons';
import { useTradeFairColors } from '@theme';
import { apiService } from '../../services/api';
import type {
  MarketIntelResult, MarketIntelRow, MarketPriceHistory, MarketPriceRow, MarketRow, Product,
} from '../../services/api';
import { formatMinor } from '../../utils/delivery';
import { parseDecimalText, sanitizeDecimalText, sanitizeIntegerText, sanitizeSignedDecimalText } from '@utils/input';
import {
  ageLabel, assumptionsLine, areaOptions, byName, emptyReason, evidenceLabel, isAging, partitionReports,
  reportAgeDays, spreadPct,
} from '../../utils/market-intel';
import { MarketBrandHeader } from '../../components/MarketBrandHeader';

interface Props {
  navigation: NavigationProp<any>;
  businessId: string;
}

type IconName = React.ComponentProps<typeof MaterialIcons>['name'];

const Text: React.FC<TextProps> = (props) => <NativeText maxFontSizeMultiplier={1.2} {...props} />;

const CONFIDENCE_ICON: Record<MarketIntelRow['confidence'], IconName> = {
  high: 'verified', medium: 'thumbs-up-down', low: 'report-problem',
};

export const MarketIntelScreen: React.FC<Props> = ({ navigation, businessId }) => {
  const c = useTradeFairColors();
  const { width } = useWindowDimensions();
  const s = useMemo(() => makeStyles(c, width < 360), [c, width]);

  const [products, setProducts] = useState<Product[]>([]);
  const [product, setProduct] = useState('');
  const [customProduct, setCustomProduct] = useState(false);
  const [quantity, setQuantity] = useState('1');
  const [lat, setLat] = useState('');
  const [lng, setLng] = useState('');
  const [perKm, setPerKm] = useState('');
  const [showRoute, setShowRoute] = useState(false);

  const [result, setResult] = useState<MarketIntelResult | null>(null);
  const [markets, setMarkets] = useState<MarketRow[] | null>(null);
  const [area, setArea] = useState<string | null>(null);
  const [staleAt, setStaleAt] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [openMarket, setOpenMarket] = useState<string | null>(null);
  const [reports, setReports] = useState<Record<string, MarketPriceRow[]>>({});
  const [checkedProduct, setCheckedProduct] = useState<string | null>(null);
  const [historyDays, setHistoryDays] = useState<7 | 30 | 90>(30);
  const [history, setHistory] = useState<MarketPriceHistory | null>(null);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [historyError, setHistoryError] = useState<string | null>(null);
  const [historyRefresh, setHistoryRefresh] = useState(0);

  // The catalogue comes from the device when there is no network, so the product picker still works.
  useEffect(() => {
    let alive = true;
    apiService.cachedProducts(businessId).then((res) => {
      if (alive) setProducts(byName(res.value ?? []));
    });
    return () => { alive = false; };
  }, [businessId]);

  // How many markets exist at all: this is what separates "nothing reported yet", which a trader can
  // fix by reporting one, from "nobody has mapped this area", which they cannot.
  useEffect(() => {
    let alive = true;
    apiService.listMarkets().then((res) => {
      if (alive && res.success) setMarkets(res.data ?? []);
    });
    return () => { alive = false; };
  }, []);

  const historyUnit = checkedProduct
    ? products.find((p) => p.name.trim().toLowerCase() === checkedProduct.toLowerCase())?.unit
    : undefined;

  useEffect(() => {
    if (!checkedProduct) return undefined;
    let alive = true;
    setHistory(null);
    setHistoryError(null);
    setHistoryLoading(true);
    apiService.marketPriceHistory(checkedProduct, historyUnit, historyDays).then((res) => {
      if (!alive) return;
      setHistoryLoading(false);
      if (res.success && res.data) {
        setHistory(res.data);
      } else {
        setHistoryError(res.error ?? 'Price history could not be loaded right now.');
      }
    }).catch(() => {
      if (alive) {
        setHistoryLoading(false);
        setHistoryError('Price history could not be loaded right now.');
      }
    });
    return () => { alive = false; };
  }, [checkedProduct, historyDays, historyRefresh, historyUnit]);

  const run = useCallback(async () => {
    const name = product.trim();
    if (!name) { setError('Pick or type a product first.'); return; }
    const qty = parseDecimalText(quantity) ?? NaN;
    if (!Number.isFinite(qty) || qty <= 0) { setError('Quantity must be a number above zero.'); return; }

    const latNum = parseDecimalText(lat) ?? NaN;
    const lngNum = parseDecimalText(lng) ?? NaN;
    const hasOrigin = lat.trim() !== '' && lng.trim() !== ''
      && Number.isFinite(latNum) && Number.isFinite(lngNum);
    const fuelPerKm = perKm.trim() ? Math.round((parseDecimalText(perKm) ?? 0) * 100) : 0;

    setError(null);
    setLoading(true);
    setCheckedProduct(name);
    setHistoryRefresh((current) => current + 1);
    // Both coordinates or neither: half a location would rank every market on a distance to the
    // wrong place, and a missing one simply means the ranking ignores transport.
    const res = await apiService.cachedMarketIntel(businessId, {
      product: name, quantity: qty,
      ...(hasOrigin ? { origin_lat: latNum, origin_lng: lngNum, cost_per_km_minor: fuelPerKm } : {}),
    });
    setLoading(false);

    // `refused` means a response arrived and said no. Showing the last cached list over that 4xx would
    // hide the reason (no access to this business, unusable product name), so it is reported instead.
    if (res.refused) { setError('The server refused this request. Check the product name, then try again.'); return; }
    if (!res.value) {
      setError(res.live
        ? 'No prices came back for that product.'
        : 'Nothing cached on this device yet — try again when you have signal.');
      return;
    }
    setResult(res.value);
    setStaleAt(res.staleness ?? null);
    setReports({});
    setOpenMarket(null);
  }, [businessId, product, quantity, lat, lng, perKm]);

  const toggleMarket = useCallback(async (marketId: string, productName: string) => {
    if (openMarket === marketId) { setOpenMarket(null); return; }
    setOpenMarket(marketId);
    if (reports[marketId]) return;
    const res = await apiService.marketPrices(marketId, productName);
    if (res.success && res.data) setReports((prev) => ({ ...prev, [marketId]: res.data ?? [] }));
  }, [openMarket, reports]);

  const maxAge = result?.assumptions.max_age_days ?? 30;
  const ranked = result?.markets ?? [];
  // The area filter narrows what is *displayed*; the backend still ranks everything, so the copy says
  // how many rows are hidden rather than pretending the other markets have no prices.
  const rows = area ? ranked.filter((r) => r.state === area) : ranked;
  const spread = spreadPct(rows);
  const areas = areaOptions(markets);
  const emptyCopy = result && ranked.length === 0
    ? emptyReason(result, { product: result.product, marketsListed: markets?.length ?? null, maxAgeDays: maxAge })
    : '';

  const latestPoint = history?.points[history.points.length - 1] ?? null;

  return (
    <SafeAreaView style={s.safe}>
      <MarketBrandHeader onBack={() => navigation.goBack()} location="Near you" />
      <KeyboardAvoidingView style={s.keyboard} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <ScrollView contentContainerStyle={s.body} keyboardShouldPersistTaps="handled">
        <Text style={s.muted}>
          What traders paid at real markets, ranked by what a load would actually cost you rather than by
          sticker price.
        </Text>
        {markets !== null && (
          <Text style={s.meta}>
            {markets.length === 0
              ? 'No markets are listed yet.'
              : `${markets.length} markets listed · ${areas.slice(0, 5).join(', ')}${areas.length > 5 ? ` +${areas.length - 5} more` : ''}`}
          </Text>
        )}

        {/* Product ------------------------------------------------------------ */}
        <Text style={s.h2}>Product</Text>
        {products.length > 0 && (
          <View style={s.wrap}>
            {products.slice(0, 8).map((p) => (
              <TouchableOpacity key={p.id} onPress={() => { setProduct(p.name); setCustomProduct(false); }}
                accessibilityRole="button" style={[s.chip, product === p.name && !customProduct && s.chipOn]}>
                <Text style={[s.chipText, product === p.name && !customProduct && s.chipOnText]}>{p.name}</Text>
              </TouchableOpacity>
            ))}
            <TouchableOpacity onPress={() => { setCustomProduct(true); setProduct(''); }} accessibilityRole="button"
              style={[s.chip, customProduct && s.chipOn]}>
              <Text style={[s.chipText, customProduct && s.chipOnText]}>Something else</Text>
            </TouchableOpacity>
          </View>
        )}
        {(customProduct || products.length === 0) && (
          <TextInput style={s.input} value={product} onChangeText={setProduct} placeholder="e.g. Rice 50kg"
            placeholderTextColor={c.outline} accessibilityLabel="Product name" maxFontSizeMultiplier={1.2} />
        )}

        <View style={s.row}>
          <Text style={[s.h2, s.flex]}>How many</Text>
          <TextInput style={[s.input, s.small]} value={quantity} onChangeText={(v) => setQuantity(sanitizeIntegerText(v))} keyboardType="numeric"
            accessibilityLabel="Quantity" maxFontSizeMultiplier={1.2} />
        </View>

        {/* Location: optional, explicit, never assumed ------------------------- */}
        <TouchableOpacity onPress={() => setShowRoute((v) => !v)} accessibilityRole="button" style={s.disclosure}>
          <MaterialIcons name={showRoute ? 'expand-less' : 'location-on'} size={18} color={c.primary} />
          <Text style={[s.link, s.flex]}>
            {showRoute ? 'Hide shop location' : 'Add my shop location to include fuel and distance'}
          </Text>
        </TouchableOpacity>
        {showRoute && (
          <View style={s.card}>
            <Text style={s.muted}>
              Optional. Left blank, markets are ranked by goods cost only — this screen never guesses
              where your shop is, because a wrong location quietly changes every ranking below.
            </Text>
            <View style={s.row}>
              <TextInput style={[s.input, s.flex]} value={lat} onChangeText={(v) => setLat(sanitizeSignedDecimalText(v))} keyboardType="decimal-pad"
                placeholder="Latitude (6.52)" placeholderTextColor={c.outline} accessibilityLabel="Shop latitude"
                maxFontSizeMultiplier={1.2} />
              <TextInput style={[s.input, s.flex]} value={lng} onChangeText={(v) => setLng(sanitizeSignedDecimalText(v))} keyboardType="decimal-pad"
                placeholder="Longitude (3.38)" placeholderTextColor={c.outline} accessibilityLabel="Shop longitude"
                maxFontSizeMultiplier={1.2} />
            </View>
            <TextInput style={s.input} value={perKm} onChangeText={(v) => setPerKm(sanitizeDecimalText(v))} keyboardType="decimal-pad"
              placeholder="Fuel cost per km, ₦ (e.g. 300)" placeholderTextColor={c.outline}
              accessibilityLabel="Fuel cost per kilometre" maxFontSizeMultiplier={1.2} />
          </View>
        )}

        {areas.length > 1 && (
          <View style={s.wrap}>
            <TouchableOpacity onPress={() => setArea(null)} accessibilityRole="button"
              style={[s.chip, area === null && s.chipOn]}>
              <Text style={[s.chipText, area === null && s.chipOnText]}>All areas</Text>
            </TouchableOpacity>
            {areas.map((a) => (
              <TouchableOpacity key={a} onPress={() => setArea(a === area ? null : a)} accessibilityRole="button"
                style={[s.chip, area === a && s.chipOn]}>
                <Text style={[s.chipText, area === a && s.chipOnText]}>{a}</Text>
              </TouchableOpacity>
            ))}
          </View>
        )}
        {area && rows.length > 0 && (
          <Text style={s.meta}>
            Showing {area}: {rows.length} of {ranked.length} markets with prices for this product.
          </Text>
        )}

        <TouchableOpacity onPress={run} disabled={loading} accessibilityRole="button" style={[s.button, loading && s.dim]}>
          {loading ? <ActivityIndicator color={c.onPrimary} /> : <Text style={s.buttonText}>Check markets</Text>}
        </TouchableOpacity>
        {error && <Text accessibilityLiveRegion="polite" style={s.error}>{error}</Text>}
        {staleAt && !error && (
          <Text accessibilityLiveRegion="polite" style={s.warn}>
            Saved on this device {staleAt}. There is no network right now, so these figures may have moved.
          </Text>
        )}

        {checkedProduct && (
          <View style={s.historyCard}>
            <Text style={s.historyTitle}>Price history · {checkedProduct}</Text>
            <Text style={s.muted}>Trader-reported prices only. No estimated or generated prices.</Text>
            <View style={s.historyControls}>
              {([7, 30, 90] as const).map((days) => (
                <TouchableOpacity
                  key={days}
                  onPress={() => setHistoryDays(days)}
                  accessibilityRole="button"
                  accessibilityState={{ selected: historyDays === days }}
                  style={[s.historyButton, historyDays === days && s.historyButtonOn]}
                >
                  <Text style={[s.chipText, historyDays === days && s.historyButtonTextOn]}>{days} days</Text>
                </TouchableOpacity>
              ))}
            </View>
            {historyLoading ? (
              <ActivityIndicator color={c.primary} />
            ) : history ? (
              <>
                {history.report_count === 0 && (
                  <Text style={s.empty}>
                    No trader-reported prices for {checkedProduct} in the last {historyDays} days.
                  </Text>
                )}
                <Text style={s.historyValue}>
                  Median: {history.median_price_minor === null ? 'Not available' : formatMinor(history.median_price_minor)}
                  {history.unit ? ` / ${history.unit}` : ''}
                </Text>
                <Text style={s.muted}>
                  {history.report_count} trader report{history.report_count === 1 ? '' : 's'} · source date: {history.source_date ?? 'not available'}
                </Text>
                {history.lowest_price_minor !== null && history.highest_price_minor !== null && (
                  <Text style={s.muted}>
                    Reported range: {formatMinor(history.lowest_price_minor)}–{formatMinor(history.highest_price_minor)}
                  </Text>
                )}
                <Text style={history.thin_data ? s.warn : s.muted}>
                  {history.thin_data ? 'Thin data. ' : ''}{history.reason}
                </Text>
                <View style={s.pointSummary}>
                  <Text style={s.meta}>Most recent daily point</Text>
                  {latestPoint ? (
                    <Text style={s.muted}>
                      {latestPoint.observed_at.slice(0, 10)} · {formatMinor(latestPoint.price_minor)}
                      {history.unit ? ` / ${history.unit}` : ''} · {latestPoint.report_count} report
                      {latestPoint.report_count === 1 ? '' : 's'}
                      {latestPoint.market ? ` · ${latestPoint.market}` : ''}
                    </Text>
                  ) : (
                    <Text style={s.muted}>No daily price point is available in this window.</Text>
                  )}
                </View>
              </>
            ) : (
              <>
                <Text style={s.empty}>
                  {historyError
                    ? `No trader-reported prices could be loaded for ${checkedProduct} right now.`
                    : `No trader-reported prices for ${checkedProduct} in the last ${historyDays} days.`}
                </Text>
                {historyError && <Text style={s.warn}>{historyError}</Text>}
              </>
            )}
          </View>
        )}

        {/* Results ------------------------------------------------------------ */}
        {result && rows.length > 0 && (
          <View style={s.results}>
            <View style={s.row}>
              <Text style={[s.h2, s.flex]} numberOfLines={1}>{result.product} × {result.quantity}</Text>
              {spread !== null && spread > 0 && <Text style={s.save}>up to {spread}% cheaper</Text>}
            </View>
            <Text style={s.assumptions}>{assumptionsLine(result)}</Text>
            {rows.map((row, i) => {
              const age = reportAgeDays(row.latest_report_at);
              const open = openMarket === row.market_id;
              // Substring search on the detail endpoint, exact on the ranking: see partitionReports.
              const shown = reports[row.market_id] ?? [];
              const partitioned = partitionReports(shown, result.product);
              return (
                <View key={row.market_id} style={s.card}>
                  <View style={s.row}>
                    <Text style={s.rank}>{i + 1}</Text>
                    <View style={s.flex}>
                      <Text style={s.marketName}>{row.market}</Text>
                      <Text style={s.muted}>{row.city}{row.state ? ` · ${row.state}` : ''}</Text>
                    </View>
                    <Text style={s.landed}>{formatMinor(row.landed_cost_minor)}</Text>
                  </View>

                  <View style={s.row}>
                    <Text style={s.muted}>
                      {formatMinor(row.median_price_minor)}{row.unit ? ` / ${row.unit}` : ''} median
                    </Text>
                    <Text style={s.flexSpacer} />
                    {row.distance_km !== null && <Text style={s.muted}>{row.distance_km} km</Text>}
                  </View>

                  {row.transport_cost_minor !== null && row.transport_cost_minor > 0 && (
                    <Text style={s.muted}>
                      goods {formatMinor(row.goods_cost_minor)} + fuel {formatMinor(row.transport_cost_minor)}
                    </Text>
                  )}
                  {row.lowest_price_minor < row.median_price_minor && (
                    <Text style={s.muted}>lowest single report {formatMinor(row.lowest_price_minor)}</Text>
                  )}
                  {row.vs_my_cost_pct !== null && (
                    <Text style={row.vs_my_cost_pct < 0 ? s.good : s.bad}>
                      {row.vs_my_cost_pct < 0 ? 'Cheaper' : 'Dearer'} than your recorded cost by{' '}
                      {Math.abs(row.vs_my_cost_pct)}%
                    </Text>
                  )}

                  <View style={s.evidence}>
                    <MaterialIcons name={CONFIDENCE_ICON[row.confidence]} size={14}
                      color={row.confidence === 'low' ? c.error : c.onSurfaceVariant} />
                    <Text style={[s.muted, row.confidence === 'low' && s.warnText]}>
                      {evidenceLabel(row, age)}
                      {isAging(age, maxAge) ? ' · ageing' : ''}
                    </Text>
                  </View>

                  <TouchableOpacity onPress={() => toggleMarket(row.market_id, result.product)} accessibilityRole="button" style={s.reportToggle}>
                    <Text style={s.link}>{open ? 'Hide reported prices' : 'See reported prices'}</Text>
                  </TouchableOpacity>
                  {open && (
                    <View style={s.reports}>
                      {partitioned.exact.length === 0 && (
                        <Text style={s.muted}>No report at this market carries that exact product name.</Text>
                      )}
                      {partitioned.exact.map((r, idx) => (
                        <View key={`${r.product}-${idx}`} style={s.reportRow}>
                          <Text style={s.flex} numberOfLines={1}>{r.product}</Text>
                          <Text style={s.reportPrice}>{formatMinor(r.price_minor)}</Text>
                          <Text style={s.muted}>{ageLabel(reportAgeDays(r.observed_at))}</Text>
                        </View>
                      ))}
                      {partitioned.other.length > 0 && (
                        <Text style={s.meta}>
                          + {partitioned.other.length} report
                          {partitioned.other.length === 1 ? '' : 's'} with a similar name (
                          {partitioned.other.slice(0, 2).map((r) => r.product).join(', ')}
                          {partitioned.other.length > 2 ? ', …' : ''}) — a different product, priced separately.
                        </Text>
                      )}
                    </View>
                  )}
                </View>
              );
            })}
          </View>
        )}

        {result && rows.length === 0 && ranked.length > 0 && (
          // The list is empty because of the area filter, not because nobody reported a price. Saying
          // "no data" here would be a lie the trader could act on by skipping the whole screen.
          <Text style={s.empty}>
            None of the {ranked.length} markets with prices for {result.product} are in {area}. Clear the
            filter to see them.
          </Text>
        )}
        {emptyCopy && <Text style={s.empty}>{emptyCopy}</Text>}

        <Text style={s.footer}>
          A median is used rather than an average, so one mistyped figure cannot set the ranking, and
          reports older than {maxAge} days are excluded. These are prices traders paid at the time —
          confirm before you travel.
        </Text>
      </ScrollView>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
};

type Colors = ReturnType<typeof useTradeFairColors>;

function makeStyles(c: Colors, compact: boolean) {
  return StyleSheet.create({
    safe: { flex: 1, backgroundColor: c.background },
    keyboard: { flex: 1, minWidth: 0 },
    body: { flexGrow: 1, minWidth: 0, padding: compact ? 14 : 16, gap: 12, paddingBottom: 40 },
    row: { flexDirection: 'row', alignItems: 'center', gap: 8 },
    wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
    flex: { flex: 1, flexShrink: 1, minWidth: 0 },
    flexSpacer: { flex: 1 },
    h2: { fontSize: 15, fontWeight: '700', color: c.onSurface },
    muted: { fontSize: 13, color: c.onSurfaceVariant },
    link: { color: c.primary, fontWeight: '600', fontSize: 13 },
    input: {
      borderWidth: 1, borderColor: c.divider, borderRadius: 12, padding: 12, minHeight: 44, fontSize: 16,
      color: c.onSurface, backgroundColor: c.field,
    },
    small: { width: 80, minHeight: 44, textAlign: 'center' },
    chip: {
      borderWidth: 1, borderColor: c.divider, borderRadius: 18, paddingHorizontal: 12, paddingVertical: 7,
      backgroundColor: c.surface, minHeight: 44, justifyContent: 'center',
    },
    chipOn: { backgroundColor: c.primary, borderColor: c.primary },
    chipText: { color: c.onSurface, fontSize: 13 },
    chipOnText: { color: c.onPrimary, fontSize: 13, fontWeight: '700' },
    disclosure: { flexDirection: 'row', alignItems: 'center', gap: 8, paddingVertical: 6, minHeight: 44 },
    card: { borderWidth: 1, borderColor: c.divider, borderRadius: 14, padding: 12, gap: 6, backgroundColor: c.surface },
    button: { backgroundColor: c.primary, borderRadius: 12, padding: 14, minHeight: 48, alignItems: 'center', justifyContent: 'center' },
    buttonText: { color: c.onPrimary, fontWeight: '700', fontSize: 15 },
    dim: { opacity: 0.5 },
    error: { color: c.error, fontSize: 13 },
    warn: { color: c.onSurfaceVariant, fontSize: 13, fontStyle: 'italic' },
    warnText: { color: c.error },
    good: { color: c.primary, fontSize: 13, fontWeight: '600' },
    bad: { color: c.error, fontSize: 13 },
    results: { gap: 10 },
    assumptions: { fontSize: 12, color: c.onSurfaceVariant, fontStyle: 'italic' },
    meta: { fontSize: 12, color: c.onSurfaceVariant, fontVariant: ['tabular-nums'] },
    save: { fontSize: 13, fontWeight: '700', color: c.primary },
    rank: { width: 22, fontSize: 15, fontWeight: '700', color: c.onSurfaceVariant },
    marketName: { fontSize: 15, fontWeight: '700', color: c.onSurface },
    landed: { fontSize: 17, fontWeight: '700', color: c.primary, fontVariant: ['tabular-nums'] },
    evidence: { flexDirection: 'row', alignItems: 'center', gap: 4 },
    reports: { borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: c.divider, paddingTop: 6, gap: 4 },
    reportToggle: { minHeight: 44, justifyContent: 'center' },
    reportRow: { flexDirection: 'row', alignItems: 'center', gap: 8 },
    reportPrice: { fontWeight: '700', color: c.onSurface, fontVariant: ['tabular-nums'] },
    historyCard: { borderWidth: 1, borderColor: c.divider, borderRadius: 14, padding: 12, gap: 8, backgroundColor: c.surface, minWidth: 0 },
    historyTitle: { fontSize: 16, fontWeight: '700', color: c.onSurface, flexShrink: 1 },
    historyValue: { fontSize: 16, fontWeight: '700', color: c.primary, flexShrink: 1 },
    historyControls: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
    historyButton: { minHeight: 44, minWidth: 72, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 10, borderWidth: 1, borderColor: c.divider, borderRadius: 18 },
    historyButtonOn: { backgroundColor: c.primary, borderColor: c.primary },
    historyButtonTextOn: { color: c.onPrimary, fontWeight: '700' },
    pointSummary: { borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: c.divider, paddingTop: 8, gap: 4 },
    footer: { fontSize: 12, color: c.onSurfaceVariant, marginTop: 8 },
    empty: { fontSize: 14, color: c.onSurfaceVariant, textAlign: 'center', marginTop: 16 },
  });
}

/**
 * Native host (iOS / Android): shows the image maze check in a WebView.
 * The page itself (challengePage.generated.ts) runs the proof-of-work, draws the maze,
 * captures the drag and posts the token back here.
 */
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Modal, Pressable, SafeAreaView, StyleSheet, Text, View } from 'react-native';
import { WebView, type WebViewMessageEvent } from 'react-native-webview';
import {
  originOf,
  parseChallengeMessage,
  registerChallengeProvider,
  type ChallengeResult,
} from './challengeBroker';
import { challengePageHtml } from './challengePage.generated';

export function MazeChallengeHost(): React.JSX.Element | null {
  const [request, setRequest] = useState<{ apiBaseUrl: string } | null>(null);
  const resolverRef = useRef<((result: ChallengeResult | null) => void) | null>(null);
  const pendingRef = useRef<Promise<ChallengeResult | null> | null>(null);

  const finish = useCallback((result: ChallengeResult | null) => {
    const resolve = resolverRef.current;
    resolverRef.current = null;
    pendingRef.current = null;
    setRequest(null);
    resolve?.(result);
  }, []);

  useEffect(() => {
    registerChallengeProvider((apiBaseUrl) => {
      // One check at a time: a second caller waits for the same answer.
      if (pendingRef.current) return pendingRef.current;
      pendingRef.current = new Promise<ChallengeResult | null>((resolve) => {
        resolverRef.current = resolve;
        setRequest({ apiBaseUrl });
      });
      return pendingRef.current;
    });
    return () => registerChallengeProvider(null);
  }, []);

  const html = useMemo(
    () => (request ? challengePageHtml(request.apiBaseUrl) : ''),
    [request],
  );

  if (!request) return null;

  const onMessage = (event: WebViewMessageEvent) => {
    const result = parseChallengeMessage(event.nativeEvent.data);
    if (result) finish(result);
  };

  return (
    <Modal visible animationType="slide" onRequestClose={() => finish(null)}>
      <SafeAreaView style={styles.root}>
        <View style={styles.header}>
          <Text style={styles.title}>Security check</Text>
          <Pressable onPress={() => finish(null)} accessibilityRole="button">
            <Text style={styles.cancel}>Cancel</Text>
          </Pressable>
        </View>
        <WebView
          originWhitelist={[originOf(request.apiBaseUrl), 'about:blank']}
          source={{ html, baseUrl: request.apiBaseUrl }}
          onMessage={onMessage}
          javaScriptEnabled
          domStorageEnabled={false}
          thirdPartyCookiesEnabled={false}
          sharedCookiesEnabled={false}
          cacheEnabled={false}
          style={styles.web}
        />
      </SafeAreaView>
    </Modal>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: '#ffffff' },
  header: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    paddingHorizontal: 16,
    paddingVertical: 12,
  },
  title: { fontSize: 16, fontWeight: '600', color: '#111111' },
  cancel: { fontSize: 15, color: '#111111' },
  web: { flex: 1 },
});

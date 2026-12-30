/// <reference lib="dom" />
/**
 * Web host (react-native-web): shows the image maze check in an iframe overlay.
 * The iframe inherits this page's origin, so the page's fetch calls are same-origin
 * with the API's CORS rules. The page is first-party code bundled with the app.
 */
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  parseChallengeMessage,
  registerChallengeProvider,
  type ChallengeResult,
} from './challengeBroker';
import { challengePageHtml } from './challengePage.generated';

export function MazeChallengeHost(): React.JSX.Element | null {
  const [request, setRequest] = useState<{ apiBaseUrl: string } | null>(null);
  const resolverRef = useRef<((result: ChallengeResult | null) => void) | null>(null);
  const pendingRef = useRef<Promise<ChallengeResult | null> | null>(null);
  const frameRef = useRef<HTMLIFrameElement | null>(null);

  const finish = useCallback((result: ChallengeResult | null) => {
    const resolve = resolverRef.current;
    resolverRef.current = null;
    pendingRef.current = null;
    setRequest(null);
    resolve?.(result);
  }, []);

  useEffect(() => {
    registerChallengeProvider((apiBaseUrl) => {
      if (pendingRef.current) return pendingRef.current;
      pendingRef.current = new Promise<ChallengeResult | null>((resolve) => {
        resolverRef.current = resolve;
        setRequest({ apiBaseUrl });
      });
      return pendingRef.current;
    });
    return () => registerChallengeProvider(null);
  }, []);

  useEffect(() => {
    if (!request) return undefined;
    const onMessage = (event: MessageEvent) => {
      // Only the check's own frame may answer.
      if (!frameRef.current || event.source !== frameRef.current.contentWindow) return;
      const result = parseChallengeMessage(event.data);
      if (result) finish(result);
    };
    window.addEventListener('message', onMessage);
    return () => window.removeEventListener('message', onMessage);
  }, [request, finish]);

  const html = useMemo(
    () => (request ? challengePageHtml(request.apiBaseUrl) : ''),
    [request],
  );

  if (!request) return null;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Security check"
      style={{
        position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.5)', zIndex: 1000,
        display: 'flex', alignItems: 'center', justifyContent: 'center',
      }}
    >
      <div
        style={{
          background: '#ffffff', borderRadius: 12, width: 'min(480px, 94vw)',
          height: 'min(640px, 90vh)', display: 'flex', flexDirection: 'column', overflow: 'hidden',
        }}
      >
        <div
          style={{
            display: 'flex', justifyContent: 'space-between', alignItems: 'center',
            padding: '10px 14px', fontWeight: 600,
          }}
        >
          <span>Security check</span>
          <button type="button" onClick={() => finish(null)}>Cancel</button>
        </div>
        <iframe
          ref={frameRef}
          title="Security check"
          srcDoc={html}
          style={{ flex: 1, width: '100%', border: 0 }}
        />
      </div>
    </div>
  );
}

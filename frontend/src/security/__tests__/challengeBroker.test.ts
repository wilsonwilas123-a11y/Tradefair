import { readFileSync } from 'fs';
import { join } from 'path';
import {
  originOf,
  parseChallengeMessage,
  registerChallengeProvider,
  requestChallenge,
} from '../challengeBroker';
import { challengePageHtml } from '../challengePage.generated';

describe('challenge broker', () => {
  afterEach(() => registerChallengeProvider(null));

  it('refuses sign-in when no check UI is mounted', async () => {
    expect(await requestChallenge('https://api.example/api/v1')).toBeNull();
  });

  it('passes the API base to the mounted host and returns its answer', async () => {
    const seen: string[] = [];
    registerChallengeProvider(async (base) => {
      seen.push(base);
      return { challenge_token: 'tok', fingerprint_id: 'fp' };
    });
    expect(await requestChallenge('https://api.example/api/v1')).toEqual({
      challenge_token: 'tok', fingerprint_id: 'fp',
    });
    expect(seen).toEqual(['https://api.example/api/v1']);
  });

  it('accepts only a solved message from the check page', () => {
    expect(parseChallengeMessage({ type: 'tradefair-challenge', status: 'ok',
      challenge_token: 'a.b.c', fingerprint_id: 'fp' })).toEqual({
      challenge_token: 'a.b.c', fingerprint_id: 'fp',
    });
    expect(parseChallengeMessage(JSON.stringify({ type: 'tradefair-challenge', status: 'ok',
      challenge_token: 'a.b.c', fingerprint_id: 'fp' }))).not.toBeNull();
    expect(parseChallengeMessage({ type: 'tradefair-challenge', status: 'refused' })).toBeNull();
    expect(parseChallengeMessage({ type: 'other', status: 'ok', challenge_token: 'x',
      fingerprint_id: 'y' })).toBeNull();
    expect(parseChallengeMessage('not json')).toBeNull();
    expect(parseChallengeMessage(null)).toBeNull();
  });

  it('keeps only the origin when the page needs an origin for its WebView whitelist', () => {
    expect(originOf('https://api.tradefair.com/api/v1')).toBe('https://api.tradefair.com');
    expect(originOf('http://10.0.2.2:8000/api/v1')).toBe('http://10.0.2.2:8000');
  });
});

describe('generated challenge page', () => {
  const source = readFileSync(join(__dirname, '../challenge-page.html'), 'utf8');

  it('is generated from the current source page (run scripts/build-challenge-page.mjs)', () => {
    const html = challengePageHtml('https://api.example/api/v1');
    expect(html).toBe(source.replace('"__API_BASE__"', JSON.stringify('https://api.example/api/v1')));
  });

  it('fills the API base in as a quoted JSON string, even with unusual characters', () => {
    const html = challengePageHtml('https://x.test/api/v1?a="b"');
    expect(html).toContain(JSON.stringify('https://x.test/api/v1?a="b"'));
  });
});

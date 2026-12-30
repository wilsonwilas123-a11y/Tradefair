const API_BASE = (window.TRADEFAIR_API_BASE_URL || 'http://localhost:8000/api/v1').replace(/\/$/, '');
const accessTokenKey = 'tradefair_admin_access_token';
const signingKeyStorageKey = 'tradefair_admin_signing_key';

const state = {
  accessToken: sessionStorage.getItem(accessTokenKey) || '',
  signingKey: sessionStorage.getItem(signingKeyStorageKey) || '',
  serverOffsetMs: 0,
  totpCode: '',
  challengeToken: '',
  user: null,
  setupSecret: '',
};

const elements = {
  loginView: document.querySelector('#loginView'),
  adminView: document.querySelector('#adminView'),
  loginForm: document.querySelector('#loginForm'),
  loginError: document.querySelector('#loginError'),
  identifier: document.querySelector('#identifier'),
  password: document.querySelector('#password'),
  adminName: document.querySelector('#adminName'),
  logoutButton: document.querySelector('#logoutButton'),
  challengeView: document.querySelector('#challengeView'),
  challengeForm: document.querySelector('#challengeForm'),
  challengeCode: document.querySelector('#challengeCode'),
  adminContent: document.querySelector('#adminContent'),
  counts: document.querySelector('#counts'),
  switches: document.querySelector('#switches'),
  audit: document.querySelector('#audit'),
  adminError: document.querySelector('#adminError'),
  setupTwoFactor: document.querySelector('#setupTwoFactor'),
  setupBox: document.querySelector('#setupBox'),
  setupSecret: document.querySelector('#setupSecret'),
  verifyCode: document.querySelector('#verifyCode'),
  verifyTwoFactor: document.querySelector('#verifyTwoFactor'),
  disableBox: document.querySelector('#disableBox'),
  disableCode: document.querySelector('#disableCode'),
  disableTwoFactor: document.querySelector('#disableTwoFactor'),
  twoFactorStatus: document.querySelector('#twoFactorStatus'),
};

// Layer 2: sign-in needs a maze check that a person solves in this session. The check
// runs in challenge-page.html (the same page the app uses), shown in an overlay iframe.
function passSecurityCheck() {
  return new Promise((resolve, reject) => {
    const overlay = document.createElement('div');
    overlay.setAttribute('role', 'dialog');
    overlay.setAttribute('aria-modal', 'true');
    overlay.style.cssText = 'position:fixed;inset:0;background:rgba(0,0,0,.5);display:flex;align-items:center;justify-content:center;z-index:1000';

    const card = document.createElement('div');
    card.style.cssText = 'background:#fff;border-radius:12px;width:min(480px,94vw);height:min(640px,90vh);display:flex;flex-direction:column;overflow:hidden';

    const bar = document.createElement('div');
    bar.style.cssText = 'display:flex;justify-content:space-between;align-items:center;padding:10px 14px;font-weight:600';
    const title = document.createElement('span');
    title.textContent = 'Security check';
    const cancel = document.createElement('button');
    cancel.type = 'button';
    cancel.textContent = 'Cancel';
    bar.append(title, cancel);

    const frame = document.createElement('iframe');
    frame.title = 'Security check';
    frame.style.cssText = 'flex:1;width:100%;border:0';
    frame.src = `challenge-page.html?api=${encodeURIComponent(API_BASE)}`;

    card.append(bar, frame);
    overlay.append(card);

    const finish = (result) => {
      window.removeEventListener('message', onMessage);
      overlay.remove();
      if (result) resolve(result);
      else reject(new Error('Sign-in cancelled. Complete the security check to continue.'));
    };
    const onMessage = (event) => {
      if (event.source !== frame.contentWindow) return;
      let msg = event.data;
      if (typeof msg === 'string') {
        try { msg = JSON.parse(msg); } catch (_) { return; }
      }
      if (msg && msg.type === 'tradefair-challenge' && msg.status === 'ok') {
        finish({ challenge_token: msg.challenge_token, fingerprint_id: msg.fingerprint_id });
      }
    };
    cancel.addEventListener('click', () => finish(null));
    window.addEventListener('message', onMessage);
    document.body.append(overlay);
  });
}

// Step-up: a sensitive route refused this session until the user proves a second factor
// (X-Step-Up-Required). Asks for the SMS code, then the caller replays the request once.
// Factor-agnostic: only the two step-up endpoints are called here.
const STEP_UP_ENDPOINT = '/auth/session/step-up';

async function stepUpCall(path, body) {
  const headers = { 'Content-Type': 'application/json' };
  if (state.accessToken) headers.Authorization = `Bearer ${state.accessToken}`;
  const payload = JSON.stringify(body || {});
  const url = new URL(`${API_BASE}${path}`);
  Object.assign(headers, await signedHeaders(state.signingKey, 'POST', url, payload, state.serverOffsetMs));
  const response = await fetch(url.href, { method: 'POST', headers, body: payload });
  let data = null;
  try { data = await response.json(); } catch (_) {}
  return { ok: response.ok, status: response.status, data };
}

function stepUpMessage(data, fallback) {
  const detail = data && data.detail;
  if (detail && typeof detail === 'object') return detail.message || fallback;
  if (typeof detail === 'string' && detail) return detail;
  return fallback;
}

// One prompt at a time: the dashboard, switches and audit calls can all be refused at once,
// and every refusal waits on the same answer instead of opening its own prompt.
let pendingStepUp = null;

function promptStepUp() {
  if (pendingStepUp) return pendingStepUp;
  pendingStepUp = new Promise((resolve) => {
    const overlay = document.createElement('div');
    overlay.setAttribute('role', 'dialog');
    overlay.setAttribute('aria-modal', 'true');
    overlay.style.cssText = 'position:fixed;inset:0;background:rgba(0,0,0,.5);display:flex;align-items:center;justify-content:center;z-index:1000';

    const card = document.createElement('div');
    card.style.cssText = 'background:#fff;border-radius:12px;width:min(400px,94vw);padding:24px;display:flex;flex-direction:column;gap:12px;box-sizing:border-box';

    const title = document.createElement('h2');
    title.textContent = "Confirm it's you";
    title.style.cssText = 'margin:0;font-size:18px';

    const info = document.createElement('p');
    info.setAttribute('role', 'status');
    info.style.cssText = 'margin:0;color:#444';

    const countdown = document.createElement('p');
    countdown.style.cssText = 'margin:0;color:#444;font-size:14px';

    const error = document.createElement('p');
    error.setAttribute('role', 'alert');
    error.style.cssText = 'margin:0;color:#b00020';

    const input = document.createElement('input');
    input.type = 'text';
    input.inputMode = 'numeric';
    input.autocomplete = 'one-time-code';
    input.maxLength = 6;
    input.placeholder = '000000';
    input.setAttribute('aria-label', 'Six-digit SMS code');
    input.style.cssText = 'font-size:22px;letter-spacing:6px;padding:10px;border:1px solid #111;border-radius:8px';

    const row = document.createElement('div');
    row.style.cssText = 'display:flex;gap:8px;justify-content:flex-end;flex-wrap:wrap';
    const makeButton = (label, primary) => {
      const b = document.createElement('button');
      b.type = 'button';
      b.textContent = label;
      b.style.cssText = primary
        ? 'background:#111;color:#fff;border:0;border-radius:8px;padding:10px 16px;cursor:pointer'
        : 'background:#fff;color:#111;border:1px solid #111;border-radius:8px;padding:10px 16px;cursor:pointer';
      return b;
    };
    const resendBtn = makeButton('Send a new code', false);
    const cancelBtn = makeButton('Cancel', false);
    const confirmBtn = makeButton('Confirm', true);
    resendBtn.hidden = true;
    row.append(resendBtn, cancelBtn, confirmBtn);
    card.append(title, info, countdown, error, input, row);
    overlay.append(card);

    let expiresAt = 0;
    let timer = null;
    let blocked = false;

    const finish = (passed) => {
      clearInterval(timer);
      overlay.remove();
      pendingStepUp = null;
      resolve(passed);
    };

    const setBlocked = (isBlocked) => {
      blocked = isBlocked;
      input.disabled = isBlocked;
      confirmBtn.disabled = isBlocked;
      resendBtn.hidden = !isBlocked;
    };

    const tick = () => {
      const left = Math.max(0, Math.ceil((expiresAt - Date.now()) / 1000));
      if (left === 0 && !blocked) {
        error.textContent = 'This code has expired. Request a new one.';
        countdown.textContent = '';
        setBlocked(true);
        clearInterval(timer);
        return;
      }
      countdown.textContent = `Code expires in ${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')}`;
    };

    const send = async () => {
      setBlocked(true);
      error.textContent = '';
      info.textContent = 'Sending your code…';
      countdown.textContent = '';
      const r = await stepUpCall(`${STEP_UP_ENDPOINT}/request`);
      if (r.status === 409) { finish(true); return; } // already trusted: replay the request
      if (!r.ok) {
        error.textContent = stepUpMessage(r.data, 'We could not send a code. Try again.');
        info.textContent = '';
        return;
      }
      expiresAt = Date.now() + r.data.expires_in_seconds * 1000;
      info.textContent = 'We sent a 6-digit code by SMS to the phone on your account.';
      setBlocked(false);
      input.value = '';
      input.focus();
      clearInterval(timer);
      timer = setInterval(tick, 1000);
      tick();
    };

    const verify = async () => {
      if (!/^\d{6}$/.test(input.value)) {
        error.textContent = 'Enter the 6-digit code from the SMS.';
        return;
      }
      confirmBtn.disabled = true;
      error.textContent = '';
      const r = await stepUpCall(`${STEP_UP_ENDPOINT}/verify`, { code: input.value });
      if (r.ok) { finish(true); return; }
      error.textContent = stepUpMessage(r.data, 'Confirmation failed. Try again.');
      const code = r.data && r.data.detail && r.data.detail.code;
      if (code === 'wrong_code') {
        // Same code, retype it: the server counts the attempt.
        input.value = '';
        confirmBtn.disabled = false;
        input.focus();
      } else {
        // expired, too_many_attempts, no_code: a new code is the only way forward.
        clearInterval(timer);
        setBlocked(true);
      }
    };

    input.addEventListener('input', () => { input.value = input.value.replace(/\D/g, '').slice(0, 6); });
    input.addEventListener('keydown', (event) => { if (event.key === 'Enter') verify(); });
    confirmBtn.addEventListener('click', verify);
    resendBtn.addEventListener('click', send);
    cancelBtn.addEventListener('click', () => finish(false));

    document.body.append(overlay);
    send();
  });
  return pendingStepUp;
}

async function api(path, options = {}) {
  const { _stepUpRetry, ...fetchOptions } = options;
  const headers = { 'Content-Type': 'application/json', ...(fetchOptions.headers || {}) };
  if (state.accessToken) headers.Authorization = `Bearer ${state.accessToken}`;
  if (state.challengeToken) headers['X-TradeFair-Admin-Challenge'] = state.challengeToken;
  else if (state.totpCode) headers['X-TradeFair-TOTP'] = state.totpCode;

  // Authenticated calls must be signed (see signing.js). Bootstrap calls have no key yet.
  const url = new URL(`${API_BASE}${path}`);
  Object.assign(headers, await signedHeaders(state.signingKey, fetchOptions.method || 'GET',
    url, typeof fetchOptions.body === 'string' ? fetchOptions.body : '', state.serverOffsetMs));
  const response = await fetch(url.href, { ...fetchOptions, headers });
  const serverTime = response.headers.get('X-TF-Server-Time');
  if (serverTime && /^\d+$/.test(serverTime)) state.serverOffsetMs = Number(serverTime) * 1000 - Date.now();
  if (response.status === 403 && response.headers.get('X-Step-Up-Required') &&
      !_stepUpRetry && !path.startsWith(STEP_UP_ENDPOINT)) {
    if (await promptStepUp()) return api(path, { ...fetchOptions, _stepUpRetry: true });
  }
  let data = null;
  try { data = await response.json(); } catch (_) {}
  if (!response.ok) {
    const detail = data && data.detail;
    throw new Error(typeof detail === 'string' ? detail : detail?.message || data?.message || `Request failed (${response.status})`);
  }
  return data;
}

function setAccessToken(token) {
  state.accessToken = token;
  if (token) sessionStorage.setItem(accessTokenKey, token);
  else sessionStorage.removeItem(accessTokenKey);
}

function setSigningKey(key) {
  state.signingKey = key || '';
  if (key) sessionStorage.setItem(signingKeyStorageKey, key);
  else sessionStorage.removeItem(signingKeyStorageKey);
}

function showLogin() {
  elements.loginView.hidden = false;
  elements.adminView.hidden = true;
  state.totpCode = '';
  state.challengeToken = '';
  setAccessToken('');
  setSigningKey('');
}

elements.loginForm.addEventListener('submit', async (event) => {
  event.preventDefault();
  elements.loginError.textContent = '';
  const identifier = elements.identifier.value.trim();
  const password = elements.password.value;
  if (!identifier || !password) {
    elements.loginError.textContent = 'Enter your phone/email and password.';
    return;
  }

  try {
    const identifierType = identifier.includes('@') ? 'email' : 'phone';
    const challenge = await passSecurityCheck();
    const login = await api('/auth/login', {
      method: 'POST',
      body: JSON.stringify({
        phone_or_email: identifier,
        password,
        identifier_type: identifierType,
        country_code: 'NG',
        challenge_token: challenge.challenge_token,
        fingerprint_id: challenge.fingerprint_id,
      }),
    });
    setAccessToken(login.access_token);
    setSigningKey(login.signing_key || '');
    state.totpCode = '';
    const me = await api('/auth/me');
    if (!me.is_admin) {
      showLogin();
      elements.loginError.textContent = 'This account is not an administrator.';
      return;
    }
    state.user = me;
    elements.adminName.textContent = me.full_name || me.email || me.phone || me.id;
    elements.loginView.hidden = true;
    elements.adminView.hidden = false;
    await loadAdmin();
  } catch (error) {
    elements.loginError.textContent = error.message;
  }
});

elements.logoutButton.addEventListener('click', () => showLogin());

elements.challengeForm.addEventListener('submit', async (event) => {
  event.preventDefault();
  const code = elements.challengeCode.value.replace(/\D/g, '').slice(0, 6);
  if (!/^\d{6}$/.test(code)) return;
  elements.challengeCode.value = '';
  try {
    const response = await api('/admin/2fa/challenge', {
      method: 'POST',
      body: JSON.stringify({ code }),
    });
    state.challengeToken = response.challenge;
    state.totpCode = '';
    await loadAdmin();
  } catch (error) {
    elements.adminError.textContent = error.message;
  }
});

async function loadAdmin() {
  elements.adminError.textContent = '';
  try {
    const [dashboard, switches, audit] = await Promise.all([
      api('/admin/dashboard'),
      api('/admin/switches'),
      api('/admin/audit?limit=50'),
    ]);
    elements.challengeView.hidden = true;
    elements.adminContent.hidden = false;
    renderDashboard(dashboard);
    renderSwitches(switches);
    renderAudit(audit);
    elements.twoFactorStatus.textContent = 'The security code prompt appears when 2FA is enabled.';
  } catch (error) {
    if (error.message.includes('TOTP') || error.message.includes('403') || error.message.includes('valid')) {
      elements.adminContent.hidden = true;
      elements.challengeView.hidden = false;
      elements.adminError.textContent = '';
      return;
    }
    elements.adminError.textContent = error.message;
  }
}

function renderDashboard(data) {
  const items = [
    ['Users', data.users],
    ['Active', data.active_users],
    ['Businesses', data.businesses],
    ['Enabled switches', data.enabled_switches],
    ['Audit events', data.audit_events],
  ];
  elements.counts.replaceChildren();
  for (const [label, value] of items) {
    const card = document.createElement('div');
    card.className = 'count';
    card.innerHTML = `<strong>${Number(value)}</strong><span>${escapeHtml(label)}</span>`;
    elements.counts.append(card);
  }
}

function renderSwitches(rows) {
  elements.switches.replaceChildren();
  for (const row of rows) {
    const item = document.createElement('div');
    item.className = 'switch-row';
    const copy = document.createElement('div');
    copy.className = 'switch-copy';
    copy.innerHTML = `<strong>${escapeHtml(row.key)}</strong><small>${escapeHtml(row.description)}</small>`;
    const toggle = document.createElement('input');
    toggle.type = 'checkbox';
    toggle.checked = row.enabled;
    toggle.addEventListener('change', async () => {
      toggle.disabled = true;
      try {
        await api(`/admin/switches/${encodeURIComponent(row.key)}`, {
          method: 'PATCH',
          body: JSON.stringify({ enabled: toggle.checked }),
        });
        await loadAdmin();
      } catch (error) {
        toggle.checked = row.enabled;
        elements.adminError.textContent = error.message;
      } finally {
        toggle.disabled = false;
      }
    });
    item.append(copy, toggle);
    elements.switches.append(item);
  }
}

function renderAudit(rows) {
  elements.audit.replaceChildren();
  if (!rows.length) {
    elements.audit.textContent = 'No audit events.';
    return;
  }
  for (const row of rows) {
    const item = document.createElement('div');
    item.className = 'audit-row';
    item.innerHTML =
      `<strong>${escapeHtml(row.action)}</strong>` +
      `<small>${escapeHtml(row.entity_type)}${row.entity_id ? ` · ${escapeHtml(row.entity_id)}` : ''}</small>`;
    elements.audit.append(item);
  }
}

elements.setupTwoFactor.addEventListener('click', async () => {
  elements.adminError.textContent = '';
  try {
    const setup = await api('/admin/2fa/setup', { method: 'POST', body: '{}' });
    state.setupSecret = setup.secret;
    elements.setupSecret.value = setup.secret;
    elements.setupBox.hidden = false;
  } catch (error) {
    elements.adminError.textContent = error.message;
  }
});

elements.verifyTwoFactor.addEventListener('click', async () => {
  const code = elements.verifyCode.value.replace(/\D/g, '').slice(0, 6);
  if (!/^\d{6}$/.test(code)) {
    elements.adminError.textContent = 'Enter a 6-digit authenticator code.';
    return;
  }
  try {
    await api('/admin/2fa/verify', { method: 'POST', body: JSON.stringify({ code }) });
    state.totpCode = '';
    state.challengeToken = '';
    state.setupSecret = '';
    elements.setupSecret.value = '';
    elements.verifyCode.value = '';
    elements.setupBox.hidden = true;
    elements.disableBox.hidden = false;
    elements.twoFactorStatus.textContent = 'Two-factor authentication is enabled.';
    await loadAdmin();
  } catch (error) {
    elements.adminError.textContent = error.message;
  }
});

elements.disableTwoFactor.addEventListener('click', async () => {
  const code = elements.disableCode.value.replace(/\D/g, '').slice(0, 6);
  if (!/^\d{6}$/.test(code)) {
    elements.adminError.textContent = 'Enter a 6-digit authenticator code.';
    return;
  }
  try {
    await api('/admin/2fa/disable', {
      method: 'POST',
      body: JSON.stringify({ code }),
    });
    state.totpCode = '';
    elements.disableCode.value = '';
    elements.disableBox.hidden = true;
    elements.twoFactorStatus.textContent = 'Two-factor authentication is disabled.';
    await loadAdmin();
  } catch (error) {
    elements.adminError.textContent = error.message;
  }
});

function escapeHtml(value) {
  return String(value)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#039;');
}

showLogin();

const API_BASE = (window.TRADEFAIR_API_BASE_URL || 'http://localhost:8000/api/v1').replace(/\/$/, '');
const accessTokenKey = 'tradefair_admin_access_token';

const state = {
  accessToken: sessionStorage.getItem(accessTokenKey) || '',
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

async function api(path, options = {}) {
  const headers = { 'Content-Type': 'application/json', ...(options.headers || {}) };
  if (state.accessToken) headers.Authorization = `Bearer ${state.accessToken}`;
  if (state.challengeToken) headers['X-TradeFair-Admin-Challenge'] = state.challengeToken;
  else if (state.totpCode) headers['X-TradeFair-TOTP'] = state.totpCode;

  const response = await fetch(`${API_BASE}${path}`, { ...options, headers });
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

function showLogin() {
  elements.loginView.hidden = false;
  elements.adminView.hidden = true;
  state.totpCode = '';
  state.challengeToken = '';
  setAccessToken('');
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
    const login = await api('/auth/login', {
      method: 'POST',
      body: JSON.stringify({
        phone_or_email: identifier,
        password,
        identifier_type: identifierType,
        country_code: 'NG',
      }),
    });
    setAccessToken(login.access_token);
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

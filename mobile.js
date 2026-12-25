'use strict';

const STORAGE_KEY = 'jarwis_mobile_device_v1';
const App = {
  deviceId: '',
  secret: '',
  deviceName: '',
  socket: null,
  reconnectTimer: null,
  reconnectSeq: 0,
  lastControl: null,
};

function $(id) {
  return document.getElementById(id);
}

function esc(value) {
  return String(value ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}

function now() {
  return new Date().toLocaleTimeString('tr-TR', { hour: '2-digit', minute: '2-digit' });
}

function log(message, data) {
  const el = $('log');
  if (!el) return;
  const suffix = data ? `\n${JSON.stringify(data, null, 2)}` : '';
  el.textContent = `[${now()}] ${message}${suffix}\n\n${el.textContent || ''}`.slice(0, 7000);
}

function setLinkState(online, label) {
  const el = $('link-state');
  if (!el) return;
  el.classList.toggle('online', !!online);
  el.textContent = label || (online ? 'çevrimiçi' : 'çevrimdışı');
}

function saveDevice(payload) {
  App.deviceId = String(payload.device_id || payload.device?.id || '');
  App.secret = String(payload.secret || '');
  App.deviceName = String(payload.device?.name || $('device-name')?.value || 'Telefon');
  localStorage.setItem(STORAGE_KEY, JSON.stringify({
    device_id: App.deviceId,
    secret: App.secret,
    device_name: App.deviceName,
  }));
}

function loadDevice() {
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || '{}');
    App.deviceId = String(saved.device_id || '');
    App.secret = String(saved.secret || '');
    App.deviceName = String(saved.device_name || '');
    if (App.deviceName && $('device-name')) $('device-name').value = App.deviceName;
  } catch {
    App.deviceId = '';
    App.secret = '';
  }
}

function hasDevice() {
  return !!(App.deviceId && App.secret);
}

function updateAuthUI() {
  const authed = hasDevice();
  ['control-card', 'action-card', 'bridge-card', 'template-card'].forEach(id => {
    const el = $(id);
    if (el) el.classList.toggle('hidden', !authed);
  });
  const pair = $('pair-card');
  if (pair) pair.classList.toggle('compact', authed);
  setLinkState(false, authed ? 'eşleşti' : 'çevrimdışı');
}

async function api(path, options = {}) {
  const headers = { ...(options.headers || {}) };
  const init = { ...options, headers };
  if (options.body && typeof options.body !== 'string') {
    headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(options.body);
  }
  const response = await fetch(path, init);
  const text = await response.text();
  let data = {};
  try {
    data = text ? JSON.parse(text) : {};
  } catch {
    data = { raw: text };
  }
  if (!response.ok || data.success === false) {
    const detail = data.detail || data.error || `HTTP ${response.status}`;
    const error = new Error(detail);
    error.payload = data;
    error.status = response.status;
    throw error;
  }
  return data;
}

function authPayload(extra = {}) {
  return { device_id: App.deviceId, secret: App.secret, ...extra };
}

async function startPairing() {
  const label = $('device-name')?.value?.trim() || 'JARWIS Telefon';
  try {
    const data = await api('/api/devices/pair/start', {
      method: 'POST',
      body: { label, host: window.location.origin },
    });
    if ($('pairing-id')) $('pairing-id').value = data.pairing_id || '';
    if ($('pairing-pin')) $('pairing-pin').value = data.pin || '';
    const out = $('pair-output');
    if (out) out.textContent = `PIN: ${data.pin}\nSüre: 5 dakika\nMobil URL: ${data.mobile_url}`;
    log('Eşleşme PIN üretildi.', { pairing_id: data.pairing_id, mobile_url: data.mobile_url });
  } catch (err) {
    const message = err.status === 403
      ? 'PIN sadece PC tarafındaki Kontrol Merkezi üzerinden üretilebilir.'
      : `PIN üretilemedi: ${err.message || err}`;
    if ($('pair-output')) $('pair-output').textContent = message;
    log(message);
  }
}

async function confirmPairing() {
  const pairingId = $('pairing-id')?.value?.trim() || '';
  const pin = $('pairing-pin')?.value?.trim() || '';
  const deviceName = $('device-name')?.value?.trim() || navigator.userAgent.slice(0, 40) || 'Telefon';
  if (!pairingId || !pin) {
    log('Eşleşme ID\'si ve PIN gerekli.');
    return;
  }
  try {
    const data = await api('/api/devices/pair/confirm', {
      method: 'POST',
      body: {
        pairing_id: pairingId,
        pin,
        device_name: deviceName,
        platform: /Android/i.test(navigator.userAgent) ? 'android-web' : /iPhone|iPad/i.test(navigator.userAgent) ? 'ios-web' : 'mobile-web',
        capabilities: ['control_center', 'commands', 'events', 'clipboard', 'file_upload', 'websocket'],
      },
    });
    saveDevice(data);
    updateAuthUI();
    log('Telefon eşleşti.', data.device);
    await refreshControl();
    await loadTemplates();
    connectSocket();
  } catch (err) {
    log(`Eşleşme başarısız: ${err.message || err}`);
  }
}

function connectSocket() {
  if (!hasDevice()) return;
  if (App.socket && [WebSocket.OPEN, WebSocket.CONNECTING].includes(App.socket.readyState)) return;
  const seq = ++App.reconnectSeq;
  const wsUrl = `${window.location.origin.replace(/^http/, 'ws')}/ws/device/${encodeURIComponent(App.deviceId)}?secret=${encodeURIComponent(App.secret)}`;
  try {
    const ws = new WebSocket(wsUrl);
    App.socket = ws;
    ws.onopen = () => {
      if (seq !== App.reconnectSeq) return;
      setLinkState(true, 'çevrimiçi');
      log('WebSocket bağlı.');
      ws.send(JSON.stringify({ type: 'ping' }));
    };
    ws.onmessage = event => {
      try {
        const data = JSON.parse(event.data);
        if (data.type === 'hello' && data.control_center) {
          App.lastControl = data.control_center;
          renderControl(data.control_center);
        }
        log(`WS: ${data.type || 'message'}`, data);
      } catch {
        log('WS mesajı okunamadı.', { raw: event.data });
      }
    };
    ws.onclose = () => {
      if (seq !== App.reconnectSeq) return;
      setLinkState(false, 'eşleşti');
      clearTimeout(App.reconnectTimer);
      App.reconnectTimer = setTimeout(connectSocket, 3000);
    };
    ws.onerror = () => log('WebSocket hatası.');
  } catch (err) {
    log(`WebSocket açılamadı: ${err.message || err}`);
  }
}

async function refreshControl() {
  if (!hasDevice()) return;
  try {
    const query = new URLSearchParams({ device_id: App.deviceId, secret: App.secret });
    const data = await api(`/api/mobile/control-center?${query.toString()}`);
    App.lastControl = data;
    renderControl(data);
    setLinkState(true, 'çevrimiçi');
  } catch (err) {
    setLinkState(false, 'eşleşti');
    log(`Kontrol merkezi okunamadı: ${err.message || err}`);
  }
}

function renderControl(data) {
  const grid = $('control-grid');
  if (!grid) return;
  const cards = data.cards || [];
  grid.innerHTML = cards.map(card => `
    <div class="control-item">
      <strong>${esc(card.title || card.id)}</strong>
      <span>${esc(card.metric || card.status || '')}</span>
    </div>
  `).join('') || '<div class="control-item"><strong>Durum yok</strong><span>Kontrol verisi bekleniyor.</span></div>';
}

async function loadTemplates() {
  try {
    const data = await api('/api/mobile/templates');
    renderTemplates(data.templates || []);
  } catch (err) {
    log(`Mobil şablonlar okunamadı: ${err.message || err}`);
  }
}

function renderTemplates(templates) {
  const list = $('template-list');
  if (!list) return;
  list.innerHTML = templates.map(tpl => `
    <div class="template-item">
      <div>
        <strong>${esc(tpl.title || tpl.id)}</strong>
        <span>${esc(tpl.description || '')}</span>
      </div>
      <button type="button" class="ghost" onclick="installMobileTemplate('${esc(tpl.id)}')">${tpl.installed ? 'Aktif' : 'Kur'}</button>
    </div>
  `).join('') || '<div class="template-item"><div><strong>Şablon yok</strong><span>Yerel çekirdek boş yanıt verdi.</span></div></div>';
}

async function installMobileTemplate(templateId) {
  if (!hasDevice()) return;
  try {
    const data = await api(`/api/mobile/templates/${encodeURIComponent(templateId)}/install`, {
      method: 'POST',
      body: authPayload(),
    });
    log('Mobil otomasyon kuruldu.', data.template);
    await loadTemplates();
  } catch (err) {
    log(`Şablon kurulamadı: ${err.message || err}`);
  }
}

async function sendCommand(action, params = {}) {
  if (!hasDevice()) return;
  try {
    const data = await api('/api/mobile/command', {
      method: 'POST',
      body: authPayload({ action, params }),
    });
    log(`Komut çalıştı: ${action}`, data.result);
    if (action === 'control_center' && data.result) renderControl(data.result);
  } catch (err) {
    log(`Komut çalışmadı (${action}): ${err.message || err}`);
  }
}

async function sendEvent(type, payload = {}) {
  if (!hasDevice()) return;
  try {
    const data = await api('/api/mobile/event', {
      method: 'POST',
      body: authPayload({ type, payload }),
    });
    log(`Olay gönderildi: ${type}`, data.automations || []);
  } catch (err) {
    log(`Olay gönderilemedi (${type}): ${err.message || err}`);
  }
}

async function sendCustomNotify() {
  const message = $('notify-text')?.value?.trim() || 'Telefondan JARWIS bildirimi';
  await sendCommand('notify', { message });
}

async function openCustomUrl() {
  const url = $('open-url')?.value?.trim() || '';
  if (!url) {
    log('URL gerekli.');
    return;
  }
  await sendCommand('open_url', { url });
}

async function sendCustomEvent() {
  const type = $('event-type')?.value?.trim() || 'event';
  let payload = {};
  const raw = $('event-payload')?.value?.trim() || '';
  if (raw) {
    try {
      payload = JSON.parse(raw);
    } catch (err) {
      log(`Olay verisi JSON değil: ${err.message || err}`);
      return;
    }
  }
  await sendEvent(type, payload);
}

async function sendClipboard() {
  if (!hasDevice()) return;
  const text = $('clip-text')?.value || '';
  try {
    const data = await api('/api/mobile/clipboard', {
      method: 'POST',
      body: authPayload({ text }),
    });
    log('Pano köprüsüne metin gönderildi.', { bytes: data.clipboard?.text?.length || 0 });
  } catch (err) {
    log(`Pano gönderilemedi: ${err.message || err}`);
  }
}

function fileToBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const result = String(reader.result || '');
      resolve(result.includes(',') ? result.split(',', 2)[1] : result);
    };
    reader.onerror = reject;
    reader.readAsDataURL(file);
  });
}

async function sendFile() {
  if (!hasDevice()) return;
  const file = $('file-input')?.files?.[0];
  if (!file) {
    log('Dosya seçilmedi.');
    return;
  }
  try {
    const contentB64 = await fileToBase64(file);
    const data = await api('/api/mobile/file', {
      method: 'POST',
      body: authPayload({ filename: file.name, content_b64: contentB64 }),
    });
    log('Dosya PC köprüsüne gönderildi.', data.file);
  } catch (err) {
    log(`Dosya gönderilemedi: ${err.message || err}`);
  }
}

function clearLog() {
  const el = $('log');
  if (el) el.textContent = '';
}

function forgetDevice() {
  localStorage.removeItem(STORAGE_KEY);
  App.deviceId = '';
  App.secret = '';
  if (App.socket) {
    App.reconnectSeq += 1;
    try { App.socket.close(); } catch {}
  }
  updateAuthUI();
  log('Cihaz eşleşmesi bu telefondan silindi.');
}

window.startPairing = startPairing;
window.confirmPairing = confirmPairing;
window.refreshControl = refreshControl;
window.loadTemplates = loadTemplates;
window.installMobileTemplate = installMobileTemplate;
window.sendCommand = sendCommand;
window.sendEvent = sendEvent;
window.sendCustomNotify = sendCustomNotify;
window.openCustomUrl = openCustomUrl;
window.sendCustomEvent = sendCustomEvent;
window.sendClipboard = sendClipboard;
window.sendFile = sendFile;
window.clearLog = clearLog;
window.forgetDevice = forgetDevice;

document.addEventListener('DOMContentLoaded', async () => {
  loadDevice();
  updateAuthUI();
  if (hasDevice()) {
    log(`Kayıtlı cihaz bulundu: ${App.deviceName || App.deviceId}`);
    connectSocket();
    await refreshControl();
    await loadTemplates();
  } else {
    log('Eşleşme bekleniyor. PIN PC Kontrol Merkezi üzerinden üretilebilir.');
  }
});

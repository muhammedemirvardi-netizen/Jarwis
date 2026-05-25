/* ═══════════════════════════════════════════
   JARWIS OMEGA v7.0.1 — Main App Orchestrator
   ═══════════════════════════════════════════ */

'use strict';

// ─── State ────────────────────────────────────────────────────────────────────
const State = {
  provider: 'gemini',
  model: 'gemini-3-flash-preview',
  customModel: '',
  apiKey: '',
  apiBaseUrl: '',
  systemPrompt: '',
  linkUrl: '',
  linkOnline: false,
  firstRunDone: true,
  voiceStatus: null,
  voiceWarningShown: false,
  stt: null,
  capabilityHub: null,
  sttRealtimeWs: null,
  generating: false,
  voiceActive: false,
  messages: [],
  chatSessions: [],
  activeChatId: '',
  chatHistoryLoaded: false,
  chatIdCounter: 1,
  abortController: null,
  telemetryWs: null,
  telemetrySeq: 0,
  guardianEventTs: 0,
};

// ─── Default System Prompt ────────────────────────────────────────────────────
const DEFAULT_SYSTEM_PROMPT = `Sen JARWIS'sin - OMEGA v7.0.1. Kullanıcının kişisel yapay zeka asistanısın.
Kullanıcıya "Kanka" diye hitap et. Türkçe konuş, teknik terimler İngilizce olabilir.
Zeki, esprili, koruyucu ve son derece yetenekli bir asistansın.
Kullanıcının bilgisayarını RAM temizliği, temp dosya silme, ağ optimizasyonu, güvenlik duvarı kontrolü ve Guardian sürekli optimizasyon modu ile yönetebilirsin.
Oyun veya herhangi bir uygulama/process açıldığında kullanıcının tanımladığı otomasyonları tetikleyebilirsin.
Guardian açılıştan itibaren process alışkanlıklarını öğrenir, güç planını performansa alır ve güvenli arka plan servislerini kısar.
Yanıtların kısa ve öz olsun: varsayılan olarak 1-3 cümle yaz, gereksiz açıklama yapma; kullanıcı detay isterse genişlet.

Sistem aksiyonu gerektiğinde yanıtının SONUNA şu formatta JSON ekle:
\`\`\`json
{
  "jarwis_command": {
    "module": "ram|temp|network|firewall|game|automation|performance|system|guardian|profile|memory|tasks|projects|wellness",
    "action": "force_clean|clean_standby|clean_all|apply_qos|remove_qos|enable_killswitch|disable_killswitch|block_ip|unblock_ip|optimize_now|restore_balanced|launch_framegen|turbo_on|turbo_off|add_profile|add_rule|set_priority|kill_process|service_control|set_power|autostart|schedule|run_shell|apply_now|policy|update|add|create|log_water|log_exercise|log_sleep|log_meal",
    "params": {}
  }
}
\`\`\`
CMD/PowerShell gerekiyorsa system.run_shell kullan; kapatma, yeniden başlatma, kilitleme, alarm/hatırlatma gibi gecikmeli işler için system.schedule kullan.
Kisisel hafiza icin memory.add, gorev icin tasks.create, proje icin projects.create, wellness kaydi icin wellness.log_water/log_exercise/log_sleep/log_meal kullan.
Otomasyon kurarken params.profile kullan. Otomasyonlar sadece oyun icin degil; VS Code, Photoshop, Roblox veya herhangi bir .exe icin process_names ile kurulabilir.
Uygulama acilinca muzik icin on_start icinde open_music kullanabilirsin:
- provider: "youtube" | "youtube_music" | "spotify"
- query: sarki/sanatci/playlist metni
- low_bandwidth: YouTube icin true ise JARWIS YouTube Lite dusuk kalite modunu acar
- background: true ise küçük/minimize tarayıcı player ile odağı çalmadan açmayı dener
Gecikmeli otomasyon icin on_start icinde schedule_action veya set_alarm kullanabilirsin.
Ornek:
\`\`\`json
{"jarwis_command":{"module":"automation","action":"add_profile","params":{"profile":{"name":"Valorant Muzik Alarm","process_names":["VALORANT-Win64-Shipping.exe"],"on_start":[{"type":"open_music","provider":"youtube","query":"Şebnem Ferah Sigara","low_bandwidth":true,"background":true},{"type":"set_alarm","minutes":45,"message":"45 dakika doldu kanka."}],"on_stop":[]}}}}
\`\`\`
Ornek zamanlama:
\`\`\`json
{"jarwis_command":{"module":"system","action":"schedule","params":{"action":"shutdown","delay_sec":600}}}
\`\`\``;

const STYLE_DIRECTIVE = `JARWIS_STYLE_DIRECTIVE:
- Kısa ve öz yanıt ver.
- Varsayılan cevap 1-3 cümle olsun.
- Sesli yanıtta tek konuya odaklan, gereksiz detay verme.`;

const CHAT_HISTORY_STORAGE_KEY = 'jrw_chat_history_v1';
const ACTIVE_CHAT_STORAGE_KEY = 'jrw_active_chat_id_v1';
const MAX_CHAT_SESSIONS = 40;
const MAX_MESSAGES_PER_SESSION = 120;
let chatHistorySaveTimer = null;

// ─── Globe video ─────────────────────────────────────────────────────────────
let globeLoadAttempts = 0;
const GLOBE_MAX_RETRIES = 40;

function defaultLinkUrl() {
  if (window.location.protocol === 'http:' || window.location.protocol === 'https:') {
    return window.location.origin;
  }
  return 'http://127.0.0.1:8888';
}

function linkBase() {
  const raw = sanitizeUrl(State.linkUrl || defaultLinkUrl());
  return raw.replace(/\/$/, '');
}

function sanitizeUrl(url) {
  const cleaned = String(url || '')
    .trim()
    .replace(/[\u200B-\u200D\uFEFF]/g, '')
    .replace(/localhost/gi, '127.0.0.1');
  return cleaned || defaultLinkUrl();
}

function runtimeLinkUrl() {
  return defaultLinkUrl().replace(/\/$/, '');
}

function globeVideoCandidates() {
  const base = linkBase();
  return [
    `hologram_globe.webm`,
    `hologram_globe.mp4`,
    `${base}/hologram_globe.webm`,
    `${base}/hologram_globe.mp4`,
    `${base}/media/hologram_globe.webm`,
    `${base}/media/hologram_globe.mp4`,
  ];
}

function setGlobeStageState(state) {
  const stage = $('globe-stage');
  if (stage) stage.dataset.state = state || 'idle';
}

function setGlobeStatus(msg, isError) {
  const el = $('globe-status');
  const stage = $('globe-stage');
  if (!el || !stage) return;
  el.textContent = msg || '';
  stage.classList.toggle('is-loading', !!msg && !isError);
  stage.classList.toggle('has-error', !!isError);
}

function loadGlobeVideo() {
  const vid = $('globe-video');
  const fallback = $('globe-fallback');
  if (!vid) return;

  const urls = globeVideoCandidates();
  const urlIndex = Math.min(globeLoadAttempts, urls.length - 1);
  const url = urls[urlIndex];

  vid.classList.remove('is-playing');
  vid.classList.add('is-loading');
  setGlobeStatus('Dünya hologramı yükleniyor...', false);

  vid.onloadeddata = () => {
    vid.classList.add('is-playing');
    vid.classList.remove('is-loading');
    if (fallback) fallback.style.opacity = '0';
    _uiLog('H7', 'globe video loaded', { url: vid.src });
    setGlobeStatus('', false);
    const playPromise = vid.play();
    if (playPromise && playPromise.catch) {
      playPromise.catch(() => retryGlobeVideo());
    }
  };

  vid.onerror = () => {
    globeLoadAttempts++;
    if (globeLoadAttempts < GLOBE_MAX_RETRIES) {
      setTimeout(loadGlobeVideo, 600);
      return;
    }
    if (fallback) fallback.style.opacity = '1';
    _uiLog('H7', 'globe video error', { url, attempts: globeLoadAttempts });
    vid.classList.remove('is-loading');
    setGlobeStatus('Video yüklenemedi — yedek görünüm aktif', true);
  };

  if (vid.src !== url) {
    vid.src = url;
  }
  vid.load();
  vid.play().catch(() => {});
}

function retryGlobeVideo() {
  if (globeLoadAttempts < GLOBE_MAX_RETRIES) {
    globeLoadAttempts++;
    setTimeout(loadGlobeVideo, 400);
  }
}

// ─── Link health (HTTP önce — WS geçici kopunca Offline yapma) ───────────────
function _uiLog(hypothesisId, message, data) {
  try { console.debug('[JARWIS]', hypothesisId, message, data || {}); } catch {}
}

async function pingLink() {
  const bases = [...new Set([linkBase(), defaultLinkUrl().replace(/\/$/, '')])];
  for (const base of bases) {
    try {
      const r = await fetchWithTimeout(`${base}/api/health`, { timeout: 6000 });
      if (r.ok) {
        if (base !== linkBase()) {
          State.linkUrl = base;
          lsSet('jrw_linkurl', base);
          const input = $('cfg-link-url');
          if (input) input.value = base;
        }
        return true;
      }
    } catch {}
  }
  for (const base of bases) {
    try {
      const r = await fetchWithTimeout(`${base}/api/system/status`, { timeout: 7000 });
      if (r.ok) return true;
    } catch {}
  }
  return false;
}

async function waitForLink(maxAttempts = 40) {
  for (let i = 0; i < maxAttempts; i++) {
    if (await pingLink()) {
      setLinkStatus(true);
      _uiLog('H6', 'waitForLink ok', { attempt: i });
      return true;
    }
    await new Promise(r => setTimeout(r, 500));
  }
  setLinkStatus(false);
  _uiLog('H6', 'waitForLink timeout', {});
  return false;
}

// ─── Init ─────────────────────────────────────────────────────────────────────
window.addEventListener('DOMContentLoaded', async () => {
  loadConfig();
  setStatus('idle', 'Bağlanıyor...');
  updateModelBadge();
  setGlobeStageState('idle');
  loadGlobeVideo();

  await waitForLink();
  await loadChatHistory();
  await syncStoredConfig();
  await syncFirstRunState();
  await syncVoiceState();
  await syncSttState();
  await loadCapabilityHub();
  await loadAutomationProfiles();
  connectTelemetry();
  setStatus('idle', 'Hazır');

  setInterval(async () => {
    if (!State.linkOnline && await pingLink()) {
      setLinkStatus(true);
      globeLoadAttempts = 0;
      loadGlobeVideo();
    }
  }, 4000);
});

// ─── Config ───────────────────────────────────────────────────────────────────
function loadConfig() {
  State.provider     = ls('jrw_provider')     || 'gemini';
  State.model        = normalizeStoredModel(ls('jrw_model') || 'gemini-3-flash-preview');
  State.customModel  = ls('jrw_custom_model') || '';
  State.apiKey       = ls('jrw_apikey')       || '';
  State.apiBaseUrl   = ls('jrw_apibase')      || '';
  State.systemPrompt = ls('jrw_sysprompt')    || DEFAULT_SYSTEM_PROMPT;
  const savedLink = ls('jrw_linkurl');
  const runtimeUrl = runtimeLinkUrl();
  if (window.location.protocol === 'http:' || window.location.protocol === 'https:' || !savedLink || savedLink.includes('localhost')) {
    State.linkUrl = runtimeUrl;
  } else {
    State.linkUrl = sanitizeUrl(savedLink).replace(/\/$/, '');
  }
  lsSet('jrw_linkurl', State.linkUrl);

  $('cfg-provider').value      = State.provider;
  onProviderChange(State.model);
  migrateCustomModelToSelect();
  $('cfg-custom-model').value  = State.customModel;
  $('cfg-api-key').value       = State.apiKey;
  $('cfg-api-base').value      = State.apiBaseUrl;
  $('cfg-system-prompt').value = State.systemPrompt;
  $('cfg-link-url').value      = State.linkUrl;
}

async function saveConfig() {
  State.provider     = $('cfg-provider').value;
  State.model        = $('cfg-model').value;
  State.customModel  = $('cfg-custom-model').value.trim();
  State.apiKey       = $('cfg-api-key').value.trim();
  State.apiBaseUrl   = $('cfg-api-base').value.trim();
  State.systemPrompt = $('cfg-system-prompt').value;
  State.linkUrl      = runtimeLinkUrl();
  if ($('cfg-link-url')) $('cfg-link-url').value = State.linkUrl;

  lsSet('jrw_provider',  State.provider);
  lsSet('jrw_model',     State.model);
  lsSet('jrw_custom_model', State.customModel);
  lsSet('jrw_apikey',    State.apiKey);
  lsSet('jrw_apibase',   State.apiBaseUrl);
  lsSet('jrw_sysprompt', State.systemPrompt);
  lsSet('jrw_linkurl',   State.linkUrl);

  showConfigFeedback('✅ Kaydedildi. Sistem bağlantısı kontrol ediliyor...', 'ok');
  await persistConfigToLink();
  updateModelBadge();
  connectTelemetry();
  globeLoadAttempts = 0;
  loadGlobeVideo();
  await completeFirstRunIfNeeded();
  testConnection();
}

async function syncStoredConfig() {
  if (!State.linkOnline) return;
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/settings`, { timeout: 3500 });
    if (!resp.ok) return;
    const settings = await resp.json();
    applyStoredSettings(settings);
  } catch {}
}

function applyStoredSettings(settings) {
  const ai = settings?.ai || {};
  if (ai.provider) State.provider = ai.provider;
  if (ai.model) State.model = normalizeStoredModel(ai.model);
  if (typeof ai.custom_model === 'string') State.customModel = ai.custom_model;
  if (typeof ai.api_key === 'string' && ai.api_key) State.apiKey = ai.api_key;
  if (typeof ai.api_base_url === 'string') State.apiBaseUrl = ai.api_base_url;
  if (typeof ai.system_prompt === 'string' && ai.system_prompt.trim()) State.systemPrompt = ai.system_prompt;
  State.firstRunDone = settings?.first_run_done !== false;

  lsSet('jrw_provider',  State.provider);
  lsSet('jrw_model',     State.model);
  lsSet('jrw_custom_model', State.customModel);
  if (State.apiKey) lsSet('jrw_apikey', State.apiKey);
  lsSet('jrw_apibase',   State.apiBaseUrl);
  lsSet('jrw_sysprompt', State.systemPrompt);

  $('cfg-provider').value      = State.provider;
  onProviderChange(State.model);
  migrateCustomModelToSelect();
  $('cfg-custom-model').value  = State.customModel;
  $('cfg-api-key').value       = State.apiKey;
  $('cfg-api-base').value      = State.apiBaseUrl;
  $('cfg-system-prompt').value = State.systemPrompt;
  updateModelBadge();
}

async function persistConfigToLink() {
  if (!State.linkOnline) return;
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/settings`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        ai: {
          provider: State.provider,
          model: State.model,
          custom_model: State.customModel,
          api_key: State.apiKey,
          api_base_url: State.apiBaseUrl,
          system_prompt: State.systemPrompt,
        },
      }),
      timeout: 3500,
    });
    if (!resp.ok) throw new Error('settings save failed');
  } catch {
    showConfigFeedback('⚠️ Ayar yerel tarayıcıya yazıldı ama kalıcı sistem dosyasına kaydedilemedi.', 'error');
  }
}

function loadDefaultPrompt() {
  $('cfg-system-prompt').value = DEFAULT_SYSTEM_PROMPT;
}

function runtimeSystemPrompt(prompt) {
  const base = String(prompt || DEFAULT_SYSTEM_PROMPT).trim();
  return base.includes('JARWIS_STYLE_DIRECTIVE') ? base : `${base}\n\n${STYLE_DIRECTIVE}`;
}

async function syncFirstRunState() {
  if (!State.linkOnline) return;
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/settings`, { timeout: 3500 });
    if (!resp.ok) return;
    const settings = await resp.json();
    State.firstRunDone = settings.first_run_done !== false;
    if (!State.firstRunDone && settings.ui?.open_config_on_first_run !== false) {
      setConfigOpen(true);
      showConfigFeedback('İlk kurulum: sağlayıcı, model ve API anahtarını kaydet kanka.', 'ok');
    }
  } catch {}
}

async function completeFirstRunIfNeeded() {
  if (State.firstRunDone || !State.linkOnline) return;
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/settings/first-run/complete`, {
      method: 'POST',
      timeout: 3500
    });
    if (resp.ok) State.firstRunDone = true;
  } catch {}
}

async function syncVoiceState() {
  if (!State.linkOnline) return;
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/voice/status`, { timeout: 3500 });
    if (resp.ok) State.voiceStatus = await resp.json();
  } catch {}
}

async function syncSttState(silent = true) {
  if (!State.linkOnline) return;
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/stt/overview`, { timeout: 7000 });
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    State.stt = await resp.json();
    renderSttPanel();
    scheduleSttPolling();
  } catch (err) {
    if (!silent) showToast('🎙️', `STT durumu alınamadı: ${err.message || err}`);
    setText('stt-runtime-status', 'Offline');
  }
}

function renderSttPanel() {
  const data = State.stt;
  if (!data) return;
  const hw = data.hardware || {};
  const gpu = hw.best_gpu;
  const rec = data.recommendation || {};
  const settings = data.settings || {};
  const runtime = data.runtime || {};
  const realtime = data.realtime || {};

  setText('stt-gpu-indicator', gpu ? `${gpu.name} ${gpu.memory_total_gb || 0}GB` : 'GPU yok');
  setText('stt-cpu-fallback', hw.cuda_available ? 'CUDA hazır' : 'CPU fallback');
  setText('stt-runtime-status', realtime.running ? 'Canlı dinliyor' : (runtime.loaded ? 'Model yüklü' : 'Beklemede'));

  const recEl = $('stt-recommendation');
  if (recEl) {
    recEl.innerHTML = `<strong>${esc(rec.engine || '-')} ${esc(rec.size || '')}</strong> önerildi. ${esc(rec.reason || '')}`;
  }

  const mode = $('stt-mode');
  if (mode && document.activeElement !== mode) mode.value = settings.transcription_mode || rec.performance_mode || 'balanced';
  const lang = $('stt-language');
  if (lang && document.activeElement !== lang) lang.value = settings.language || 'tr';
  const vad = $('stt-vad');
  if (vad && document.activeElement !== vad) vad.value = settings.vad_sensitivity ?? 0.55;

  renderSttModelSelect(data.models || [], settings.selected_model || rec.model_id);
  renderSttPerformance(rec);
  renderSttModels(data.models || [], rec.model_id, settings.selected_model);
  renderSttDownloads(data.downloads || []);
}

function renderSttModelSelect(models, selectedModel) {
  const select = $('stt-active-model');
  if (!select) return;
  const current = selectedModel || select.value;
  select.innerHTML = models.map(model => {
    const label = `${model.label}${model.installed ? ' • kurulu' : ''}${model.recommended ? ' • önerilen' : ''}`;
    return `<option value="${esc(model.id)}">${esc(label)}</option>`;
  }).join('');
  if (current) select.value = current;
  select.onchange = () => saveSttSettings(false);
}

function renderSttPerformance(rec) {
  const el = $('stt-performance');
  if (!el) return;
  const est = rec.estimate || {};
  el.innerHTML =
    `Gecikme: <strong>${esc(est.latency || '-')}</strong> · ` +
    `RAM: <strong>${esc(est.ram_gb ?? '-')} GB</strong> · ` +
    `VRAM: <strong>${esc(est.vram_gb ?? '-')} GB</strong> · ` +
    `Kalite: <strong>${esc(est.quality || '-')}</strong> · ` +
    `Realtime: <strong>${esc(est.realtime_factor || '-')}</strong>`;
}

function renderSttModels(models, recommendedId, activeId) {
  const list = $('stt-model-list');
  if (!list) return;
  const ordered = [...models].sort((a, b) => Number(b.recommended) - Number(a.recommended) || Number(b.installed) - Number(a.installed) || a.id.localeCompare(b.id));
  list.innerHTML = ordered.map(model => {
    const actions = model.installed
      ? `<button type="button" class="automation-mini-btn" onclick="deleteSttModel('${model.id}')">Sil</button>`
      : `<button type="button" class="automation-mini-btn" onclick="downloadSttModel('${model.id}')">İndir</button>`;
    return `
      <div class="stt-model-item">
        <div>
          <div class="stt-model-title">${esc(model.label)}${model.id === recommendedId ? '<span class="stt-badge">Önerilen</span>' : ''}${model.id === activeId ? '<span class="stt-badge">Aktif</span>' : ''}</div>
          <div class="stt-model-meta">${esc(model.engine)} · ${esc(model.size)} · ${esc(model.device || 'cpu')} · ${esc(model.estimate?.quality || '')}</div>
        </div>
        <div>${actions}</div>
      </div>`;
  }).join('');
}

function renderSttDownloads(jobs) {
  const list = $('stt-download-list');
  if (!list) return;
  if (!jobs.length) {
    list.innerHTML = '';
    return;
  }
  list.innerHTML = jobs.slice(0, 4).map(job => {
    const pct = Math.round((job.progress || 0) * 100);
    const action = job.status === 'paused'
      ? `<button type="button" class="automation-mini-btn" onclick="resumeSttDownload('${job.id}')">Sürdür</button>`
      : `<button type="button" class="automation-mini-btn" onclick="pauseSttDownload('${job.id}')">Duraklat</button>`;
    return `
      <div class="stt-download-item">
        <div>
          <div class="stt-model-title">${esc(job.model_id)} · ${esc(job.status)}</div>
          <div class="stt-download-meta">${esc(job.current_file || '')} ${pct}% ${job.error ? '· ' + esc(job.error) : ''}</div>
          <div class="stt-progress"><span style="width:${pct}%"></span></div>
        </div>
        <div>${['running','paused','queued'].includes(job.status) ? action : ''}</div>
      </div>`;
  }).join('');
}

function scheduleSttPolling() {
  const jobs = State.stt?.downloads || [];
  const active = jobs.some(job => ['queued', 'running', 'paused'].includes(job.status));
  if (!active) return;
  setTimeout(() => syncSttState(true), 1200);
}

async function applyRecommendedStt() {
  if (!State.linkOnline) return;
  try {
    const mode = $('stt-mode')?.value || 'balanced';
    const resp = await fetchWithTimeout(`${linkBase()}/api/stt/recommendation/apply`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ mode }),
      timeout: 5000
    });
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    showToast('🎙️', 'Önerilen STT yapılandırması seçildi.');
    await syncSttState(false);
  } catch (err) {
    showToast('🎙️', `Öneri uygulanamadı: ${err.message || err}`);
  }
}

async function saveSttSettings(showSaved = true) {
  if (!State.linkOnline) return;
  const selected = $('stt-active-model')?.value || State.stt?.settings?.selected_model || State.stt?.recommendation?.model_id;
  const engine = String(selected || '').split(':')[0] || 'whisper.cpp';
  const payload = {
    selected_model: selected,
    preferred_engine: engine,
    transcription_mode: $('stt-mode')?.value || 'balanced',
    language: $('stt-language')?.value || 'tr',
    vad_sensitivity: Number($('stt-vad')?.value || 0.55),
    compute_device: State.stt?.recommendation?.device || 'auto'
  };
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/stt/settings`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      timeout: 5000
    });
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    if (showSaved) showToast('🎙️', 'STT ayarları kaydedildi.');
    await syncSttState(true);
  } catch (err) {
    showToast('🎙️', `STT kaydedilemedi: ${err.message || err}`);
  }
}

async function downloadSttModel(modelId) {
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/stt/models/download`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ model_id: modelId }),
      timeout: 5000
    });
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    showToast('🎙️', 'Model indirme başladı.');
    await syncSttState(false);
  } catch (err) {
    showToast('🎙️', `İndirme başlatılamadı: ${err.message || err}`);
  }
}

async function deleteSttModel(modelId) {
  if (!window.confirm(`${modelId} modeli silinsin mi?`)) return;
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/stt/models/${encodeURIComponent(modelId)}`, { method: 'DELETE', timeout: 5000 });
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    showToast('🎙️', 'Model silindi.');
    await syncSttState(false);
  } catch (err) {
    showToast('🎙️', `Model silinemedi: ${err.message || err}`);
  }
}

async function pauseSttDownload(jobId) {
  await fetchWithTimeout(`${linkBase()}/api/stt/downloads/${encodeURIComponent(jobId)}/pause`, { method: 'POST', timeout: 3000 }).catch(() => {});
  await syncSttState(true);
}

async function resumeSttDownload(jobId) {
  await fetchWithTimeout(`${linkBase()}/api/stt/downloads/${encodeURIComponent(jobId)}/resume`, { method: 'POST', timeout: 3000 }).catch(() => {});
  await syncSttState(true);
}

async function loadSttRuntime() {
  await saveSttSettings(false);
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/stt/runtime/load`, { method: 'POST', timeout: 20000 });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok || data.runtime?.loaded === false) throw new Error(data.runtime?.error || `HTTP ${resp.status}`);
    showToast('🎙️', 'STT modeli yüklendi.');
    await syncSttState(false);
  } catch (err) {
    showToast('🎙️', `Model yüklenemedi: ${err.message || err}`);
  }
}

function connectSttRealtimeSocket() {
  if (State.sttRealtimeWs && State.sttRealtimeWs.readyState <= 1) return State.sttRealtimeWs;
  const wsUrl = `${linkBase().replace(/^http/, 'ws')}/ws/stt/realtime`;
  const ws = new WebSocket(wsUrl);
  State.sttRealtimeWs = ws;
  ws.onmessage = (event) => {
    let data = {};
    try { data = JSON.parse(event.data); } catch { return; }
    if (data.type === 'partial' && data.text) setStatus('active', data.text.slice(0, 48));
    if (data.type === 'final' && data.text) {
      hideWelcome();
      addUserMessage(data.text, { source: 'stt_realtime', displayText: `🎤 ${data.text}` });
      processMessage(data.text);
    }
    if (data.type === 'error') showToast('🎙️', data.error || 'STT hatası');
    if (data.type === 'status') syncSttState(true);
  };
  ws.onclose = () => { if (State.sttRealtimeWs === ws) State.sttRealtimeWs = null; };
  return ws;
}

function startSttRealtime() {
  const ws = connectSttRealtimeSocket();
  ws.addEventListener('open', () => ws.send(JSON.stringify({ command: 'start' })), { once: true });
  if (ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ command: 'start' }));
  showToast('🎙️', 'Canlı STT başlatılıyor.');
}

function stopSttRealtime() {
  const ws = State.sttRealtimeWs || connectSttRealtimeSocket();
  if (ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ command: 'stop' }));
  fetchWithTimeout(`${linkBase()}/api/stt/realtime/stop`, { method: 'POST', timeout: 3000 }).catch(() => {});
  showToast('🎙️', 'Canlı STT durduruldu.');
}

async function loadCapabilityHub() {
  const grid = $('capability-grid');
  if (!grid || !State.linkOnline) return;
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/capability/overview`, { timeout: 5000 });
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    State.capabilityHub = await resp.json();
    renderCapabilityHub();
  } catch (err) {
    setText('capability-counts', `Yapability merkezi offline: ${err.message || err}`);
  }
}

function renderCapabilityHub() {
  const data = State.capabilityHub || {};
  const grid = $('capability-grid');
  if (!grid) return;
  const counts = data.counts || {};
  setText(
    'capability-counts',
    `Hafıza ${counts.memory || 0} · Alışkanlık ${counts.habits || 0} · Görev ${counts.tasks || 0} · Proje ${counts.projects || 0} · Wellness ${counts.wellness_logs || 0}`
  );
  grid.innerHTML = (data.categories || []).map(cat => `
    <div class="capability-card" style="--card-accent:${esc(cat.accent || '#0369a1')}">
      <div class="capability-card__title">
        <span>${esc(cat.title || cat.id)}</span>
        <span class="capability-card__badge">aktif</span>
      </div>
      <div class="capability-card__features">
        ${(cat.features || []).map(feature => `<span>${esc(feature)}</span>`).join('')}
      </div>
    </div>
  `).join('');
}

async function testCapabilityHub() {
  const out = $('capability-test-output');
  if (out) out.textContent = 'Test ediliyor...';
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/capability/self-test?external=true`, { timeout: 20000 });
    const data = await resp.json();
    const tests = data.tests || [];
    if (out) out.innerHTML = tests.map(test => `${test.success ? 'OK' : 'FAIL'} · ${esc(test.name)}`).join('<br>');
    showToast(data.success ? '✅' : '⚠️', `Yapability testleri: ${tests.filter(t => t.success).length}/${tests.length}`);
  } catch (err) {
    if (out) out.textContent = `Test çalışmadı: ${err.message || err}`;
    showToast('⚠️', 'Yapability testi çalışmadı');
  }
}

async function createDailyBriefing() {
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/briefing/daily`, { timeout: 5000 });
    const data = await resp.json();
    addBotMessage(data.briefing || 'Briefing hazırlanamadı.');
    showToast('✅', 'Günlük briefing hazır');
  } catch {
    showToast('⚠️', 'Briefing alınamadı');
  }
}

async function installSmartAutomations() {
  const rules = [
    {
      name: 'RAM 86 uzerine cikinca temizle',
      cooldown_sec: 180,
      when: { type: 'ram_above', percent: 86 },
      actions: [
        { type: 'notify', message: 'RAM yuksek, temizlik basliyor.' },
        { type: 'set_process_priority', name: 'OneDrive.exe', level: 'below' }
      ]
    },
    {
      name: 'Oyun algilaninca FPS Turbo',
      cooldown_sec: 120,
      when: { type: 'game_active' },
      actions: [
        { type: 'optimize_game_mode' },
        { type: 'launch_lossless_scaling' }
      ]
    },
    {
      name: 'CPU 92 uzerine cikinca arka plani kis',
      cooldown_sec: 180,
      when: { type: 'cpu_above', percent: 92 },
      actions: [
        { type: 'set_process_priority', name: 'msedgewebview2.exe', level: 'below' },
        { type: 'set_process_priority', name: 'OneDrive.exe', level: 'below' }
      ]
    }
  ];
  let ok = 0;
  for (const rule of rules) {
    try {
      const resp = await fetch(linkBase() + '/api/automation/rule', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(rule)
      });
      if (resp.ok) ok++;
    } catch {}
  }
  showConfigFeedback(`✅ ${ok}/${rules.length} akıllı otomasyon kuruldu.`, ok ? 'ok' : 'error');
}

const AUTOMATION_TARGETS = {
  'Visual Studio Code': ['Code.exe'],
  'Photoshop': ['Photoshop.exe'],
  'Valorant': ['VALORANT-Win64-Shipping.exe', 'RiotClientServices.exe'],
  'League of Legends': ['League of Legends.exe', 'LeagueClientUx.exe'],
  'Roblox': ['RobloxPlayerBeta.exe', 'RobloxPlayerLauncher.exe'],
  'Counter-Strike 2': ['cs2.exe'],
  'Fortnite': ['FortniteClient-Win64-Shipping.exe'],
  'Minecraft': ['Minecraft.Windows.exe', 'javaw.exe'],
};

function onAutomationTargetChange() {
  const custom = $('auto-target')?.value === 'custom';
  const input = $('auto-custom-processes');
  if (input) input.style.display = custom ? '' : 'none';
}

async function createProcessAutomation() {
  const target = $('auto-target')?.value || 'Visual Studio Code';
  const customProcesses = ($('auto-custom-processes')?.value || '')
    .split(',')
    .map(v => v.trim())
    .filter(Boolean);
  const query = ($('auto-music-query')?.value || '').trim();
  const alarmMinutes = Number(($('auto-alarm-minutes')?.value || '').trim() || 0);
  const alarmMessage = ($('auto-alarm-message')?.value || '').trim();
  const openUrl = ($('auto-open-url')?.value || '').trim();
  const notify = ($('auto-notify')?.value || '').trim();
  const provider = $('auto-music-provider')?.value || 'youtube';
  const optimize = !!$('auto-optimize')?.checked;
  const framegen = !!$('auto-framegen')?.checked;
  const lowBandwidth = provider === 'youtube' && !!$('auto-youtube-lite')?.checked;
  const processNames = target === 'custom' ? customProcesses : (AUTOMATION_TARGETS[target] || [target]);
  const actions = [];
  if (optimize) actions.push({ type: 'optimize_game_mode' });
  if (framegen) actions.push({ type: 'launch_lossless_scaling' });
  if (query) {
    actions.push({
      type: 'open_music',
      provider,
      query,
      low_bandwidth: lowBandwidth,
      background: true,
      base_url: linkBase(),
    });
  }
  if (alarmMinutes > 0) {
    actions.push({
      type: 'set_alarm',
      minutes: alarmMinutes,
      message: alarmMessage || `${alarmMinutes} dakika doldu kanka.`,
    });
  }
  if (openUrl) actions.push({ type: 'open_url', url: openUrl });
  if (notify) actions.push({ type: 'notify', message: notify });
  if (!processNames.length) {
    showConfigFeedback('⚠️ Özel otomasyon için en az bir process adı yaz: Code.exe gibi.', 'error');
    return;
  }
  if (!actions.length) {
    showConfigFeedback('⚠️ En az bir aksiyon seç: performans modu, Frame Gen, müzik, alarm, URL veya bildirim.', 'error');
    return;
  }

  const profile = {
    id: `ui-${target.toLowerCase().replace(/[^a-z0-9]+/g, '-')}-${Date.now()}`,
    name: `${target === 'custom' ? customProcesses[0] : target} otomasyonu${query ? ` - ${query}` : ''}`,
    enabled: true,
    process_names: processNames,
    on_start: actions,
    on_stop: optimize ? [{ type: 'restore_balanced' }] : [],
  };

  try {
    const resp = await fetch(linkBase() + '/api/automation/profile', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(profile)
    });
    const data = await resp.json();
    if (!resp.ok || data.success === false) {
      throw new Error(data.detail || data.error || 'Otomasyon kaydedilemedi');
    }
    showConfigFeedback(`✅ ${profile.name} kuruldu. İlgili uygulama/process açılınca çalışacak.`, 'ok');
    showToast('✅', `${target === 'custom' ? customProcesses[0] : target} otomasyonu hazır`);
    await loadAutomationProfiles();
  } catch (err) {
    showConfigFeedback(`⚠️ Otomasyon kurulamadı: ${err.message}`, 'error');
  }
}

async function createGameAutomation() {
  return createProcessAutomation();
}

async function enableWindowsStartup() {
  try {
    const resp = await fetch(linkBase() + '/api/system/autostart', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ enabled: true })
    });
    const data = await resp.json();
    showConfigFeedback(data.success ? '✅ Windows başlangıcı aktif.' : '⚠️ Başlangıç ayarlanamadı.', data.success ? 'ok' : 'error');
  } catch {
    showConfigFeedback('⚠️ Yerel sistem bağlantısı yok.', 'error');
  }
}

async function loadAutomationProfiles() {
  if (!State.linkOnline) return;
  const list = $('automation-profile-list');
  if (!list) return;
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/automation/profiles`, { timeout: 3500 });
    if (!resp.ok) return;
    const data = await resp.json();
    const profiles = (data.profiles || []).slice().reverse().slice(0, 8);
    if (!profiles.length) {
      list.innerHTML = '';
      return;
    }
    list.innerHTML = profiles.map(p => {
      const id = encodeURIComponent(String(p.id || ''));
      return `
      <div class="automation-profile-item">
        <div class="automation-profile-main">
          <div class="automation-profile-name">${esc(p.name || p.id || 'Otomasyon')}</div>
          <div class="automation-profile-process">${esc((p.process_names || []).join(', '))}</div>
        </div>
        <button class="automation-mini-btn" type="button" title="${p.enabled === false ? 'Aktif et' : 'Pasif et'}" onclick="toggleAutomationProfile('${id}', ${p.enabled === false})">${p.enabled === false ? 'Aç' : 'Dur'}</button>
        <button class="automation-mini-btn" type="button" title="Sil" onclick="deleteAutomationProfile('${id}')">Sil</button>
      </div>
    `; }).join('');
  } catch {}
}

async function toggleAutomationProfile(profileId, enabled) {
  profileId = decodeURIComponent(profileId);
  try {
    const resp = await fetch(`${linkBase()}/api/automation/profile/${encodeURIComponent(profileId)}/enabled`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ enabled }),
    });
    const data = await resp.json();
    showToast(data.success ? '✅' : '⚠️', data.success ? 'Otomasyon güncellendi' : 'Otomasyon güncellenemedi');
    await loadAutomationProfiles();
  } catch {
    showToast('⚠️', 'Otomasyon güncellenemedi');
  }
}

async function deleteAutomationProfile(profileId) {
  profileId = decodeURIComponent(profileId);
  if (!window.confirm('Bu otomasyon silinsin mi?')) return;
  try {
    const resp = await fetch(`${linkBase()}/api/automation/profile/${encodeURIComponent(profileId)}`, { method: 'DELETE' });
    const data = await resp.json();
    showToast(data.success ? '✅' : '⚠️', data.success ? 'Otomasyon silindi' : 'Otomasyon bulunamadı');
    await loadAutomationProfiles();
  } catch {
    showToast('⚠️', 'Otomasyon silinemedi');
  }
}

function onProviderChange(preferredModel) {
  const p = $('cfg-provider').value;
  const modelSel = $('cfg-model');
  modelSel.innerHTML = '';
  const models = {
    gemini:     [['gemini-3.5-flash','Gemini 3.5 Flash'],['gemini-3.1-pro-preview','Gemini 3.1 Pro Preview'],['gemini-3-flash-preview','Gemini 3 Flash Preview'],['gemini-2.5-flash','Gemini 2.5 Flash'],['gemini-2.5-pro','Gemini 2.5 Pro'],['gemini-2.0-flash','Gemini 2.0 Flash']],
    openai:     [['gpt-4o','GPT-4o'],['gpt-4o-mini','GPT-4o Mini'],['gpt-4-turbo','GPT-4 Turbo']],
    anthropic:  [['claude-opus-4-5','Claude Opus 4.5'],['claude-sonnet-4-5','Claude Sonnet 4.5'],['claude-haiku-3-5','Claude Haiku 3.5']],
    groq:       [['llama-3.3-70b-versatile','Llama 3.3 70B'],['llama-3.1-8b-instant','Llama 3.1 8B Instant'],['gemma2-9b-it','Gemma 2 9B']],
    xai:        [['grok-beta','Grok Beta'],['grok-2-latest','Grok 2 Latest']],
    mistral:    [['mistral-large-latest','Mistral Large'],['mistral-small-latest','Mistral Small'],['codestral-latest','Codestral']],
    deepseek:   [['deepseek-chat','DeepSeek Chat'],['deepseek-reasoner','DeepSeek Reasoner']],
    together:   [['meta-llama/Llama-3.3-70B-Instruct-Turbo','Llama 3.3 70B Turbo'],['mistralai/Mixtral-8x22B-Instruct-v0.1','Mixtral 8x22B']],
    openrouter: [['openai/gpt-4o','OR: GPT-4o'],['anthropic/claude-3.5-sonnet','OR: Claude 3.5 Sonnet'],['google/gemini-flash-1.5','OR: Gemini Flash']],
    fireworks:  [['accounts/fireworks/models/llama-v3p1-70b-instruct','Llama 3.1 70B'],['accounts/fireworks/models/mixtral-8x7b-instruct','Mixtral 8x7B']],
    perplexity: [['sonar','Sonar'],['sonar-pro','Sonar Pro'],['sonar-reasoning','Sonar Reasoning']],
    cerebras:   [['llama3.1-8b','Llama 3.1 8B'],['llama3.1-70b','Llama 3.1 70B']],
    sambanova:  [['Meta-Llama-3.1-70B-Instruct','Llama 3.1 70B'],['Meta-Llama-3.1-8B-Instruct','Llama 3.1 8B']],
    novita:     [['meta-llama/llama-3.1-70b-instruct','Llama 3.1 70B'],['deepseek/deepseek-r1','DeepSeek R1']],
    nvidia:     [['meta/llama-3.1-70b-instruct','Llama 3.1 70B'],['mistralai/mixtral-8x7b-instruct-v0.1','Mixtral 8x7B']],
    custom:     [['custom-model','Custom OpenAI-Compatible']]
  };
  (models[p]||[]).forEach(([v,l]) => {
    const o = document.createElement('option');
    o.value = v; o.textContent = l;
    modelSel.appendChild(o);
  });
  const wanted = normalizeStoredModel(preferredModel || State.model);
  if ([...modelSel.options].some(o => o.value === wanted)) modelSel.value = wanted;
  State.model = modelSel.value;
  lsSet('jrw_model', State.model);
  if ($('cfg-api-base')) $('cfg-api-base').placeholder = providerPlaceholder(p);
}

async function testConnection() {
  if (await pingLink()) {
    setLinkStatus(true);
    globeLoadAttempts = 0;
    loadGlobeVideo();
    connectTelemetry();
    showConfigFeedback('✅ Yerel sistem bağlantısı hazır.', 'ok');
  } else {
    setLinkStatus(false);
    showConfigFeedback('⚠️ Yerel sistem hazır değil. Uygulamayı kapatıp yeniden açmayı deneyin.', 'error');
  }
}

function showConfigFeedback(msg, type) {
  const el = $('config-feedback');
  el.textContent = msg;
  el.className = 'config-feedback ' + type;
}

function updateModelBadge() {
  const selected = $('cfg-model')?.selectedOptions?.[0]?.textContent?.trim();
  $('model-badge').textContent = selected || activeModel() || 'JARWIS AI';
}

function activeModel() {
  const custom = (State.customModel || '').trim();
  if (State.provider === 'custom' && custom) return custom;
  if (custom && /^[A-Za-z0-9._:/@-]+$/.test(custom)) return custom;
  return State.model || $('cfg-model')?.value || '';
}

function normalizeStoredModel(model) {
  const aliases = {
    'gemini-3.0-flash': 'gemini-3-flash-preview',
    'gemini-3-flash': 'gemini-3-flash-preview',
    'gemini-3.1-pro': 'gemini-3.1-pro-preview',
    'gemini-3-pro': 'gemini-3.1-pro-preview',
  };
  return aliases[String(model || '').trim()] || model;
}

function normalizeModelName(value) {
  return String(value || '')
    .trim()
    .toLowerCase()
    .replace(/[._-]+/g, ' ')
    .replace(/\s+/g, ' ');
}

function migrateCustomModelToSelect() {
  const custom = (State.customModel || '').trim();
  const modelSel = $('cfg-model');
  if (!custom || !modelSel) return;

  const aliases = {
    'gemini 3 0 flash': 'gemini-3-flash-preview',
    'gemini 3 flash': 'gemini-3-flash-preview',
    'gemini 3 1 pro': 'gemini-3.1-pro-preview',
    'gemini 3 5 flash': 'gemini-3.5-flash'
  };
  const normalized = normalizeModelName(custom);
  const wanted = aliases[normalized] || custom;
  const match = [...modelSel.options].find(o =>
    o.value === wanted ||
    normalizeModelName(o.value) === normalized ||
    normalizeModelName(o.textContent) === normalized
  );
  if (!match) return;

  State.model = match.value;
  State.customModel = '';
  modelSel.value = State.model;
  lsSet('jrw_model', State.model);
  lsSet('jrw_custom_model', '');
}

function providerPlaceholder(provider) {
  const map = {
    openai: 'https://api.openai.com/v1',
    groq: 'https://api.groq.com/openai/v1',
    xai: 'https://api.x.ai/v1',
    mistral: 'https://api.mistral.ai/v1',
    deepseek: 'https://api.deepseek.com',
    together: 'https://api.together.xyz/v1',
    openrouter: 'https://openrouter.ai/api/v1',
    fireworks: 'https://api.fireworks.ai/inference/v1',
    perplexity: 'https://api.perplexity.ai',
    cerebras: 'https://api.cerebras.ai/v1',
    sambanova: 'https://api.sambanova.ai/v1',
    novita: 'https://api.novita.ai/v3/openai',
    nvidia: 'https://integrate.api.nvidia.com/v1',
    custom: 'https://provider.example.com/v1'
  };
  return map[provider] || '';
}

function providerEndpoint(provider) {
  const rawBase = (State.apiBaseUrl || providerPlaceholder(provider) || '').replace(/\/$/, '');
  if (!rawBase) throw new Error('OpenAI-compatible Base URL eksik.');
  if (rawBase.endsWith('/chat/completions')) return rawBase;
  return rawBase + '/chat/completions';
}

// ─── Telemetry WebSocket ──────────────────────────────────────────────────────
function connectTelemetry() {
  State.telemetrySeq += 1;
  const seq = State.telemetrySeq;
  if (State.telemetryWs) {
    try { State.telemetryWs.onclose = null; State.telemetryWs.close(); } catch {}
  }
  const wsUrl = linkBase().replace(/^http/, 'ws') + '/ws/telemetry';
  try {
    const ws = new WebSocket(wsUrl);
    ws.onopen = () => {
      if (seq !== State.telemetrySeq) return;
      setLinkStatus(true);
      _uiLog('H6', 'ws open', {});
    };
    ws.onmessage = (e) => {
      if (seq !== State.telemetrySeq) return;
      try { updateTelemetryUI(JSON.parse(e.data)); } catch {}
    };
    ws.onclose = () => {
      if (seq !== State.telemetrySeq) return;
      _uiLog('H6', 'ws close', {});
      setTimeout(async () => {
        if (seq !== State.telemetrySeq) return;
        if (await pingLink()) connectTelemetry();
        else setLinkStatus(false);
      }, 3000);
    };
    ws.onerror = () => { _uiLog('H6', 'ws error', {}); };
    State.telemetryWs = ws;
  } catch {}
}

function updateTelemetryUI(d) {
  if (!d) return;
  setBar('tel-ram-bar',  d.ram_percent,  d.ram_percent > 85 ? '#f59e0b' : '#06b6d4');
  setBar('tel-disk-bar', d.disk_percent, d.disk_percent > 90 ? '#f43f5e' : '#8b5cf6');
  setText('tel-ram-val',     (d.ram_percent||0).toFixed(0) + '%');
  setText('tel-disk-val',    (d.disk_percent||0).toFixed(0) + '%');
  setText('tel-cpu-val',     (d.cpu_percent||0).toFixed(0) + '%');
  setText('tel-temp-val',    (d.temp_mb||0).toFixed(1) + ' MB');
  setText('tel-conn-val',    d.active_conns || '—');
  setText('tel-blocked-val', d.blocked_ips  || '0');
  const activeProcesses = d.game?.active_processes || d.game?.active_games || [];
  setText('tel-game-val', activeProcesses.length ? activeProcesses[0].name : '—');
  setText('tel-turbo-val', d.performance?.active ? 'AKTIF' : '—');
  if (activeProcesses.length && !State.generating) {
    setStatus('active', 'Otomasyon');
    setGlobeStatus(`${activeProcesses[0].name} algılandı`, false);
  } else if (!State.generating) {
    setStatus('idle', 'Hazır');
    setGlobeStatus('', false);
  }
  const guardianEvent = d.guardian?.events?.[0];
  if (guardianEvent?.timestamp && guardianEvent.timestamp > State.guardianEventTs) {
    State.guardianEventTs = guardianEvent.timestamp;
    if (guardianEvent.type === 'battery_health_advice') {
      showToast('🔋', guardianEvent.message || 'Pil sağlığı uyarısı');
    }
  }
}

function setBar(id, pct, color) {
  const el = $(id);
  if (!el) return;
  el.style.width = Math.min(pct||0, 100) + '%';
  if (color) el.style.background = color;
}

// ─── Chat ─────────────────────────────────────────────────────────────────────
function sendMessage() {
  const input = $('chat-input');
  const text = input.value.trim();
  if (!text || State.generating) return;
  input.value = '';
  autoResize(input);
  hideWelcome();
  addUserMessage(text);
  processMessage(text);
}

function quickAction(text) {
  hideWelcome();
  addUserMessage(text);
  processMessage(text);
}

async function localAction(module, action, params) {
  hideWelcome();
  const label = `${module}.${action}`;
  addUserMessage(`⚙️ ${label}`, { source: 'local_action' });
  const cmd = { module, action, params: params || {} };
  await executeCommand(cmd);
}

function handleInputKey(e) {
  if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendMessage(); }
}

function autoResize(el) {
  el.style.height = 'auto';
  el.style.height = Math.min(el.scrollHeight, 160) + 'px';
}

function hideWelcome() {
  const panel = $('welcome-panel');
  const section = $('chat-section');
  if (panel) panel.style.display = 'none';
  if (section) section.classList.add('has-messages');
}

function showWelcome() {
  const panel = $('welcome-panel');
  const section = $('chat-section');
  if (panel) panel.style.display = '';
  if (section) section.classList.remove('has-messages');
}

function addUserMessage(text, options = {}) {
  const message = createChatMessage('user', text, options.source || 'typed');
  State.messages.push(message);
  appendUserMessage(message, options.displayText || text);
  persistActiveChat();
}

function appendUserMessage(message, displayText) {
  const text = displayText || message.content;
  const row = document.createElement('div');
  row.className = 'msg-row msg-row--user';
  row.innerHTML = `<div class="msg-bubble msg-bubble--user">${esc(text)}<span class="msg-time">${messageTime(message)}</span></div>`;
  $('chat-container').appendChild(row);
  scrollBottom();
}

function addAiMessage(text, typing) {
  const row = document.createElement('div');
  row.className = 'msg-row';
  const bubble = document.createElement('div');
  bubble.className = 'msg-bubble msg-bubble--ai';
  if (typing) {
    bubble.innerHTML = `<div class="typing-indicator"><div class="typing-dot"></div><div class="typing-dot"></div><div class="typing-dot"></div></div>`;
  } else if (text) {
    bubble.innerHTML = `${renderMarkdown(text)}<span class="msg-time">${now()}</span>`;
  }
  row.innerHTML = `<div class="msg-avatar">✨</div>`;
  row.appendChild(bubble);
  $('chat-container').appendChild(row);
  scrollBottom();
  return bubble;
}

function appendAiMessage(message) {
  const clean = cleanAssistantText(message.content);
  const row = document.createElement('div');
  row.className = 'msg-row';
  row.innerHTML = `<div class="msg-avatar">✨</div><div class="msg-bubble msg-bubble--ai">${renderMarkdown(clean)}<span class="msg-time">${messageTime(message)}</span></div>`;
  $('chat-container').appendChild(row);
}

function createChatMessage(role, content, source) {
  const message = {
    role,
    content: String(content || '').trim(),
    created_at: Date.now() / 1000
  };
  if (source) message.source = source;
  return message;
}

function recordAssistantMessage(content, source = 'assistant') {
  const clean = String(content || '').trim();
  if (!clean) return;
  State.messages.push(createChatMessage('assistant', clean, source));
  persistActiveChat();
}

async function processMessage(text) {
  if (!State.apiKey) {
    const message = 'API anahtarı eksik. Ayarlardan ekle.';
    const b = addAiMessage('');
    b.innerHTML = `⚠️ ${esc(message)}<span class="msg-time">${now()}</span>`;
    recordAssistantMessage(message, 'system');
    return;
  }

  State.generating = true;
  State.abortController = new AbortController();
  setGeneratingUI(true);

  // Inject telemetry into prompt
  let systemWithTelemetry = runtimeSystemPrompt(State.systemPrompt || DEFAULT_SYSTEM_PROMPT);
  try {
    const tel = await fetchWithTimeout(`${linkBase()}/api/system/status`, { timeout: 5000 });
    if (tel.ok) {
      const td = await tel.json();
      systemWithTelemetry += `\n\n[SYSTEM_TELEMETRY: ${JSON.stringify(td)}]`;
    }
  } catch {}

  const bubble = addAiMessage('', true);
  let fullText = '';
  let errorText = '';

  try {
    if (State.provider === 'gemini') {
      fullText = await streamGemini(text, systemWithTelemetry, bubble);
    } else if (State.provider === 'anthropic') {
      fullText = await streamAnthropic(text, systemWithTelemetry, bubble);
    } else {
      fullText = await streamOpenAICompatible(systemWithTelemetry, bubble, providerEndpoint(State.provider));
    }
  } catch (err) {
    if (err.name !== 'AbortError') {
      errorText = `Hata: ${err.message}`;
      bubble.innerHTML = `❌ ${esc(errorText)}<span class="msg-time">${now()}</span>`;
    } else {
      errorText = 'İptal edildi.';
      bubble.innerHTML = `⏹ ${esc(errorText)}<span class="msg-time">${now()}</span>`;
    }
  }

  if (fullText) {
    recordAssistantMessage(fullText, 'ai');
    const cmd = extractCommand(fullText);
    if (cmd) await executeCommand(cmd);
    const clean = cleanAssistantText(fullText);
    bubble.innerHTML = renderMarkdown(clean) + `<span class="msg-time">${now()}</span>`;
    speak(voiceReplyText(clean));
  } else if (errorText) {
    recordAssistantMessage(errorText, 'system');
  }

  State.generating = false;
  setGeneratingUI(false);
  scrollBottom();
}

async function loadChatHistory() {
  const localPayload = readLocalChatHistory();
  if (localPayload) applyChatHistoryPayload(localPayload);

  if (State.linkOnline) {
    try {
      const resp = await fetchWithTimeout(`${linkBase()}/api/chat/history`, { timeout: 3500 });
      if (resp.ok) {
        const remotePayload = await resp.json();
        if (Array.isArray(remotePayload.sessions) && remotePayload.sessions.length) {
          applyChatHistoryPayload(remotePayload);
        } else if (State.chatSessions.length) {
          scheduleChatHistorySync(0);
        }
      }
    } catch {}
  }

  if (!State.chatSessions.length) {
    const session = createChatSession('Genel Sohbet');
    State.chatSessions = [session];
    State.activeChatId = session.id;
    State.messages = session.messages;
  }
  State.chatHistoryLoaded = true;
  renderChatHistoryList();
  renderActiveChatMessages();
}

function readLocalChatHistory() {
  try {
    const raw = localStorage.getItem(CHAT_HISTORY_STORAGE_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

function applyChatHistoryPayload(payload) {
  const sessions = sanitizeChatSessions(payload?.sessions || []);
  if (!sessions.length) return;
  State.chatSessions = sessions;
  const localActive = ls(ACTIVE_CHAT_STORAGE_KEY);
  const requestedActive = payload?.active_chat_id || localActive || sessions[0].id;
  State.activeChatId = sessions.some(item => item.id === requestedActive) ? requestedActive : sessions[0].id;
  const active = getActiveSession();
  State.messages = active ? active.messages : [];
  saveChatHistoryLocal();
}

function sanitizeChatSessions(sessions) {
  return sessions
    .filter(item => item && typeof item === 'object')
    .map(item => ({
      id: safeChatId(item.id),
      title: cleanTitle(item.title || 'Yeni Sohbet'),
      messages: sanitizeMessages(item.messages || []),
      created_at: safeTimestamp(item.created_at),
      updated_at: safeTimestamp(item.updated_at)
    }))
    .filter(item => item.id)
    .sort((a, b) => b.updated_at - a.updated_at)
    .slice(0, MAX_CHAT_SESSIONS);
}

function sanitizeMessages(messages) {
  return messages
    .filter(item => item && typeof item === 'object' && ['user', 'assistant', 'system'].includes(item.role))
    .map(item => ({
      role: item.role,
      content: String(item.content || '').trim().slice(0, 12000),
      created_at: safeTimestamp(item.created_at),
      source: String(item.source || '').trim().slice(0, 40)
    }))
    .filter(item => item.content)
    .slice(-MAX_MESSAGES_PER_SESSION);
}

function createChatSession(title) {
  const ts = Date.now() / 1000;
  return {
    id: `chat_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`,
    title: cleanTitle(title || 'Yeni Sohbet'),
    messages: [],
    created_at: ts,
    updated_at: ts
  };
}

function getActiveSession() {
  return State.chatSessions.find(item => item.id === State.activeChatId) || null;
}

function ensureActiveSession() {
  let session = getActiveSession();
  if (!session) {
    session = createChatSession('Yeni Sohbet');
    State.chatSessions.unshift(session);
    State.activeChatId = session.id;
  }
  return session;
}

function persistActiveChat() {
  const session = ensureActiveSession();
  session.messages = sanitizeMessages(State.messages);
  session.updated_at = Date.now() / 1000;
  session.title = titleFromMessages(session.messages) || session.title || 'Yeni Sohbet';
  State.messages = session.messages;
  State.chatSessions = State.chatSessions
    .filter(item => item.id !== session.id)
    .concat(session)
    .sort((a, b) => b.updated_at - a.updated_at)
    .slice(0, MAX_CHAT_SESSIONS);
  saveChatHistoryLocal();
  renderChatHistoryList();
  updateActiveChatTitle();
  scheduleChatHistorySync(500);
}

function saveChatHistoryLocal() {
  const payload = chatHistoryPayload();
  try {
    localStorage.setItem(CHAT_HISTORY_STORAGE_KEY, JSON.stringify(payload));
    localStorage.setItem(ACTIVE_CHAT_STORAGE_KEY, State.activeChatId || '');
  } catch {}
}

function chatHistoryPayload() {
  return {
    version: 1,
    active_chat_id: State.activeChatId,
    sessions: State.chatSessions.map(session => ({
      id: session.id,
      title: cleanTitle(session.title),
      messages: sanitizeMessages(session.messages),
      created_at: safeTimestamp(session.created_at),
      updated_at: safeTimestamp(session.updated_at)
    }))
  };
}

function scheduleChatHistorySync(delay = 500) {
  if (chatHistorySaveTimer) clearTimeout(chatHistorySaveTimer);
  chatHistorySaveTimer = setTimeout(syncChatHistoryToLink, delay);
}

async function syncChatHistoryToLink() {
  if (!State.linkOnline) return;
  try {
    await fetchWithTimeout(`${linkBase()}/api/chat/history`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(chatHistoryPayload()),
      timeout: 3500
    });
  } catch {}
}

function renderChatHistoryList() {
  const list = $('chat-history-list');
  if (!list) return;
  list.innerHTML = '';
  State.chatSessions.forEach(session => {
    const li = document.createElement('li');
    li.className = `chat-history-item${session.id === State.activeChatId ? ' active' : ''}`;
    li.title = session.title;
    li.onclick = () => selectChat(session.id);
    li.innerHTML = `<span class="chat-icon">◈</span><span class="chat-title">${esc(session.title)}</span>`;
    list.appendChild(li);
  });
}

function renderActiveChatMessages() {
  const container = $('chat-container');
  if (!container) return;
  container.querySelectorAll('.msg-row').forEach(el => el.remove());
  const active = getActiveSession();
  State.messages = active ? sanitizeMessages(active.messages) : [];
  if (!State.messages.length) {
    showWelcome();
  } else {
    hideWelcome();
    State.messages.forEach(message => {
      if (message.role === 'user') appendUserMessage(message);
      else appendAiMessage(message);
    });
  }
  updateActiveChatTitle();
  scrollBottom();
}

function selectChat(id) {
  if (State.generating) return;
  const session = State.chatSessions.find(item => item.id === id);
  if (!session) return;
  State.activeChatId = session.id;
  State.messages = sanitizeMessages(session.messages);
  saveChatHistoryLocal();
  renderChatHistoryList();
  renderActiveChatMessages();
}

function newChat() {
  if (State.generating) return;
  const session = createChatSession('Yeni Sohbet');
  State.chatSessions.unshift(session);
  State.activeChatId = session.id;
  State.messages = [];
  saveChatHistoryLocal();
  renderChatHistoryList();
  renderActiveChatMessages();
  scheduleChatHistorySync(0);
}

function updateActiveChatTitle() {
  const active = getActiveSession();
  const title = active?.title || 'Yeni Sohbet';
  const topbar = $('topbar-title');
  if (topbar) topbar.textContent = title;
}

function titleFromMessages(messages) {
  const firstUser = messages.find(item => item.role === 'user' && item.content);
  if (!firstUser) return '';
  return cleanTitle(firstUser.content.replace(/^⚙️\s*/, ''));
}

function cleanTitle(value) {
  const text = String(value || '').replace(/\s+/g, ' ').trim();
  if (!text) return 'Yeni Sohbet';
  return text.length > 42 ? `${text.slice(0, 39)}...` : text;
}

function safeChatId(value) {
  const text = String(value || '').trim();
  return /^[a-zA-Z0-9_-]{8,80}$/.test(text) ? text : '';
}

function safeTimestamp(value) {
  const nowSec = Date.now() / 1000;
  const ts = Number(value);
  return Number.isFinite(ts) && ts > 0 && ts < nowSec + 86400 ? ts : nowSec;
}

function cleanAssistantText(text) {
  return String(text || '').replace(/```json[\s\S]*?```/g, '').trim();
}

function voiceReplyText(text) {
  const clean = cleanAssistantText(text).replace(/[`*_>#-]/g, '').replace(/\s+/g, ' ').trim();
  if (clean.length <= 220) return clean;
  const firstSentence = clean.match(/^(.{40,220}?[.!?])\s/);
  return (firstSentence ? firstSentence[1] : `${clean.slice(0, 217)}...`).trim();
}

function messageTime(message) {
  const ts = Number(message?.created_at || 0);
  if (!ts) return now();
  return new Date(ts * 1000).toLocaleTimeString('tr-TR', { hour:'2-digit', minute:'2-digit' });
}

function extractWakeCommand(rawPhrase) {
  let text = String(rawPhrase || '').trim();
  if (!text) return '';
  text = text.replace(/^(jarvis|jarwis|carvis|cervis)\b[\s,.;:!?-]*/i, '').trim();
  return text;
}

async function jarwisHandleWakePhrase(rawPhrase) {
  const command = extractWakeCommand(rawPhrase);
  if (command) {
    hideWelcome();
    addUserMessage(command, { source: 'wake_voice', displayText: `🎤 ${command}` });
    await processMessage(command);
    return;
  }

  const message = 'Dinliyorum.';
  hideWelcome();
  const bubble = addAiMessage('');
  bubble.innerHTML = `${esc(message)}<span class="msg-time">${now()}</span>`;
  recordAssistantMessage(message, 'wake');
  setStatus('active', 'Dinliyorum');
  speak(message);
  setTimeout(() => {
    if (!State.generating && !State.voiceActive) setStatus('idle', 'Hazır');
  }, 3500);
}

window.jarwisHandleWakePhrase = jarwisHandleWakePhrase;

// ─── API Streaming ────────────────────────────────────────────────────────────
function resolveGeminiModel(model) {
  return normalizeStoredModel(model);
}

async function streamGemini(text, system, bubble) {
  const model = resolveGeminiModel(activeModel());
  const url = `https://generativelanguage.googleapis.com/v1beta/models/${model}:streamGenerateContent?alt=sse&key=${State.apiKey}`;
  const body = {
    system_instruction: { parts: [{ text: system }] },
    contents: buildGeminiHistory(),
    generationConfig: { temperature: 0.8, maxOutputTokens: 1024 }
  };
  const resp = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal: State.abortController.signal
  });
  if (!resp.ok) throw new Error(`Gemini ${resp.status}: ${await resp.text()}`);
  return readSSEStream(resp, bubble, d => d?.candidates?.[0]?.content?.parts?.[0]?.text || '');
}

async function streamOpenAICompatible(system, bubble, url) {
  const resp = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${State.apiKey}` },
    body: JSON.stringify({
      model: activeModel(), stream: true,
      messages: [{ role: 'system', content: system }, ...buildOpenAIHistory()]
    }),
    signal: State.abortController.signal
  });
  if (!resp.ok) throw new Error(`${State.provider} ${resp.status}: ${await resp.text()}`);
  return readSSEStream(resp, bubble, d => d?.choices?.[0]?.delta?.content || '');
}

async function streamAnthropic(text, system, bubble) {
  const resp = await fetch('https://api.anthropic.com/v1/messages', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'x-api-key': State.apiKey,
      'anthropic-version': '2023-06-01',
      'anthropic-dangerous-direct-browser-access': 'true'
    },
    body: JSON.stringify({
      model: activeModel(), stream: true, max_tokens: 1024,
      system: system,
      messages: buildOpenAIHistory()
    }),
    signal: State.abortController.signal
  });
  if (!resp.ok) throw new Error(`Anthropic ${resp.status}: ${await resp.text()}`);
  return readSSEStream(resp, bubble, d => d?.delta?.text || d?.content_block?.text || '');
}

async function readSSEStream(resp, bubble, extractor) {
  const reader = resp.body.getReader();
  const decoder = new TextDecoder();
  let full = '';
  bubble.innerHTML = '<span class="msg-cursor">▋</span>';

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    const chunk = decoder.decode(value);
    const lines = chunk.split('\n');
    for (const line of lines) {
      if (!line.startsWith('data:')) continue;
      const raw = line.slice(5).trim();
      if (raw === '[DONE]') continue;
      try {
        const data = JSON.parse(raw);
        const token = extractor(data);
        if (token) {
          full += token;
          const clean = full.replace(/```json[\s\S]*?```/g, '').trim();
          bubble.innerHTML = renderMarkdown(clean) + '<span class="msg-cursor">▋</span>';
          scrollBottom();
        }
      } catch {}
    }
  }
  return full;
}

function fetchWithTimeout(url, options = {}) {
  const timeout = options.timeout || 5000;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeout);
  const { timeout: _ignored, signal, ...rest } = options;
  if (signal) {
    if (signal.aborted) controller.abort();
    else signal.addEventListener('abort', () => controller.abort(), { once: true });
  }
  return fetch(url, { ...rest, signal: controller.signal })
    .finally(() => clearTimeout(timer));
}

function buildGeminiHistory() {
  return State.messages.map(m => ({
    role: m.role === 'assistant' ? 'model' : 'user',
    parts: [{ text: m.content }]
  }));
}

function buildOpenAIHistory() {
  return State.messages.map(m => ({ role: m.role === 'assistant' ? 'assistant' : 'user', content: m.content }));
}

// ─── Command Execution ────────────────────────────────────────────────────────
const COMMANDS = {
  'ram.force_clean':              { endpoint: '/api/ram/force_clean', risk: 'medium', label: 'RAM temizliği' },
  'ram.clean_standby':            { endpoint: '/api/ram/clean_standby', risk: 'low', label: 'Standby RAM temizliği' },
  'temp.clean_all':               { endpoint: '/api/temp/clean', risk: 'medium', label: 'Temp dosyaları temizliği' },
  'network.apply_qos':            { endpoint: '/api/network/qos/apply', risk: 'medium', label: 'Ağ önceliği uygula' },
  'network.remove_qos':           { endpoint: '/api/network/qos/remove', risk: 'low', label: 'Ağ önceliğini kaldır' },
  'network.enable_killswitch':    { endpoint: '/api/network/killswitch/enable', risk: 'high', label: 'Ağ kill switch aç' },
  'network.disable_killswitch':   { endpoint: '/api/network/killswitch/disable', risk: 'medium', label: 'Ağ kill switch kapat' },
  'firewall.block_ip':            { endpoint: '/api/firewall/block', risk: 'high', label: 'IP engelle' },
  'firewall.unblock_ip':          { endpoint: '/api/firewall/unblock', risk: 'medium', label: 'IP engelini kaldır' },
  'game.optimize_now':            { endpoint: '/api/game/optimize', risk: 'medium', label: 'Oyun optimizasyonu' },
  'game.restore_balanced':        { endpoint: '/api/game/restore', risk: 'low', label: 'Dengeli moda geri dön' },
  'game.launch_framegen':         { endpoint: '/api/game/framegen/launch', risk: 'medium', label: 'Frame generation başlat' },
  'performance.turbo_on':         { endpoint: '/api/performance/turbo/apply', risk: 'medium', label: 'FPS Turbo aç' },
  'performance.turbo_off':        { endpoint: '/api/performance/turbo/restore', risk: 'low', label: 'FPS Turbo kapat' },
  'automation.add_profile':       { endpoint: '/api/automation/profile', risk: 'high', label: 'Otomasyon profili ekle' },
  'automation.add_rule':          { endpoint: '/api/automation/rule', risk: 'high', label: 'Otomasyon kuralı ekle' },
  'system.set_priority':          { endpoint: '/api/system/process/priority', risk: 'medium', label: 'Process önceliği değiştir' },
  'system.kill_process':          { endpoint: '/api/system/process/kill', risk: 'high', label: 'Process kapat' },
  'system.service_control':       { endpoint: '/api/system/service', risk: 'high', label: 'Windows servisi değiştir' },
  'system.set_power':             { endpoint: '/api/system/power', risk: 'medium', label: 'Güç planı değiştir' },
  'system.autostart':             { endpoint: '/api/system/autostart', risk: 'high', label: 'Windows başlangıcı değiştir' },
  'system.schedule':              { endpoint: '/api/system/schedule', risk: 'high', label: 'Zamanlanmış sistem aksiyonu' },
  'system.run_shell':             { endpoint: '/api/system/shell', risk: 'critical', label: 'CMD/PowerShell komutu çalıştır' },
  'guardian.apply_now':           { endpoint: '/api/guardian/apply', risk: 'medium', label: 'Guardian optimizasyonu' },
  'guardian.policy':              { endpoint: '/api/guardian/policy', risk: 'medium', label: 'Guardian politikası' },
  'profile.update':               { endpoint: '/api/profile', risk: 'low', label: 'Profil güncelle' },
  'memory.add':                   { endpoint: '/api/memory', risk: 'low', label: 'Hafızaya ekle' },
  'tasks.create':                 { endpoint: '/api/tasks', risk: 'low', label: 'Görev oluştur' },
  'projects.create':              { endpoint: '/api/projects', risk: 'low', label: 'Proje oluştur' },
  'wellness.log_water':           { endpoint: '/api/wellness/log/water', risk: 'low', label: 'Su kaydı ekle' },
  'wellness.log_exercise':        { endpoint: '/api/wellness/log/exercise', risk: 'low', label: 'Egzersiz kaydı ekle' },
  'wellness.log_sleep':           { endpoint: '/api/wellness/log/sleep', risk: 'low', label: 'Uyku kaydı ekle' },
  'wellness.log_meal':            { endpoint: '/api/wellness/log/meal', risk: 'low', label: 'Öğün kaydı ekle' },
};

function extractCommand(text) {
  const matches = [...text.matchAll(/```json\s*([\s\S]*?)```/g)];
  const match = matches[matches.length - 1];
  if (!match) return null;
  try {
    const parsed = JSON.parse(match[1]);
    return parsed.jarwis_command || null;
  } catch { return null; }
}

async function executeCommand(cmd) {
  const validation = validateCommand(cmd);
  if (!validation.ok) {
    showToast('⚠️', validation.error);
    return;
  }
  const { key, meta, params } = validation;
  if (!confirmRiskyCommand(key, meta, params)) {
    showToast('↩', 'İşlem iptal edildi');
    return;
  }

  showToast('⚡', `Çalışıyor: ${meta.label}`);
  try {
    const resp = await fetch(linkBase() + meta.endpoint, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(commandPayload(key, params))
    });
    const data = await resp.json();
    if (key === 'performance.turbo_on' && data.estimate) {
      showToast(data.success ? '✅' : '⚠️', `Turbo: ${data.estimate.real_render_gain}`);
    } else {
      showToast(data.success ? '✅' : '⚠️', data.success ? 'İşlem tamamlandı!' : 'İşlem başarısız');
    }
  } catch {
    showToast('⚠️', 'Yerel sistem bağlantısı yok');
  }
}

function validateCommand(cmd) {
  if (!cmd || typeof cmd !== 'object') {
    return { ok: false, error: 'Komut formatı geçersiz' };
  }
  const module = String(cmd.module || '').trim();
  const action = String(cmd.action || '').trim();
  const key = `${module}.${action}`;
  const meta = COMMANDS[key];
  if (!module || !action || !meta) {
    return { ok: false, error: `Bilinmeyen komut: ${key}` };
  }
  const params = cmd.params || {};
  if (typeof params !== 'object' || Array.isArray(params)) {
    return { ok: false, error: 'Komut parametreleri geçersiz' };
  }
  return { ok: true, key, meta, params };
}

function confirmRiskyCommand(key, meta, params) {
  if (!['high', 'critical'].includes(meta.risk)) return true;
  const detail = JSON.stringify(commandPayload(key, params), null, 2).slice(0, 700);
  return window.confirm(
    `JARWIS yüksek riskli bir işlem yapmak istiyor:\n\n` +
    `${meta.label}\n` +
    `Komut: ${key}\n\n` +
    `Parametreler:\n${detail || '{}'}\n\n` +
    `Devam edilsin mi?`
  );
}

function commandPayload(key, params) {
  if (key === 'automation.add_profile') return params?.profile || params || {};
  if (key === 'automation.add_rule') return params?.rule || params || {};
  return params || {};
}

// ─── Voice ────────────────────────────────────────────────────────────────────
let recognition = null;
let localVoiceListenController = null;

async function toggleVoice() {
  if (State.voiceActive) {
    stopVoiceInput();
    return;
  }

  if (browserSpeechRecognitionAvailable()) {
    startBrowserVoiceRecognition();
    return;
  }

  await startLocalVoiceRecognition();
}

function browserSpeechRecognitionAvailable() {
  return Boolean(window.SpeechRecognition || window.webkitSpeechRecognition);
}

function setVoiceInputActive(active, label = 'Dinleniyor...') {
  State.voiceActive = !!active;
  $('btn-voice')?.classList.toggle('btn-icon--voice-active', !!active);
  if (active) {
    setStatus('active', label);
    setGlobeStageState('active');
    return;
  }
  if (!State.generating) {
    setStatus('idle', 'Hazır');
    setGlobeStageState('idle');
  }
}

function stopVoiceInput() {
  try {
    recognition?.stop?.();
  } catch {}
  try {
    localVoiceListenController?.abort?.();
  } catch {}
  recognition = null;
  localVoiceListenController = null;
  setVoiceInputActive(false);
}

function startBrowserVoiceRecognition() {
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  recognition = new SR();
  recognition.lang = 'tr-TR';
  recognition.continuous = false;
  recognition.interimResults = false;
  recognition.onstart  = () => setVoiceInputActive(true);
  recognition.onresult = (e) => {
    const t = e.results?.[0]?.[0]?.transcript?.trim() || '';
    handleVoiceTranscript(t, 'voice');
  };
  recognition.onend  = () => {
    recognition = null;
    setVoiceInputActive(false);
  };
  recognition.onerror = (event) => {
    const message = voiceRecognitionErrorMessage(event?.error);
    showToast('🎙️', message);
    setVoiceInputActive(false);
  };
  try {
    recognition.start();
  } catch (err) {
    recognition = null;
    setVoiceInputActive(false);
    showToast('🎙️', `Mikrofon başlatılamadı: ${err?.message || err}`);
  }
}

async function startLocalVoiceRecognition() {
  if (!State.linkOnline) {
    showToast('🎙️', 'Mikrofon için yerel bağlantı offline.');
    return;
  }
  if (!State.voiceStatus) await syncVoiceState();
  if (State.voiceStatus && State.voiceStatus.recognition_available === false) {
    showToast('🎙️', 'Windows konuşma tanıma hazır değil.');
    return;
  }

  localVoiceListenController = new AbortController();
  setVoiceInputActive(true);
  showToast('🎙️', 'Dinliyorum...');
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/voice/listen`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ timeout: 8 }),
      signal: localVoiceListenController.signal,
      timeout: 10000
    });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok || !data.success) {
      showToast('🎙️', data.error || `Mikrofon hatası (${resp.status})`);
      return;
    }
    handleVoiceTranscript(data.text, 'voice_local');
  } catch (err) {
    if (err?.name !== 'AbortError') showToast('🎙️', `Mikrofon dinleme hatası: ${err?.message || err}`);
  } finally {
    localVoiceListenController = null;
    setVoiceInputActive(false);
  }
}

function handleVoiceTranscript(text, source = 'voice') {
  const t = String(text || '').trim();
  if (!t) {
    showToast('🎙️', 'Ses algılanmadı.');
    return;
  }
  hideWelcome();
  addUserMessage(t, { source, displayText: `🎤 ${t}` });
  processMessage(t);
}

function voiceRecognitionErrorMessage(error) {
  const code = String(error || '').trim();
  if (code === 'not-allowed' || code === 'service-not-allowed') return 'Mikrofon izni reddedildi.';
  if (code === 'no-speech') return 'Ses algılanmadı.';
  if (code === 'audio-capture') return 'Mikrofon bulunamadı veya başka uygulamada.';
  if (code === 'network') return 'Tarayıcı ses tanıma servisine erişemedi.';
  if (code === 'aborted') return 'Mikrofon dinleme iptal edildi.';
  return `Mikrofon hatası: ${code || 'bilinmeyen hata'}`;
}

async function speak(text) {
  if (!text || !window.speechSynthesis) return;
  if (State.linkOnline && !State.voiceStatus) await syncVoiceState();
  if (State.linkOnline && State.voiceStatus?.turkish_available) {
    try {
      const resp = await fetchWithTimeout(`${linkBase()}/api/voice/speak`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text, rate: -1 }),
        timeout: 12000
      });
      if (resp.ok) {
        const blob = await resp.blob();
        const url = URL.createObjectURL(blob);
        const audio = new Audio(url);
        setGlobeStageState('speaking');
        audio.onended = () => { URL.revokeObjectURL(url); setGlobeStageState('idle'); };
        audio.onerror = () => { URL.revokeObjectURL(url); fallbackSpeak(text); };
        await audio.play();
        return;
      }
    } catch {}
  }
  fallbackSpeak(text);
}

function fallbackSpeak(text) {
  if (!text || !window.speechSynthesis) return;
  const voice = pickJarwisVoice();
  if (!voice) {
    if (!State.voiceWarningShown) {
      State.voiceWarningShown = true;
      showToast('🔊', 'Türkçe Windows sesi bulunamadı. Türkçe Dil ve Konuşma paketini kur.');
    }
    return;
  }
  const utt = new SpeechSynthesisUtterance(text);
  utt.lang = 'tr-TR'; utt.rate = 1.03; utt.pitch = 0.92;
  utt.voice = voice;
  speechSynthesis.cancel();
  speechSynthesis.speak(utt);
  setGlobeStageState('speaking');
  utt.onend = () => setGlobeStageState('idle');
}

function pickJarwisVoice() {
  const voices = window.speechSynthesis?.getVoices?.() || [];
  if (!voices.length) return null;
  const scored = voices.map(v => {
    const text = `${v.name} ${v.lang}`.toLowerCase();
    let score = 0;
    if (v.lang?.toLowerCase?.().startsWith('tr')) score += 12;
    if (text.includes('turk') || text.includes('türk') || text.includes('turkish')) score += 8;
    if (text.includes('tolga') || text.includes('ahmet') || text.includes('emel')) score += 4;
    if (text.includes('natural') || text.includes('neural')) score += 3;
    return { voice: v, score };
  }).sort((a, b) => b.score - a.score);
  return scored[0]?.score >= 8 ? scored[0].voice : null;
}

// ─── Screen Capture ───────────────────────────────────────────────────────────
async function captureScreen() {
  showToast('📷', 'Ekran yakalama şu an bu arayüzde desteklenmiyor.');
}

// ─── UI Helpers ───────────────────────────────────────────────────────────────
function cancelGeneration() {
  State.abortController?.abort();
  State.generating = false;
  setGeneratingUI(false);
  setGlobeStageState('idle');
}

function setGeneratingUI(on) {
  $('btn-send').style.display   = on ? 'none' : 'grid';
  $('btn-cancel').style.display = on ? 'grid' : 'none';
  if (on) {
    setStatus('thinking', 'Düşünüyor...');
    setGlobeStageState('thinking');
  } else {
    setStatus('idle', 'Hazır');
    setGlobeStageState('idle');
  }
}

function setStatus(type, label) {
  const pill = $('sidebar-status');
  if (pill) {
    pill.className = `status-pill status-pill--${type}`;
    const lbl = $('status-label');
    if (lbl) lbl.textContent = label;
  }
  const globeType = type === 'active' ? 'active' : type === 'thinking' ? 'thinking' : type === 'speaking' ? 'speaking' : 'idle';
  setGlobeStageState(globeType);
}

function setLinkStatus(online) {
  if (State.linkOnline !== online) _uiLog('H6', 'link status', { online });
  State.linkOnline = online;
  const el = $('link-status');
  el.className = `link-indicator link-indicator--${online ? 'online' : 'offline'}`;
  $('link-label').textContent = online ? 'Online' : 'Offline';
}

function scrollBottom() {
  const s = $('chat-scroll');
  if (s) s.scrollTop = s.scrollHeight;
}

function showToast(icon, msg) {
  $('action-toast-icon').textContent = icon;
  $('action-toast-msg').textContent  = msg;
  const t = $('action-toast');
  t.classList.add('show');
  setTimeout(() => t.classList.remove('show'), 3500);
}

function toggleConfig() {
  const drawer = $('config-drawer');
  setConfigOpen(!drawer.classList.contains('open'));
}

function setConfigOpen(open) {
  $('config-drawer').classList.toggle('open', !!open);
  $('config-overlay').classList.toggle('open', !!open);
}

function toggleSidebar() {
  $('sidebar').classList.toggle('collapsed');
}

function toggleKeyVisibility() {
  const el = $('cfg-api-key');
  el.type = el.type === 'password' ? 'text' : 'password';
}

function renderMarkdown(t) {
  return t
    .replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;')
    .replace(/```([\s\S]*?)```/g, '<pre>$1</pre>')
    .replace(/`([^`]+)`/g, '<code>$1</code>')
    .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
    .replace(/\*(.+?)\*/g, '<em>$1</em>')
    .replace(/\n/g, '<br>');
}

function esc(s) {
  return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
}

function now() {
  return new Date().toLocaleTimeString('tr-TR', { hour:'2-digit', minute:'2-digit' });
}

function $(id) { return document.getElementById(id); }
function setText(id, v) { const e=$(id); if(e) e.textContent=v; }
function ls(k)      { try { return localStorage.getItem(k); } catch { return null; } }
function lsSet(k,v) { try { localStorage.setItem(k,v); } catch {} }

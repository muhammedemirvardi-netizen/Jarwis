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
  generating: false,
  voiceActive: false,
  messages: [],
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

Sistem aksiyonu gerektiğinde yanıtının SONUNA şu formatta JSON ekle:
\`\`\`json
{
  "jarwis_command": {
    "module": "ram|temp|network|firewall|game|automation|performance|system|guardian",
    "action": "force_clean|clean_standby|clean_all|apply_qos|remove_qos|enable_killswitch|disable_killswitch|block_ip|unblock_ip|optimize_now|restore_balanced|launch_framegen|turbo_on|turbo_off|add_profile|add_rule|set_priority|kill_process|service_control|set_power|autostart|schedule|run_shell|apply_now|policy",
    "params": {}
  }
}
\`\`\`
CMD/PowerShell gerekiyorsa system.run_shell kullan; kapatma, yeniden başlatma, kilitleme, alarm/hatırlatma gibi gecikmeli işler için system.schedule kullan.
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
  await syncStoredConfig();
  await syncFirstRunState();
  await syncVoiceState();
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
  addUserMessage(`⚙️ ${label}`);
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

function addUserMessage(text) {
  State.messages.push({ role: 'user', content: text });
  const row = document.createElement('div');
  row.className = 'msg-row msg-row--user';
  row.innerHTML = `<div class="msg-bubble msg-bubble--user">${esc(text)}<span class="msg-time">${now()}</span></div>`;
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
  }
  row.innerHTML = `<div class="msg-avatar">✨</div>`;
  row.appendChild(bubble);
  $('chat-container').appendChild(row);
  scrollBottom();
  return bubble;
}

async function processMessage(text) {
  if (!State.apiKey) {
    const b = addAiMessage('');
    b.innerHTML = '⚠️ API Anahtarı girilmemiş kanka! Sağ üstteki <strong>⚙️ API Ayarları</strong> bölümünden anahtarını ekle.<span class="msg-time">' + now() + '</span>';
    return;
  }

  State.generating = true;
  State.abortController = new AbortController();
  setGeneratingUI(true);

  // Inject telemetry into prompt
  let systemWithTelemetry = State.systemPrompt || DEFAULT_SYSTEM_PROMPT;
  try {
    const tel = await fetchWithTimeout(`${linkBase()}/api/system/status`, { timeout: 5000 });
    if (tel.ok) {
      const td = await tel.json();
      systemWithTelemetry += `\n\n[SYSTEM_TELEMETRY: ${JSON.stringify(td)}]`;
    }
  } catch {}

  const bubble = addAiMessage('', true);
  let fullText = '';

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
      bubble.innerHTML = `❌ Hata: ${esc(err.message)}<span class="msg-time">${now()}</span>`;
    } else {
      bubble.innerHTML = `⏹ İptal edildi.<span class="msg-time">${now()}</span>`;
    }
  }

  if (fullText) {
    State.messages.push({ role: 'assistant', content: fullText });
    const cmd = extractCommand(fullText);
    if (cmd) await executeCommand(cmd);
    const clean = fullText.replace(/```json[\s\S]*?```/g, '').trim();
    bubble.innerHTML = renderMarkdown(clean) + `<span class="msg-time">${now()}</span>`;
    speak(clean.substring(0, 300));
  }

  State.generating = false;
  setGeneratingUI(false);
  scrollBottom();
}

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
let recognition;
function toggleVoice() {
  if (!('webkitSpeechRecognition' in window || 'SpeechRecognition' in window)) {
    alert('Tarayıcın ses tanımayı desteklemiyor.'); return;
  }
  if (State.voiceActive) {
    recognition?.stop();
    State.voiceActive = false;
    $('btn-voice').classList.remove('btn-icon--voice-active');
    setStatus('idle', 'Hazır');
    return;
  }
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  recognition = new SR();
  recognition.lang = 'tr-TR';
  recognition.continuous = false;
  recognition.interimResults = false;
  recognition.onstart  = () => { State.voiceActive = true; $('btn-voice').classList.add('btn-icon--voice-active'); setStatus('active', 'Dinleniyor...'); setGlobeStageState('active'); };
  recognition.onresult = (e) => {
    const t = e.results[0][0].transcript.trim();
    if (t) { hideWelcome(); addUserMessage(`🎤 ${t}`); processMessage(t); }
  };
  recognition.onend  = () => { State.voiceActive = false; $('btn-voice').classList.remove('btn-icon--voice-active'); setStatus('idle', 'Hazır'); };
  recognition.onerror = () => { State.voiceActive = false; setStatus('idle', 'Hazır'); };
  recognition.start();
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

function newChat() {
  State.messages = [];
  const container = $('chat-container');
  if (!container) return;
  container.querySelectorAll('.msg-row').forEach(el => el.remove());
  showWelcome();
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

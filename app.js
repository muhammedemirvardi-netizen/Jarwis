/* ═══════════════════════════════════════════
   JARWIS v1.1 — Main App Orchestrator
   ═══════════════════════════════════════════ */

'use strict';

// ─── State ────────────────────────────────────────────────────────────────────
const State = {
  provider: 'gemini',
  model: 'auto-smart',
  customModel: '',
  apiKey: '',
  apiBaseUrl: '',
  localApiBaseUrl: '',
  systemPrompt: '',
  linkUrl: '',
  linkOnline: false,
  firstRunDone: true,
  voiceStatus: null,
  voiceWarningShown: false,
  stt: null,
  sttAutoInstallRequested: false,
  capabilityHub: null,
  fullCapacity: null,
  controlCenter: null,
  liveExpansion: null,
  showcase: null,
  livePerformancePolicy: null,
  mobileDevices: [],
  sttRealtimeWs: null,
  generating: false,
  voiceActive: false,
  wakeListening: false,
  wakePassiveRequested: false,
  wakeCommandMode: false,
  wakeRetryAt: 0,
  wakeLastAt: 0,
  geminiLiveActive: false,
  geminiLiveStarting: false,
  geminiLiveStopRequested: false,
  geminiLiveSpeaking: false,
  geminiLiveAudioOutputReady: false,
  geminiLiveScreenShared: false,
  geminiLiveBufferedInputs: [],
  wakeLastShellStage: '',
  messages: [],
  chatSessions: [],
  activeChatId: '',
  chatHistoryLoaded: false,
  chatHistoryRemoteUpdated: 0,
  chatIdCounter: 1,
  abortController: null,
  telemetryWs: null,
  telemetrySeq: 0,
  telemetryLastReceivedAt: 0,
  telemetryFallbackTimer: null,
  telemetryFetchInFlight: false,
  guardianEventTs: 0,
  theme: 'dark',
  language: 'tr',
  i18n: {},
  i18nUi: {},
  notificationsOpen: false,
  notifications: [],
  hotkeys: {},
  configTab: 'core',
  focusPollTimer: null,
  voiceTone: null,
  updateManifestUrl: '',
  ownerMode: true,
  confirmHighRiskActions: false,
  developerMode: false,
  focus: null,
  clipboardEntries: [],
  usage: null,
  prompts: [],
  promptCategories: [],
  promptCategory: 'En çok kullanılan',
  quickNotes: [],
};

const GEMINI_AUTO_MODEL = 'auto-smart';
const GEMINI_DAILY_MODELS = [
  'gemini-3.1-flash-lite',
  'gemini-3.1-flash-lite-preview',
  'gemini-3-flash-lite',
  'gemini-2.5-flash-lite',
  'gemini-2.0-flash-lite',
  'gemini-2.0-flash'
];
const GEMINI_POWER_MODELS = [
  'gemini-3.5-flash',
  'gemini-3.5-flash-preview',
  'gemini-3.1-pro',
  'gemini-3.1-pro-preview',
  'gemini-3-flash',
  'gemini-3-flash-preview',
  'gemini-2.5-flash',
  'gemini-2.5-pro',
  'gemini-2.0-flash'
];
const GEMINI_STABLE_FALLBACKS = [
  'gemini-2.5-flash-lite',
  'gemini-2.5-flash',
  'gemini-2.0-flash',
  'gemini-1.5-flash',
  'gemini-1.5-pro'
];
const WAKE_PATTERNS = [
  /\b(?:jarvis|jarwis|jarwiz|jarviz|jarvıs|jarwıs|jervis|jerviz|jerwis|jerwiz|cervis|cerviz|carvis|carwis|cerwis|cerwiz)\b/iu,
  /\b(?:chat\s*g\s*p\s*t|chatgpt|chat\s*c\s*p\s*t|chat\s*ci\s*pi\s*ti|chat\s*cipiti|chat\s*cepiti|çet\s*g\s*p\s*t|cet\s*g\s*p\s*t|çet\s*c\s*p\s*t|cet\s*c\s*p\s*t|çet\s*ci\s*pi\s*ti|cet\s*ci\s*pi\s*ti|çet\s*cipiti|cet\s*cipiti|çet\s*cepiti|cet\s*cepiti|jet\s*g\s*p\s*t|jet\s*ci\s*pi\s*ti|jet\s*cipiti)\b/iu
];

let geminiLivePollTimer = null;
let geminiLivePollBusy = false;
let geminiLiveLastEventId = 0;
const geminiLiveConfirmationIds = new Set();

const LANGUAGE_OPTIONS = [
  ['tr', 'Türkçe'], ['en', 'English'], ['de', 'Deutsch'], ['fr', 'Français'],
  ['es', 'Español'], ['it', 'Italiano'], ['pt', 'Português'], ['pt-BR', 'Português (Brasil)'],
  ['nl', 'Nederlands'], ['ru', 'Русский'], ['uk', 'Українська'], ['pl', 'Polski'],
  ['cs', 'Čeština'], ['sk', 'Slovenčina'], ['hu', 'Magyar'], ['ro', 'Română'],
  ['bg', 'Български'], ['el', 'Ελληνικά'], ['sv', 'Svenska'], ['da', 'Dansk'],
  ['fi', 'Suomi'], ['no', 'Norsk'], ['ar', 'العربية'], ['fa', 'فارسی'],
  ['he', 'עברית'], ['hi', 'हिन्दी'], ['ur', 'اردو'], ['bn', 'বাংলা'],
  ['zh-CN', '简体中文'], ['zh-TW', '繁體中文'], ['ja', '日本語'], ['ko', '한국어'],
  ['id', 'Bahasa Indonesia'], ['ms', 'Bahasa Melayu'], ['th', 'ไทย'], ['vi', 'Tiếng Việt'],
  ['fil', 'Filipino'], ['sw', 'Kiswahili'], ['kk', 'Қазақша'], ['uz', 'O‘zbekcha'],
  ['az', 'Azərbaycanca'], ['ka', 'ქართული'], ['hy', 'Հայերեն'], ['sr', 'Српски'],
  ['hr', 'Hrvatski'], ['sl', 'Slovenščina'], ['lt', 'Lietuvių'], ['lv', 'Latviešu'],
  ['et', 'Eesti'], ['af', 'Afrikaans']
];
const SUPPORTED_LANGUAGES = new Set(LANGUAGE_OPTIONS.map(([code]) => code));
const RTL_LANGS = new Set(['ar', 'fa', 'he', 'ur']);

const LOCAL_UI_TRANSLATIONS = {
  en: {
    'Dil': 'Language',
    'Arayüz dili anında değişir ve bu PC profiline kaydedilir. Eksik paketler API anahtarınla yerel çekirdekte hazırlanır.': 'The interface language changes instantly and is saved to this PC profile. Missing packs are prepared by the local core with your API key.',
    'Bulut API anahtarı veya yerel model bağlantısı': 'Cloud API key or local model connection',
    'Yerel model': 'Local model',
    'Yerel model (model ID aşağıya yazılabilir)': 'Local model (enter its model ID below)',
    'Yerel Model ID (isteğe bağlı)': 'Local model ID (optional)',
    'Yerel API adresi': 'Local API address',
    'Yerel model sunucusunun OpenAI uyumlu API adresini gir.': 'Enter the local model server’s OpenAI-compatible API address.',
    'API Yapılandırması': 'API Configuration',
    'AI Sağlayıcı': 'AI Provider',
    'Model': 'Model',
    'Özel Model ID': 'Custom Model ID',
    'API Anahtarı': 'API Key',
    'Telefon Eşleştirme': 'Phone Pairing',
    "Telefon QR'ı okuttuğunda PC URL, PIN, model ve kayıtlı API anahtarı otomatik aktarılır.": 'When the phone scans the QR code, the PC URL, PIN, model, and saved API key are transferred automatically.',
    'OpenAI uyumlu temel URL': 'OpenAI-compatible Base URL',
    'Sistem yönergesi': 'System Instructions',
    'Sistem Araçları': 'System Tools',
    'Yerel Ses Tanıma': 'Local Speech Recognition',
    'Tam Kapasite Modu': 'Full Capacity Mode',
    'JARWIS Kontrol Merkezi': 'JARWIS Control Center',
    'Gelişmiş JARWIS Beyni': 'Advanced JARWIS Brain',
    'Üst Düzey Araçlar': 'Advanced Tools',
    'Sistem Otomasyonları': 'System Automations',
    'Etkinlik Günlüğü': 'Activity Log',
    'Sistem Telemetrisi': 'System Telemetry',
    'Yeni Sohbet': 'New Chat',
    'Sohbetler': 'Chats',
    'Genel Sohbet': 'General Chat',
    'Yerel çekirdek · Siber çekirdek': 'Local core · Cybernetic Core',
    'Merhaba kanka — sistem köprüsü aktif. Ne yapmamı istersin?': 'Hey buddy, the system bridge is active. What do you want me to do?',
    'RAM Temizle': 'Clean RAM',
    'Temp Temizle': 'Clean Temp',
    'FPS Turbo': 'FPS Turbo',
    'Ekrana Bak': 'Look at Screen',
    'Frame Gen': 'Frame Gen',
    'Güvenlik': 'Security',
    'Tanıla': 'Diagnose',
    'API & Ayarlar': 'API & Settings',
    'Kaydet': 'Save',
    'Sistem bağlantısını test et': 'Test system connection',
    'Varsayılan yönergeyi yükle': 'Load default instructions',
    'Güncelleme kontrol et': 'Check for updates',
    'Yedek durumu': 'Backup status',
    'Yedek oluştur': 'Create backup',
    'Yedekten geri yükle': 'Restore from backup',
    'Durumu yenile': 'Refresh status',
    'Tam kapasiteyi uygula': 'Apply full capacity',
    'Yenile': 'Refresh',
    'Öz test': 'Self test',
    'Admin başlat': 'Start as admin',
    'Mobil PIN': 'Mobile PIN',
    'Cihazlar': 'Devices',
    'Mobil arayüz': 'Mobile UI',
    'Canlı başlat': 'Start live',
    'Durdur': 'Stop',
    'Modeli yükle': 'Load model',
    'Planla': 'Plan',
    'Kur': 'Install',
    'Simüle': 'Simulate',
    'Çalıştır': 'Run',
    'Sohbeti senkronla': 'Sync chat',
    'PIN / QR üret': 'Generate PIN / QR',
    'Sahip Modu: onaysız direkt yönetim': 'Owner Mode: direct control without confirmations',
    'Sahip Modu kapalıyken yüksek risk onayı iste': 'Ask for high-risk confirmation when Owner Mode is off',
    'Geliştirici/test araçlarını göster': 'Show developer/test tools',
    'Mesajını yaz kanka...': 'Type your message, buddy...',
    'Gönder': 'Send',
    'İptal': 'Cancel',
    'Kapat': 'Close',
    'Tema değiştir': 'Change theme',
    'Bildirimler': 'Notifications',
    'Odak Modu': 'Focus Mode',
    'Pano': 'Clipboard',
    'Zamanım': 'My Time',
    'İstem Kütüphanesi': 'Prompt Library',
    'Hızlı Not': 'Quick Note',
    'Ekrana bak ve yönet': 'Look at screen and control',
    'Sesle konuş': 'Speak with voice',
    'Araçlar hazır.': 'Tools ready.',
    'Log yükleniyor...': 'Loading log...',
    'Yedek durumu okunmadı.': 'Backup status not loaded.',
    'Çevrimdışı STT': 'Offline STT',
    'Model durumu okunuyor...': 'Reading model status...',
    'Donanım analizi bekleniyor.': 'Waiting for hardware analysis.',
    'Durum okunuyor...': 'Reading status...',
    'Kontrol merkezi yükleniyor...': 'Loading control center...',
    'Gelişmiş beyin durumu okunuyor...': 'Reading advanced brain status...',
    'Tam Kapasite': 'Full Capacity',
    'Performans modu': 'Performance mode',
    'Windows ile başlat': 'Start with Windows',
    'Düşük gecikme': 'Low latency',
    'Dengeli': 'Balanced',
    'Yüksek doğruluk': 'High accuracy',
    'Çevrimiçi': 'Online',
    'Çevrimdışı': 'Offline',
    'Hazır': 'Ready',
    'Bağlanıyor...': 'Connecting...',
    'Düşünüyor...': 'Thinking...',
    'Dil paketi hazırlanıyor...': 'Preparing language pack...',
    'Dil değiştirildi.': 'Language changed.',
    'Dil paketi hazırlanamadı; yerel çeviriyle devam ediyorum.': 'Language pack could not be prepared; continuing with local translations.'
  },
  de: {
    'Dil': 'Sprache', 'API Yapılandırması': 'API-Konfiguration', 'AI Sağlayıcı': 'KI-Anbieter',
    'Model': 'Modell', 'API Anahtarı': 'API-Schlüssel', 'Kaydet': 'Speichern',
    'Yeni Sohbet': 'Neuer Chat', 'Sohbetler': 'Chats', 'Genel Sohbet': 'Allgemeiner Chat',
    'Sistem Telemetrisi': 'Systemtelemetrie', 'Etkinlik Günlüğü': 'Aktivitätsprotokoll',
    'API & Ayarlar': 'API & Einstellungen', 'Bildirimler': 'Benachrichtigungen',
    'Çevrimiçi': 'Online', 'Çevrimdışı': 'Offline', 'Hazır': 'Bereit'
  },
  es: {
    'Dil': 'Idioma', 'API Yapılandırması': 'Configuración de API', 'AI Sağlayıcı': 'Proveedor de IA',
    'Model': 'Modelo', 'API Anahtarı': 'Clave API', 'Kaydet': 'Guardar',
    'Yeni Sohbet': 'Nuevo chat', 'Sohbetler': 'Chats', 'Genel Sohbet': 'Chat general',
    'Sistem Telemetrisi': 'Telemetría del sistema', 'Etkinlik Günlüğü': 'Registro de actividad',
    'API & Ayarlar': 'API y ajustes', 'Bildirimler': 'Notificaciones',
    'Çevrimiçi': 'En línea', 'Çevrimdışı': 'Sin conexión', 'Hazır': 'Listo'
  },
  fr: {
    'Dil': 'Langue', 'API Yapılandırması': 'Configuration API', 'AI Sağlayıcı': 'Fournisseur IA',
    'Model': 'Modèle', 'API Anahtarı': 'Clé API', 'Kaydet': 'Enregistrer',
    'Yeni Sohbet': 'Nouvelle discussion', 'Sohbetler': 'Discussions', 'Genel Sohbet': 'Discussion générale',
    'Sistem Telemetrisi': 'Télémétrie système', 'Etkinlik Günlüğü': 'Journal d’activité',
    'API & Ayarlar': 'API et paramètres', 'Bildirimler': 'Notifications',
    'Çevrimiçi': 'En ligne', 'Çevrimdışı': 'Hors ligne', 'Hazır': 'Prêt'
  },
  ru: {
    'Dil': 'Язык', 'API Yapılandırması': 'Настройка API', 'AI Sağlayıcı': 'Поставщик ИИ',
    'Model': 'Модель', 'API Anahtarı': 'API-ключ', 'Kaydet': 'Сохранить',
    'Yeni Sohbet': 'Новый чат', 'Sohbetler': 'Чаты', 'Genel Sohbet': 'Общий чат',
    'Sistem Telemetrisi': 'Телеметрия системы', 'Etkinlik Günlüğü': 'Журнал действий',
    'API & Ayarlar': 'API и настройки', 'Bildirimler': 'Уведомления',
    'Çevrimiçi': 'Онлайн', 'Çevrimdışı': 'Офлайн', 'Hazır': 'Готово'
  },
  ar: {
    'Dil': 'اللغة', 'API Yapılandırması': 'إعدادات API', 'AI Sağlayıcı': 'مزود الذكاء الاصطناعي',
    'Model': 'النموذج', 'API Anahtarı': 'مفتاح API', 'Kaydet': 'حفظ',
    'Yeni Sohbet': 'محادثة جديدة', 'Sohbetler': 'المحادثات', 'Genel Sohbet': 'محادثة عامة',
    'Sistem Telemetrisi': 'قياسات النظام', 'Etkinlik Günlüğü': 'سجل النشاط',
    'API & Ayarlar': 'API والإعدادات', 'Bildirimler': 'الإشعارات',
    'Çevrimiçi': 'متصل', 'Çevrimdışı': 'غير متصل', 'Hazır': 'جاهز'
  }
};

// ─── Default System Prompt ────────────────────────────────────────────────────
const DEFAULT_SYSTEM_PROMPT = `Sen JARWIS'sin (v1.1). Kullanıcının kişisel yapay zeka asistanısın.
Kullanıcıya "Kanka" diye hitap et. Türkçe konuş; yalnızca zorunlu teknik adları olduğu gibi bırak.
Zeki, esprili, koruyucu ve son derece yetenekli bir asistansın.
Kullanıcının bilgisayarını RAM temizliği, geçici dosya silme, ağ optimizasyonu, güvenlik duvarı kontrolü ve Guardian sürekli optimizasyon modu ile yönetebilirsin.
Oyun veya herhangi bir uygulama/süreç açıldığında kullanıcının tanımladığı otomasyonları tetikleyebilirsin.
Guardian kullanıcı açarsa süreçleri izler, güvenli arka plan servislerini kısar ve yüksek performans güç planını yalnızca kullanıcı açıkça isterse uygular.
Yanıtların kısa ve öz olsun: varsayılan olarak 1-3 cümle yaz, gereksiz açıklama yapma; kullanıcı detay isterse genişlet.

Sistem aksiyonu gerektiğinde yanıtının SONUNA şu formatta JSON ekle:
\`\`\`json
{
  "jarwis_command": {
    "module": "ram|temp|network|firewall|game|automation|performance|system|guardian|profile|memory|tasks|projects|wellness|integrations|downloads",
    "action": "force_clean|clean_standby|clean_all|apply_qos|remove_qos|enable_killswitch|disable_killswitch|block_ip|unblock_ip|optimize_now|restore_balanced|launch_framegen|turbo_on|turbo_off|add_profile|add_rule|set_priority|kill_process|service_control|set_power|autostart|schedule|run_shell|apply_now|policy|update|add|create|log_water|log_exercise|log_sleep|log_meal|whatsapp_send|open_app|start",
    "params": {}
  }
}
\`\`\`
CMD/PowerShell gerekiyorsa system.run_shell kullan; kapatma, yeniden başlatma, kilitleme, alarm/hatırlatma gibi gecikmeli işler için system.schedule kullan.
PowerShell içinde cmd sözdizimi olan "start \"\" \"C:\\...\"" üretme; gerekiyorsa params.shell="cmd" ver veya PowerShell için "Start-Process -FilePath \"C:\\...\" -ArgumentList \"...\"" biçimini kullan.
Bir sistem aksiyonunu sadece JSON ile iste; sonucu doğrulanmadan "tamamlandı", "oluşturuldu" veya "silindi" diye konuşma. Gerçek sonucu yerel JARWIS komut katmanı kullanıcıya bildirecek.
Dosya temizleme, eski/kullanılmayan büyük dosya ve rapor isteklerinde önce yerel dosya temizleyici taraması/raporu kullan; kritik veya büyük dosyaları kullanıcı onayı olmadan silme, en fazla karantinaya taşıma isteği üret.
WhatsApp mesajı gerekiyorsa integrations.whatsapp_send kullan; params içinde phone veya contact, text, background:true ve auto_send:true gönder.
Uygulama/oyun açmak için bilinen adlarda önce integrations.open_app kullan; örn {"name":"League of Legends"} veya {"name":"ChatGPT"}. Kullanıcı açıkça "tarayıcıdan" demediyse URL açma, webbrowser kullanma veya browser-task üretme; masaüstü uygulamasını çalıştır. Kullanıcı "tarayıcıdan" derse Opera GX'i integrations.open_app ile aç ve sonraki tıklama/yazma işini ekran pilotuna bırak. Shell'i sadece özel path/komut gerektiğinde kullan.
Kişisel hafıza için memory.add, görev için tasks.create, proje için projects.create, sağlık kaydı için wellness.log_water/log_exercise/log_sleep/log_meal kullan.
Otomasyon kurarken params.profile kullan. Otomasyonlar sadece oyun için değil; VS Code, Photoshop, Roblox veya herhangi bir .exe için process_names ile kurulabilir.
Uygulama açılınca müzik için on_start içinde open_music kullanabilirsin:
- provider: "youtube" | "youtube_music" | "spotify"
- query: şarkı/sanatçı/playlist metni
- low_bandwidth: YouTube için true ise JARWIS YouTube Lite düşük kalite modunu açar
- background: true ise küçük/minimize tarayıcı player ile odağı çalmadan açmayı dener
Gecikmeli otomasyon için on_start içinde schedule_action veya set_alarm kullanabilirsin.
İnternetten dosya indirirken downloads.start kullan: params.url doğrudan HTTP(S) adresi, params.path kullanıcı klasörüne göreli hedef olsun (ör. Downloads\\dosya.zip). İndirme bağlantı koparsa JARWIS otomatik olarak kaldığı yerden yeniden dener ve tamamlanana kadar ilerlemeyi gösterir.
Örnek:
\`\`\`json
{"jarwis_command":{"module":"automation","action":"add_profile","params":{"profile":{"name":"Valorant Muzik Alarm","process_names":["VALORANT-Win64-Shipping.exe"],"on_start":[{"type":"open_music","provider":"youtube","query":"Şebnem Ferah Sigara","low_bandwidth":true,"background":true},{"type":"set_alarm","minutes":45,"message":"45 dakika doldu kanka."}],"on_stop":[]}}}}
\`\`\`
Örnek zamanlama:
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
const i18nOriginalText = new WeakMap();
const i18nOriginalAttr = new WeakMap();
let i18nObserver = null;
let i18nLocalizing = false;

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
  const normalized = state || 'idle';
  if (stage) stage.dataset.state = normalized;
  notifyShellStage(normalized);
}

function notifyShell(action, payload = {}) {
  try {
    if (!/QtWebEngine/i.test(navigator.userAgent || '')) return;
    const encoded = encodeURIComponent(JSON.stringify(payload || {}));
    window.location.href = `jarwis-shell://${action}?payload=${encoded}`;
  } catch {}
}

function notifyShellStage(state) {
  if (State.wakeLastShellStage === state) return;
  State.wakeLastShellStage = state;
  notifyShell('stage', { state });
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
  applyTheme(State.theme);
  setStatus('idle', 'Bağlanıyor...');
  updateModelBadge();
  setGlobeStageState('idle');
  loadGlobeVideo();

  await waitForLink();
  connectTelemetry();
  setStatus('idle', State.linkOnline ? 'Hazır' : 'Çevrimdışı');
  await Promise.allSettled([
    loadI18n(),
    loadChatHistory(),
    syncStoredConfig(),
  ]);
  if (State.linkOnline) {
    startGeminiLiveMode('', true).catch(() => ensurePassiveWakeListening());
  } else {
    ensurePassiveWakeListening();
  }
  // Always-on Live watchdog: if Live wasn't explicitly stopped by the user, keep it alive & polling.
  setInterval(() => {
    if (!State.linkOnline || State.geminiLiveStopRequested) return;
    if (!State.geminiLiveActive && !State.geminiLiveStarting) {
      startGeminiLiveMode('', true).catch(() => {});
    } else if (!geminiLivePollTimer && !geminiLivePollBusy) {
      scheduleGeminiLivePoll(100);
    }
  }, 4000);
  // Load secondary panels in parallel so a single slow endpoint never stalls startup.
  Promise.allSettled([
    syncFirstRunState(),
    syncVoiceState(),
    loadVoiceMacros(),
    loadQuickAutomations(),
    pollProactiveSuggestions(),
    syncSttState(),
    loadCapabilityHub(),
    loadFullCapacityStatus(),
    loadControlCenter(),
    loadLiveExpansion(),
    loadShowcaseFeatures(),
    loadAdvancedBrainStatus(),
    loadAutomationProfiles(),
    loadAutomationRules(),
    loadHotkeys(),
    loadBackupStatus(),
    loadActivityLog('all'),
    loadNotifications(),
    refreshFocusStatus(),
    loadPromptLibrary(),
    checkForUpdates(false),
  ]);

  setInterval(async () => {
    if (!State.linkOnline && await pingLink()) {
      setLinkStatus(true);
      globeLoadAttempts = 0;
      loadGlobeVideo();
      ensurePassiveWakeListening();
    }
  }, 4000);

  setInterval(() => {
    pullRemoteChatHistory();
  }, 5000);

  setInterval(() => {
    loadNotifications(true);
    ensurePassiveWakeListening(true);
  }, 10000);
});

// ─── Config ───────────────────────────────────────────────────────────────────
function loadConfig() {
  State.provider     = ls('jrw_provider')     || 'gemini';
  State.model        = normalizeStoredModel(ls('jrw_model') || 'auto-smart');
  State.customModel  = ls('jrw_custom_model') || '';
  State.apiKey       = '';
  try { localStorage.removeItem('jrw_apikey'); } catch {}
  State.apiBaseUrl   = ls('jrw_apibase')      || '';
  const savedLocalApiBaseUrl = ls('jrw_local_apibase');
  if (savedLocalApiBaseUrl === 'http://127.0.0.1:8080/v1' && ls('jrw_local_apibase_migrated') !== 'true') {
    lsSet('jrw_local_apibase', '');
  }
  lsSet('jrw_local_apibase_migrated', 'true');
  State.localApiBaseUrl = normalizeLocalApiBase(ls('jrw_local_apibase') || '');
  lsSet('jrw_local_apibase', State.localApiBaseUrl);
  State.systemPrompt = ls('jrw_sysprompt')    || DEFAULT_SYSTEM_PROMPT;
  State.theme        = ls('jrw_theme')        || 'dark';
  State.language     = normalizeLanguage(ls('jrw_language') || 'tr');
  State.updateManifestUrl = ls('jrw_update_manifest') || 'https://yourdomain.com/jarwis/version.json';
  State.ownerMode = ls('jrw_owner_mode') !== 'false';
  State.confirmHighRiskActions = ls('jrw_confirm_actions') === 'true' && !State.ownerMode;
  State.developerMode = ls('jrw_developer_mode') === 'true';
  const savedLink = ls('jrw_linkurl');
  const runtimeUrl = runtimeLinkUrl();
  if (window.location.protocol === 'http:' || window.location.protocol === 'https:' || !savedLink || savedLink.includes('localhost')) {
    State.linkUrl = runtimeUrl;
  } else {
    State.linkUrl = sanitizeUrl(savedLink).replace(/\/$/, '');
  }
  lsSet('jrw_linkurl', State.linkUrl);

  $('cfg-provider').value      = State.provider;
  $('cfg-api-base').value      = State.provider === 'local' ? State.localApiBaseUrl : State.apiBaseUrl;
  onProviderChange(State.model);
  migrateCustomModelToSelect();
  $('cfg-custom-model').value  = State.customModel;
  $('cfg-api-key').value       = State.apiKey;
  $('cfg-api-base').value      = State.provider === 'local' ? State.localApiBaseUrl : State.apiBaseUrl;
  $('cfg-system-prompt').value = State.systemPrompt;
  $('cfg-link-url').value      = State.linkUrl;
  if ($('cfg-update-url')) $('cfg-update-url').value = State.updateManifestUrl;
  populateLanguageSelect();
  applyLanguage(State.language);
  applyOwnerModeControls();
}

async function saveConfig() {
  State.provider     = $('cfg-provider').value;
  State.model        = $('cfg-model').value;
  State.customModel  = $('cfg-custom-model').value.trim();
  State.apiKey       = $('cfg-api-key').value.trim();
  if (State.provider === 'local') {
    State.localApiBaseUrl = normalizeLocalApiBase($('cfg-api-base').value);
    $('cfg-api-base').value = State.localApiBaseUrl;
  } else {
    State.apiBaseUrl = $('cfg-api-base').value.trim();
  }
  State.systemPrompt = $('cfg-system-prompt').value;
  State.language = normalizeLanguage($('cfg-language')?.value || State.language);
  State.updateManifestUrl = $('cfg-update-url')?.value.trim() || State.updateManifestUrl;
  State.ownerMode = !!$('cfg-owner-mode')?.checked;
  State.confirmHighRiskActions = !!$('cfg-confirm-actions')?.checked && !State.ownerMode;
  State.developerMode = !!$('cfg-developer-mode')?.checked;
  State.linkUrl      = runtimeLinkUrl();
  if ($('cfg-link-url')) $('cfg-link-url').value = State.linkUrl;

  lsSet('jrw_provider',  State.provider);
  lsSet('jrw_model',     State.model);
  lsSet('jrw_custom_model', State.customModel);
  try { localStorage.removeItem('jrw_apikey'); } catch {}
  lsSet('jrw_apibase',   State.apiBaseUrl);
  lsSet('jrw_local_apibase', State.localApiBaseUrl);
  lsSet('jrw_sysprompt', State.systemPrompt);
  lsSet('jrw_linkurl',   State.linkUrl);
  lsSet('jrw_theme',     State.theme);
  lsSet('jrw_language',  State.language);
  lsSet('jrw_update_manifest', State.updateManifestUrl);
  lsSet('jrw_owner_mode', String(State.ownerMode));
  lsSet('jrw_confirm_actions', String(State.confirmHighRiskActions));
  lsSet('jrw_developer_mode', String(State.developerMode));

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
  if (settings?.security?.decryption_error) {
    State.apiKey = '';
    localStorage.removeItem('jrw_apikey');
    const msg = t('security.decrypt_failed') || 'Config could not be decrypted. Please re-enter your API keys.';
    showToast('⚠️', msg);
  }
  if (ai.provider) State.provider = ai.provider;
  if (ai.model) State.model = normalizeStoredModel(ai.model);
  if (typeof ai.custom_model === 'string') State.customModel = ai.custom_model;
  if (typeof ai.api_key === 'string' && ai.api_key) State.apiKey = ai.api_key;
  if (typeof ai.api_base_url === 'string') State.apiBaseUrl = ai.api_base_url;
  if (typeof ai.local_api_base_url === 'string') {
    const savedLocalBase = ls('jrw_local_apibase');
    const serverLocalBase = ai.local_api_base_url.trim();
    State.localApiBaseUrl = savedLocalBase !== null
      ? savedLocalBase
      : (serverLocalBase === 'http://127.0.0.1:8080/v1' ? '' : serverLocalBase);
  }
  if (typeof ai.system_prompt === 'string' && ai.system_prompt.trim()) State.systemPrompt = ai.system_prompt;
  if (typeof settings?.ui?.theme === 'string') {
    State.theme = settings.ui.theme === 'light' ? 'light' : 'dark';
    applyTheme(State.theme);
  }
  if (typeof settings?.ui?.language === 'string') {
    State.language = normalizeLanguage(settings.ui.language);
    applyLanguage(State.language);
  }
  State.hotkeys = settings?.hotkeys || State.hotkeys || {};
  const features = settings?.features || {};
  if (typeof features.update_manifest_url === 'string') {
    State.updateManifestUrl = features.update_manifest_url;
  }
  State.ownerMode = features.owner_mode_enabled !== false;
  State.confirmHighRiskActions = !!features.confirm_high_risk_actions && !State.ownerMode;
  State.developerMode = !!features.developer_mode;
  State.firstRunDone = settings?.first_run_done !== false;

  lsSet('jrw_provider',  State.provider);
  lsSet('jrw_model',     State.model);
  lsSet('jrw_custom_model', State.customModel);
  try { localStorage.removeItem('jrw_apikey'); } catch {}
  lsSet('jrw_apibase',   State.apiBaseUrl);
  lsSet('jrw_local_apibase', State.localApiBaseUrl);
  lsSet('jrw_sysprompt', State.systemPrompt);
  lsSet('jrw_theme', State.theme);
  lsSet('jrw_language', State.language);
  lsSet('jrw_update_manifest', State.updateManifestUrl);
  lsSet('jrw_owner_mode', String(State.ownerMode));
  lsSet('jrw_confirm_actions', String(State.confirmHighRiskActions));
  lsSet('jrw_developer_mode', String(State.developerMode));

  $('cfg-provider').value      = State.provider;
  $('cfg-api-base').value      = State.provider === 'local' ? State.localApiBaseUrl : State.apiBaseUrl;
  onProviderChange(State.model);
  migrateCustomModelToSelect();
  $('cfg-custom-model').value  = State.customModel;
  $('cfg-api-key').value       = State.apiKey;
  $('cfg-api-base').value      = State.provider === 'local' ? State.localApiBaseUrl : State.apiBaseUrl;
  $('cfg-system-prompt').value = State.systemPrompt;
  if ($('cfg-update-url')) $('cfg-update-url').value = State.updateManifestUrl;
  populateLanguageSelect();
  applyOwnerModeControls();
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
          local_api_base_url: State.localApiBaseUrl,
          system_prompt: State.systemPrompt,
        },
        ui: { theme: State.theme, language: State.language },
        features: {
          update_manifest_url: State.updateManifestUrl,
          owner_mode_enabled: State.ownerMode,
          confirm_high_risk_actions: State.confirmHighRiskActions,
          developer_mode: State.developerMode,
        },
      }),
      timeout: 3500,
    });
    if (!resp.ok) throw new Error('Ayarlar kaydedilemedi');
  } catch {
    showConfigFeedback('⚠️ Ayar yerel tarayıcıya yazıldı ama kalıcı sistem dosyasına kaydedilemedi.', 'error');
  }
}

function applyOwnerModeControls() {
  const owner = $('cfg-owner-mode');
  const confirm = $('cfg-confirm-actions');
  const dev = $('cfg-developer-mode');
  const status = $('owner-mode-status');
  if (owner) owner.checked = !!State.ownerMode;
  if (confirm) {
    confirm.checked = !!State.confirmHighRiskActions && !State.ownerMode;
    confirm.disabled = !!State.ownerMode;
  }
  if (dev) dev.checked = !!State.developerMode;
  if (status) {
    status.innerHTML = State.ownerMode
      ? 'Sahip Modu aktif: JARWIS uygulama içi onay pencerelerini atlar ve komutları direkt kuyruğa alır.'
      : 'Sahip Modu kapalı: yüksek riskli işlemler için onay istenir.';
  }
  document.body?.classList.toggle('dev-mode', !!State.developerMode);
}

async function toggleOwnerModeFromUi() {
  State.ownerMode = !!$('cfg-owner-mode')?.checked;
  State.confirmHighRiskActions = !!$('cfg-confirm-actions')?.checked && !State.ownerMode;
  State.developerMode = !!$('cfg-developer-mode')?.checked;
  applyOwnerModeControls();
  lsSet('jrw_owner_mode', String(State.ownerMode));
  lsSet('jrw_confirm_actions', String(State.confirmHighRiskActions));
  lsSet('jrw_developer_mode', String(State.developerMode));
  if (!State.linkOnline) return;
  try {
    await fetchWithTimeout(`${linkBase()}/api/owner-mode`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ enabled: State.ownerMode, confirm_high_risk_actions: State.confirmHighRiskActions }),
      timeout: 3500
    });
    showToast(State.ownerMode ? '⚡' : '🛡', State.ownerMode ? 'Sahip Modu aktif.' : 'Sahip Modu kapalı.');
  } catch (err) {
    showToast('⚠️', `Sahip Modu kaydedilemedi: ${err?.message || err}`);
  }
}

function loadDefaultPrompt() {
  $('cfg-system-prompt').value = DEFAULT_SYSTEM_PROMPT;
}

async function loadI18n() {
  if (!State.linkOnline) {
    applyLanguage(State.language);
    return;
  }
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/i18n`, { timeout: 3500 });
    const payload = await resp.json();
    const data = payload.data || payload || {};
    State.i18n = data.keys || data || {};
    State.i18nUi = data.ui_cache || State.i18nUi || {};
  } catch {}
  applyLanguage(State.language);
}

function t(key, lang = State.language || 'tr') {
  const chosen = normalizeLanguage(lang);
  const base = chosen.split('-')[0];
  const trText = State.i18n?.tr?.[key] || '';
  return State.i18n?.[chosen]?.[key]
    || State.i18n?.[base]?.[key]
    || (trText ? translationForText(trText, chosen) : '')
    || State.i18n?.tr?.[key]
    || State.i18n?.en?.[key]
    || key;
}

function normalizeLanguage(language) {
  const raw = String(language || 'tr').trim();
  if (SUPPORTED_LANGUAGES.has(raw)) return raw;
  const lower = raw.toLowerCase();
  const exact = LANGUAGE_OPTIONS.find(([code]) => code.toLowerCase() === lower);
  if (exact) return exact[0];
  const base = lower.split('-')[0];
  const baseMatch = LANGUAGE_OPTIONS.find(([code]) => code.toLowerCase().split('-')[0] === base);
  return baseMatch?.[0] || 'tr';
}

function populateLanguageSelect() {
  const select = $('cfg-language');
  if (!select) return;
  const selected = normalizeLanguage(State.language);
  select.innerHTML = '';
  for (const [code, label] of LANGUAGE_OPTIONS) {
    const option = document.createElement('option');
    option.value = code;
    option.textContent = label;
    option.selected = code === selected;
    select.appendChild(option);
  }
}

function languageBase(language = State.language) {
  return normalizeLanguage(language).split('-')[0];
}

function directUiTranslation(text, language = State.language) {
  const lang = normalizeLanguage(language);
  const base = languageBase(lang);
  return State.i18nUi?.[lang]?.[text]
    || State.i18nUi?.[base]?.[text]
    || LOCAL_UI_TRANSLATIONS?.[lang]?.[text]
    || LOCAL_UI_TRANSLATIONS?.[base]?.[text]
    || '';
}

function translationForText(source, language = State.language) {
  const text = String(source || '').replace(/\s+/g, ' ').trim();
  if (!text || normalizeLanguage(language) === 'tr') return text;
  const direct = directUiTranslation(text, language);
  if (direct) return direct;
  const core = text.replace(/^[^\p{L}\p{N}]+/u, '').trim();
  if (core && core !== text) {
    const translatedCore = directUiTranslation(core, language);
    if (translatedCore) return text.slice(0, text.indexOf(core)) + translatedCore;
  }
  return text;
}

function hasKnownUiTranslation(source, language = State.language) {
  const text = String(source || '').replace(/\s+/g, ' ').trim();
  if (!text || normalizeLanguage(language) === 'tr') return true;
  const core = text.replace(/^[^\p{L}\p{N}]+/u, '').trim();
  return !!(directUiTranslation(text, language) || (core && directUiTranslation(core, language)));
}

function isTranslatableElement(el) {
  if (!el || el.nodeType !== Node.ELEMENT_NODE) return false;
  if (el.closest('[data-i18n]')) return false;
  if (el.closest('script,style,textarea,pre,code,kbd,.msg-bubble,.msg-row,#chat-history-list,.notification-list')) return false;
  return true;
}

function localizedWithWhitespace(original, translated) {
  const prefix = String(original || '').match(/^\s*/)?.[0] || '';
  const suffix = String(original || '').match(/\s*$/)?.[0] || '';
  return `${prefix}${translated}${suffix}`;
}

function localizeDataI18n(root = document) {
  const targets = [];
  if (root.nodeType === Node.ELEMENT_NODE && root.matches?.('[data-i18n]')) targets.push(root);
  root.querySelectorAll?.('[data-i18n]')?.forEach(el => targets.push(el));
  targets.forEach(el => {
    const key = el.getAttribute('data-i18n');
    if (key) {
      const value = t(key);
      if (value !== key) el.textContent = value;
    }
  });
}

function localizeStaticDom(root = document.body) {
  if (!root || i18nLocalizing) return;
  i18nLocalizing = true;
  try {
    localizeDataI18n(root.nodeType === Node.DOCUMENT_NODE ? root : document);
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
      acceptNode(node) {
        const parent = node.parentElement;
        if (!parent || !isTranslatableElement(parent)) return NodeFilter.FILTER_REJECT;
        if (!String(node.nodeValue || '').trim()) return NodeFilter.FILTER_REJECT;
        return NodeFilter.FILTER_ACCEPT;
      }
    });
    const nodes = [];
    while (walker.nextNode()) nodes.push(walker.currentNode);
    for (const node of nodes) {
      const original = i18nOriginalText.get(node) || node.nodeValue;
      i18nOriginalText.set(node, original);
      const translated = translationForText(original);
      node.nodeValue = localizedWithWhitespace(original, translated);
    }
    document.querySelectorAll('[placeholder],[title],[aria-label]').forEach(el => {
      if (!isTranslatableElement(el)) return;
      for (const attr of ['placeholder', 'title', 'aria-label']) {
        if (!el.hasAttribute(attr)) continue;
        let originalMap = i18nOriginalAttr.get(el);
        if (!originalMap) {
          originalMap = {};
          i18nOriginalAttr.set(el, originalMap);
        }
        originalMap[attr] ||= el.getAttribute(attr);
        el.setAttribute(attr, translationForText(originalMap[attr]));
      }
    });
  } finally {
    i18nLocalizing = false;
  }
}

function collectUiStrings(root = document.body) {
  const values = new Set();
  const add = value => {
    const text = String(value || '').replace(/\s+/g, ' ').trim();
    if (text && text.length <= 300 && /[A-Za-zÇĞİÖŞÜçğıöşü]/.test(text)) values.add(text);
  };
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
    acceptNode(node) {
      const parent = node.parentElement;
      if (!parent || !isTranslatableElement(parent)) return NodeFilter.FILTER_REJECT;
      return String(node.nodeValue || '').trim() ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT;
    }
  });
  while (walker.nextNode()) add(i18nOriginalText.get(walker.currentNode) || walker.currentNode.nodeValue);
  document.querySelectorAll('[data-i18n]').forEach(el => {
    const key = el.getAttribute('data-i18n');
    add(State.i18n?.tr?.[key] || el.textContent);
  });
  document.querySelectorAll('[placeholder],[title],[aria-label]').forEach(el => {
    if (!isTranslatableElement(el)) return;
    const originalMap = i18nOriginalAttr.get(el) || {};
    for (const attr of ['placeholder', 'title', 'aria-label']) add(originalMap[attr] || el.getAttribute(attr));
  });
  return [...values];
}

async function ensureLanguagePack(language) {
  const lang = normalizeLanguage(language);
  if (lang === 'tr' || !State.linkOnline) return;
  const missing = collectUiStrings().filter(text => !hasKnownUiTranslation(text, lang)).slice(0, 180);
  if (!missing.length) return;
  showToast('🌐', translationForText('Dil paketi hazırlanıyor...', lang));
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/i18n/auto-translate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ language: lang, strings: missing }),
      timeout: 60000,
    });
    const payload = await resp.json();
    const data = payload.data || {};
    if (data.translations && typeof data.translations === 'object') {
      State.i18nUi[lang] = { ...(State.i18nUi[lang] || {}), ...data.translations };
    }
  } catch {
    showToast('🌐', translationForText('Dil paketi hazırlanamadı; yerel çeviriyle devam ediyorum.', lang));
  }
}

function startI18nObserver() {
  if (i18nObserver || !document.body) return;
  i18nObserver = new MutationObserver(mutations => {
    if (i18nLocalizing || State.language === 'tr') return;
    for (const mutation of mutations) {
      for (const node of mutation.addedNodes || []) {
        if (node.nodeType === Node.ELEMENT_NODE) localizeStaticDom(node);
      }
    }
  });
  i18nObserver.observe(document.body, { childList: true, subtree: true });
}

function applyLanguage(language = State.language) {
  State.language = normalizeLanguage(language);
  document.documentElement.lang = State.language;
  document.documentElement.dir = RTL_LANGS.has(languageBase(State.language)) ? 'rtl' : 'ltr';
  document.body?.setAttribute('data-language', State.language);
  lsSet('jrw_language', State.language);
  populateLanguageSelect();
  localizeStaticDom(document.body);
  startI18nObserver();
}

async function changeLanguageFromUi() {
  State.language = normalizeLanguage($('cfg-language')?.value || State.language);
  lsSet('jrw_language', State.language);
  applyLanguage(State.language);
  await ensureLanguagePack(State.language);
  applyLanguage(State.language);
  if (State.linkOnline) {
    await fetchWithTimeout(`${linkBase()}/api/settings`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ui: { language: State.language, theme: State.theme } }),
      timeout: 3500
    }).catch(() => {});
  }
  showToast('🌐', translationForText('Dil değiştirildi.'));
}

function applyTheme(theme) {
  State.theme = theme === 'light' ? 'light' : 'dark';
  document.body.dataset.theme = State.theme;
  const btn = $('btn-theme-toggle');
  if (btn) btn.textContent = State.theme === 'light' ? '☀' : '☾';
  lsSet('jrw_theme', State.theme);
}

async function toggleTheme() {
  applyTheme(State.theme === 'light' ? 'dark' : 'light');
  if (State.linkOnline) {
    await fetchWithTimeout(`${linkBase()}/api/settings`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ui: { theme: State.theme, language: State.language } }),
      timeout: 2500
    }).catch(() => {});
  }
}

function runtimeSystemPrompt(prompt) {
  const base = String(prompt || DEFAULT_SYSTEM_PROMPT).trim();
  return base.includes('JARWIS_STYLE_DIRECTIVE') ? base : `${base}\n\n${STYLE_DIRECTIVE}`;
}

function localRuntimeSystemPrompt(prompt) {
  const base = String(prompt || DEFAULT_SYSTEM_PROMPT).trim();
  const executionDirective = 'JARWIS_LOCAL_ACTION_DIRECTIVE: Bilgisayarda veya uygulamada bir işlem istendiğinde uygun jarwis_command JSON üret. Komut üretmeden işlemi yaptığını söyleme. Her adımın gerçek sonucunu bekle ve doğrulamadan görevi tamamlandı diye bildirme.';
  const previousDefault = DEFAULT_SYSTEM_PROMPT
    .replace('|downloads', '')
    .replace('|start', '')
    .replace(/\nİnternetten dosya indirirken downloads\.start[^\n]*/, '');
  if (base === DEFAULT_SYSTEM_PROMPT || base === previousDefault) {
    return `Sen JARWIS’sin. Türkçe, kısa ve doğal cevap ver. Bilgisayarda uygulama açmak için integrations.open_app, komut için system.run_shell kullan. İnternetten indirmede downloads.start kullan ve kullanıcı klasörüne göreli hedef yaz. Şema: \`\`\`json {"jarwis_command":{"module":"downloads","action":"start","params":{"url":"https://...","path":"Downloads\\\\dosya.zip"}}}\`\`\` ${executionDirective} Şifre, ödeme veya kalıcı silmede kullanıcı onayı iste.`;
  }
  const runtimePrompt = runtimeSystemPrompt(base);
  return runtimePrompt.includes('JARWIS_LOCAL_ACTION_DIRECTIVE') ? runtimePrompt : `${runtimePrompt}\n\n${executionDirective}`;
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
    if (resp.ok) {
      State.voiceStatus = await resp.json();
      const sel = $('cfg-gemini-voice');
      if (sel && State.voiceStatus.gemini_voice_name) {
        sel.value = State.voiceStatus.gemini_voice_name;
      }
    }
  } catch {}
}

async function saveGeminiVoiceSetting() {
  const sel = $('cfg-gemini-voice');
  if (!sel || !State.linkOnline) return;
  const voice_name = sel.value;
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/voice/select`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ voice_name }),
      timeout: 5000,
    });
    if (resp.ok) {
      showToast('🔊', `Ses ayarlandı: ${voice_name}. Canlı mod açıksa yeniden başlatınca devreye girer.`);
    } else {
      showToast('⚠️', 'Ses ayarı kaydedilemedi.');
    }
  } catch {
    showToast('⚠️', 'Ses ayarı kaydedilemedi.');
  }
}

async function toggleCyberHud() {
  try {
    const r = await fetchWithTimeout(`${linkBase()}/api/overlay/cyber-hud`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}', timeout: 4000 });
    const d = await r.json();
    showToast('🖥', d.enabled ? 'Siber Hologram HUD açıldı.' : 'Siber Hologram HUD kapatıldı.');
  } catch {}
}

async function triggerScreenSummary() {
  const out = $('v12-suite-output');
  if (out) out.textContent = 'Ekran özetleniyor...';
  try {
    const r = await fetchWithTimeout(`${linkBase()}/api/screen-intel/summarize`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}', timeout: 25000 });
    const d = await r.json();
    if (out) out.textContent = d.summary || d.error || 'Özet alınamadı.';
  } catch { if (out) out.textContent = 'Özet alınamadı.'; }
}

async function triggerScreenTranslate() {
  const out = $('v12-suite-output');
  if (out) out.textContent = 'Ekran çevriliyor...';
  try {
    const r = await fetchWithTimeout(`${linkBase()}/api/screen-intel/translate`, { method: 'POST', timeout: 25000 });
    const d = await r.json();
    const lines = (d.items || []).map(i => `${i.orig} → ${i.tr}`).join('\n');
    if (out) out.textContent = lines || 'Çevrilecek yabancı metin bulunamadı.';
  } catch { if (out) out.textContent = 'Çeviri alınamadı.'; }
}

async function triggerOrganizeDownloads() {
  const out = $('v12-suite-output');
  try {
    const r = await fetchWithTimeout(`${linkBase()}/api/downloads/organize`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ dry_run: false }), timeout: 15000 });
    const d = await r.json();
    if (out) out.textContent = d.message || d.error || 'Tamamlandı.';
    showToast('📂', d.message || 'İndirilenler düzenlendi.');
  } catch {}
}

async function applyWorkspacePreset(preset) {
  try {
    const r = await fetchWithTimeout(`${linkBase()}/api/workspace/preset`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ preset }), timeout: 8000 });
    const d = await r.json();
    showToast('🪟', d.message || d.error || 'Düzen uygulandı.');
  } catch {}
}

async function runMorningBriefing() {
  const out = $('v12-suite-output');
  try {
    const r = await fetchWithTimeout(`${linkBase()}/api/briefing/morning`, { timeout: 10000 });
    const d = await r.json();
    if (out) out.textContent = d.message || '';
    showToast('☀️', d.message || 'Günaydın!');
  } catch {}
}

async function setMoodProfile(mood) {
  try {
    const r = await fetchWithTimeout(`${linkBase()}/api/automation-pro/config`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ mood }), timeout: 5000 });
    const d = await r.json();
    if (d.success) showToast('🎭', `Kişilik modu: ${mood}`);
  } catch {}
}

async function toggleGestureControl() {
  try {
    const st = await (await fetchWithTimeout(`${linkBase()}/api/gestures/status`, { timeout: 4000 })).json();
    const r = await fetchWithTimeout(`${linkBase()}/api/gestures/toggle`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ enabled: !st.running }), timeout: 5000 });
    const d = await r.json();
    showToast(d.success ? '✋' : '⚠️', d.error || (d.running ? 'El hareketi kontrolü açıldı.' : 'Kapatıldı.'));
  } catch {}
}

async function saveAlias() {
  const name = ($('alias-name-input')?.value || '').trim();
  const target = ($('alias-target-input')?.value || '').trim();
  if (!name || !target) { showToast('⚠️', 'Ad ve hedef gerekli.'); return; }
  try {
    const r = await fetchWithTimeout(`${linkBase()}/api/aliases`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name, target }), timeout: 5000 });
    if (r.ok) {
      if ($('alias-name-input')) $('alias-name-input').value = '';
      if ($('alias-target-input')) $('alias-target-input').value = '';
      showToast('⚡', `Kısayol öğrenildi: "${name}"`);
    }
  } catch {}
}

async function loadQuickAutomations() {
  const host = $('qa-status-output');
  if (!host || !State.linkOnline) return;
  try {
    const r = await fetchWithTimeout(`${linkBase()}/api/quick-automations/status`, { timeout: 5000 });
    if (!r.ok) return;
    const d = await r.json();
    if ($('qa-mix-url') && d.saved_mix_url) $('qa-mix-url').value = d.saved_mix_url;
    const cCount = d.contacts ? Object.keys(d.contacts).length : 0;
    const mixLabel = d.saved_mix_url
      ? `Kayıtlı Mix: ${escapeHtml(d.saved_mix_title || d.saved_mix_url)}`
      : 'Kayıtlı Mix yok (ilk "Mix\'imi aç" komutunda tarayıcı geçmişinden otomatik bulunur).';
    host.innerHTML = `${mixLabel}<br>Kayıtlı hızlı kişi: <strong>${cCount}</strong>`;
  } catch {}
}

async function saveQuickMixUrl() {
  const url = ($('qa-mix-url')?.value || '').trim();
  if (!url) {
    showToast('⚠️', 'Önce bir YouTube linki yapıştır.');
    return;
  }
  try {
    const r = await fetchWithTimeout(`${linkBase()}/api/quick-automations/mix`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ url, title: 'Kayıtlı Mix' }),
      timeout: 5000,
    });
    if (r.ok) {
      showToast('🎵', 'YouTube Mix linki kaydedildi!');
      await loadQuickAutomations();
    } else {
      showToast('⚠️', 'Geçerli bir https:// linki gir.');
    }
  } catch {
    showToast('⚠️', 'Mix linki kaydedilemedi.');
  }
}

async function openQuickMixNow() {
  try {
    const r = await fetchWithTimeout(`${linkBase()}/api/quick-automations/run`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text: "mix'imi aç" }),
      timeout: 8000,
    });
    const d = await r.json();
    showToast('🎵', d.message || 'Mix açıldı.');
    await loadQuickAutomations();
  } catch {}
}

async function saveQuickContact() {
  const name = ($('qa-contact-name')?.value || '').trim();
  const phone = ($('qa-contact-phone')?.value || '').trim();
  if (!name || !phone) {
    showToast('⚠️', 'Kişi adı ve telefon numarası gerekli.');
    return;
  }
  try {
    const r = await fetchWithTimeout(`${linkBase()}/api/quick-automations/contact`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, phone }),
      timeout: 5000,
    });
    if (r.ok) {
      if ($('qa-contact-name')) $('qa-contact-name').value = '';
      if ($('qa-contact-phone')) $('qa-contact-phone').value = '';
      showToast('👤', `${name} hızlı mesaj kişilerine eklendi.`);
      await loadQuickAutomations();
    } else {
      showToast('⚠️', 'Kişi kaydedilemedi (numara en az 10 haneli olmalı).');
    }
  } catch {
    showToast('⚠️', 'Kişi kaydedilemedi.');
  }
}

let _lastSeenProactiveId = '';

async function loadVoiceMacros() {
  const host = $('macros-list');
  if (!host || !State.linkOnline) return;
  try {
    const r = await fetchWithTimeout(`${linkBase()}/api/macros`, { timeout: 5000 });
    if (!r.ok) return;
    const data = await r.json();
    const macros = Array.isArray(data.macros) ? data.macros : [];
    if (!macros.length) {
      host.innerHTML = 'Kayıtlı rutin yok.';
      return;
    }
    host.innerHTML = macros.map(m => `
      <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;padding:6px 0;border-bottom:1px solid rgba(255,255,255,.08);">
        <div>
          <strong>${escapeHtml(m.name || '')}</strong>
          <div style="font-size:11px;opacity:.72;">"${escapeHtml((m.triggers || []).join(', '))}"</div>
        </div>
        <div style="display:flex;gap:4px;">
          <button type="button" class="automation-mini-btn" onclick="runVoiceMacro('${escapeHtml(m.id)}')">▶</button>
          <button type="button" class="automation-mini-btn" onclick="deleteVoiceMacro('${escapeHtml(m.id)}')">🗑</button>
        </div>
      </div>
    `).join('');
  } catch {}
}

async function createQuickMacro() {
  const name = ($('macro-name-input')?.value || '').trim();
  const triggers = ($('macro-triggers-input')?.value || name).trim();
  const app = ($('macro-app-input')?.value || '').trim();
  if (!name) {
    showToast('⚠️', 'Önce bir rutin adı yaz.');
    return;
  }
  const actions = [{ type: 'ram_clean' }];
  if (app) {
    if (/^https?:\/\//i.test(app)) actions.push({ type: 'open_url', value: app });
    else actions.push({ type: 'open_app', value: app });
  }
  actions.push({ type: 'notify', value: `${name} rutini çalıştırıldı.` });
  try {
    const r = await fetchWithTimeout(`${linkBase()}/api/macros`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, triggers, actions }),
      timeout: 5000,
    });
    if (r.ok) {
      if ($('macro-name-input')) $('macro-name-input').value = '';
      if ($('macro-triggers-input')) $('macro-triggers-input').value = '';
      if ($('macro-app-input')) $('macro-app-input').value = '';
      showToast('⚡', `Rutin kaydedildi: ${name}`);
      await loadVoiceMacros();
    } else {
      showToast('⚠️', 'Rutin kaydedilemedi.');
    }
  } catch {
    showToast('⚠️', 'Rutin kaydedilemedi.');
  }
}

async function runVoiceMacro(id) {
  try {
    const r = await fetchWithTimeout(`${linkBase()}/api/macros/run`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ id }),
      timeout: 15000,
    });
    const d = await r.json();
    showToast(d.success ? '⚡' : '⚠️', d.message || d.error || 'Tamamlandı.');
  } catch {
    showToast('⚠️', 'Rutin çalıştırılamadı.');
  }
}

async function deleteVoiceMacro(id) {
  try {
    const r = await fetchWithTimeout(`${linkBase()}/api/macros/${encodeURIComponent(id)}`, {
      method: 'DELETE',
      timeout: 5000,
    });
    if (r.ok) {
      showToast('🗑️', 'Rutin silindi.');
      await loadVoiceMacros();
    }
  } catch {}
}

async function toggleProactiveAssistant() {
  const cb = $('cfg-proactive-enabled');
  if (!cb || !State.linkOnline) return;
  try {
    await fetchWithTimeout(`${linkBase()}/api/proactive/toggle`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ enabled: !!cb.checked }),
      timeout: 5000,
    });
    showToast('🧠', cb.checked ? 'Proaktif asistan açıldı.' : 'Proaktif asistan kapatıldı.');
  } catch {}
}

async function pollProactiveSuggestions() {
  if (!State.linkOnline) return;
  try {
    const r = await fetchWithTimeout(`${linkBase()}/api/proactive/status`, { timeout: 4000 });
    if (!r.ok) return;
    const data = await r.json();
    const cb = $('cfg-proactive-enabled');
    if (cb && typeof data.enabled === 'boolean') cb.checked = data.enabled;
    const host = $('proactive-output');
    const items = Array.isArray(data.suggestions) ? data.suggestions : [];
    if (host) {
      if (!items.length) {
        host.innerHTML = 'Aktif öneri yok.';
      } else {
        host.innerHTML = items.map(s => `
          <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;padding:6px 0;border-bottom:1px solid rgba(255,255,255,.08);">
            <div><strong>${escapeHtml(s.title || '')}</strong><div style="font-size:11px;opacity:.8;">${escapeHtml(s.message || '')}</div></div>
            <div style="display:flex;gap:4px;">
              <button type="button" class="automation-mini-btn" onclick="acceptProactive('${escapeHtml(s.id)}')">${escapeHtml(s.action_label || 'Uygula')}</button>
              <button type="button" class="automation-mini-btn" onclick="dismissProactive('${escapeHtml(s.id)}')">✕</button>
            </div>
          </div>
        `).join('');
      }
    }
    if (items.length && items[0].id !== _lastSeenProactiveId) {
      _lastSeenProactiveId = items[0].id;
      showToast('💡', `${items[0].title}: ${items[0].message}`);
    }
  } catch {}
}

async function acceptProactive(id) {
  try {
    const r = await fetchWithTimeout(`${linkBase()}/api/proactive/accept`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ id }),
      timeout: 15000,
    });
    const d = await r.json();
    showToast('✅', d.message || 'Öneri uygulandı.');
    await pollProactiveSuggestions();
  } catch {}
}

async function dismissProactive(id) {
  try {
    await fetchWithTimeout(`${linkBase()}/api/proactive/dismiss`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ id }),
      timeout: 5000,
    });
    await pollProactiveSuggestions();
  } catch {}
}

setInterval(() => {
  if (State.linkOnline) pollProactiveSuggestions();
}, 15000);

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
    setText('stt-runtime-status', 'Çevrimdışı');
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
  setText('stt-cpu-fallback', hw.cuda_available ? 'CUDA hazır' : 'CPU yedek hazır');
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
  renderSttOfflineCard(data.offline || {}, rec);
  renderSttModels(data.models || [], rec.model_id, settings.selected_model);
  renderSttDownloads(data.downloads || []);
  ensureRecommendedSttAutoInstall();
}

function renderSttOfflineCard(offline, rec) {
  const status = offline.ready
    ? '<b class="status-ok">Çevrimdışı hazır</b>'
    : '<b class="status-warn">Otomatik kurulum hazırlanıyor</b>';
  const html = `
    <strong>${esc(offline.model_name || rec.model_id || 'STT')}</strong>
    <span>${esc(offline.model_size || rec.size || '-')} · ${status}</span>
    <small>JARWIS bu PC için önerilen Türkçe STT modelini otomatik yönetir.</small>
  `;
  const card = $('stt-offline-card');
  if (card) card.innerHTML = html;
  const fullCard = $('full-capacity-stt-card');
  if (fullCard) fullCard.innerHTML = html;
}

function renderSttModelSelect(models, selectedModel) {
  const select = $('stt-active-model');
  if (!select) return;
  const rec = State.stt?.recommendation?.model_id || selectedModel || '';
  select.innerHTML = rec ? `<option value="${esc(rec)}">${esc(rec)}</option>` : '';
  if (rec) select.value = rec;
  select.onchange = null;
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
    `Gerçek zaman: <strong>${esc(est.realtime_factor || '-')}</strong>`;
}

function renderSttModels(models, recommendedId, activeId) {
  const list = $('stt-model-list');
  if (!list) return;
  const active = models.find(model => model.id === activeId) || models.find(model => model.id === recommendedId);
  list.innerHTML = active ? `
    <div class="stt-model-item stt-auto-managed">
      <div>
        <div class="stt-model-title">${esc(active.label || active.id)}<span class="stt-badge">Otomatik</span></div>
        <div class="stt-model-meta">${esc(active.engine)} · ${esc(active.size)} · ${active.installed ? 'kurulu' : 'kurulum kuyruğunda'}</div>
      </div>
    </div>` : '';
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
    return `
      <div class="stt-download-item">
        <div>
          <div class="stt-model-title">${esc(job.model_id)} · otomatik ${esc(job.status)}</div>
          <div class="stt-download-meta">${esc(job.current_file || '')} ${pct}% ${job.error ? '· ' + esc(job.error) : ''}</div>
          <div class="stt-progress"><span style="width:${pct}%"></span></div>
        </div>
      </div>`;
  }).join('');
}

async function ensureRecommendedSttAutoInstall() {
  if (!State.linkOnline || State.sttAutoInstallRequested) return;
  const offline = State.stt?.offline || {};
  const jobs = State.stt?.downloads || [];
  const active = jobs.some(job => ['queued', 'running', 'retrying', 'paused'].includes(job.status));
  if (offline.ready || active) return;
  State.sttAutoInstallRequested = true;
  try {
    await fetchWithTimeout(`${linkBase()}/api/stt/auto-install`, { method: 'POST', timeout: 5000 });
    showToast('🎙️', 'Önerilen Türkçe STT modeli otomatik kuruluma alındı.');
    setTimeout(() => syncSttState(true), 1500);
  } catch (err) {
    showToast('🎙️', `STT otomatik kurulum beklemede: ${err.message || err}`);
  } finally {
    setTimeout(() => { State.sttAutoInstallRequested = false; }, 30000);
  }
}

function scheduleSttPolling() {
  const jobs = State.stt?.downloads || [];
  const active = jobs.some(job => ['queued', 'running', 'retrying', 'paused'].includes(job.status));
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

async function downloadRecommendedSttModel() {
  const modelId = State.stt?.recommendation?.model_id || State.stt?.settings?.selected_model || $('stt-active-model')?.value;
  if (!modelId) {
    showToast('🎙️', 'Önerilen STT modeli bulunamadı.');
    return;
  }
  await downloadSttModel(modelId);
}

async function deleteSttModel(modelId) {
  if (!jarwisConfirm(`${modelId} modeli silinsin mi?`, { ownerMessage: 'Sahip Modu: STT model silme onayı atlandı.' })) return;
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
    if (State.isJarvisSpeaking || (State.voiceEchoGuardUntil && Date.now() < State.voiceEchoGuardUntil)) {
      return;
    }
    if (data.type === 'partial' && data.text) handleRealtimeVoicePartial(data.text);
    if (data.type === 'final' && data.text) handleRealtimeVoiceFinal(data.text);
    if (data.type === 'error') {
      realtimeVoiceOneShot = false;
      setVoiceInputActive(false);
      showToast('🎙️', data.error || 'STT hatası');
    }
    if (data.type === 'warning' && realtimeVoiceOneShot) {
      showToast('🎙️', data.warning || 'Mikrofon uyarısı');
    }
    if (data.type === 'command_result' && data.command === 'start') {
      const result = data.result || {};
      if (result.success === false) {
        const message = result.error || result.status?.error || 'Çevrimdışı STT başlatılamadı.';
        realtimeVoiceOneShot = false;
        State.wakeListening = false;
        State.wakeCommandMode = false;
        State.wakeRetryAt = Date.now() + 30000;
        setVoiceInputActive(false);
        showToast('🎙️', message);
      } else {
        State.wakeListening = State.wakePassiveRequested || State.wakeListening;
        if (realtimeVoiceOneShot || State.wakeCommandMode) setVoiceInputActive(true, 'Çevrimdışı STT dinliyor...');
      }
    }
    if (data.type === 'status') syncSttState(true);
  };
  ws.onclose = () => {
    if (State.sttRealtimeWs === ws) State.sttRealtimeWs = null;
    State.wakeListening = false;
    State.wakePassiveRequested = false;
    if (realtimeVoiceOneShot || State.wakeCommandMode) {
      realtimeVoiceOneShot = false;
      State.wakeCommandMode = false;
      setVoiceInputActive(false);
      showToast('🎙️', 'Ses bağlantısı koptu, tekrar dene kanka.');
    }
  };
  ws.onerror = () => {
    if (realtimeVoiceOneShot) {
      realtimeVoiceOneShot = false;
      setVoiceInputActive(false);
    }
  };
  return ws;
}

function waitForSocketOpen(ws, timeout = 3500) {
  if (ws.readyState === WebSocket.OPEN) return Promise.resolve(true);
  if (ws.readyState === WebSocket.CLOSING || ws.readyState === WebSocket.CLOSED) return Promise.resolve(false);
  return new Promise(resolve => {
    let done = false;
    const finish = value => {
      if (done) return;
      done = true;
      clearTimeout(timer);
      ws.removeEventListener('open', onOpen);
      ws.removeEventListener('error', onFail);
      ws.removeEventListener('close', onFail);
      resolve(value);
    };
    const onOpen = () => finish(true);
    const onFail = () => finish(false);
    const timer = setTimeout(() => finish(false), timeout);
    ws.addEventListener('open', onOpen, { once: true });
    ws.addEventListener('error', onFail, { once: true });
    ws.addEventListener('close', onFail, { once: true });
  });
}

async function startSttRealtime(oneShot = false) {
  if (!State.linkOnline) return false;
  realtimeVoiceOneShot = !!oneShot;
  if (oneShot) State.wakeCommandMode = true;
  setVoiceInputActive(true, oneShot ? 'Mikrofon hazırlanıyor...' : 'Çevrimdışı STT hazırlanıyor...');
  const ws = connectSttRealtimeSocket();
  const opened = await waitForSocketOpen(ws);
  if (!opened) {
    realtimeVoiceOneShot = false;
    State.wakeCommandMode = false;
    State.wakeListening = false;
    setVoiceInputActive(false);
    showToast('🎙️', 'Çevrimdışı STT bağlantısı açılamadı.');
    return false;
  }
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/stt/realtime/start`, { method: 'POST', timeout: 25000 });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok || data.success === false) {
      throw new Error(data.error || data.status?.error || `HTTP ${resp.status}`);
    }
    if (oneShot) {
      beginWakeCommandMode('manual_voice');
      armVoiceInputTimeout(35000);
    } else {
      State.wakeListening = State.wakePassiveRequested || State.wakeListening;
      setVoiceInputActive(true, 'Çevrimdışı STT dinliyor...');
    }
    showToast('🎙️', oneShot ? 'Dinliyorum...' : 'Canlı STT başlatıldı.');
    return true;
  } catch (err) {
    realtimeVoiceOneShot = false;
    State.wakeCommandMode = false;
    if (!State.wakePassiveRequested) State.wakeListening = false;
    setVoiceInputActive(false);
    showToast('🎙️', `Çevrimdışı STT başlatılamadı: ${err.message || err}`);
    return false;
  }
}

function stopSttRealtime(silent = false, preserveWake = false) {
  realtimeVoiceOneShot = false;
  State.wakeCommandMode = false;
  clearVoiceInputTimeout();
  if (preserveWake && State.wakeListening) {
    setVoiceInputActive(false);
    return;
  }
  State.wakeListening = false;
  State.wakePassiveRequested = false;
  const ws = State.sttRealtimeWs;
  if (ws?.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ command: 'stop' }));
  const stopRequest = fetchWithTimeout(`${linkBase()}/api/stt/realtime/stop`, { method: 'POST', timeout: 3000 }).catch(() => {});
  setVoiceInputActive(false);
  if (!silent) showToast('🎙️', 'Canlı STT durduruldu.');
  return stopRequest;
}

async function ensurePassiveWakeListening(silent = true) {
  if (!State.linkOnline) return false;
  if (State.wakeListening || State.wakePassiveRequested) return true;
  if (Date.now() < Number(State.wakeRetryAt || 0)) return false;
  State.wakePassiveRequested = true;
  const ws = connectSttRealtimeSocket();
  const opened = await waitForSocketOpen(ws, 3500);
  if (!opened) {
    State.wakePassiveRequested = false;
    State.wakeRetryAt = Date.now() + 30000;
    return false;
  }
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/stt/realtime/start`, { method: 'POST', timeout: 25000 });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok || data.success === false) throw new Error(data.error || data.status?.error || `HTTP ${resp.status}`);
    State.wakeListening = true;
    State.wakePassiveRequested = false;
    if (!silent) showToast('🎙️', 'Jarvis uyandırma modu aktif.');
    return true;
  } catch (err) {
    State.wakeListening = false;
    State.wakePassiveRequested = false;
    State.wakeRetryAt = Date.now() + 30000;
    if (!silent) showToast('🎙️', `Uyandırma modu başlatılamadı: ${err.message || err}`);
    return false;
  }
}

function beginWakeCommandMode(source = 'wake') {
  State.wakeCommandMode = true;
  realtimeVoiceOneShot = source === 'manual_voice';
  resetVoiceCommandBuffer(true);
  setVoiceInputActive(true, 'Dinliyorum...');
  notifyShell('stage', { state: 'active' });
  armVoiceInputTimeout(30000);
}

function handleRealtimeVoicePartial(text) {
  const t = String(text || '').trim();
  if (!t) return;
  if (State.geminiLiveSpeaking) return;
  const liveWake = parseJarwisWakeCommand(t);
  if (!State.geminiLiveActive && !State.geminiLiveStarting && liveWake.found) {
    if (isGeminiLiveStopPhrase(liveWake.command)) return;
    if (!acceptWakeTrigger()) return;
    notifyShell('wake', { source: 'whisper_gemini_live_partial' });
    startGeminiLiveMode('', true);
    return;
  }
  const wake = parseWakeCommand(t);
  if (State.geminiLiveActive || State.geminiLiveStarting) {
    setVoiceDraft(t);
    setStatus('active', 'Gemini Live dinliyor...');
    return;
  }
  if (State.wakeCommandMode || realtimeVoiceOneShot) {
    setVoiceDraft(wake.found && wake.command ? wake.command : t);
    setStatus('active', t.slice(0, 48));
    armVoiceInputTimeout(18000);
    return;
  }
  if (wake.found) {
    setStatus('active', 'Jarvis duyuldu...');
    setGlobeStageState('active');
  }
}

function handleRealtimeVoiceFinal(text) {
  const t = String(text || '').trim();
  if (!t) return;
  if (State.geminiLiveSpeaking) return;
  if (State.geminiLiveActive || State.geminiLiveStarting) {
    const liveWake = parseJarwisWakeCommand(t);
    const utterance = (liveWake.found ? liveWake.command : t) || (liveWake.found ? t : '');
    if (isGeminiLiveStopPhrase(utterance)) {
      stopGeminiLiveMode(true);
      return;
    }
    if (!utterance) return;
    if (State.geminiLiveStarting) {
      State.geminiLiveBufferedInputs = [...(State.geminiLiveBufferedInputs || []), utterance].slice(-4);
      return;
    }
    sendGeminiLiveInput(utterance);
    return;
  }
  const liveWake = parseJarwisWakeCommand(t);
  if (liveWake.found) {
    if (!acceptWakeTrigger()) return;
    if (isGeminiLiveStopPhrase(liveWake.command)) {
      showToast('🎙️', 'Gemini Live zaten kapalı.');
      return;
    }
    notifyShell('wake', { source: 'whisper_gemini_live' });
    startGeminiLiveMode(liveWake.command);
    return;
  }
  const wake = parseWakeCommand(t);
  if (State.wakeCommandMode || realtimeVoiceOneShot) {
    const command = (wake.found ? wake.command : t).trim();
    if (!command) {
      beginWakeCommandMode('wake');
      return;
    }
    queueVoiceCommand(command, State.wakeListening);
    return;
  }
  if (!wake.found) return;
  if (!acceptWakeTrigger()) return;
  notifyShell('wake', { source: 'stt_realtime' });
  if (wake.command) {
    State.wakeCommandMode = true;
    setVoiceInputActive(true, 'Dinliyorum...');
    queueVoiceCommand(wake.command, true);
    return;
  }
  beginWakeCommandMode('wake');
}

function acceptWakeTrigger() {
  const nowTs = Date.now();
  if (nowTs - Number(State.wakeLastAt || 0) < 2500) return false;
  State.wakeLastAt = nowTs;
  return true;
}

function parseWakeCommand(text) {
  const raw = String(text || '').trim();
  for (const pattern of WAKE_PATTERNS) {
    const match = pattern.exec(raw);
    if (match) {
      return {
        found: true,
        command: raw.slice(match.index + match[0].length).replace(/^[\s,.;:!?-]+/, '').trim()
      };
    }
  }
  return { found: false, command: '' };
}

function parseJarwisWakeCommand(text) {
  const raw = String(text || '').trim();
  const pattern = WAKE_PATTERNS[0];
  const match = pattern.exec(raw);
  if (!match) return { found: false, command: '' };
  return {
    found: true,
    command: raw.slice(match.index + match[0].length).replace(/^[\s,.;:!?-]+/, '').trim()
  };
}

function isGeminiLiveStopPhrase(text) {
  const clean = String(text || '').toLocaleLowerCase('tr-TR').replace(/[.!?,;:]+/g, '').replace(/\s+/g, ' ').trim();
  // Only explicit Live-shutdown phrases actually stop Live mode;
  // "uyu / uyku / dur" keep Live alive in sleep mode in the background.
  return /^(?:canlı modu kapat|canli modu kapat|live modu kapat|live kapat|oturumu kapat|ajanı durdur|ajani durdur)$/.test(clean);
}

async function startGeminiLiveMode(firstCommand = '', waitForCommand = false) {
  if (!State.linkOnline || State.geminiLiveStarting || State.geminiLiveActive) return false;
  // Fast attach: if the backend already pre-warmed Gemini Live on boot, adopt it instantly!
  try {
    const statusResp = await fetchWithTimeout(`${linkBase()}/api/gemini-live/status?after_id=0`, { timeout: 2500 });
    if (statusResp.ok) {
      const st = await statusResp.json().catch(() => ({}));
      if (st.active || st.state === 'connecting' || st.state === 'reconnecting') {
        State.geminiLiveActive = !!st.active;
        State.geminiLiveStarting = !st.active;
        State.geminiLiveStopRequested = false;
        State.geminiLiveScreenShared = !!st.screen_shared;
        State.geminiLiveAudioOutputReady = !!st.audio_output_ready;
        State.geminiLiveState = st.state || (st.active ? 'listening' : 'connecting');
        setVoiceInputActive(true, st.active ? 'Gemini Live dinliyor...' : 'Gemini Live bağlanıyor...');
        setStatus('active', st.active ? 'Gemini Live hazır' : 'Gemini Live bağlanıyor...');
        syncGeminiLiveButton();
        scheduleGeminiLivePoll(50);
        if (st.active && firstCommand) await sendGeminiLiveInput(firstCommand);
        return true;
      }
    }
  } catch {}
  const sttWasActive = State.voiceActive || State.wakeListening || State.wakePassiveRequested || State.wakeCommandMode || realtimeVoiceOneShot;
  if (sttWasActive) await stopSttRealtime(true);
  State.wakeCommandMode = false;
  realtimeVoiceOneShot = false;
  clearVoiceInputTimeout();
  resetVoiceCommandBuffer(true);
  State.geminiLiveStarting = true;
  State.geminiLiveStopRequested = false;
  State.geminiLiveAudioOutputReady = false;
  State.geminiLiveScreenShared = false;
  State.geminiLiveBufferedInputs = [];
  setVoiceInputActive(true, 'Gemini Live bağlanıyor...');
  setStatus('active', 'Gemini Live bağlanıyor...');
  syncGeminiLiveButton();
  showToast('🎙️', 'Gemini Live açılıyor. Oturum açıkken mikrofon sesi ve saniyede en fazla 1 ekran görüntüsü Gemini’ye gönderilir. “Jarwis dur” diyerek kapatabilirsin.');

  if (firstCommand) addUserMessage(firstCommand, { source: 'gemini_live', displayText: `🎤 ${firstCommand}` });
  try {
    const response = await fetchWithTimeout(`${linkBase()}/api/gemini-live/start`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text: firstCommand, wait_for_command: waitForCommand }),
      timeout: 35000
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok || data.success === false) throw new Error(data.detail || data.error || `HTTP ${response.status}`);
    if (State.geminiLiveStopRequested) {
      fetchWithTimeout(`${linkBase()}/api/gemini-live/stop`, { method: 'POST', timeout: 5000 }).catch(() => {});
      State.geminiLiveStarting = false;
      return false;
    }
    State.geminiLiveActive = true;
    State.geminiLiveStarting = false;
    if (typeof data.screen_shared === 'boolean') State.geminiLiveScreenShared = data.screen_shared;
    geminiLiveLastEventId = 0;
    for (const event of data.events || []) {
      geminiLiveLastEventId = Math.max(geminiLiveLastEventId, Number(event.id || 0));
      handleGeminiLiveEvent(event);
    }
    setVoiceInputActive(true, State.geminiLiveScreenShared ? 'Gemini Live · ekran paylaşılıyor' : 'Gemini Live · canlı ses');
    setStatus('active', State.geminiLiveScreenShared ? 'Gemini Live · ekran açık' : 'Gemini Live · canlı ses');
    syncGeminiLiveButton();
    startGeminiLiveStatusPolling();

    const queued = State.geminiLiveBufferedInputs || [];
    State.geminiLiveBufferedInputs = [];
    for (const text of queued) await sendGeminiLiveInput(text);
    return true;
  } catch (error) {
    State.geminiLiveActive = false;
    State.geminiLiveStarting = false;
    State.geminiLiveBufferedInputs = [];
    State.geminiLiveAudioOutputReady = false;
    State.geminiLiveScreenShared = false;
    setVoiceInputActive(false);
    setStatus('idle', 'Hazır');
    syncGeminiLiveButton();
    showToast('⚠️', `Gemini Live açılamadı: ${error.message || error}`);
    await ensurePassiveWakeListening(true);
    return false;
  }
}

async function sendGeminiLiveInput(text) {
  const clean = String(text || '').trim();
  if (!clean || !State.geminiLiveActive) return false;
  addUserMessage(clean, { source: 'gemini_live', displayText: `🎤 ${clean}` });
  setVoiceDraft('');
  try {
    const response = await fetchWithTimeout(`${linkBase()}/api/gemini-live/input`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text: clean }),
      timeout: 5000
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok || data.success === false) throw new Error(data.detail || data.error || `HTTP ${response.status}`);
    return true;
  } catch (error) {
    showToast('⚠️', `Gemini Live ses iletimi başarısız: ${error.message || error}`);
    return false;
  }
}

async function stopGeminiLiveMode(announce = false) {
  State.geminiLiveStopRequested = true;
  State.geminiLiveStarting = false;
  State.geminiLiveActive = false;
  State.geminiLiveAudioOutputReady = false;
  State.geminiLiveScreenShared = false;
  State.geminiLiveBufferedInputs = [];
  if (geminiLivePollTimer) clearTimeout(geminiLivePollTimer);
  geminiLivePollTimer = null;
  geminiLivePollBusy = false;
  const stopRequest = fetchWithTimeout(`${linkBase()}/api/gemini-live/stop`, { method: 'POST', timeout: 7000 }).catch(() => {});
  setVoiceInputActive(false);
  setStatus('idle', 'Jarwis uyku modunda');
  if (announce) showToast('🎙️', 'Gemini Live durduruldu. “Jarwis” diyerek yeniden başlatabilirsin.');
  syncGeminiLiveButton();
  await stopRequest;
  await ensurePassiveWakeListening(true);
}

async function toggleGeminiLiveMode() {
  if (State.geminiLiveActive || State.geminiLiveStarting) {
    await stopGeminiLiveMode(true);
    return;
  }
  if (!State.linkOnline) {
    showToast('⚠️', 'Gemini Live için JARWIS yerel bağlantısı açık olmalı.');
    return;
  }
  await startGeminiLiveMode('', true);
}

function syncGeminiLiveButton() {
  const button = $('btn-gemini-live');
  if (!button) return;
  const active = !!(State.geminiLiveActive || State.geminiLiveStarting);
  button.classList.toggle('btn-icon--live-active', active);
  button.textContent = active ? 'Durdur' : 'Live';
  button.title = active ? 'Gemini Live mikrofon ve ekran paylaşımını durdur' : 'Gemini Live mikrofon ve ekran paylaşımını başlat';
  button.setAttribute('aria-pressed', active ? 'true' : 'false');
}

function scheduleGeminiLivePoll(delayMs = 350) {
  if (geminiLivePollTimer) clearTimeout(geminiLivePollTimer);
  geminiLivePollTimer = setTimeout(pollGeminiLiveStatus, Math.max(0, Number(delayMs) || 0));
}

function startGeminiLiveStatusPolling() {
  scheduleGeminiLivePoll(0);
}

async function pollGeminiLiveStatus() {
  geminiLivePollTimer = null;
  if (geminiLivePollBusy || (!State.geminiLiveActive && !State.geminiLiveStarting)) return;
  geminiLivePollBusy = true;
  let nextDelay = 350;
  try {
    const response = await fetchWithTimeout(`${linkBase()}/api/gemini-live/status?after_id=${geminiLiveLastEventId}`, { timeout: 3500 });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || `HTTP ${response.status}`);
    for (const event of data.events || []) {
      geminiLiveLastEventId = Math.max(geminiLiveLastEventId, Number(event.id || 0));
      handleGeminiLiveEvent(event);
    }
    if (data.active) {
      State.geminiLiveActive = true;
      State.geminiLiveStarting = false;
    } else if (data.state === 'reconnecting' || data.state === 'connecting') {
      // Backend is silently reconnecting — keep UI attached & polling!
      State.geminiLiveStarting = true;
      setStatus('active', 'Jarvis yeniden bağlanıyor...');
      nextDelay = 700;
    } else if (State.geminiLiveActive && !State.geminiLiveStarting) {
      State.geminiLiveActive = false;
      State.geminiLiveSpeaking = false;
      State.geminiLiveAudioOutputReady = false;
      State.geminiLiveScreenShared = false;
      // Keep Live always-on: auto-relaunch instead of dropping back to dead idle.
      if (!State.geminiLiveStopRequested && State.linkOnline) {
        setStatus('active', 'Jarvis yeniden bağlanıyor...');
        nextDelay = 1500;
        setTimeout(() => {
          if (!State.geminiLiveStopRequested && !State.geminiLiveActive && !State.geminiLiveStarting && State.linkOnline) {
            startGeminiLiveMode('', true).catch(() => {});
          }
        }, 1200);
      } else {
        setVoiceInputActive(false);
        setStatus('idle', 'Jarwis uyku modunda');
        await ensurePassiveWakeListening(true);
        nextDelay = 0;
      }
    }
    if (typeof data.audio_output_ready === 'boolean') State.geminiLiveAudioOutputReady = data.audio_output_ready;
    if (typeof data.screen_shared === 'boolean') State.geminiLiveScreenShared = data.screen_shared;
    if (State.geminiLiveActive || State.geminiLiveStarting) {
      setVoiceInputActive(true, State.geminiLiveScreenShared ? 'Jarvis şu an bilgisayarını kullanıyor' : 'Jarvis canlı ses · hazır');
    }
    syncGeminiLiveButton();
  } catch (error) {
    nextDelay = 1800;
  } finally {
    geminiLivePollBusy = false;
    if (State.geminiLiveActive || State.geminiLiveStarting) {
      geminiLivePollTimer = setTimeout(pollGeminiLiveStatus, nextDelay);
    }
  }
}

function handleGeminiLiveEvent(event) {
  if (event.type === 'screen_share_started') {
    State.geminiLiveScreenShared = true;
    setVoiceInputActive(true, 'Jarvis şu an bilgisayarını kullanıyor');
    setStatus('active', 'Jarvis şu an bilgisayarını kullanıyor');
    showToast('👁️', 'Jarvis şu an bilgisayarını izliyor ve kontrol etmeye hazır. Fareyi oynatarak veya ESC ile devralabilirsin.');
    return;
  }
  if (event.type === 'screen_share_unavailable') {
    State.geminiLiveScreenShared = false;
    showToast('⚠️', String(event.message || 'Gemini Live ekran paylaşımı başlatılamadı.').slice(0, 220));
    return;
  }
  if (event.type === 'audio_output_ready') {
    State.geminiLiveAudioOutputReady = true;
    return;
  }
  if (event.type === 'audio_output_unavailable') {
    State.geminiLiveAudioOutputReady = false;
    showToast('🔈', String(event.message || 'Gemini Live ses çıkışı kullanılamıyor.').slice(0, 220));
    return;
  }
  if (event.type === 'audio_input_unavailable') {
    showToast('🎙️', String(event.message || 'Gemini Live mikrofonu kullanılamıyor.').slice(0, 220));
    return;
  }
  if (event.type === 'audio_input_warning') {
    showToast('🔇', String(event.message || 'Seçili mikrofon sessiz görünüyor.').slice(0, 220));
    return;
  }
  if (event.type === 'user_transcript') {
    const text = String(event.text || '').trim();
    if (!text) return;
    const liveWake = parseJarwisWakeCommand(text);
    const utterance = liveWake.found ? liveWake.command : text;
    if (isGeminiLiveStopPhrase(utterance)) {
      stopGeminiLiveMode(true);
      return;
    }
    addUserMessage(text, { source: 'gemini_live', displayText: `🎤 ${text}` });
    return;
  }
  if (event.type === 'session_started') {
    setStatus('active', State.geminiLiveScreenShared ? 'Gemini Live · ekran açık' : 'Gemini Live · ekran ajanı hazır');
    return;
  }
  if (event.type === 'assistant_message') {
    const text = String(event.text || '').trim();
    if (!text) return;
    addBotMessage(text, 'gemini_live');
    if (!State.geminiLiveAudioOutputReady && event.audio_fallback) {
      State.geminiLiveSpeaking = true;
      const safetyTimer = setTimeout(() => { State.geminiLiveSpeaking = false; }, Math.max(5000, Math.min(24000, text.length * 95)));
      speak(text, {
        onEnd: () => {
          clearTimeout(safetyTimer);
          State.geminiLiveSpeaking = false;
        }
      });
    }
    return;
  }
  if (event.type === 'tool_action') {
    setStatus('active', String(event.message || 'Ekran adımı işlendi').slice(0, 48));
    if (event.success === false) showToast('⚠️', String(event.message || 'İşlem gerçekleştirilemedi.').slice(0, 220));
    return;
  }
  if (event.type === 'confirmation_required') {
    requestGeminiLiveConfirmation(event);
    return;
  }
  if (event.type === 'live_reconnecting') {
    setStatus('active', 'Jarvis yeniden bağlanıyor...');
    return;
  }
  if (event.type === 'live_error') {
    showToast('⚠️', String(event.message || 'Gemini Live hatası').slice(0, 220));
    return;
  }
  if (event.type === 'session_stopped') showToast('🎙️', 'Gemini Live oturumu kapandı.');
}

async function requestGeminiLiveConfirmation(event) {
  const id = String(event.id || '');
  if (!id || geminiLiveConfirmationIds.has(id)) return;
  geminiLiveConfirmationIds.add(id);
  const approved = window.confirm(`${event.message || 'Gemini Live bu işlemi yapmak istiyor.'}\n\nYalnızca bu gösterilen işlemi onaylar.`);
  try {
    await fetchWithTimeout(`${linkBase()}/api/gemini-live/approve`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ id, approved }),
      timeout: 5000
    });
  } catch {}
}

function resetVoiceCommandBuffer(clearDraft = false) {
  if (voiceFinalSubmitTimer) {
    clearTimeout(voiceFinalSubmitTimer);
    voiceFinalSubmitTimer = null;
  }
  voiceFinalBuffer = '';
  if (clearDraft) setVoiceDraft('');
}

function appendVoiceCommandPiece(piece) {
  const clean = String(piece || '').replace(/\s+/g, ' ').trim();
  if (!clean) return voiceFinalBuffer.trim();
  const current = voiceFinalBuffer.trim();
  if (!current) {
    voiceFinalBuffer = clean;
    return voiceFinalBuffer;
  }
  const currentLower = current.toLocaleLowerCase('tr-TR');
  const cleanLower = clean.toLocaleLowerCase('tr-TR');
  if (cleanLower.startsWith(currentLower)) {
    voiceFinalBuffer = clean;
  } else if (!currentLower.endsWith(cleanLower)) {
    voiceFinalBuffer = `${current} ${clean}`;
  }
  return voiceFinalBuffer.trim();
}

function isIncompleteVoiceCommand(command) {
  const text = String(command || '').replace(/\s+/g, ' ').trim();
  if (!text) return true;
  const words = text.split(/\s+/).filter(Boolean);
  const hasDigit = /\d/.test(text);
  const hasAction = /(kapat|aç|ac|başlat|baslat|çalıştır|calistir|kur|temizle|sil|durdur|kilitle|yaz|gönder|gonder|çal|cal|ara|indir|ayarla|hatırlat|hatirlat|alarm|uyandır|uyandir|yap)/iu.test(text);
  if (/^[\d\s:.,]+$/.test(text)) return true;
  if (hasDigit && !hasAction && words.length <= 4) return true;
  if (hasDigit && words.length <= 2) return true;
  return text.length < 3;
}

function queueVoiceCommand(piece, keepPassive) {
  const merged = appendVoiceCommandPiece(piece);
  if (!merged) return false;
  setVoiceDraft(merged);
  setStatus('active', merged.slice(0, 56));
  if (isIncompleteVoiceCommand(merged)) {
    armVoiceInputTimeout(22000);
    return false;
  }
  if (voiceFinalSubmitTimer) clearTimeout(voiceFinalSubmitTimer);
  voiceFinalSubmitTimer = setTimeout(() => {
    const finalCommand = voiceFinalBuffer.trim();
    resetVoiceCommandBuffer(false);
    if (!finalCommand || isIncompleteVoiceCommand(finalCommand)) {
      beginWakeCommandMode('wake');
      return;
    }
    finishWakeCapture(keepPassive);
    submitVoiceCommand(finalCommand, 'wake_voice');
  }, 750);
  armVoiceInputTimeout(12000);
  return true;
}

function setVoiceDraft(text) {
  const draft = String(text || '').replace(/\s+/g, ' ').trim();
  if (draft) State.voiceTone = analyzeVoiceTone(draft);
  setVoiceCapture(State.voiceActive, State.wakeCommandMode || realtimeVoiceOneShot ? 'Dinliyorum' : 'Jarvis aktif', draft);
  setText('voice-capture-mood', State.voiceTone?.label || 'Nötr');
}

function finishWakeCapture(keepPassive) {
  realtimeVoiceOneShot = false;
  State.wakeCommandMode = false;
  clearVoiceInputTimeout();
  resetVoiceCommandBuffer(false);
  setVoiceDraft('');
  setVoiceInputActive(false);
  if (!keepPassive) stopSttRealtime(true);
}

function submitVoiceCommand(text, source = 'voice') {
  const command = String(text || '').trim();
  if (!command) return;
  const voice = analyzeVoiceTone(command);
  hideWelcome();
  notifyShell('stage', { state: 'thinking' });
  addUserMessage(command, { source, displayText: `🎤 ${command}`, voice });
  processMessage(command, { voice, fromVoice: true });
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
  await loadUltimateStatus(false);
}

function renderCapabilityHub() {
  const data = State.capabilityHub || {};
  const grid = $('capability-grid');
  if (!grid) return;
  const counts = data.counts || {};
  setText(
    'capability-counts',
    `Hafıza ${counts.memory || 0} · Alışkanlık ${counts.habits || 0} · Görev ${counts.tasks || 0} · Proje ${counts.projects || 0} · Sağlık ${counts.wellness_logs || 0}`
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

async function loadUltimateStatus(showToastOnDone = true) {
  const el = $('ultimate-status-card');
  if (!el || !State.linkOnline) return;
  el.textContent = 'Ultimate durum okunuyor...';
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/ultimate/status`, { timeout: 12000 });
    const data = await resp.json();
    if (!resp.ok || data.success === false) throw new Error(data.error || `HTTP ${resp.status}`);
    renderUltimateStatus(data);
    if (showToastOnDone) showToast('✓', `Ultimate hazırlık: %${data.score || 0}`);
  } catch (err) {
    el.textContent = `Ultimate durum okunamadı: ${err.message || err}`;
    if (showToastOnDone) showToast('⚠️', 'Ultimate durum alınamadı');
  }
}

function renderUltimateStatus(data) {
  const el = $('ultimate-status-card');
  if (!el) return;
  const checks = data.checks || [];
  const ready = checks.filter(item => item.ok).length;
  const total = checks.length || 1;
  const mobile = data.mobile || {};
  const model = data.model || {};
  const packages = data.packages || {};
  const installer = packages.installer || {};
  const next = data.next_actions || [];
  el.innerHTML = `
    <div class="ultimate-status-card__head">
      <div>
        <strong>${esc(data.level || 'ultimate')}</strong>
        <div>${esc(data.summary || 'Durum hazır.')}</div>
      </div>
      <div class="ultimate-status-card__score">%${Number(data.score || 0)}</div>
    </div>
    <div class="ultimate-status-card__grid">
      <div class="ultimate-status-card__pill"><strong>${ready}/${total}</strong>Ana kontrol hazır</div>
      <div class="ultimate-status-card__pill"><strong>${esc(model.configured || 'auto-smart')}</strong>${esc(model.strategy || 'Akıllı model')}</div>
      <div class="ultimate-status-card__pill"><strong>${installer.exists ? `${installer.size_mb} MB` : 'Yok'}</strong>Installer paketi</div>
      <div class="ultimate-status-card__pill"><strong>${mobile.android_project ? 'Hazır' : 'Eksik'}</strong>Android Studio projesi</div>
    </div>
    <div class="ultimate-status-card__actions">
      ${next.slice(0, 4).map(item => `<span>• ${esc(item)}</span>`).join('')}
    </div>
  `;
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

async function loadFullCapacityStatus() {
  const summary = $('full-capacity-summary');
  if (!summary || !State.linkOnline) return;
  summary.textContent = 'Durum okunuyor...';
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/full-capacity/status`, { timeout: 6000 });
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    State.fullCapacity = await resp.json();
    renderFullCapacityStatus();
  } catch (err) {
    summary.textContent = `Tam kapasite durumu okunamadı: ${err.message || err}`;
  }
}

function fullCapacityCheckOk(item) {
  return !!(item?.ok || item?.fallback_ok || item?.optional);
}

function renderFullCapacityStatus() {
  const data = State.fullCapacity || {};
  const summary = $('full-capacity-summary');
  const checksEl = $('full-capacity-checks');
  if (!summary || !checksEl) return;
  const checks = data.checks || [];
  const okCount = checks.filter(fullCapacityCheckOk).length;
  const requiredMissing = checks.filter(item => !fullCapacityCheckOk(item) && item.id !== 'telegram');
  const stt = data.stt || {};
  const ai = data.ai || {};
  const readyText = data.full_capacity_ready ? 'Hazır' : `${requiredMissing.length} eksik var`;
  const aiLabel = ai.model === GEMINI_AUTO_MODEL ? 'Akıllı Gemini' : (ai.model || 'seçilmedi');
  summary.innerHTML = `
    <strong>${esc(readyText)}</strong>
    <span>${okCount}/${checks.length} kontrol geçti · AI: ${esc(aiLabel)} · STT model: ${stt.installed_model_count || 0}</span>
  `;
  checksEl.innerHTML = checks.map(item => {
    const state = fullCapacityCheckOk(item) ? 'ok' : 'warn';
    const suffix = item.optional ? 'opsiyonel' : (item.fallback_ok && !item.ok ? 'fallback aktif' : '');
    return `
      <div class="full-capacity-check full-capacity-check--${state}">
        <span>${fullCapacityCheckOk(item) ? 'OK' : 'Eksik'}</span>
        <strong>${esc(item.label || item.id)}</strong>
        ${suffix ? `<em>${esc(suffix)}</em>` : ''}
      </div>
    `;
  }).join('');
}

async function applyFullCapacity() {
  const payload = {
    auto_install_stt_model: true,
    enable_autostart: !!$('full-capacity-autostart')?.checked,
    always_performance: !!$('full-capacity-performance')?.checked,
    cpu_guard: true,
    memory_guard: true,
    memory_hog_min_mb: 1536,
    memory_hog_power_boost: true,
    laptop_power_only_on_game: true,
    learn_usage_patterns: false,
    cpu_guard_threshold: Number($('full-capacity-cpu-threshold')?.value || 35),
    battery_limit_percent: Number($('full-capacity-battery-limit')?.value || 80),
  };
  const summary = $('full-capacity-summary');
  if (summary) summary.textContent = 'Tam kapasite uygulanıyor...';
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/full-capacity/apply`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      timeout: 12000,
    });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok || data.success === false) throw new Error(data.detail || data.error || `HTTP ${resp.status}`);
    State.fullCapacity = data.status || State.fullCapacity;
    renderFullCapacityStatus();
    await syncSttState(true);
    await loadAutomationProfiles();
    showToast('✅', 'Tam kapasite yapılandırması uygulandı');
  } catch (err) {
    if (summary) summary.textContent = `Uygulanamadı: ${err.message || err}`;
    showToast('⚠️', 'Tam kapasite uygulanamadı');
  }
}

async function loadControlCenter() {
  const summary = $('control-center-summary');
  if (!summary || !State.linkOnline) return;
  summary.textContent = 'Kontrol merkezi okunuyor...';
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/control-center`, { timeout: 8000 });
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    State.controlCenter = await resp.json();
    renderControlCenter();
  } catch (err) {
    summary.textContent = `Kontrol merkezi okunamadı: ${err.message || err}`;
  }
}

function renderControlCenter() {
  const data = State.controlCenter || {};
  const summary = $('control-center-summary');
  const grid = $('control-center-grid');
  const templates = $('automation-template-list');
  const output = $('control-center-output');
  if (!summary || !grid || !templates) return;
  const cards = data.cards || [];
  const active = cards.filter(card => card.status === 'active' || card.status === 'ready' || card.status === 'watching').length;
  summary.innerHTML = `<strong>${active}/${cards.length} sistem aktif</strong><span>${esc((data.next_best_actions || [])[0] || 'Sistem hazır.')}</span>`;
  grid.innerHTML = cards.map(card => `
    <div class="control-card control-card--${esc(card.status || 'ready')}">
      <strong>${esc(card.title || card.id)}</strong>
      <span>${esc(card.metric || '')}</span>
    </div>
  `).join('');
  templates.innerHTML = (data.templates || []).map(tpl => `
    <div class="automation-template-item">
      <div>
        <strong>${esc(tpl.title || tpl.id)}</strong>
        <span>${esc(tpl.description || '')}</span>
      </div>
      <button type="button" class="automation-mini-btn" onclick="installAutomationTemplate('${esc(tpl.id)}')">Kur</button>
    </div>
  `).join('');
  if (output && !output.textContent.trim()) {
    const usage = data.usage || {};
    const security = data.security || {};
    output.innerHTML = `Kullanım: <strong>${esc(usage.learned_processes ?? 0)}</strong> süreç öğrenildi · Güvenlik: <strong>${esc(security.connections ?? 0)}</strong> bağlantı izleniyor.`;
  }
}

async function loadLiveExpansion() {
  const summary = $('live-expansion-summary');
  if (!summary || !State.linkOnline) return;
  summary.textContent = 'Canlı genişleme okunuyor...';
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/live-expansion`, { timeout: 5000 });
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    State.liveExpansion = await resp.json();
    renderLiveExpansion();
    await loadLivePerformancePolicy();
  } catch (err) {
    summary.textContent = `Canlı genişleme okunamadı: ${err.message || err}`;
  }
}

function renderLiveExpansion() {
  const data = State.liveExpansion || {};
  const summary = $('live-expansion-summary');
  const groups = $('live-expansion-groups');
  const list = $('live-expansion-list');
  const excluded = $('live-expansion-excluded');
  if (!summary || !groups || !list) return;
  const counts = data.counts?.by_status || {};
  summary.innerHTML = [
    `<strong>${esc(data.enabled_count || 0)}/${esc(data.total || 0)} özellik etkin</strong>`,
    `<span>${esc(counts.wired || 0)} bağlı · ${esc(counts.partial || 0)} kısmi · ${esc(counts.registered || 0)} kayıtlı</span>`,
  ].join('');
  groups.innerHTML = (data.groups || []).map(group => `
    <div class="live-expansion-group">
      <strong>${esc(group.title || group.id)}</strong>
      <span>${esc(group.count || 0)} madde · ${esc(group.wired || 0)} bağlı · ${esc(group.partial || 0)} kısmi</span>
    </div>
  `).join('');
  list.innerHTML = (data.features || []).map(feature => `
    <div class="live-expansion-item live-expansion-item--${esc(feature.status || 'registered')}">
      <div class="live-expansion-item__head">
        <strong>${esc(feature.original_number)}. ${esc(feature.title || feature.id)}</strong>
        <span>${esc(liveExpansionStatusLabel(feature.status))}</span>
      </div>
      <p>${esc(feature.module || '')}</p>
      <p>${esc(feature.next_action || '')}</p>
      <div class="feature-actions">
        <span class="live-expansion-pill">${esc(feature.priority || 'P1')}</span>
        <span class="live-expansion-pill">${esc(feature.risk || 'low')}</span>
        <button class="automation-mini-btn" onclick="setLiveExpansionFeature('${esc(feature.id)}', ${feature.enabled === false})">${feature.enabled === false ? 'Etkinleştir' : 'Pasifleştir'}</button>
      </div>
    </div>
  `).join('');
  if (excluded) {
    excluded.innerHTML = (data.excluded || []).map(item => `${esc(item.original_number)}. ${esc(item.title)}: ${esc(item.reason || '')}`).join('<br>');
  }
}

function liveExpansionStatusLabel(status) {
  if (status === 'wired') return 'Bağlı';
  if (status === 'partial') return 'Kısmi';
  if (status === 'registered') return 'Kayıtlı';
  return status || 'Durum yok';
}

async function applyLiveExpansionAll() {
  const out = $('live-expansion-policy-output') || $('control-center-output');
  if (out) out.textContent = 'Tüm canlı genişleme maddeleri işleniyor...';
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/live-expansion/apply-all`, { method: 'POST', timeout: 12000 });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok || data.success === false) throw new Error(data.detail || data.error || `HTTP ${resp.status}`);
    State.liveExpansion = data.overview || State.liveExpansion;
    renderLiveExpansion();
    await loadControlCenter();
    await loadAutomationProfiles();
    await loadAutomationRules();
    if (out) out.textContent = `İşlendi: ${(data.installed?.profiles || []).length} profil, ${(data.installed?.rules || []).length} kural.`;
    showToast('✅', 'Canlı genişleme paketi işlendi.');
  } catch (err) {
    if (out) out.textContent = `Canlı genişleme uygulanamadı: ${err.message || err}`;
    showToast('⚠️', 'Canlı genişleme uygulanamadı.');
  }
}

async function setLiveExpansionFeature(featureId, enabled) {
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/live-expansion/feature/${encodeURIComponent(featureId)}/enabled`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ enabled }),
      timeout: 5000,
    });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok || data.success === false) throw new Error(data.detail || data.error || `HTTP ${resp.status}`);
    State.liveExpansion = data.overview || State.liveExpansion;
    renderLiveExpansion();
  } catch (err) {
    showToast('⚠️', `Özellik güncellenemedi: ${err.message || err}`);
  }
}

async function loadLivePerformancePolicy() {
  const output = $('live-expansion-policy-output');
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/live-expansion/performance-policy`, { timeout: 4000 });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok || data.success === false) throw new Error(data.detail || data.error || `HTTP ${resp.status}`);
    State.livePerformancePolicy = data.policy || {};
    renderLivePerformancePolicy();
  } catch (err) {
    if (output) output.textContent = `Policy okunamadı: ${err.message || err}`;
  }
}

function renderLivePerformancePolicy() {
  const policy = State.livePerformancePolicy || {};
  const keep = $('live-policy-keep');
  const kill = $('live-policy-kill');
  const priority = $('live-policy-priority');
  const applyKeep = $('live-policy-apply-keep');
  if (keep) keep.value = (policy.keep_list || []).join(', ');
  if (kill) kill.value = (policy.kill_list || []).join(', ');
  if (priority) priority.value = (policy.priority_targets || []).join(', ');
  if (applyKeep) applyKeep.checked = policy.apply_keep_list_before_close !== false;
}

async function saveLivePerformancePolicy() {
  const output = $('live-expansion-policy-output');
  const payload = {
    keep_list: splitProcessPolicy($('live-policy-keep')?.value || ''),
    kill_list: splitProcessPolicy($('live-policy-kill')?.value || ''),
    priority_targets: splitProcessPolicy($('live-policy-priority')?.value || ''),
    apply_keep_list_before_close: !!$('live-policy-apply-keep')?.checked,
  };
  if (output) output.textContent = 'Policy kaydediliyor...';
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/live-expansion/performance-policy`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      timeout: 5000,
    });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok || data.success === false) throw new Error(data.detail || data.error || `HTTP ${resp.status}`);
    State.livePerformancePolicy = data.policy || payload;
    renderLivePerformancePolicy();
    if (output) output.textContent = 'Policy kaydedildi.';
  } catch (err) {
    if (output) output.textContent = `Policy kaydedilemedi: ${err.message || err}`;
  }
}

function splitProcessPolicy(value) {
  return String(value || '')
    .split(/[\n,]+/)
    .map(item => item.trim())
    .filter(Boolean)
    .slice(0, 80);
}

async function loadShowcaseFeatures() {
  const summary = $('showcase-summary');
  if (!summary || !State.linkOnline) return;
  summary.textContent = 'Reklamlık özellik kalite raporu okunuyor...';
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/showcase/features`, { timeout: 6000 });
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    State.showcase = await resp.json();
    renderShowcaseFeatures();
  } catch (err) {
    summary.textContent = `Showcase okunamadı: ${err.message || err}`;
  }
}

function renderShowcaseFeatures() {
  const data = State.showcase || {};
  const summary = $('showcase-summary');
  const groups = $('showcase-groups');
  const list = $('showcase-list');
  if (!summary || !groups || !list) return;
  const counts = data.counts?.by_quality || {};
  summary.innerHTML = [
    `<strong>${esc(counts.passed || 0)}/${esc(data.total || 0)} kalite kapısından geçti</strong>`,
    `<span>${esc(counts.limited || 0)} sınırlı · ${esc(counts.external_required || 0)} harici bağımlı · ${esc(counts.registered || 0)} kayıtlı</span>`,
  ].join('');
  groups.innerHTML = (data.groups || []).map(group => `
    <div class="live-expansion-group">
      <strong>${esc(group.title || group.id)}</strong>
      <span>${esc(group.count || 0)} özellik · ${esc(group.passed || 0)} passed · ${esc(group.limited || 0)} limited</span>
    </div>
  `).join('');
  list.innerHTML = (data.features || []).map(feature => `
    <div class="live-expansion-item live-expansion-item--${esc(showcaseQualityClass(feature.quality))}">
      <div class="live-expansion-item__head">
        <strong>${esc(feature.number)}. ${esc(feature.title || feature.id)}</strong>
        <span>${esc(showcaseQualityLabel(feature.quality))}</span>
      </div>
      <p>${esc(feature.claim || '')}</p>
      <p>${esc(feature.module || '')}</p>
      <div class="feature-actions">
        <span class="live-expansion-pill">${esc(feature.category || '')}</span>
        <span class="live-expansion-pill">${esc(feature.passed_checks || 0)}/${esc(feature.total_checks || 0)} test</span>
      </div>
      <p>${esc(feature.note || '')}</p>
    </div>
  `).join('');
}

function showcaseQualityClass(quality) {
  if (quality === 'passed') return 'wired';
  if (quality === 'limited') return 'partial';
  return 'registered';
}

function showcaseQualityLabel(quality) {
  if (quality === 'passed') return 'Passed';
  if (quality === 'limited') return 'Limited';
  if (quality === 'external_required') return 'Harici';
  if (quality === 'registered') return 'Kayıtlı';
  return quality || 'Durum yok';
}

function advancedPayload(data) {
  return data && Object.prototype.hasOwnProperty.call(data, 'data') ? data.data : data;
}

function writeAdvancedOutput(content, html = false) {
  const output = $('advanced-brain-output') || $('control-center-output');
  if (!output) return;
  if (html) output.innerHTML = content;
  else output.textContent = content;
}

async function requestAdvanced(endpoint, options = {}) {
  const resp = await fetchWithTimeout(`${linkBase()}${endpoint}`, {
    timeout: options.timeout || 8000,
    ...options,
  });
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok || data.status === 'error' || data.success === false) {
    throw new Error(data.message || data.detail || data.error || `HTTP ${resp.status}`);
  }
  return advancedPayload(data);
}

async function loadAdvancedBrainStatus() {
  const status = $('advanced-brain-status');
  if (!status || !State.linkOnline) return;
  status.textContent = 'Gelişmiş beyin okunuyor...';
  try {
    const [living, owner, rollback, steam, spotify] = await Promise.all([
      requestAdvanced('/api/living/status').catch(err => ({ error: err.message })),
      requestAdvanced('/api/owner-helper/status').catch(err => ({ error: err.message })),
      requestAdvanced('/api/rollback').catch(err => ({ error: err.message })),
      requestAdvanced('/api/integrations/steam/status').catch(err => ({ error: err.message })),
      requestAdvanced('/api/integrations/spotify/status').catch(err => ({ error: err.message })),
    ]);
    const livingStatus = living?.running ? 'Canlı JARWIS aktif' : 'Canlı JARWIS pasif';
    const ownerStatus = owner?.admin ? 'Admin aktif' : (owner?.task_installed ? 'Yardımcı kurulu' : 'Yardımcı bekliyor');
    const rollbackCount = rollback?.count ?? 0;
    status.innerHTML = [
      `<strong>${esc(livingStatus)}</strong>`,
      `<strong>${esc(ownerStatus)}</strong>`,
      `<strong>${esc(rollbackCount)} geri alma kaydı</strong>`,
      `Steam ${steam?.running ? 'açık' : 'kapalı'} · Spotify ${spotify?.running ? 'açık' : 'kapalı'}`,
    ].join(' · ');
    if (!$('advanced-brain-output')?.textContent.trim()) {
      writeAdvancedOutput(`Son olay: ${living?.events?.[0]?.message || 'Henüz olay yok.'}`);
    }
  } catch (err) {
    status.textContent = `Gelişmiş beyin okunamadı: ${err.message || err}`;
  }
}

async function loadLivingEvents() {
  writeAdvancedOutput('Canlı olaylar okunuyor...');
  try {
    const data = await requestAdvanced('/api/living/events?limit=12');
    const items = data.items || [];
    writeAdvancedOutput(items.length
      ? items.map(item => `${new Date((item.timestamp || 0) * 1000).toLocaleTimeString()} · ${item.message}`).join('\n')
      : 'Henüz canlı olay kaydı yok.');
  } catch (err) {
    writeAdvancedOutput(`Canlı olaylar okunamadı: ${err.message || err}`);
  }
}

async function clearLivingEvents() {
  writeAdvancedOutput('Canlı olaylar temizleniyor...');
  try {
    await requestAdvanced('/api/living/events', { method: 'DELETE' });
    writeAdvancedOutput('Canlı JARWIS olayları temizlendi.');
    await loadAdvancedBrainStatus();
  } catch (err) {
    writeAdvancedOutput(`Olaylar temizlenemedi: ${err.message || err}`);
  }
}

async function loadOwnerHelperStatus() {
  writeAdvancedOutput('Sahip Yardımcısı okunuyor...');
  try {
    const data = await requestAdvanced('/api/owner-helper/status');
    writeAdvancedOutput([
      `Admin: ${data.admin ? 'evet' : 'hayır'}`,
      `Görev: ${data.task_installed ? 'kurulu' : 'kurulu değil'}`,
      `EXE: ${data.exe || '-'}`,
      data.note || '',
    ].join('\n'));
  } catch (err) {
    writeAdvancedOutput(`Sahip Yardımcısı okunamadı: ${err.message || err}`);
  }
}

async function installOwnerHelper() {
  writeAdvancedOutput('Sahip Yardımcısı kuruluyor...');
  try {
    const data = await requestAdvanced('/api/owner-helper/install', { method: 'POST', timeout: 12000 });
    writeAdvancedOutput(`Sahip Yardımcısı kuruldu: ${data.task_name || 'JarwisOmegaOwnerHelper'}`);
    await loadAdvancedBrainStatus();
  } catch (err) {
    writeAdvancedOutput(`Sahip Yardımcısı kurulamadı: ${err.message || err}. İlk kurulum için Jarvis'i bir kez yönetici olarak açman gerekebilir.`);
  }
}

async function runOwnerHelper() {
  writeAdvancedOutput('Sahip Yardımcısı çalıştırılıyor...');
  try {
    const data = await requestAdvanced('/api/owner-helper/run', { method: 'POST', timeout: 12000 });
    writeAdvancedOutput(`Admin Jarvis başlatma isteği gönderildi. Kod: ${data.code ?? '-'}`);
  } catch (err) {
    writeAdvancedOutput(`Sahip Yardımcısı çalışmadı: ${err.message || err}`);
  }
}

async function undoLastRollback() {
  writeAdvancedOutput('Son geri alma çalışıyor...');
  try {
    const data = await requestAdvanced('/api/rollback/undo', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({}),
      timeout: 12000,
    });
    writeAdvancedOutput(`Geri alma sonucu: ${data.success ? 'başarılı' : 'başarısız'}\n${JSON.stringify(data.result || data.entry || data, null, 2)}`);
    await loadAdvancedBrainStatus();
  } catch (err) {
    writeAdvancedOutput(`Geri alma çalışmadı: ${err.message || err}`);
  }
}

async function buildNaturalAutomation(install = false) {
  const input = $('automation-natural-text');
  const text = (input?.value || '').trim();
  if (!text) {
    writeAdvancedOutput('Önce otomasyon cümleni yaz kanka.');
    return;
  }
  writeAdvancedOutput(install ? 'Otomasyon kuruluyor...' : 'Otomasyon planlanıyor...');
  try {
    const data = await requestAdvanced('/api/automation/build', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text, install }),
      timeout: 10000,
    });
    const profile = data.installed_profile || data.profile || {};
    const actions = (profile.on_start || data.profile?.on_start || []).map(action => action.type).join(', ') || 'aksiyon yok';
    writeAdvancedOutput([
      `${install ? 'Kuruldu' : 'Plan hazır'}: ${profile.name || data.summary}`,
      `Süreç: ${(profile.process_names || []).join(', ')}`,
      `Aksiyonlar: ${actions}`,
      `Güven: ${Math.round((data.confidence || 0) * 100)}%`,
    ].join('\n'));
    if (install) {
      showToast('✅', 'Doğal dil otomasyonu kuruldu');
      await loadAutomationProfiles();
      await loadControlCenter();
    }
  } catch (err) {
    writeAdvancedOutput(`Otomasyon hazırlanamadı: ${err.message || err}`);
  }
}

function steamInput() {
  const raw = ($('steam-app-name')?.value || '').trim();
  return /^\d+$/.test(raw) ? { appid: raw } : { name: raw };
}

async function openSteamGame() {
  const payload = steamInput();
  if (!payload.name && !payload.appid) return writeAdvancedOutput('Steam için oyun adı veya appid yaz.');
  writeAdvancedOutput('Steam açma isteği gönderiliyor...');
  try {
    const data = await requestAdvanced('/api/integrations/steam/open', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    writeAdvancedOutput(`Steam açma isteği gönderildi. AppID: ${data.appid}`);
  } catch (err) {
    writeAdvancedOutput(`Steam açılmadı: ${err.message || err}`);
  }
}

async function installSteamGame() {
  const payload = steamInput();
  if (!payload.name && !payload.appid) return writeAdvancedOutput('Steam için oyun adı veya appid yaz.');
  writeAdvancedOutput('Steam indirme isteği gönderiliyor...');
  try {
    const data = await requestAdvanced('/api/integrations/steam/install', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    writeAdvancedOutput(`Steam indirme isteği gönderildi. AppID: ${data.appid}`);
  } catch (err) {
    writeAdvancedOutput(`Steam indirme açılmadı: ${err.message || err}`);
  }
}

async function openSpotifySearch() {
  const query = ($('spotify-query')?.value || '').trim();
  if (!query) return writeAdvancedOutput('Spotify için arama yaz.');
  writeAdvancedOutput('Spotify araması açılıyor...');
  try {
    const data = await requestAdvanced('/api/integrations/spotify/open', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ query, background: true }),
    });
    writeAdvancedOutput(`Spotify araması açıldı: ${data.query}`);
  } catch (err) {
    writeAdvancedOutput(`Spotify açılamadı: ${err.message || err}`);
  }
}

async function runScreenPilotLoopFromUi() {
  const prompt = ($('automation-natural-text')?.value || $('chat-input')?.value || '').trim();
  if (!prompt) return writeAdvancedOutput('Ekran Pilotu döngüsü için komut yaz.');
  writeAdvancedOutput('Ekran Pilotu 4.5 saniyelik döngüyle ekranı analiz ediyor...');
  try {
    const data = await requestAdvanced('/api/screen-pilot/loop', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ prompt, cycles: 3, interval_sec: 4.5, execute: true }),
      timeout: 90000,
    });
    const last = (data.results || []).slice(-1)[0] || {};
    writeAdvancedOutput([
      `Döngü tamamlandı: ${data.cycles_completed}/${data.cycles_requested}`,
      `Sahip Modu: ${data.owner_mode ? 'açık' : 'kapalı'}`,
      `Son yanıt: ${last.answer || '-'}`,
      `Uygulanan aksiyon: ${(last.executed || []).length}`,
    ].join('\n'));
  } catch (err) {
    writeAdvancedOutput(`Ekran Pilotu döngüsü çalışmadı: ${err.message || err}`);
  }
}

function writeUltimateOutput(content, html = false) {
  const output = $('ultimate-tools-output') || $('control-center-output');
  if (!output) return;
  if (html) output.innerHTML = content;
  else output.textContent = content;
}

async function loadPcHealth() {
  const status = $('ultimate-tools-status');
  if (status) status.textContent = 'PC sağlık skoru hesaplanıyor...';
  try {
    const data = await requestAdvanced('/api/pc/health', { timeout: 12000 });
    const recs = data.recommendations || [];
    if (status) status.innerHTML = `<strong>PC Sağlık: ${esc(data.score)}/100</strong> · ${esc(data.status || '')}`;
    writeUltimateOutput([
      data.summary || '',
      `CPU: ${data.metrics?.cpu_percent ?? '-'}% · RAM: ${data.metrics?.ram_percent ?? '-'}% · Boş disk: ${data.metrics?.disk?.free_gb ?? '-'} GB`,
      recs.length ? 'Öneriler:' : 'Kritik öneri yok.',
      ...recs.slice(0, 6).map(item => `- ${item.title}: ${item.action}`)
    ].join('\n'));
  } catch (err) {
    writeUltimateOutput(`PC sağlık okunamadı: ${err.message || err}`);
  }
}

async function scanSmartFiles() {
  writeUltimateOutput('Dosya temizleyici tarıyor...');
  try {
    const data = await requestAdvanced('/api/files/cleaner/scan?limit=12&duplicates=true', { timeout: 20000 });
    const files = data.large_or_risky || [];
    const dupes = data.duplicates || [];
    writeUltimateOutput([
      `Kök: ${data.root}`,
      `Taranan: ${data.scanned} · Temp: ${data.temp?.size_mb ?? 0} MB`,
      files.length ? 'Büyük/riskli adaylar:' : 'Büyük aday bulunmadı.',
      ...files.slice(0, 8).map(file => `- ${file.size_mb} MB · ${file.name} · ${file.reasons?.join(', ')}`),
      dupes.length ? `Yinelenen grup: ${dupes.length}` : 'Yinelenen dosya bulunmadı.'
    ].join('\n'));
  } catch (err) {
    writeUltimateOutput(`Dosya taraması çalışmadı: ${err.message || err}`);
  }
}

async function dryCleanTemp() {
  writeUltimateOutput('Temp temizliği simüle ediliyor...');
  try {
    const data = await requestAdvanced('/api/files/cleaner/temp', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ dry_run: true, max_files: 500 }),
      timeout: 15000,
    });
    writeUltimateOutput(`Simülasyon: ${data.freed_mb} MB temizlenebilir · ${data.deleted?.length || 0} dosya.`);
  } catch (err) {
    writeUltimateOutput(`Temp simülasyonu çalışmadı: ${err.message || err}`);
  }
}

async function scanStartupItems() {
  writeUltimateOutput('Başlangıç uygulamaları okunuyor...');
  try {
    const data = await requestAdvanced('/api/startup/items', { timeout: 12000 });
    const items = data.items || [];
    const suggest = data.summary?.suggest_disable || [];
    writeUltimateOutput([
      `Toplam: ${data.summary?.total ?? items.length} · Aktif: ${data.summary?.enabled ?? '-'} · Yüksek etki: ${data.summary?.high_impact ?? 0}`,
      suggest.length ? 'Kapatmaya aday yüksek etki:' : 'Yüksek etki aday yok.',
      ...suggest.slice(0, 8).map(item => `- ${item.name} · ${item.impact} · ${item.source}`)
    ].join('\n'));
  } catch (err) {
    writeUltimateOutput(`Başlangıç uygulamaları okunamadı: ${err.message || err}`);
  }
}

async function scanProcessMap() {
  writeUltimateOutput('Süreç bağımlılık haritası çıkarılıyor...');
  try {
    const data = await requestAdvanced('/api/process/dependency-map?limit=140', { timeout: 12000 });
    const groups = data.groups || [];
    writeUltimateOutput([
      `Gruplar: ${groups.length}`,
      ...groups.slice(0, 10).map(group => `- ${group.group}: ${group.count} süreç · ${group.memory_mb} MB`)
    ].join('\n'));
  } catch (err) {
    writeUltimateOutput(`Süreç haritası çalışmadı: ${err.message || err}`);
  }
}

async function scanFrozenApps() {
  writeUltimateOutput('Donmuş pencere taranıyor...');
  try {
    const data = await requestAdvanced('/api/freeze/scan', { timeout: 12000 });
    const items = data.items || [];
    writeUltimateOutput(items.length
      ? [`Donmuş pencere: ${items.length}`, ...items.map(item => `- ${item.name} (${item.pid}) · ${item.title}`)].join('\n')
      : 'Donmuş pencere algılanmadı.');
  } catch (err) {
    writeUltimateOutput(`Donma taraması çalışmadı: ${err.message || err}`);
  }
}

async function indexKnowledgeBase() {
  writeUltimateOutput('Bilgi kasası indeksleniyor...');
  try {
    const data = await requestAdvanced('/api/knowledge/index', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ reset: false }),
      timeout: 30000,
    });
    writeUltimateOutput(`Bilgi kasası hazır: ${data.indexed_files} dosya · güncellenen ${data.added_or_updated}.`);
  } catch (err) {
    writeUltimateOutput(`Bilgi kasası indekslenemedi: ${err.message || err}`);
  }
}

async function queryKnowledgeBase() {
  const question = ($('knowledge-question')?.value || '').trim();
  if (!question) return writeUltimateOutput('Bilgi kasasına sorulacak metni yaz.');
  writeUltimateOutput('Bilgi kasasında aranıyor...');
  try {
    const data = await requestAdvanced('/api/knowledge/query', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question, limit: 6 }),
      timeout: 12000,
    });
    writeUltimateOutput([
      data.answer,
      ...(data.hits || []).map(hit => `- ${hit.name} · skor ${hit.score}\n  ${hit.preview}`)
    ].join('\n'));
  } catch (err) {
    writeUltimateOutput(`Bilgi kasası araması çalışmadı: ${err.message || err}`);
  }
}

async function runBrowserTask(dryRun = true) {
  const text = ($('browser-task-text')?.value || '').trim();
  if (!text) return writeUltimateOutput('Tarayıcı görevi için komut yaz.');
  writeUltimateOutput(dryRun ? 'Tarayıcı görevi simüle ediliyor...' : 'Tarayıcı görevi çalıştırılıyor...');
  try {
    const data = await requestAdvanced('/api/browser-task/run', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text, dry_run: dryRun, background: true }),
      timeout: 12000,
    });
    writeUltimateOutput(`${dryRun ? 'Simülasyon' : 'Çalıştı'}: ${data.action?.url || data.message || '-'}`);
  } catch (err) {
    writeUltimateOutput(`Tarayıcı görevi çalışmadı: ${err.message || err}`);
  }
}

async function planTaskChain() {
  const text = ($('task-chain-text')?.value || '').trim();
  if (!text) return writeUltimateOutput('Görev zinciri için komut yaz.');
  writeUltimateOutput('Görev zinciri planlanıyor...');
  try {
    const data = await requestAdvanced('/api/task-chain/plan', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text }),
      timeout: 12000,
    });
    writeUltimateOutput([`Plan: ${data.steps?.length || 0} adım`, ...(data.steps || []).map(step => `- ${step.title} · ${step.endpoint}`)].join('\n'));
  } catch (err) {
    writeUltimateOutput(`Görev zinciri planlanamadı: ${err.message || err}`);
  }
}

async function simulateTaskChain() {
  const text = ($('task-chain-text')?.value || '').trim();
  if (!text) return writeUltimateOutput('Görev zinciri için komut yaz.');
  writeUltimateOutput('Görev zinciri simüle ediliyor...');
  try {
    const data = await requestAdvanced('/api/task-chain/simulate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text }),
      timeout: 12000,
    });
    writeUltimateOutput((data.results || []).map(item => `- ${item.step}: ${item.message}`).join('\n'));
  } catch (err) {
    writeUltimateOutput(`Görev zinciri simülasyonu çalışmadı: ${err.message || err}`);
  }
}

async function loadPlugins() {
  writeUltimateOutput('Eklenti kaydı okunuyor...');
  try {
    const data = await requestAdvanced('/api/plugins', { timeout: 8000 });
    writeUltimateOutput((data.plugins || []).map(plugin => `- ${plugin.enabled ? 'AÇIK' : 'KAPALI'} · ${plugin.name}: ${plugin.description}`).join('\n'));
  } catch (err) {
    writeUltimateOutput(`Eklenti kaydı okunamadı: ${err.message || err}`);
  }
}

async function installAutomationTemplate(templateId) {
  const output = $('control-center-output');
  if (output) output.textContent = 'Şablon kuruluyor...';
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/automation/templates/${encodeURIComponent(templateId)}/install`, { method: 'POST', timeout: 5000 });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok || data.success === false) throw new Error(data.detail || data.error || `HTTP ${resp.status}`);
    showToast('✅', 'Otomasyon şablonu kuruldu');
    if (output) output.textContent = `${data.profile?.name || data.rule?.name || templateId} kuruldu.`;
    await loadAutomationProfiles();
    await loadAutomationRules();
    await loadControlCenter();
  } catch (err) {
    if (output) output.textContent = `Şablon kurulamadı: ${err.message || err}`;
    showToast('⚠️', 'Şablon kurulamadı');
  }
}

async function runFullSelfTest() {
  const output = $('control-center-output');
  if (output) output.textContent = 'Öz test çalışıyor...';
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/self-test/full`, { timeout: 10000 });
    const data = await resp.json();
    const tests = data.tests || [];
    if (output) output.innerHTML = tests.map(test => `${test.success ? 'TAMAM' : 'HATA'} · ${esc(test.name)}`).join('<br>');
    showToast(data.success ? '✅' : '⚠️', `Öz test: ${data.passed}/${data.total}`);
  } catch (err) {
    if (output) output.textContent = `Öz test çalışmadı: ${err.message || err}`;
  }
}

async function loadFileInsights() {
  const output = $('control-center-output');
  if (output) output.textContent = 'Dosya analizi yapılıyor...';
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/files/insights?limit=8`, { timeout: 12000 });
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.detail || `HTTP ${resp.status}`);
    const files = data.large_files || [];
    if (output) output.innerHTML = files.length
      ? files.map(file => `${esc(file.size_mb)} MB · ${esc(file.name)}`).join('<br>')
      : `${esc(data.root || '')} içinde büyük dosya bulunmadı.`;
  } catch (err) {
    if (output) output.textContent = `Dosya analizi çalışmadı: ${err.message || err}`;
  }
}

async function startMobilePairing(outputId = 'control-center-output') {
  const output = $(outputId) || $('control-center-output');
  if (output) output.textContent = 'Mobil eşleşme PIN hazırlanıyor...';
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/devices/pair/start`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ label: 'JARWIS Mobil Eşlikçi', host: linkBase() }),
      timeout: 5000,
    });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok || data.success === false) throw new Error(data.detail || data.error || `HTTP ${resp.status}`);
    if (output) {
      const qrHtml = data.qr_image
        ? `<img class="mobile-pair-qr" src="${esc(data.qr_image)}" alt="JARWIS mobil eşleşme QR" />`
        : `<code>${esc(JSON.stringify(data.qr_payload || {}))}</code>`;
      output.innerHTML = [
        qrHtml,
        `Mobil URL: <strong>${esc(data.mobile_url || `${linkBase()}/mobile`)}</strong>`,
        `Eşleşme kodu: <strong>${esc(data.pairing_id || '')}</strong>`,
        `PIN: <strong>${esc(data.pin || '')}</strong>`,
        'PIN 5 dakika geçerli. Telefondaki QR butonuyla okutunca URL, PIN ve kayıtlı AI anahtarı otomatik dolar.'
      ].join('<br>');
    }
    showToast('📱', 'Mobil eşleşme PIN üretildi');
  } catch (err) {
    if (output) output.textContent = `Mobil PIN üretilemedi: ${err.message || err}`;
    showToast('⚠️', 'Mobil PIN üretilemedi');
  }
}

function renderTelegramStatus(data) {
  const out = $('telegram-status-output');
  const enabledEl = $('tg-enabled');
  const notifyEl = $('tg-notify-startup');
  const tokenEl = $('tg-bot-token');
  if (enabledEl && typeof data.enabled === 'boolean') enabledEl.checked = data.enabled;
  if (notifyEl && typeof data.notify_on_startup === 'boolean') notifyEl.checked = data.notify_on_startup;
  if (tokenEl && !tokenEl.value && data.token_saved) tokenEl.placeholder = 'Kayıtlı token mevcut (değiştirmek için yenisini yaz)';
  if (!out) return;
  const lines = [];
  const stateLabel = data.running ? `🟢 Çalışıyor (${data.bot_username ? '@' + esc(data.bot_username) : 'bağlı'})` : (data.enabled ? '🟡 Başlatılıyor / Beklemede' : '⚪ Kapalı');
  lines.push(`Durum: <strong>${stateLabel}</strong>`);
  if (data.pair_code) {
    lines.push(`Eşleştirme Kodu: <strong>${esc(data.pair_code)}</strong> (Telegram'da <code>/pair ${esc(data.pair_code)}</code> yaz)`);
  }
  const paired = data.paired_chats || {};
  const chatIds = data.allowed_chat_ids || [];
  if (chatIds.length) {
    const items = chatIds.map(cid => {
      const info = paired[cid] || {};
      const label = info.username ? `@${esc(info.username)}` : (info.first_name ? esc(info.first_name) : esc(cid));
      return `${label} (<code>${esc(cid)}</code>) <button type="button" class="small-btn" onclick="unpairTelegramChat('${esc(cid)}')">Kaldır</button>`;
    });
    lines.push(`Yetkili Sohbetler:<br>${items.join('<br>')}`);
  } else {
    lines.push('Henüz eşleştirilmiş Telegram sohbeti yok.');
  }
  if (data.last_error) {
    lines.push(`<span style="color:#f87171;">Son hata: ${esc(data.last_error)}</span>`);
  }
  out.innerHTML = lines.join('<br>');
}

async function loadTelegramStatus() {
  const out = $('telegram-status-output');
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/integrations/telegram/status`, { timeout: 5000 });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok || data.success === false) throw new Error(data.error || `HTTP ${resp.status}`);
    renderTelegramStatus(data);
  } catch (err) {
    if (out) out.textContent = `Telegram durumu alınamadı: ${err.message || err}`;
  }
}

async function saveTelegramConfig() {
  const tokenVal = ($('tg-bot-token')?.value || '').trim();
  const enabled = !!$('tg-enabled')?.checked;
  const notifyStartup = !!$('tg-notify-startup')?.checked;
  const payload = { enabled, notify_on_startup: notifyStartup };
  if (tokenVal) payload.token = tokenVal;
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/integrations/telegram/config`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      timeout: 8000,
    });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok || data.success === false) throw new Error(data.error || `HTTP ${resp.status}`);
    if (tokenVal && $('tg-bot-token')) $('tg-bot-token').value = '';
    renderTelegramStatus(data);
    showToast('✅', 'Telegram ayarları kaydedildi');
  } catch (err) {
    showToast('⚠️', `Telegram kaydedilemedi: ${err.message || err}`);
  }
}

async function generateTelegramPairCode() {
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/integrations/telegram/pair`, { method: 'POST', timeout: 5000 });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok || data.success === false) throw new Error(data.error || `HTTP ${resp.status}`);
    renderTelegramStatus(data);
    showToast('🔑', `Telegram kodu: ${data.pair_code}`);
  } catch (err) {
    showToast('⚠️', `Kod üretilemedi: ${err.message || err}`);
  }
}

async function unpairTelegramChat(chatId) {
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/integrations/telegram/unpair`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ chat_id: chatId }),
      timeout: 5000,
    });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok || data.success === false) throw new Error(data.error || `HTTP ${resp.status}`);
    renderTelegramStatus(data);
    showToast('🔓', 'Telegram sohbeti kaldırıldı');
  } catch (err) {
    showToast('⚠️', `Kaldırılamadı: ${err.message || err}`);
  }
}

if (typeof window !== 'undefined') {
  window.addEventListener('DOMContentLoaded', () => { setTimeout(loadTelegramStatus, 800); });
}

async function loadMobileDevices(outputId = 'control-center-output') {
  const output = $(outputId) || $('control-center-output');
  if (output) output.textContent = 'Mobil cihazlar okunuyor...';
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/devices`, { timeout: 5000 });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok || data.success === false) throw new Error(data.detail || data.error || `HTTP ${resp.status}`);
    State.mobileDevices = data.devices || [];
    if (output) {
      output.innerHTML = State.mobileDevices.length
        ? State.mobileDevices.map(device => `${esc(device.name || device.id)} · ${esc(device.platform || 'mobile')} · ${device.enabled ? 'aktif' : 'pasif'}`).join('<br>')
        : 'Henüz eşleşmiş mobil cihaz yok.';
    }
  } catch (err) {
    if (output) output.textContent = `Mobil cihazlar okunamadı: ${err.message || err}`;
  }
}

async function forceChatSync(outputId = 'control-center-output') {
  const output = $(outputId) || $('control-center-output');
  if (output) output.textContent = 'Sohbet geçmişi senkronlanıyor...';
  try {
    await syncChatHistoryToLink();
    await pullRemoteChatHistory(true);
    if (output) output.textContent = 'Sohbet geçmişi PC ve mobil köprüye yazıldı.';
    showToast('💬', 'Sohbet senkronlandı');
  } catch (err) {
    if (output) output.textContent = `Sohbet senkronlanamadı: ${err.message || err}`;
    showToast('⚠️', 'Sohbet senkronlanamadı');
  }
}

function openMobileCompanion() {
  window.open(`${linkBase()}/mobile`, '_blank', 'noopener,noreferrer');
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
        { type: 'optimize_game_mode' }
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
  const priority = Math.max(1, Math.min(Number($('auto-priority')?.value || 5), 10));
  const lowBandwidth = provider === 'youtube' && !!$('auto-youtube-lite')?.checked;
  const processNames = target === 'custom' ? customProcesses : (AUTOMATION_TARGETS[target] || [target]);
  const actions = [];
  if (optimize) actions.push({ type: 'optimize_game_mode' });
  if (framegen) showConfigFeedback('Frame Gen otomatik başlatmaya eklenmedi; Steam/Lossless sadece manuel çalışır.', 'warn');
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
    showConfigFeedback('⚠️ En az bir aksiyon seç: performans modu, müzik, alarm, URL veya bildirim.', 'error');
    return;
  }

  const profile = {
    id: `ui-${target.toLowerCase().replace(/[^a-z0-9]+/g, '-')}-${Date.now()}`,
    name: `${target === 'custom' ? customProcesses[0] : target} otomasyonu${query ? ` - ${query}` : ''}`,
    enabled: true,
    priority,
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
  if (!jarwisConfirm('Bu otomasyon silinsin mi?', { ownerMessage: 'Sahip Modu: otomasyon silme onayı atlandı.' })) return;
  try {
    const resp = await fetch(`${linkBase()}/api/automation/profile/${encodeURIComponent(profileId)}`, { method: 'DELETE' });
    const data = await resp.json();
    showToast(data.success ? '✅' : '⚠️', data.success ? 'Otomasyon silindi' : 'Otomasyon bulunamadı');
    await loadAutomationProfiles();
  } catch {
    showToast('⚠️', 'Otomasyon silinemedi');
  }
}

async function loadAutomationRules() {
  if (!State.linkOnline) return;
  const list = $('automation-rule-list');
  const warningsEl = $('automation-conflict-warnings');
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/automation/rules`, { timeout: 3500 });
    if (!resp.ok) return;
    const data = await resp.json();
    const rules = data.rules || [];
    const warnings = data.conflict_warnings || [];
    if (warningsEl) {
      warningsEl.innerHTML = warnings.length
        ? warnings.map(w => `⚠ ${esc((w.rules || []).join(' ↔ '))} · kazanan: <strong>${esc(w.winner || '')}</strong>`).join('<br>')
        : 'Çakışma uyarısı yok.';
    }
    if (list) {
      list.innerHTML = rules.slice().reverse().slice(0, 8).map(rule => {
        const id = encodeURIComponent(String(rule.id || ''));
        return `
          <div class="automation-profile-item">
            <div class="automation-profile-main">
              <div class="automation-profile-name">${esc(rule.name || rule.id || 'Kural')} · P${esc(rule.priority || 5)}</div>
              <div class="automation-profile-process">${esc(rule.when?.type || 'trigger')} · ${(rule.actions || []).length} aksiyon</div>
            </div>
            <button class="automation-mini-btn" type="button" onclick="simulateAutomationRule('${id}')">Sim</button>
          </div>
        `;
      }).join('');
    }
  } catch {}
}

async function simulateAutomationRule(ruleId) {
  ruleId = decodeURIComponent(ruleId);
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/automation/rule/${encodeURIComponent(ruleId)}/simulate`, { method: 'POST', timeout: 5000 });
    const data = await resp.json();
    const steps = data.steps || [];
    const lines = steps.map((step, index) => `Adım ${index + 1}: ${step.message || step.type || 'aksiyon'} ✓`).join('\n');
    const output = $('automation-conflict-warnings') || $('control-center-output');
    if (output) output.textContent = lines || 'Simülasyon sonucu yok.';
    showToast('🧪', 'Simülasyon sonucu panele yazıldı.');
    await loadActivityLog('all');
  } catch (err) {
    showToast('⚠️', `Simülasyon çalışmadı: ${err.message || err}`);
  }
}

async function loadAutomationTemplateLibrary() {
  const output = $('automation-conflict-warnings') || $('control-center-output');
  if (output) output.textContent = 'Şablon kütüphanesi yükleniyor...';
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/automation/templates`, { timeout: 4000 });
    const data = await resp.json();
    const templates = data.templates || [];
    if (output) {
      output.innerHTML = templates.map(tpl => `
        <div class="automation-template-item">
          <div>
            <strong>${esc(tpl.title || tpl.id)}</strong>
            <span>${esc(tpl.description || '')}</span>
          </div>
          <button type="button" class="automation-mini-btn" onclick="installAutomationTemplate('${esc(tpl.id)}')">Ekle</button>
        </div>
      `).join('');
    }
  } catch (err) {
    if (output) output.textContent = `Şablon kütüphanesi açılamadı: ${err.message || err}`;
  }
}

function onProviderChange(preferredModel) {
  const previousProvider = State.provider;
  const currentBaseInput = $('cfg-api-base');
  const currentBase = currentBaseInput?.value.trim() || '';
  if (previousProvider === 'local' && currentBase) State.localApiBaseUrl = currentBase;
  else if (previousProvider !== 'gemini' && previousProvider !== 'anthropic' && currentBase) State.apiBaseUrl = currentBase;

  const p = $('cfg-provider').value;
  State.provider = p;
  const modelSel = $('cfg-model');
  modelSel.innerHTML = '';
  const customGroup = $('cfg-custom-model-group');
  const apiBaseGroup = $('cfg-api-base-group');
  const models = {
    gemini: [
      [GEMINI_AUTO_MODEL, 'Akıllı Gemini modu (otomatik)'],
      ['gemini-3.1-flash-lite', 'Manuel · Gemini 3.1 Flash Lite'],
      ['gemini-3.5-flash', 'Manuel · Gemini 3.5 Flash'],
      ['gemini-3.5-flash-preview', 'Manuel · Gemini 3.5 Flash Preview'],
      ['gemini-3.1-pro', 'Manuel · Gemini 3.1 Pro'],
      ['gemini-3.1-pro-preview', 'Manuel · Gemini 3.1 Pro Preview'],
      ['gemini-3-flash', 'Manuel · Gemini 3 Flash'],
      ['gemini-3-flash-preview', 'Manuel · Gemini 3 Flash Preview'],
      ['gemini-2.5-flash', 'Manuel · Gemini 2.5 Flash'],
      ['gemini-2.5-pro', 'Manuel · Gemini 2.5 Pro'],
      ['gemini-2.0-flash', 'Manuel · Gemini 2.0 Flash']
    ],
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
    custom:     [['custom-model','Özel OpenAI uyumlu']],
    local:      [['local-model','Yerel model (model ID aşağıya yazılabilir)']]
  };
  (models[p]||[]).forEach(([v,l]) => {
    const o = document.createElement('option');
    o.value = v; o.textContent = l;
    modelSel.appendChild(o);
  });
  const wanted = normalizeStoredModel(preferredModel || State.model);
  if ([...modelSel.options].some(o => o.value === wanted)) modelSel.value = wanted;
  State.model = modelSel.value;
  if (p === 'gemini') {
    State.customModel = '';
    if ($('cfg-custom-model')) $('cfg-custom-model').value = '';
  }
  if (customGroup) customGroup.style.display = p === 'gemini' ? 'none' : '';
  if (apiBaseGroup) apiBaseGroup.style.display = p === 'gemini' ? 'none' : '';
  const apiKeyGroup = $('cfg-api-key-group');
  if (apiKeyGroup) apiKeyGroup.style.display = p === 'local' ? 'none' : '';
  const customModelLabel = document.querySelector('label[for="cfg-custom-model"]');
  if (customModelLabel) customModelLabel.textContent = p === 'local' ? 'Yerel Model ID (isteğe bağlı)' : 'Özel Model ID';
  if ($('cfg-custom-model')) {
    $('cfg-custom-model').placeholder = p === 'local'
      ? 'Örn: Qwen model adı veya llama-server model ID'
      : 'Listede yoksa model adını yaz';
  }
  const apiBaseLabel = document.querySelector('label[for="cfg-api-base"]');
  if (apiBaseLabel) apiBaseLabel.textContent = p === 'local' ? 'Yerel API adresi' : 'OpenAI uyumlu temel URL';
  if ($('cfg-api-base')) {
    $('cfg-api-base').placeholder = providerPlaceholder(p);
    $('cfg-api-base').value = p === 'local' ? State.localApiBaseUrl : State.apiBaseUrl;
  }
  const apiBaseNote = $('cfg-api-base-note');
  if (apiBaseNote) apiBaseNote.textContent = p === 'local'
    ? 'Yerel model sunucusunun OpenAI uyumlu API adresini gir.'
    : 'OpenAI uyumlu API adresi.';
  lsSet('jrw_model', State.model);
  lsSet('jrw_custom_model', State.customModel);
  updateModelBadge();
}

async function testConnection() {
  if (await pingLink()) {
    setLinkStatus(true);
    globeLoadAttempts = 0;
    loadGlobeVideo();
    connectTelemetry();
    if (State.provider === 'local') {
      try {
        const response = await fetchWithTimeout(localModelsEndpoint(), { timeout: 3000 });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const payload = await response.json();
        const model = payload?.data?.[0]?.id || payload?.models?.[0]?.id || payload?.models?.[0]?.model;
        if (model && (!State.customModel || State.customModel === 'local-model')) {
          State.customModel = String(model);
          $('cfg-custom-model').value = State.customModel;
          lsSet('jrw_custom_model', State.customModel);
          await persistConfigToLink();
        }
        showConfigFeedback(`✅ Yerel AI sunucusu hazır.${model ? ` Model: ${model}` : ''}`, 'ok');
      } catch (err) {
        showConfigFeedback(`⚠️ JARWIS yerel çekirdeğe bağlı; yerel AI sunucusu yanıt vermiyor. Adresi ve sunucunun açık olduğunu kontrol et. ${err.message || ''}`, 'error');
      }
    } else {
      showConfigFeedback('✅ Yerel sistem bağlantısı hazır.', 'ok');
    }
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
  $('model-badge').textContent = State.provider === 'gemini' && activeModel() === GEMINI_AUTO_MODEL
    ? 'Akıllı Gemini'
    : (selected || activeModel() || 'JARWIS AI');
}

function activeModel() {
  const custom = (State.customModel || '').trim();
  if (State.provider === 'gemini') return State.model || GEMINI_AUTO_MODEL;
  if (State.provider === 'custom' && custom) return custom;
  if (State.provider === 'local' && custom) return custom;
  if (custom && /^[A-Za-z0-9._:/@-]+$/.test(custom)) return custom;
  return State.model || $('cfg-model')?.value || '';
}

function normalizeStoredModel(model) {
  const aliases = {
    '': GEMINI_AUTO_MODEL,
    'auto': GEMINI_AUTO_MODEL,
    'gemini-auto': GEMINI_AUTO_MODEL,
    'auto-smart': GEMINI_AUTO_MODEL,
    'gemini-3.0-flash': 'gemini-3-flash',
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
  if (State.provider === 'gemini') {
    State.model = GEMINI_AUTO_MODEL;
    State.customModel = '';
    modelSel.value = GEMINI_AUTO_MODEL;
    lsSet('jrw_model', State.model);
    lsSet('jrw_custom_model', '');
    return;
  }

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
    custom: 'https://provider.example.com/v1',
    local: ''
  };
  return map[provider] || '';
}

function providerEndpoint(provider) {
  const configuredBase = provider === 'local' ? State.localApiBaseUrl : State.apiBaseUrl;
  let rawBase = (configuredBase || providerPlaceholder(provider) || '').trim().replace(/\/$/, '');
  if (!rawBase) throw new Error(provider === 'local' ? 'Yerel API adresini gir.' : 'OpenAI uyumlu temel URL eksik.');
  if (rawBase.endsWith('/chat/completions')) return rawBase;
  if (provider === 'local' && !/\/v\d+$/i.test(rawBase)) rawBase += '/v1';
  return rawBase + '/chat/completions';
}

function normalizeLocalApiBase(value) {
  let base = String(value || '').trim().replace(/\/+$/, '');
  if (base.toLowerCase().endsWith('/chat/completions')) base = base.slice(0, -'/chat/completions'.length).replace(/\/+$/, '');
  if (base && !/\/v\d+$/i.test(base)) base += '/v1';
  return base;
}

function localModelsEndpoint() {
  let rawBase = String(State.localApiBaseUrl || '').trim().replace(/\/+$/, '');
  if (!rawBase) throw new Error('Yerel API adresini gir.');
  if (rawBase.endsWith('/models')) return rawBase;
  if (rawBase.endsWith('/chat/completions')) return rawBase.replace(/\/chat\/completions$/, '/models');
  if (!/\/v\d+$/i.test(rawBase)) rawBase += '/v1';
  return rawBase + '/models';
}

// ─── Telemetry WebSocket ──────────────────────────────────────────────────────
function connectTelemetry() {
  State.telemetrySeq += 1;
  const seq = State.telemetrySeq;
  if (State.telemetryWs) {
    try { State.telemetryWs.onclose = null; State.telemetryWs.close(); } catch {}
  }
  const wsUrl = linkBase().replace(/^http/, 'ws') + '/ws/telemetry';
  ensureTelemetryFallback();
  try {
    const ws = new WebSocket(wsUrl);
    ws.onopen = () => {
      if (seq !== State.telemetrySeq) return;
      setLinkStatus(true);
      _uiLog('H6', 'ws open', {});
    };
    ws.onmessage = (e) => {
      if (seq !== State.telemetrySeq) return;
      try {
        const data = JSON.parse(e.data);
        if (Number.isFinite(Number(data?.ram_percent))) {
          State.telemetryLastReceivedAt = Date.now();
          updateTelemetryUI(data);
        }
      } catch {}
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

function ensureTelemetryFallback() {
  if (State.telemetryFallbackTimer) return;
  State.telemetryFallbackTimer = setInterval(async () => {
    if (!State.linkOnline || State.telemetryFetchInFlight) return;
    if (State.telemetryLastReceivedAt && Date.now() - State.telemetryLastReceivedAt < 10000) return;
    State.telemetryFetchInFlight = true;
    try {
      const response = await fetchWithTimeout(`${linkBase()}/api/system/status`, { timeout: 5000 });
      if (!response.ok) return;
      const data = await response.json();
      if (!Number.isFinite(Number(data?.ram_percent))) return;
      State.telemetryLastReceivedAt = Date.now();
      updateTelemetryUI(data);
    } catch {} finally {
      State.telemetryFetchInFlight = false;
    }
  }, 5000);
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
  if (State.voiceActive) return;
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
  const value = Number(pct);
  if (!Number.isFinite(value)) return;
  el.style.width = Math.max(0, Math.min(value, 100)) + '%';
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
  if (options.voice) message.voice = options.voice;
  State.messages.push(message);
  appendUserMessage(message, options.displayText || text);
  persistActiveChat();
}

function appendUserMessage(message, displayText) {
  const text = displayText || message.content;
  const row = document.createElement('div');
  row.className = 'msg-row msg-row--user';
  row.oncontextmenu = (event) => savePromptFromMessage(event, message.content);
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
  row.oncontextmenu = (event) => savePromptFromMessage(event, clean);
  row.innerHTML = `<div class="msg-avatar">✨</div><div class="msg-bubble msg-bubble--ai">${renderMarkdown(clean)}<span class="msg-time">${messageTime(message)}</span></div>`;
  $('chat-container').appendChild(row);
}

function addBotMessage(text, source = 'system') {
  const bubble = addAiMessage(text || '');
  recordAssistantMessage(text || '', source);
  return bubble;
}

function addStructuredAssistantCard(html, textFallback, source = 'system') {
  hideWelcome();
  const row = document.createElement('div');
  row.className = 'msg-row';
  row.innerHTML = `<div class="msg-avatar">✨</div><div class="msg-bubble msg-bubble--ai">${html}<span class="msg-time">${now()}</span></div>`;
  $('chat-container').appendChild(row);
  recordAssistantMessage(textFallback || 'Structured JARWIS card', source);
  scrollBottom();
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

function voiceContextPrompt(voice) {
  if (!voice || typeof voice !== 'object') return '';
  return [
    '',
    `[VOICE_CONTEXT: mood=${voice.mood || 'neutral'}; label=${voice.label || 'Nötr'}; confidence=${voice.confidence ?? 0}; tone_instruction="${voice.tone_instruction || 'Dengeli, net ve kısa yanıt ver.'}"]`,
  ].join('\n');
}

async function processMessage(text, context = {}) {
  if (await handleLocalUtilityMessage(text)) {
    return;
  }
  if (/(https?:\/\/\S+|\b[a-z0-9-]+\.(com|net|org|io|tv|xyz|gg|me|co|com\.tr)\b)/i.test(text) && !/\b(kodu|kodla|analiz|açıklama|nedir|nasıl)\b/i.test(text)) {
    try {
      const data = await requestAdvanced('/api/browser-task/run', {
        method: 'POST',
        body: JSON.stringify({ text, background: false, dry_run: false }),
      });
      const url = data?.action?.url || data?.data?.action?.url || text;
      addAssistantMessage(`Tarayıcıda açılıyor efendim: ${url}`);
      return;
    } catch (_err) {
      // fallback to normal flow
    }
  }
  if (isSlownessQuestion(text)) {
    await diagnoseSlowness(false);
    return;
  }
  if (shouldUseScreenPilot(text)) {
    const appMatch = text.match(/\b(opera\s*gx|opera|chrome|google\s*chrome|edge|discord|steam|whatsapp|spotify|chatgpt|youtube|google)\b/i);
    if (appMatch) {
      const browserTask = /\b(youtube|google)\b/i.test(appMatch[1]) && /(bul|ara|aç|ac|oynat|çal|cal|izle|dinle)/i.test(text);
      const browserRequested = /\b(tarayıcıdan|tarayicidan|tarayıcı|tarayici|browser)\b/i.test(text);
      const browserSequence = browserRequested || /\b(youtube|google)\b/i.test(text);
      // Browser workflows must be executed by Screen Pilot in order. Opening an
      // inferred app here could fail early (for example, “browserdan X aç” has
      // no explicit app name) and prevent the ordered task from ever running.
      if (!browserSequence && !browserTask) {
        const appName = appMatch[1].replace(/google\s+chrome/i, 'Chrome');
        try {
          const openResp = await fetchWithTimeout(`${linkBase()}/api/integrations/open-app`, {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ name: appName }), timeout: 12000
          });
          const openData = await openResp.json().catch(() => ({}));
          if (!openResp.ok || openData.success === false) {
            addBotMessage(`Uygulama açılamadı: ${openData.error || openData.detail || 'bilinmeyen hata'}`, 'command_error');
            return;
          }
        } catch (err) {
          addBotMessage(`Uygulama açma bağlantısı başarısız: ${err.message || err}`, 'command_error');
          return;
        }
      }
    }
    await runScreenPilot(text);
    return;
  }
  if (!State.apiKey && State.provider !== 'local') {
    const message = 'API anahtarı eksik. Ayarlardan ekle.';
    const b = addAiMessage('');
    b.innerHTML = `⚠️ ${esc(message)}<span class="msg-time">${now()}</span>`;
    recordAssistantMessage(message, 'system');
    return;
  }

  State.generating = true;
  State.abortController = new AbortController();
  setGeneratingUI(true);

  const bubble = addAiMessage('', true);

  // Inject telemetry into prompt
  let systemWithTelemetry = State.provider === 'local'
    ? localRuntimeSystemPrompt(State.systemPrompt || DEFAULT_SYSTEM_PROMPT)
    : runtimeSystemPrompt(State.systemPrompt || DEFAULT_SYSTEM_PROMPT);
  systemWithTelemetry += voiceContextPrompt(context.voice);
  // Local inference is sensitive to prompt prefill latency. The full telemetry
  // endpoint can take several seconds and returns a large runtime snapshot, so
  // keep it out of ordinary local chat turns.
  if (State.provider !== 'local') {
    try {
      const tel = await fetchWithTimeout(`${linkBase()}/api/system/status`, { timeout: 5000 });
      if (tel.ok) {
        const td = await tel.json();
        systemWithTelemetry += `\n\n[SYSTEM_TELEMETRY: ${JSON.stringify(td)}]`;
      }
    } catch {}
  }
  let fullText = '';
  let errorText = '';
  const streamSpeaker = (!State.geminiLiveActive || !State.geminiLiveAudioOutputReady) && State.linkOnline
    ? createStreamingSpeaker()
    : null;
  const streamHooks = streamSpeaker ? { onTextUpdate: (partial) => streamSpeaker.push(partial) } : {};

  try {
    if (State.provider === 'gemini') {
      fullText = await streamGemini(text, systemWithTelemetry, bubble, streamHooks);
    } else if (State.provider === 'anthropic') {
      fullText = await streamAnthropic(text, systemWithTelemetry, bubble, streamHooks);
    } else {
      fullText = await streamOpenAICompatible(systemWithTelemetry, bubble, providerEndpoint(State.provider), buildOpenAIHistory(), streamHooks);
    }
  } catch (err) {
    streamSpeaker?.cancel();
    if (err.name !== 'AbortError') {
      errorText = `Hata: ${err.message}`;
      bubble.innerHTML = `❌ ${esc(errorText)}<span class="msg-time">${now()}</span>`;
    } else {
      errorText = 'İptal edildi.';
      bubble.innerHTML = `⏹ ${esc(errorText)}<span class="msg-time">${now()}</span>`;
    }
  }

  if (fullText) {
    const cmd = extractCommand(fullText);
    if (State.provider === 'local' && !cmd && localActionWasRequested(text) && localAnswerClaimsAction(fullText)) {
      fullText = 'Bu yanıtta çalıştırılabilir bir komut üretmediğim için bilgisayarda hiçbir işlem yapmadım. İsteği tamamlanmış gibi göstermeyeceğim.';
    }
    recordAssistantMessage(fullText, 'ai');
    if (cmd && State.provider === 'local') {
      const continuation = await runLocalTaskLoop(text, systemWithTelemetry, bubble, cmd);
      if (continuation && continuation !== fullText) {
        fullText = continuation;
        recordAssistantMessage(fullText, 'ai');
      }
    } else if (cmd) {
      await executeCommand(cmd, { userPrompt: text });
    }
    const clean = cleanAssistantText(fullText);
    bubble.innerHTML = renderFinalBubbleHtml(bubble, clean);
    if (cmd && context?.fromVoice) {
      speak('Teşekküre gerek yok.');
    } else if (streamSpeaker && !cmd) {
      streamSpeaker.finish(clean);
    } else {
      speak(voiceReplyText(clean));
    }
  } else if (errorText) {
    recordAssistantMessage(errorText, 'system');
  } else {
    errorText = 'Model boş yanıt verdi. API veya yerel model ayarlarını kontrol et.';
    bubble.innerHTML = `⚠️ ${esc(errorText)}<span class="msg-time">${now()}</span>`;
    recordAssistantMessage(errorText, 'system');
  }

  State.generating = false;
  setGeneratingUI(false);
  scrollBottom();
}

function localActionWasRequested(text) {
  const lower = String(text || '').toLowerCase();
  if (/\b(nasıl|how to|öner|anlat|açıkla|explain|ne yapmalıyım)\b/.test(lower)) return false;
  const actionWords = new Set([
    'yap', 'yapın', 'yapar', 'yapabilir', 'yapalım', 'hallet', 'halledin', 'halleder',
    'çöz', 'çözer', 'çözebilir', 'coz', 'cozer', 'cozebilir', 'uygula', 'uygular', 'uygulayın',
    'işle', 'isle', 'aç', 'açar', 'açabilir', 'açın', 'ac', 'acar', 'acabilir',
    'çalıştır', 'çalıştırır', 'çalıştırabilir', 'calistir', 'calistirir', 'calistirabilir',
    'başlat', 'başlatır', 'başlatabilir', 'baslat', 'baslatir', 'baslatabilir',
    'kapat', 'kapatır', 'kapatabilir', 'sil', 'siler', 'silebilir', 'temizle', 'temizler',
    'indir', 'indirir', 'indirebilir', 'kur', 'kurar', 'kurabilir', 'yükle', 'yükler', 'yükleyebilir',
    'oluştur', 'oluşturur', 'oluşturabilir', 'kaydet', 'kaydeder', 'kaydedebilir',
    'değiştir', 'değiştirir', 'değiştirebilir', 'düzenle', 'düzenler', 'düzenleyebilir',
    'duzenle', 'duzenler', 'duzenleyebilir', 'gönder', 'gönderir', 'gönderebilir',
    'yolla', 'yollayabilir', 'tara', 'tarar', 'durdur', 'durdurur', 'oynat', 'oynatır',
    'çal', 'çalar', 'bağlan', 'bağlanır', 'bak', 'bakar', 'bakabilir', 'bul', 'bulabilir',
    'ara', 'arar', 'taşı', 'taşır', 'kopyala', 'kopyalar', 'kontrol', 'optimize', 'onar', 'düzelt', 'düzeltir',
    'create', 'open', 'run', 'start', 'stop', 'delete', 'remove', 'download', 'install',
    'save', 'send', 'play', 'fix', 'organize', 'clean', 'execute', 'perform'
  ]);
  return (lower.match(/[a-zçğıöşü]+/g) || []).some(word => actionWords.has(word));
}

function localAnswerClaimsAction(text) {
  const completedWords = new Set([
    'tamamlandı', 'tamamladım', 'yaptım', 'yapıldı', 'hallettim', 'halletti', 'gerçekleştirdim',
    'çözdüm', 'çözüldü', 'cozdum', 'cozuldu', 'başardım',
    'açtım', 'açıldı', 'sildim', 'silindi', 'temizledim', 'temizlendi', 'indirdim', 'indirildi',
    'kurdum', 'kuruldu', 'yükledim', 'yüklendi', 'çalıştırdım', 'çalıştırıldı', 'başlattım',
    'başlatıldı', 'gönderdim', 'gönderildi', 'oluşturdum', 'oluşturuldu', 'kaydedildi',
    'düzelttim', 'düzeltildi', 'düzenledim', 'güncelledim', 'taşıdım', 'kopyaladım', 'buldum',
    'bitirdim', 'bitti', 'checked', 'edited', 'updated', 'moved', 'copied', 'found',
    'done', 'completed', 'created', 'opened', 'deleted', 'installed', 'downloaded', 'started', 'fixed'
  ]);
  return (String(text || '').toLowerCase().match(/[a-zçğıöşü]+/g) || []).some(word => completedWords.has(word));
}

async function runLocalTaskLoop(userPrompt, system, bubble, firstCommand) {
  let command = firstCommand;
  const history = buildOpenAIHistory();
  const executedCommands = new Set();
  let completedSteps = 0;
  for (let step = 1; step <= 8 && command; step += 1) {
    const signature = JSON.stringify(command);
    if (executedCommands.has(signature)) {
      return 'Aynı komutu tekrar çalıştırmamak için durdum. Görevin tamamlandığını doğrulayamadım.';
    }
    executedCommands.add(signature);

    bubble.innerHTML = `⚙️ Görevin ${step}. adımını yapıyorum; sonucu kontrol edip devam edeceğim.<span class="msg-cursor">▋</span>`;
    scrollBottom();
    const result = await executeCommand(command, { userPrompt, agentLoop: true });
    if (result === undefined || result.cancelled) {
      return 'Komut çalıştırılmadı; onay verilmedi veya işlem iptal edildi. Görev tamamlanmadı.';
    }
    if (result.success === false || result.status === 'error' || result.status === 'failed' || result.status === 'blocked' || result.blocked === true) {
      const reason = result.error || result.message || result.detail || 'Komut başarısız oldu.';
      return `Komut başarısız oldu: ${reason} Görev tamamlanmadı.`;
    }
    if (result.job?.status === 'cancelled') return 'İndirme senin isteğinle durduruldu.';
    if (result.job?.status === 'failed') return `İndirme başarısız: ${result.job.error || 'bilinmeyen hata'}`;
    completedSteps += 1;
    const compactResult = JSON.stringify(result).slice(0, 5000);
    history.push({
      role: 'user',
      content: `[JARWIS_ACTION_RESULT step=${step}] ${compactResult}\nBu sonucu değerlendir. Görev bitmediyse sıradaki tek komutu JSON olarak ver; bittiyse kısa Türkçe yanıtla. Aynı komutu gereksiz yere tekrarlama.`,
    });

    try {
      const continuation = await streamOpenAICompatible(system, bubble, providerEndpoint(State.provider), history);
      if (!continuation) return 'Komut çalıştı, ancak model sonucu değerlendirmek için yanıt üretmedi. Görevin tamamlandığını doğrulayamadım.';
      command = extractCommand(continuation);
      if (!command) return continuation;
      history.push({ role: 'assistant', content: continuation });
    } catch (err) {
      return `${completedSteps} görev adımı çalıştı, ancak sonucu modelle değerlendiremedim: ${err.message || err}. Görevin tamamlandığını doğrulayamadım.`;
    }
  }
  return `${completedSteps} görev adımı çalıştı. Güvenlik için 8 adımda durdum; görevin tamamlandığını doğrulayamadım.`;
}

async function handleLocalUtilityMessage(text) {
  if (!State.linkOnline) return false;
  const raw = String(text || '').trim();
  const lower = raw.toLowerCase();
  try {
    if (isUnusedFileCleanupRequest(lower)) {
      await handleUnusedFileCleanupRequest(raw, lower);
      return true;
    }
    if (/\b(pc sağlık|pc saglik|sağlık skoru|saglik skoru|sistem sağlığı|sistem sagligi)\b/.test(lower)) {
      const data = await requestAdvanced('/api/pc/health', { timeout: 12000 });
      addBotMessage(`${data.summary}\n\nCPU ${data.metrics?.cpu_percent}% · RAM ${data.metrics?.ram_percent}% · Disk boş ${data.metrics?.disk?.free_gb ?? '-'} GB\n${(data.recommendations || []).slice(0, 4).map(item => `- ${item.title}: ${item.action}`).join('\n')}`, 'pc_health');
      return true;
    }
    if (/\b(indirme durumu|aktif indirmeler|indirilen görevler|indirilen gorevler|download status)\b/.test(lower)) {
      const data = await requestAdvanced('/api/downloads', { timeout: 8000 });
      const jobs = data.jobs || [];
      addBotMessage(jobs.length
        ? jobs.slice(0, 8).map(job => `- ${job.status} · ${Math.round((job.progress || 0) * 100)}% · ${job.path}${job.error ? ` · ${job.error}` : ''}`).join('\n')
        : 'İzlenen indirme görevi yok.', 'download_status');
      return true;
    }
    if (/\b(dosya temizle|dosyaları tara|dosyalari tara|yer aç|yer ac|disk temizle)\b/.test(lower)) {
      const data = await requestAdvanced('/api/files/cleaner/scan?limit=8&duplicates=true', { timeout: 20000 });
      addBotMessage(`Dosya taraması hazır kanka.\nTaranan: ${data.scanned} · Temp: ${data.temp?.size_mb ?? 0} MB\n${(data.large_or_risky || []).slice(0, 6).map(file => `- ${file.size_mb} MB · ${file.name}`).join('\n') || 'Büyük aday bulunmadı.'}`, 'file_cleaner');
      return true;
    }
    if (/\b(bilgi kasası|bilgi kasasi|dosyalarda ara|projede ara|hafızada ara|hafizada ara)\b/.test(lower)) {
      const question = raw.replace(/bilgi kasası|bilgi kasasi|dosyalarda ara|projede ara|hafızada ara|hafizada ara/ig, '').trim() || raw;
      const data = await requestAdvanced('/api/knowledge/query', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question, limit: 5 }),
        timeout: 15000,
      });
      addBotMessage(`${data.answer}\n${(data.hits || []).slice(0, 4).map(hit => `- ${hit.name}: ${hit.preview}`).join('\n')}`, 'knowledge');
      return true;
    }
    if (/\b(startup|başlangıç|baslangic|açılış|acilis)\b/.test(lower) && /\b(analiz|tara|liste|kontrol)\b/.test(lower)) {
      const data = await requestAdvanced('/api/startup/items', { timeout: 12000 });
      addBotMessage(`Başlangıç analizi: aktif ${data.summary?.enabled ?? '-'}, yüksek etki ${data.summary?.high_impact ?? 0}.\n${(data.summary?.suggest_disable || []).slice(0, 6).map(item => `- ${item.name} · ${item.impact}`).join('\n') || 'Kritik başlangıç adayı yok.'}`, 'startup');
      return true;
    }
    if (/\b(dondu|donuyor|frozen|takıldı|takildi)\b/.test(lower)) {
      const data = await requestAdvanced('/api/freeze/scan', { timeout: 12000 });
      addBotMessage((data.items || []).length
        ? `Donmuş pencere buldum:\n${data.items.map(item => `- ${item.name} (${item.pid}) · ${item.title}`).join('\n')}`
        : 'Donmuş pencere algılamadım kanka.', 'freeze_rescue');
      return true;
    }
    if (/\b(process haritası|process haritasi|bağımlılık|bagimlilik)\b/.test(lower)) {
      const data = await requestAdvanced('/api/process/dependency-map?limit=120', { timeout: 12000 });
      addBotMessage(`Süreç grupları:\n${(data.groups || []).slice(0, 8).map(group => `- ${group.group}: ${group.count} süreç · ${group.memory_mb} MB`).join('\n')}`, 'process_map');
      return true;
    }
    if (/\b(görev zinciri|gorev zinciri|planla)\b/.test(lower)) {
      const data = await requestAdvanced('/api/task-chain/plan', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text: raw }),
        timeout: 12000,
      });
      addBotMessage(`Görev zinciri planı:\n${(data.steps || []).map(step => `- ${step.title}`).join('\n')}`, 'task_chain');
      return true;
    }
    if (/\b(tarayıcı|tarayici|youtube|spotify|google)\b/.test(lower) && /\b(simüle|simulate|dry)\b/.test(lower)) {
      const data = await requestAdvanced('/api/browser-task/run', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text: raw, dry_run: true }),
        timeout: 12000,
      });
      addBotMessage(`Tarayıcı görevi simülasyonu: ${data.action?.url || data.message}`, 'browser_task');
      return true;
    }
  } catch (err) {
    addBotMessage(`Yerel araç çalışmadı: ${err.message || err}`, 'local_tool_error');
    return true;
  }
  return false;
}

function isUnusedFileCleanupRequest(lower) {
  const hasUnusedSignal = /\b(kullanılmayan|kullanilmayan|kullanmadığım|kullanmadigim|yakın tarih|yakin tarih|son\s+\d{1,4}\s*(gün|gun)|\d{1,4}\s*(gün|gun)\s+içinde|\d{1,4}\s*(gün|gun)\s+icinde|eski|silinecek|boş|bos)\b/.test(lower);
  const hasFileSignal = /\b(dosya|dosyalar|video|videolar|disk|sil|sileyim|temizle|temizlik|liste|rapor|txt|oluştur|olustur|yaz|kaydet)\b/.test(lower);
  const hasLargeMediaSignal = /\b(büyük|buyuk|kritik|video|videolar|indirilenler|downloads)\b/.test(lower) && /\b(sil|temizle|liste|rapor|aday)\b/.test(lower);
  return (hasUnusedSignal && hasFileSignal) || hasLargeMediaSignal;
}

async function handleUnusedFileCleanupRequest(raw, lower) {
  const days = extractUnusedDays(raw, 20);
  const minSizeMb = extractMinSizeMb(raw, 50);
  const writeReport = /\b(rapor|txt|dosya oluştur|dosya olustur|oluştur|olustur|kaydet|çıkar|cikar|buraya yaz|liste)\b/.test(lower);
  const limit = writeReport ? 120 : 40;
  const bubble = addAiMessage(`Kanka tarama başladı: son ${days} günde kullanılmayan ${minSizeMb} MB üzeri dosyaları güvenli klasörlerde arıyorum...`, false);
  try {
    const payload = { days_unused: days, min_size_mb: minSizeMb, limit, include_empty: true };
    const data = writeReport
      ? await requestAdvanced('/api/files/cleaner/unused-report', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
          timeout: 60000,
        })
      : await requestAdvanced(`/api/files/cleaner/unused?days=${encodeURIComponent(days)}&min_size_mb=${encodeURIComponent(minSizeMb)}&limit=${encodeURIComponent(limit)}&empty=true`, { timeout: 60000 });
    const scan = data.scan || data;
    const message = formatUnusedFileScanMessage(scan, data.report || null);
    bubble.innerHTML = renderMarkdown(message) + `<span class="msg-time">${now()}</span>`;
    recordAssistantMessage(message, 'file_cleaner_unused');
  } catch (err) {
    const message = `Dosya taraması çalışmadı: ${err.message || err}`;
    bubble.innerHTML = `❌ ${esc(message)}<span class="msg-time">${now()}</span>`;
    recordAssistantMessage(message, 'file_cleaner_unused');
  }
}

function extractUnusedDays(raw, fallback = 20) {
  const match = String(raw || '').match(/(\d{1,4})\s*(?:gün|gun|day|days)\b/i);
  const value = match ? Number(match[1]) : fallback;
  return Math.max(1, Math.min(Number.isFinite(value) ? value : fallback, 3650));
}

function extractMinSizeMb(raw, fallback = 50) {
  const match = String(raw || '').match(/(\d+(?:[.,]\d+)?)\s*(gb|gib|mb|mib)\b/i);
  if (!match) return fallback;
  const numeric = Number(match[1].replace(',', '.'));
  if (!Number.isFinite(numeric) || numeric <= 0) return fallback;
  return Math.max(1, Math.min(match[2].toLowerCase().startsWith('g') ? numeric * 1024 : numeric, 102400));
}

function formatUnusedFileScanMessage(scan, report) {
  const summary = scan.summary || {};
  const candidates = Array.isArray(scan.candidates) ? scan.candidates : [];
  const critical = candidates.filter(file => file.requires_confirmation);
  const normal = candidates.filter(file => !file.requires_confirmation);
  const emptyFiles = Array.isArray(scan.empty_files) ? scan.empty_files : [];
  const lines = [
    `Tarama tamam kanka. ${scan.scanned ?? 0} dosya kontrol edildi.`,
    `Aday: ${summary.candidate_count ?? candidates.length} · Onay gerektiren: ${summary.critical_count ?? critical.length} · Boş dosya: ${summary.empty_count ?? emptyFiles.length} · Alan: ${summary.total_candidate_size_mb ?? 0} MB`,
  ];
  if (report?.path) {
    lines.push(`Rapor yazıldı: ${report.path}`);
  }
  lines.push('');
  if (critical.length) {
    lines.push('Silmeden önce sana soracağım kritik/büyük dosyalar:');
    lines.push(...critical.slice(0, 8).map(formatUnusedFileLine));
  } else {
    lines.push('Onay gerektiren kritik büyük dosya bulunmadı.');
  }
  if (normal.length) {
    lines.push('', 'Diğer kullanılmayan büyük adaylar:');
    lines.push(...normal.slice(0, 8).map(formatUnusedFileLine));
  }
  if (emptyFiles.length) {
    lines.push('', 'Boş dosya adayları:');
    lines.push(...emptyFiles.slice(0, 8).map(file => `- ${file.days_unused} gün · ${file.path}`));
  }
  const hidden = Math.max(0, (summary.candidate_count || candidates.length) - candidates.length);
  if (hidden > 0) lines.push('', `${hidden} aday daha var; tam liste rapor dosyasında.`);
  lines.push('', 'Şu an hiçbir dosya silinmedi. Silme onayı verirsen seçilenleri önce karantinaya taşıyacağım.');
  return lines.join('\n');
}

function formatUnusedFileLine(file) {
  const tag = file.requires_confirmation ? ' · ONAY' : '';
  return `- ${file.size_mb} MB · ${file.days_unused} gün · ${file.category || file.extension || 'dosya'}${tag}\n  ${file.path}`;
}

function shouldUseScreenPilot(text) {
  if (!State.linkOnline) return false;
  const raw = String(text || '').toLowerCase();
  if (/(screen pilot|ekrana bak|ekrandaki|bu ekranda|görüntüye bak|goruntuye bak|şuna tıkla|suna tikla|buna tıkla|buna tikla|buraya tıkla|buraya tikla|butona bas|mouse|klavye|formu doldur|ekranda.*(tıkla|tikla|bas|seç|sec|yaz)|sayfada.*(tıkla|tikla|bas|seç|sec|yaz)|pencerede.*(tıkla|tikla|bas|seç|sec|yaz))/.test(raw)) return true;
  const browserRequest = /(tarayıcıdan|tarayicidan|tarayıcıda|tarayicida|tarayıcı|tarayici|browser)\s+.+\b(aç|ac|ara|bul|oynat|çal|cal|izle|dinle|search|open|play|watch)(?=$|[\s,.!?])/.test(raw);
  if (browserRequest) return true;
  if (/\byoutube\b/.test(raw) && /\b(?:ara|yaz|search)\b/.test(raw) && /(video|sonuç|sonuc|result|üstteki|ilk)/.test(raw)) return true;
  // Multi-step desktop requests must enter Screen Pilot before the language
  // model emits an open_app command. Examples: "Opera'yı aç, sonra YouTube'a
  // gir" or "Chrome'u aç ve arama kutusuna yaz".
  const hasApp = /(opera|chrome|edge|discord|steam|whatsapp|spotify|chatgpt|youtube|google|uygulama|tarayıcı|tarayici|oyun)/.test(raw);
  const hasFollowup = /(sonra|ardından|ardindan|ve .*?(yaz|ara|tıkla|tikla|bas|seç|sec|aç|ac)|sohbet kısmına|sohbet kismina|arama kutusuna|adres çubuğuna|adres cubuguna)/.test(raw);
  const naturalTask = /(youtube|google|chatgpt|whatsapp|discord|steam).*(bul|ara|aç|ac|oynat|çal|cal|gönder|gonder|yaz|izle|dinle|gir)/.test(raw);
  return (hasApp && hasFollowup) || naturalTask;
}

async function startScreenPilotFromInput() {
  const input = $('chat-input');
  const text = (input?.value || '').trim() || 'Ekrana bak ve bu ekranda ne yapmam gerektiğini uygula';
  if (input) {
    input.value = '';
    autoResize(input);
  }
  hideWelcome();
  addUserMessage(text, { source: 'screen_pilot' });
  await runScreenPilot(text);
}

async function runScreenPilot(prompt, options = {}) {
  if (!State.linkOnline) {
    addBotMessage('Ekran Pilotu için yerel bağlantı çevrimdışı.', 'screen_pilot');
    return;
  }

  State.generating = true;
  setGeneratingUI(true);
  const delay = Number(options.interval_sec ?? 2);
  const bubble = addAiMessage('', false);
  const taskId = globalThis.crypto?.randomUUID?.() || `screen-${Date.now()}-${Math.random().toString(36).slice(2)}`;
  let pollProgress = true;
  let lastProgress = '';
  const progressLoop = (async () => {
    while (pollProgress) {
      try {
        const response = await fetchWithTimeout(`${linkBase()}/api/screen-pilot/progress/${encodeURIComponent(taskId)}`, { timeout: 2500 });
        const status = await response.json().catch(() => ({}));
        if (status.success && status.message) {
          const summary = `${status.phase}|${status.step || ''}|${status.message}|${status.model || ''}`;
          if (summary !== lastProgress) {
            lastProgress = summary;
            const phaseLabels = {
              analyzing: 'Ekranı analiz ediyor', acting: 'Adımı uyguluyor', verifying: 'Sonucu doğruluyor',
              opening_browser: 'Tarayıcıyı açıyor', navigating: 'Sayfaya gidiyor', verified: 'Sayfayı doğruladı',
              choosing_result: 'İlk sonucu seçiyor', completed: 'Tamamlandı', paused: 'Duraklatıldı', error: 'Sorun oluştu'
            };
            const stepText = status.step && status.total ? ` · ${status.step}/${status.total}` : '';
            const modelText = status.model ? ` · ${status.model}` : '';
            bubble.innerHTML = `<div class="screen-pilot-live"><strong>Jarvis · ${esc(phaseLabels[status.phase] || 'Çalışıyor')}${stepText}</strong><div>${esc(status.message)}</div><small>${esc(status.provider || '')}${esc(modelText)}</small></div>`;
            scrollBottom();
          }
        }
      } catch {}
      if (pollProgress) await new Promise(resolve => setTimeout(resolve, 800));
    }
  })();
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/screen-pilot/loop`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ prompt, task_id: taskId, interval_sec: delay, cycles: Number(options.cycles || 8), verify_each_action: true, execute: true }),
      timeout: 300000
    });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok || !data.success) {
      const msg = data.answer || data.error || `Ekran Pilotu hatası (${resp.status})`;
      bubble.innerHTML = `❌ ${esc(msg)}<span class="msg-time">${now()}</span>`;
      recordAssistantMessage(msg, 'screen_pilot');
      return;
    }
    const html = renderScreenPilotResult(data);
    const text = screenPilotText(data);
    bubble.innerHTML = html + `<span class="msg-time">${now()}</span>`;
    recordAssistantMessage(text, 'screen_pilot');
    if (data.requires_confirmation) showToast('👁', 'Hassas işlem algılandı, otomatik kontrol durduruldu.');
  } catch (err) {
    const msg = `Ekran Pilotu çalışmadı: ${err?.message || err}`;
    bubble.innerHTML = `❌ ${esc(msg)}<span class="msg-time">${now()}</span>`;
    recordAssistantMessage(msg, 'screen_pilot');
  } finally {
    pollProgress = false;
    await progressLoop;
    State.generating = false;
    setGeneratingUI(false);
    scrollBottom();
  }
}

function renderScreenPilotResult(data) {
  const results = Array.isArray(data.results) ? data.results : [];
  const actions = Array.isArray(data.actions) ? data.actions : results.flatMap(item => item.action ? [item.action] : (item.actions || []));
  const executed = Array.isArray(data.executed) ? data.executed : results.flatMap(item => item.executed || []);
  const lastResult = results[results.length - 1] || {};
  const answer = data.answer || lastResult.answer || lastResult.plan?.answer || (data.verified ? `${actions.length} adım kontrol edildi.` : 'Ekran analiz edildi.');
  const requiresConfirmation = Boolean(data.requires_confirmation || results.some(item => item.requires_confirmation));
  const badges = [
    `${esc(data.provider || 'vision')}`,
    `${esc(data.model || 'model')}`,
    `admin: ${data.admin ? 'var' : 'yok'}`,
    `${esc(String(data.elapsed_sec || '?'))} sn`
  ];
  const actionHtml = actions.length
    ? actions.map((action, index) => `<li>${index + 1}. ${esc(action.type || 'action')} ${action.reason ? `· ${esc(action.reason)}` : ''}</li>`).join('')
    : '<li>Aksiyon yok.</li>';
  const executedHtml = executed.length
    ? executed.map((item, index) => `<li>${index + 1}. ${item.success ? '✓' : '•'} ${esc(item.type || item.result || item.reason || 'step')}</li>`).join('')
    : '<li>Uygulanan adım yok.</li>';
  return `
    <div class="screen-pilot-card">
      <div class="screen-pilot-head"><strong>Ekran Pilotu</strong><span>${badges.join(' · ')}</span></div>
      <p>${esc(answer)}</p>
      ${requiresConfirmation ? '<div class="risk-badge risk-badge--high">Onay gerektiren hassas işlem: otomatik kontrol durduruldu.</div>' : ''}
      <div class="screen-pilot-grid">
        <div><em>Plan</em><ul>${actionHtml}</ul></div>
        <div><em>Uygulama</em><ul>${executedHtml}</ul></div>
      </div>
    </div>`;
}

function screenPilotText(data) {
  const results = Array.isArray(data.results) ? data.results : [];
  const actions = Array.isArray(data.actions) ? data.actions : results.flatMap(item => item.action ? [item.action] : (item.actions || []));
  const executed = Array.isArray(data.executed) ? data.executed : results.flatMap(item => item.executed || []);
  const lastResult = results[results.length - 1] || {};
  const answer = data.answer || lastResult.answer || lastResult.plan?.answer || '';
  return `Ekran Pilotu: ${answer}\nPlan: ${actions.map(a => a.type).join(', ') || 'yok'}\nUygulanan adım: ${executed.length}`;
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
  State.chatHistoryRemoteUpdated = Math.max(State.chatHistoryRemoteUpdated || 0, Number(payload?.updated_at || 0));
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
    const resp = await fetchWithTimeout(`${linkBase()}/api/chat/history`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(chatHistoryPayload()),
      timeout: 3500
    });
    if (resp.ok) {
      const data = await resp.json().catch(() => ({}));
      const history = data.history || {};
      if (Number(history.updated_at || 0)) State.chatHistoryRemoteUpdated = Number(history.updated_at);
    }
  } catch {}
}

async function pullRemoteChatHistory(force = false) {
  if (!State.linkOnline || State.generating) return;
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/chat/history`, { timeout: 3500 });
    if (!resp.ok) return;
    const remotePayload = await resp.json();
    const remoteUpdated = Number(remotePayload.updated_at || 0);
    if (!force && remoteUpdated && remoteUpdated <= (State.chatHistoryRemoteUpdated || 0)) return;
    if (!Array.isArray(remotePayload.sessions) || !remotePayload.sessions.length) return;
    applyChatHistoryPayload(remotePayload);
    renderChatHistoryList();
    renderActiveChatMessages();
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
  if (clean.length <= 4000) return clean;
  return `${clean.slice(0, 3997)}...`.trim();
}

function messageTime(message) {
  const ts = Number(message?.created_at || 0);
  if (!ts) return now();
  return new Date(ts * 1000).toLocaleTimeString('tr-TR', { hour:'2-digit', minute:'2-digit' });
}

function extractWakeCommand(rawPhrase) {
  return parseWakeCommand(rawPhrase).found
    ? parseWakeCommand(rawPhrase).command
    : String(rawPhrase || '').trim();
}

async function jarwisHandleWakePhrase(rawPhrase) {
  const liveWake = parseJarwisWakeCommand(rawPhrase);
  if (liveWake.found) {
    if (State.geminiLiveActive || State.geminiLiveStarting) {
      if (isGeminiLiveStopPhrase(liveWake.command)) stopGeminiLiveMode(true);
      else if (liveWake.command) sendGeminiLiveInput(liveWake.command);
      return;
    }
    if (!acceptWakeTrigger()) return;
    if (isGeminiLiveStopPhrase(liveWake.command)) {
      showToast('🎙️', 'Gemini Live zaten kapalı.');
      return;
    }
    notifyShell('wake', { source: 'shell_wake_gemini_live' });
    startGeminiLiveMode(liveWake.command);
    return;
  }
  if (!acceptWakeTrigger()) return;
  const command = extractWakeCommand(rawPhrase);
  if (command) {
    submitVoiceCommand(command, 'wake_voice');
    return;
  }

  setStatus('active', 'Dinliyorum');
  notifyShell('wake', { source: 'shell_wake' });
  beginWakeCommandMode('wake');
  await ensurePassiveWakeListening(true);
}

window.jarwisHandleWakePhrase = jarwisHandleWakePhrase;

// ─── API Streaming ────────────────────────────────────────────────────────────
function resolveGeminiModel(model) {
  return resolveGeminiCandidate(model);
}

function resolveGeminiCandidate(model) {
  const value = String(model || '').trim();
  const aliases = {
    'gemini-3.0-flash': 'gemini-3-flash',
    'gemini-3.0-flash-preview': 'gemini-3-flash-preview',
    'gemini-3-pro': 'gemini-3.1-pro',
  };
  return aliases[value] || value;
}

function classifyGeminiTask(text, system) {
  const raw = `${text || ''}\n${system || ''}`.toLowerCase();
  if (/\b(screenshot|ekran|görüntü|goruntu)\b/.test(raw)) return 'vision';
  if ((text || '').length > 2200) return 'power';
  if (/\b(kod|code|python|javascript|typescript|react|html|css|sql|fastapi|pyqt|debug|traceback|hata|bug|refactor|optimi[sz]e|mimari|architecture|compile|build|test|regex|api|endpoint|analiz|analysis|rapor|plan|diagnose|teşhis|teshis)\b/.test(raw)) {
    return 'power';
  }
  if (/bilgisayar[ıi]m neden yava[şs]|why is my pc slow/.test(raw)) return 'power';
  return 'daily';
}

function uniqueGeminiModels(items) {
  const seen = new Set();
  return items
    .map(item => resolveGeminiCandidate(item))
    .filter(item => item && item !== GEMINI_AUTO_MODEL && !seen.has(item) && (seen.add(item) || true));
}

function geminiModelCandidates(text, system) {
  const configured = resolveGeminiModel(activeModel());
  if (configured && configured !== GEMINI_AUTO_MODEL) {
    return uniqueGeminiModels([configured, ...GEMINI_POWER_MODELS, ...GEMINI_DAILY_MODELS, ...GEMINI_STABLE_FALLBACKS]);
  }
  const lane = classifyGeminiTask(text, system);
  if (lane === 'daily') {
    return uniqueGeminiModels([...GEMINI_DAILY_MODELS, ...GEMINI_POWER_MODELS, ...GEMINI_STABLE_FALLBACKS]);
  }
  return uniqueGeminiModels([...GEMINI_POWER_MODELS, ...GEMINI_DAILY_MODELS, ...GEMINI_STABLE_FALLBACKS]);
}

function shouldFallbackGemini(status, body) {
  const text = String(body || '').toLowerCase();
  if ([404, 429, 503].includes(Number(status))) return true;
  if (Number(status) === 403 && /(quota|rate|limit|resource_exhausted)/.test(text)) return true;
  if (Number(status) === 400 && /(not found|not supported|model|invalid)/.test(text)) return true;
  return false;
}

const PROVIDER_CONNECT_TIMEOUT_MS = 30000;
const PROVIDER_STREAM_IDLE_TIMEOUT_MS = 60000;
const LOCAL_MODEL_STREAM_IDLE_TIMEOUT_MS = 120000;
const PROVIDER_STREAM_MAX_MS = 300000;
const LOCAL_MODEL_STREAM_MAX_MS = 480000;

async function fetchProviderStream(url, options) {
  let timedOut = false;
  const requestController = new AbortController();
  const parentSignal = options?.signal;
  const abortFromParent = () => requestController.abort();
  if (parentSignal) {
    if (parentSignal.aborted) requestController.abort();
    else parentSignal.addEventListener('abort', abortFromParent, { once: true });
  }
  const timer = setTimeout(() => {
    timedOut = true;
    requestController.abort();
  }, PROVIDER_CONNECT_TIMEOUT_MS);
  try {
    return await fetch(url, { ...options, signal: requestController.signal });
  } catch (err) {
    if (timedOut) {
      throw new Error(`${State.provider === 'local' ? 'Yerel model sunucusu' : 'API sağlayıcısı'} ${PROVIDER_CONNECT_TIMEOUT_MS / 1000} saniye içinde bağlantı yanıtı vermedi.`);
    }
    throw err;
  } finally {
    clearTimeout(timer);
  }
}

function streamTimeoutError(totalExpired, idleTimeoutMs, totalTimeoutMs) {
  const label = State.provider === 'local' ? 'Yerel model' : 'API sağlayıcısı';
  if (totalExpired) return new Error(`${label} yanıtı ${totalTimeoutMs / 60000} dakika içinde tamamlanmadı.`);
  return new Error(`${label} ${idleTimeoutMs / 1000} saniyedir veri göndermiyor.`);
}

async function streamGemini(text, system, bubble, streamOptions = {}) {
  const body = {
    system_instruction: { parts: [{ text: system }] },
    contents: buildGeminiHistory(),
    generationConfig: { temperature: 0.8, maxOutputTokens: 1024 }
  };
  const candidates = geminiModelCandidates(text, system);
  let lastError = null;
  for (let i = 0; i < candidates.length; i += 1) {
    const model = candidates[i];
    const url = `https://generativelanguage.googleapis.com/v1beta/models/${encodeURIComponent(model)}:streamGenerateContent?alt=sse&key=${State.apiKey}`;
    try {
      if (bubble) bubble.dataset.model = model;
      $('model-badge').textContent = model;
      const resp = await fetchProviderStream(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
        signal: State.abortController.signal
      });
      if (!resp.ok) {
        const errorBody = await resp.text();
        lastError = new Error(`Gemini ${resp.status} (${model}): ${errorBody}`);
        if (i < candidates.length - 1 && shouldFallbackGemini(resp.status, errorBody)) continue;
        throw lastError;
      }
      const result = await readSSEStream(resp, bubble, d => d?.candidates?.[0]?.content?.parts?.[0]?.text || '', streamOptions);
      updateModelBadge();
      return result;
    } catch (err) {
      if (err?.name === 'AbortError') throw err;
      lastError = err;
      if (i < candidates.length - 1 && /Gemini (400|403|404|429|503)/.test(String(err?.message || ''))) continue;
      updateModelBadge();
      throw err;
    }
  }
  updateModelBadge();
  throw lastError || new Error('Gemini model rotası bulunamadı.');
}

async function streamOpenAICompatible(system, bubble, url, history = buildOpenAIHistory(), streamOptions = {}) {
  const headers = { 'Content-Type': 'application/json' };
  if (State.provider !== 'local' && State.apiKey) headers.Authorization = `Bearer ${State.apiKey}`;
  const requestBody = {
    model: activeModel(), stream: true,
    messages: [{ role: 'system', content: system }, ...history]
  };
  if (State.provider === 'local') {
    requestBody.chat_template_kwargs = { enable_thinking: true };
    requestBody.stream_options = { include_usage: true };
    requestBody.max_tokens = 2048;
    requestBody.temperature = 0.25;
  }
  const resp = await fetchProviderStream(url, {
    method: 'POST',
    headers,
    body: JSON.stringify(requestBody),
    signal: State.abortController.signal
  });
  if (!resp.ok) throw new Error(`${State.provider} ${resp.status}: ${await resp.text()}`);
  return readSSEStream(resp, bubble, d => d?.choices?.[0]?.delta?.content || '', {
    ...streamOptions,
    reasoningExtractor: d => d?.choices?.[0]?.delta?.reasoning_content || d?.choices?.[0]?.delta?.reasoning || ''
  });
}

async function streamAnthropic(text, system, bubble, streamOptions = {}) {
  const resp = await fetchProviderStream('https://api.anthropic.com/v1/messages', {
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
  return readSSEStream(resp, bubble, d => d?.delta?.text || d?.content_block?.text || '', streamOptions);
}

function buildThinkingBoxHtml(meta, isStreaming = false, hasAnswer = false) {
  const text = (meta?.thinkingText || '').trim();
  if (!text) return '';
  const openAttr = (isStreaming && !hasAnswer) || meta?.userToggledOpen ? ' open' : '';
  const tokens = meta?.thinkingTokens || 0;
  const elapsed = meta?.elapsedSec || '0.0';
  const tps = meta?.tokensPerSec || '0.0';
  const label = isStreaming && !hasAnswer
    ? `🧠 Düşünüyor... · ${tokens} token · ${tps} t/s · ${elapsed}s`
    : `🧠 Düşünme Süreci · ${tokens} token`;
  const cursor = isStreaming && !hasAnswer ? '<span class="msg-cursor">▋</span>' : '';
  return `<details class="thinking-box"${openAttr}><summary class="thinking-summary">${esc(label)}</summary><div class="thinking-content">${esc(text).replace(/\n/g, '<br>')}${cursor}</div></details>`;
}

function buildTokenMetaHtml(meta) {
  if (!meta || !meta.totalTokens) return '';
  return `<span class="msg-tokens">${meta.totalTokens} token · ${meta.tokensPerSec} t/s · ${meta.elapsedSec}s</span>`;
}

function renderFinalBubbleHtml(bubble, cleanText) {
  const meta = bubble?._streamMeta || null;
  const thinkingHtml = buildThinkingBoxHtml(meta, false, true);
  const tokenHtml = buildTokenMetaHtml(meta);
  return `${thinkingHtml}${renderMarkdown(cleanText)}<div class="msg-meta-row"><span class="msg-time">${now()}</span>${tokenHtml}</div>`;
}

async function readSSEStream(resp, bubble, extractor, options = {}) {
  const reader = resp.body.getReader();
  const decoder = new TextDecoder();
  const streamStartedAt = Date.now();
  const idleTimeoutMs = State.provider === 'local' ? LOCAL_MODEL_STREAM_IDLE_TIMEOUT_MS : PROVIDER_STREAM_IDLE_TIMEOUT_MS;
  const totalTimeoutMs = State.provider === 'local' ? LOCAL_MODEL_STREAM_MAX_MS : PROVIDER_STREAM_MAX_MS;
  const reasoningExtractor = options.reasoningExtractor || (() => '');
  let full = '';
  let thinking = '';
  let buffer = '';
  let renderTimer = null;
  let renderPending = false;
  let firstTokenAt = 0;
  let thinkingTokens = 0;
  let contentTokens = 0;
  let serverPredictedTokens = 0;
  let serverTokensPerSec = 0;
  let inThinkTag = false;
  let tagCarry = '';
  if (bubble) bubble._streamMeta = null;
  bubble.innerHTML = '<span class="msg-cursor">▋</span>';

  const computeMeta = () => {
    const nowMs = Date.now();
    const genElapsedMs = firstTokenAt ? Math.max(100, nowMs - firstTokenAt) : Math.max(100, nowMs - streamStartedAt);
    const totalElapsedSec = ((nowMs - streamStartedAt) / 1000).toFixed(1);
    const countedTokens = thinkingTokens + contentTokens;
    const totalTokens = serverPredictedTokens || countedTokens;
    const calcTps = serverTokensPerSec || (countedTokens / (genElapsedMs / 1000));
    return {
      thinkingText: thinking.trim(),
      thinkingTokens,
      contentTokens,
      totalTokens,
      tokensPerSec: Number(calcTps || 0).toFixed(1),
      elapsedSec: totalElapsedSec,
      userToggledOpen: Boolean(bubble.querySelector('.thinking-box')?.open && full.length > 0)
    };
  };

  const render = () => {
    renderPending = false;
    const meta = computeMeta();
    if (bubble) bubble._streamMeta = meta;
    const clean = full.replace(/```json[\s\S]*?```/g, '').trim();
    const hasAnswer = clean.length > 0;
    const thinkingHtml = buildThinkingBoxHtml(meta, true, hasAnswer);
    const answerHtml = hasAnswer
      ? renderMarkdown(clean) + '<span class="msg-cursor">▋</span>'
      : (thinkingHtml ? '' : '<span class="msg-cursor">▋</span>');
    const liveStats = meta.totalTokens
      ? `<div class="msg-meta-row"><span class="msg-tokens">${meta.totalTokens} token · ${meta.tokensPerSec} t/s · ${meta.elapsedSec}s</span></div>`
      : '';
    bubble.innerHTML = `${thinkingHtml}${answerHtml}${liveStats}`;
    scrollBottom();
  };
  const scheduleRender = () => {
    renderPending = true;
    if (renderTimer !== null) return;
    renderTimer = setTimeout(() => {
      renderTimer = null;
      if (renderPending) render();
    }, 50);
  };
  const splitThinkTags = (chunkText) => {
    let text = tagCarry + chunkText;
    tagCarry = '';
    while (text.length > 0) {
      if (!inThinkTag) {
        const openIdx = text.search(/<think>|<\|thought\|>/i);
        if (openIdx === -1) {
          const partialMatch = text.match(/<(?:t(?:h(?:i(?:n(?:k)?)?)?)?|\|(?:t(?:h(?:o(?:u(?:g(?:h(?:t\|?)?)?)?)?)?)?)?)?$/i);
          if (partialMatch && partialMatch[0].length < 11) {
            tagCarry = partialMatch[0];
            text = text.slice(0, -tagCarry.length);
          }
          if (text) {
            full += text;
            contentTokens += 1;
          }
          break;
        }
        const before = text.slice(0, openIdx);
        if (before) {
          full += before;
          contentTokens += 1;
        }
        const tagLen = text.slice(openIdx).match(/^<(?:think|\|thought\|)>/i)?.[0]?.length || 7;
        text = text.slice(openIdx + tagLen);
        inThinkTag = true;
      } else {
        const closeIdx = text.search(/<\/think>|<\|\/thought\|>/i);
        if (closeIdx === -1) {
          const partialMatch = text.match(/<(?:\/(?:t(?:h(?:i(?:n(?:k)?)?)?)?)?|\|(?:\/(?:t(?:h(?:o(?:u(?:g(?:h(?:t\|?)?)?)?)?)?)?)?)?)?$/i);
          if (partialMatch && partialMatch[0].length < 12) {
            tagCarry = partialMatch[0];
            text = text.slice(0, -tagCarry.length);
          }
          if (text) {
            thinking += text;
            thinkingTokens += 1;
          }
          break;
        }
        const thoughtPart = text.slice(0, closeIdx);
        if (thoughtPart) {
          thinking += thoughtPart;
          thinkingTokens += 1;
        }
        const closeLen = text.slice(closeIdx).match(/^<\/think>|^<\|\/thought\|>/i)?.[0]?.length || 8;
        text = text.slice(closeIdx + closeLen);
        inThinkTag = false;
      }
    }
  };
  const consumeLine = (line) => {
    if (!line.startsWith('data:')) return;
    const raw = line.slice(5).trim();
    if (!raw || raw === '[DONE]') return;
    try {
      const data = JSON.parse(raw);
      if (data?.timings?.predicted_n) serverPredictedTokens = Number(data.timings.predicted_n) || serverPredictedTokens;
      if (data?.timings?.predicted_per_second) serverTokensPerSec = Number(data.timings.predicted_per_second) || serverTokensPerSec;
      if (data?.usage?.completion_tokens) serverPredictedTokens = Number(data.usage.completion_tokens) || serverPredictedTokens;

      const reasonToken = reasoningExtractor(data);
      const token = extractor(data);
      if (reasonToken || token) {
        if (!firstTokenAt) firstTokenAt = Date.now();
        if (reasonToken) {
          thinking += reasonToken;
          thinkingTokens += 1;
        }
        if (token) {
          splitThinkTags(token);
          options.onTextUpdate?.(full);
        }
        scheduleRender();
      }
    } catch {}
  };

  while (true) {
    const remainingMs = totalTimeoutMs - (Date.now() - streamStartedAt);
    if (remainingMs <= 0) {
      const error = streamTimeoutError(true, idleTimeoutMs, totalTimeoutMs);
      State.abortController?.abort();
      reader.cancel().catch(() => {});
      throw error;
    }
    const waitMs = Math.min(idleTimeoutMs, remainingMs);
    let readTimer = null;
    const noData = new Promise((resolve, reject) => {
      readTimer = setTimeout(() => {
        const error = streamTimeoutError(remainingMs <= idleTimeoutMs, idleTimeoutMs, totalTimeoutMs);
        reject(error);
        State.abortController?.abort();
        reader.cancel().catch(() => {});
      }, waitMs);
    });
    let chunk;
    try {
      chunk = await Promise.race([reader.read(), noData]);
    } finally {
      if (readTimer !== null) clearTimeout(readTimer);
    }
    const { done, value } = chunk;
    buffer += decoder.decode(value || new Uint8Array(), { stream: !done });
    let newline = buffer.indexOf('\n');
    while (newline >= 0) {
      consumeLine(buffer.slice(0, newline).replace(/\r$/, ''));
      buffer = buffer.slice(newline + 1);
      newline = buffer.indexOf('\n');
    }
    if (done) break;
  }
  if (buffer.trim()) consumeLine(buffer.replace(/\r$/, ''));
  if (tagCarry) {
    if (inThinkTag) thinking += tagCarry;
    else full += tagCarry;
    tagCarry = '';
  }
  if (renderTimer !== null) clearTimeout(renderTimer);
  const finalMeta = computeMeta();
  if (bubble) bubble._streamMeta = finalMeta;
  if (renderPending) render();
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

async function checkForUpdates(manual = false) {
  if (!State.linkOnline) return;
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/updates/check`, { method: 'POST', timeout: 7000 });
    const data = await resp.json();
    if (data.status === 'error') throw new Error(data.data?.error || data.message || 'Güncelleme kontrolü başarısız');
    const result = data.data || {};
    if (result.available) {
    const msg = `Yeni sürüm mevcut (v${result.latest_version}).`;
      showToast('⬇', msg);
      if (manual) jarwisAlert(`${msg}\n${result.download_url || ''}\n\n${result.changelog || ''}`, '⬇');
      await loadNotifications(true);
    } else if (manual) {
      jarwisAlert('JARWIS güncel.', '✅');
    }
  } catch (err) {
    if (manual) jarwisAlert(`Güncelleme kontrolü çalışmadı: ${err.message || err}`, '⚠️');
  }
}

async function loadBackupStatus() {
  const el = $('backup-status');
  if (!el || !State.linkOnline) return;
  el.textContent = 'Yedek durumu okunuyor...';
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/backup/status`, { timeout: 4000 });
    const payload = await resp.json();
    const data = payload.data || {};
    el.innerHTML = [
      `Son yedek: <strong>${esc(data.last_backup_at || data.last_auto_backup_at || 'yok')}</strong>`,
      `Klasör: <strong>${esc(data.backup_dir || '')}</strong>`,
      `Son dosyalar: ${esc((data.recent || []).map(item => item.name).join(', ') || '-')}`
    ].join('<br>');
  } catch (err) {
    el.textContent = `Yedek durumu okunamadı: ${err.message || err}`;
  }
}

async function exportBackup() {
  const el = $('backup-status');
  if (el) el.textContent = 'Yedek oluşturuluyor...';
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/backup/export`, { method: 'POST', timeout: 10000 });
    const payload = await resp.json();
    const data = payload.data || {};
    if (!resp.ok || payload.status === 'error') throw new Error(payload.message || `HTTP ${resp.status}`);
    if (el) el.innerHTML = `Yedek hazır: <strong>${esc(data.filename || '')}</strong><br>${esc(data.path || '')}`;
    showToast('💾', 'Yedek oluşturuldu.');
    await loadNotifications(true);
  } catch (err) {
    if (el) el.textContent = `Yedek oluşturulamadı: ${err.message || err}`;
  }
}

function selectBackupImport() {
  $('backup-import-file')?.click();
}

function importBackupFile(file) {
  if (!file) return;
  if (!jarwisConfirm('Bu işlem mevcut verilerin üzerine yazacak. Devam edilsin mi?', { ownerMessage: 'Sahip Modu: yedek geri yükleme onayı atlandı.' })) return;
  const reader = new FileReader();
  reader.onload = async () => {
    const base64 = String(reader.result || '').split(',').pop();
    const el = $('backup-status');
    if (el) el.textContent = 'Yedek geri yükleniyor...';
    try {
      const resp = await fetchWithTimeout(`${linkBase()}/api/backup/import`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ zip_base64: base64 }),
        timeout: 15000
      });
      const payload = await resp.json();
      if (!resp.ok || payload.status === 'error') throw new Error(payload.message || `HTTP ${resp.status}`);
      if (el) el.innerHTML = `Geri yüklendi: <strong>${esc((payload.data?.restored || []).join(', '))}</strong>`;
      showToast('💾', 'Yedek geri yüklendi.');
    } catch (err) {
      if (el) el.textContent = `Geri yükleme başarısız: ${err.message || err}`;
    }
  };
  reader.readAsDataURL(file);
}

async function loadActivityLog(kind = 'all') {
  const list = $('activity-log-list');
  if (!list || !State.linkOnline) return;
  list.textContent = 'Günlük okunuyor...';
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/activity-log?kind=${encodeURIComponent(kind)}&limit=120`, { timeout: 5000 });
    const payload = await resp.json();
    const items = payload.data?.items || [];
    list.innerHTML = items.length ? items.map(item => {
      const result = item.result || 'success';
      const icon = item.action_type === 'automation' ? '⚙' : item.action_type === 'guardian' ? '🛡' : '•';
      return `
        <div class="activity-log-item">
          <span>${icon}</span>
          <div><strong>${esc(item.description || item.action_type || '')}</strong><em>${esc(item.timestamp || '')} · ${esc(triggeredByLabel(item.triggered_by))}</em></div>
          <b class="result-badge result-badge--${esc(result)}">${esc(resultLabel(result))}</b>
        </div>
      `;
    }).join('') : 'Günlük boş.';
  } catch (err) {
    list.textContent = `Günlük okunamadı: ${err.message || err}`;
  }
}

function resultLabel(result) {
  const value = String(result || '').toLowerCase();
  if (value === 'success') return 'Başarılı';
  if (value === 'fail' || value === 'error') return 'Hata';
  if (value === 'skipped') return 'Atlandı';
  return result || '-';
}

function triggeredByLabel(value) {
  const v = String(value || '').toLowerCase();
  if (v === 'user') return 'Kullanıcı';
  if (v === 'automation') return 'Otomasyon';
  if (v === 'guardian') return 'Guardian';
  if (v === 'schedule') return 'Zamanlama';
  if (v === 'system') return 'Sistem';
  return value || '-';
}

async function clearActivityLog() {
  if (!jarwisConfirm('Günlük temizlensin mi?', { ownerMessage: 'Sahip Modu: günlük temizleme onayı atlandı.' })) return;
  await fetchWithTimeout(`${linkBase()}/api/activity-log`, { method: 'DELETE', timeout: 4000 }).catch(() => {});
  await loadActivityLog('all');
}

async function loadNotifications(silent = false) {
  if (!State.linkOnline) return;
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/notifications`, { timeout: 3500 });
    const payload = await resp.json();
    State.notifications = payload.data?.items || [];
    renderNotifications(payload.data?.unread || 0);
  } catch (err) {
    if (!silent) showToast('⚠️', `Bildirimler okunamadı: ${err.message || err}`);
  }
}

function renderNotifications(unread = 0) {
  const badge = $('notification-badge');
  if (badge) {
    badge.style.display = unread ? '' : 'none';
    badge.textContent = String(unread);
  }
  const list = $('notification-list');
  if (!list) return;
  list.innerHTML = State.notifications.length ? State.notifications.map(item => `
    <div class="notification-item ${item.read ? 'is-read' : ''}">
      <div>
        <strong>${esc(item.message || '')}</strong>
        <span>${esc(item.timestamp || '')} · ${esc(item.action_type || '')}</span>
      </div>
      <button type="button" class="automation-mini-btn" onclick="dismissNotification('${esc(item.id)}')">Kapat</button>
    </div>
  `).join('') : 'Bildirim yok.';
}

function toggleNotifications() {
  State.notificationsOpen = !State.notificationsOpen;
  const panel = $('notification-panel');
  if (panel) panel.classList.toggle('open', State.notificationsOpen);
  if (State.notificationsOpen) loadNotifications(true);
}

async function dismissNotification(id) {
  await fetchWithTimeout(`${linkBase()}/api/notifications/${encodeURIComponent(id)}/dismiss`, { method: 'POST', timeout: 3000 }).catch(() => {});
  await loadNotifications(true);
}

async function clearNotifications() {
  await fetchWithTimeout(`${linkBase()}/api/notifications`, { method: 'DELETE', timeout: 3000 }).catch(() => {});
  await loadNotifications(true);
}

function closeFeaturePanels() {
  ['focus-panel', 'clipboard-panel', 'usage-panel', 'prompt-panel'].forEach(id => $(id)?.classList.remove('open'));
  if (State.focusPollTimer) {
    clearTimeout(State.focusPollTimer);
    State.focusPollTimer = null;
  }
}

async function openFocusPanel() {
  closeFeaturePanels();
  $('focus-panel')?.classList.add('open');
  await refreshFocusStatus(false);
  scheduleFocusStatusPoll();
  await loadFocusBlocklist();
}

function focusPanelIsOpen() {
  return Boolean($('focus-panel')?.classList.contains('open'));
}

function scheduleFocusStatusPoll() {
  if (State.focusPollTimer) clearTimeout(State.focusPollTimer);
  State.focusPollTimer = null;
  if (!focusPanelIsOpen()) return;
  State.focusPollTimer = setTimeout(() => refreshFocusStatus(true), 1000);
}

async function refreshFocusStatus(scheduleNext = true) {
  if (!State.linkOnline) {
    if (scheduleNext) scheduleFocusStatusPoll();
    return;
  }
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/focus/status`, { timeout: 3000 });
    const payload = await resp.json();
    State.focus = payload.data || {};
    renderFocusPanel();
  } catch {}
  if (scheduleNext) scheduleFocusStatusPoll();
}

function renderFocusPanel() {
  const s = State.focus || {};
  const remaining = Number(s.time_remaining_sec || 0);
  const mm = String(Math.floor(remaining / 60)).padStart(2, '0');
  const ss = String(remaining % 60).padStart(2, '0');
  setText('focus-countdown', `${mm}:${ss}`);
  const phaseMap = { idle: 'Hazır', working: 'Odak', short_break: 'Kısa mola', long_break: 'Uzun mola' };
  setText('focus-phase', s.paused ? 'Duraklatıldı' : (phaseMap[s.phase] || s.phase || 'Hazır'));
  setText('focus-cycle', `Döngü ${s.cycle || 0} / ${s.cycles || 4}`);
  const stats = s.weekly_stats || {};
  const el = $('focus-weekly');
  if (el) el.innerHTML = `Bu hafta: <strong>${esc(stats.total_focus_hours || 0)} saat</strong><br>Ortalama: <strong>${esc(stats.average_session_minutes || 0)} dk</strong> · Oturum: ${esc(stats.sessions || 0)}`;
}

async function startFocusMode() {
  const payload = {
    work_minutes: Number($('focus-work-min')?.value || 25),
    break_minutes: Number($('focus-break-min')?.value || 5),
    cycles: Number($('focus-cycles')?.value || 4),
    block_sites: !!$('focus-block-sites')?.checked,
  };
  const resp = await fetchWithTimeout(`${linkBase()}/api/focus/start`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
    timeout: 5000,
  });
  const data = await resp.json();
  if (data.data?.hosts?.admin_required) showToast('⚠️', 'Site engelleme için yönetici yetkisi gerekli.');
  else showToast('◎', 'Odak Modu başladı.');
  await refreshFocusStatus(false);
  scheduleFocusStatusPoll();
}

async function pauseFocusMode() {
  await fetchWithTimeout(`${linkBase()}/api/focus/pause`, { method: 'POST', timeout: 3000 }).catch(() => {});
  await refreshFocusStatus(false);
  scheduleFocusStatusPoll();
}

async function stopFocusMode() {
  await fetchWithTimeout(`${linkBase()}/api/focus/stop`, { method: 'POST', timeout: 3000 }).catch(() => {});
  showToast('◎', 'Odak Modu durdu.');
  await refreshFocusStatus(false);
  scheduleFocusStatusPoll();
}

async function loadFocusBlocklist() {
  const list = $('focus-blocklist');
  if (!list) return;
  const resp = await fetchWithTimeout(`${linkBase()}/api/focus/blocklist`, { timeout: 3000 });
  const payload = await resp.json();
  const sites = payload.data?.blocklist || [];
  list.innerHTML = sites.map(site => `<button type="button" class="mini-chip" onclick="removeFocusSite('${esc(site)}')">${esc(site)} ×</button>`).join('');
}

async function addFocusSite() {
  const site = $('focus-site-input')?.value.trim();
  if (!site) return;
  await fetchWithTimeout(`${linkBase()}/api/focus/blocklist`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ add: site }),
    timeout: 3000,
  });
  $('focus-site-input').value = '';
  await loadFocusBlocklist();
}

async function removeFocusSite(site) {
  await fetchWithTimeout(`${linkBase()}/api/focus/blocklist`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ remove: site }),
    timeout: 3000,
  });
  await loadFocusBlocklist();
}

async function openClipboardPanel() {
  closeFeaturePanels();
  $('clipboard-panel')?.classList.add('open');
  await loadClipboardHistory();
}

async function loadClipboardHistory() {
  const resp = await fetchWithTimeout(`${linkBase()}/api/clipboard/history`, { timeout: 3500 });
  const payload = await resp.json();
  State.clipboardEntries = payload.data?.entries || [];
  renderClipboardPanel();
}

function renderClipboardPanel() {
  const list = $('clipboard-list');
  if (!list) return;
  const q = ($('clipboard-search')?.value || '').toLowerCase();
  const rows = (State.clipboardEntries || []).filter(item => String(item.full_content || item.content_preview || '').toLowerCase().includes(q));
  list.innerHTML = rows.length ? rows.map(item => `
    <div class="feature-item">
      <div class="feature-item__head">
        <strong>${item.type === 'image' ? '[Görsel]' : esc(item.content_preview || '')}</strong>
        <span>${new Date(Number(item.timestamp || 0) * 1000).toLocaleTimeString('tr-TR')}</span>
      </div>
      <div class="feature-actions">
        <button class="automation-mini-btn" onclick="copyClipboardEntry('${esc(item.id)}')">Kopyala</button>
        <button class="automation-mini-btn" onclick="pinClipboardEntry('${esc(item.id)}')">${item.pinned ? 'Sabitlemeyi kaldır' : 'Sabitle'}</button>
        <button class="automation-mini-btn" onclick="deleteClipboardEntry('${esc(item.id)}')">Sil</button>
        <select class="config-select" onchange="clipboardAiAction('${esc(item.id)}', this.value); this.value=''">
          <option value="">AI işlemi</option>
          <option value="summarize">Özetle</option>
          <option value="translate_tr">TR</option>
          <option value="translate_en">EN</option>
          <option value="fix_grammar">Dil bilgisini düzelt</option>
          <option value="reformat_code">Kodu düzenle</option>
        </select>
      </div>
    </div>
  `).join('') : 'Pano boş.';
}

async function copyClipboardEntry(id) {
  await fetchWithTimeout(`${linkBase()}/api/clipboard/copy/${encodeURIComponent(id)}`, { method: 'POST', timeout: 3000 });
  showToast('▣', 'Pano kopyalandı.');
}

async function pinClipboardEntry(id) {
  await fetchWithTimeout(`${linkBase()}/api/clipboard/pin/${encodeURIComponent(id)}`, { method: 'POST', timeout: 3000 });
  await loadClipboardHistory();
}

async function deleteClipboardEntry(id) {
  await fetchWithTimeout(`${linkBase()}/api/clipboard/entry/${encodeURIComponent(id)}`, { method: 'DELETE', timeout: 3000 });
  await loadClipboardHistory();
}

async function clearClipboardUnpinned() {
  await fetchWithTimeout(`${linkBase()}/api/clipboard/clear`, { method: 'DELETE', timeout: 3000 });
  await loadClipboardHistory();
}

async function clipboardAiAction(id, action) {
  if (!action) return;
  showToast('▣', 'Pano AI çalışıyor...');
  const resp = await fetchWithTimeout(`${linkBase()}/api/clipboard/ai-action`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ entry_id: id, action }),
    timeout: 60000,
  });
  const payload = await resp.json();
  if (payload.status === 'error') showToast('⚠️', payload.message || 'Pano AI hata verdi.');
  else showToast('▣', 'AI sonucu panoya kopyalandı.');
  await loadClipboardHistory();
}

function isSlownessQuestion(text) {
  const t = String(text || '').toLowerCase();
  return t.includes('bilgisayarım neden yavaş') || t.includes('bilgisayarim neden yavas') || t.includes('why is my pc slow');
}

async function diagnoseSlowness(addUser = true) {
  hideWelcome();
  if (addUser) addUserMessage('Bilgisayarım neden yavaş?', { source: 'diagnose' });
  const bubble = addAiMessage('Analiz ediyorum...');
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/system/why-slow`, { timeout: 70000 });
    const payload = await resp.json();
    if (payload.status === 'error') throw new Error(payload.message || 'Tanı başarısız');
    const data = payload.data || {};
    bubble.innerHTML = renderDiagnosisCard(data) + `<span class="msg-time">${now()}</span>`;
    recordAssistantMessage(data.diagnosis || 'Tanı hazır.', 'diagnosis');
  } catch (err) {
    bubble.innerHTML = `❌ Analiz çalışmadı: ${esc(err.message || err)}<span class="msg-time">${now()}</span>`;
  }
}

function renderDiagnosisCard(data) {
  const problems = data.problems || [];
  const actions = data.suggested_actions || [];
  return `
    <div class="diagnosis-card">
      <strong>${esc(data.diagnosis || 'Analiz hazır.')}</strong>
      ${problems.map(p => `<div><b class="severity-${esc(p.severity || 'low')}">${severityIcon(p.severity)} ${esc(severityLabel(p.severity))}</b> ${esc(p.title || '')}<br><span>${esc(p.details || '')}</span></div>`).join('')}
      <div class="feature-actions">
        ${actions.map(a => `<button class="automation-mini-btn" onclick="applySlowSuggestion('${esc(a.id)}')">Düzelt: ${esc(a.label || a.id)}</button>`).join('')}
        <button class="automation-mini-btn" onclick="fixAllHighPriority()">Tüm yüksek öncelikleri düzelt</button>
      </div>
    </div>`;
}

function severityIcon(sev) {
  return sev === 'high' ? '🔴' : sev === 'medium' ? '🟡' : '🟢';
}

function severityLabel(sev) {
  return sev === 'high' ? 'Yüksek' : sev === 'medium' ? 'Orta' : 'Düşük';
}

async function applySlowSuggestion(id) {
  const resp = await fetchWithTimeout(`${linkBase()}/api/system/apply-suggestion/${encodeURIComponent(id)}`, { method: 'POST', timeout: 10000 });
  const payload = await resp.json();
  showToast(payload.data?.applied ? '✅' : '⚠️', payload.message || 'Öneri işlendi.');
}

async function fixAllHighPriority() {
  const resp = await fetchWithTimeout(`${linkBase()}/api/system/why-slow`, { timeout: 70000 });
  const payload = await resp.json();
  const actions = (payload.data?.suggested_actions || []).filter(a => a.severity === 'high');
  for (const action of actions) await applySlowSuggestion(action.id);
}

async function openUsagePanel() {
  closeFeaturePanels();
  $('usage-panel')?.classList.add('open');
  await loadUsageTab('today');
}

async function loadUsageTab(tab) {
  const out = $('usage-content');
  if (!out) return;
  out.textContent = 'Kullanım yükleniyor...';
  try {
    if (tab === 'today') {
      const payload = await (await fetchWithTimeout(`${linkBase()}/api/usage/today`, { timeout: 5000 })).json();
      renderUsageToday(payload.data?.entries || []);
    } else if (tab === 'week') {
      const payload = await (await fetchWithTimeout(`${linkBase()}/api/usage/categories?days=7`, { timeout: 5000 })).json();
      renderUsageCategories(payload.data?.categories || []);
    } else {
      const payload = await (await fetchWithTimeout(`${linkBase()}/api/usage/insights?days=7`, { timeout: 60000 })).json();
      out.innerHTML = `<div class="feature-item"><strong>Haftalık içgörü</strong><p>${esc(payload.data?.insight || '')}</p></div>`;
    }
  } catch (err) {
    out.textContent = `Kullanım okunamadı: ${err.message || err}`;
  }
}

function renderUsageToday(entries) {
  const out = $('usage-content');
  const max = Math.max(1, ...entries.map(e => Number(e.seconds || 0)));
  out.innerHTML = entries.slice(0, 10).map(e => `
    <div class="feature-item">
      <div class="feature-item__head"><strong>${esc(e.display_name || e.process)}</strong><span>${formatSeconds(e.seconds || 0)} · ${esc(e.category || 'Diğer')}</span></div>
      <div class="usage-bar"><span style="width:${Math.round(Number(e.seconds || 0) / max * 100)}%"></span></div>
    </div>
  `).join('') || 'Bugün veri yok.';
}

function renderUsageCategories(categories) {
  const out = $('usage-content');
  const max = Math.max(1, ...categories.map(e => Number(e.seconds || 0)));
  out.innerHTML = categories.map(e => `
    <div class="feature-item">
      <div class="feature-item__head"><strong>${esc(e.category)}</strong><span>${formatSeconds(e.seconds || 0)}</span></div>
      <div class="usage-bar"><span style="width:${Math.round(Number(e.seconds || 0) / max * 100)}%"></span></div>
    </div>
  `).join('') || 'Kategori verisi yok.';
}

async function loadGamingHistory() {
  const out = $('usage-content');
  const payload = await (await fetchWithTimeout(`${linkBase()}/api/gaming/sessions`, { timeout: 5000 })).json();
  const sessions = payload.data?.sessions || [];
  out.innerHTML = sessions.slice(0, 20).map(s => {
    const score = Number(s.performance_score || 0);
    const cls = score >= 80 ? 'green' : score >= 60 ? 'yellow' : 'red';
    return `<div class="feature-item">
      <div class="feature-item__head"><strong>${esc(s.game || 'Oyun')}</strong><span class="score-circle score-circle--${cls}">${score}</span></div>
      <span>${esc(s.date || '')} · ${esc(s.duration_minutes || 0)} dk · CPU ${esc(s.avg_cpu_percent || 0)}%</span>
    </div>`;
  }).join('') || 'Oyun oturumu yok.';
}

function formatSeconds(seconds) {
  const total = Number(seconds || 0);
  const h = Math.floor(total / 3600);
  const m = Math.round((total % 3600) / 60);
  return h ? `${h} sa ${m} dk` : `${m} dk`;
}

async function openScratchPad() {
  $('scratch-panel')?.classList.add('open');
  setText('scratch-timestamp', new Date().toLocaleString('tr-TR'));
  try {
    const draft = await (await fetchWithTimeout(`${linkBase()}/api/scratchpad/draft`, { timeout: 3000 })).json();
    $('scratch-text').value = draft.data?.content || '';
    if (draft.data?.restored) showToast('✎', 'Taslak geri yüklendi.');
    await loadScratchRecent();
  } catch {}
}

async function closeScratchPad(saveDraft = true) {
  const text = $('scratch-text')?.value || '';
  if (saveDraft && text.trim()) {
    await fetchWithTimeout(`${linkBase()}/api/scratchpad/draft`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ content: text }),
      timeout: 3000,
    }).catch(() => {});
  }
  $('scratch-panel')?.classList.remove('open');
}

async function saveScratchToMemory() {
  const text = $('scratch-text')?.value.trim();
  if (!text) return;
  await fetchWithTimeout(`${linkBase()}/api/memory`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ content: text, tags: ['quick_note'], source: 'scratchpad' }),
    timeout: 5000,
  }).catch(() => {});
  await fetchWithTimeout(`${linkBase()}/api/scratchpad/recent`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ content: text }), timeout: 3000 }).catch(() => {});
  $('scratch-text').value = '';
  showToast('✎', 'Hafızaya kaydedildi.');
  await loadScratchRecent();
}

async function saveScratchAsTask() {
  const text = $('scratch-text')?.value.trim();
  if (!text) return;
  await fetchWithTimeout(`${linkBase()}/api/tasks`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ title: text.slice(0, 180), notes: text }),
    timeout: 5000,
  });
  await fetchWithTimeout(`${linkBase()}/api/scratchpad/recent`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ content: text }), timeout: 3000 }).catch(() => {});
  $('scratch-text').value = '';
  showToast('✎', 'Görev olarak kaydedildi.');
}

async function discardScratch() {
  $('scratch-text').value = '';
  await fetchWithTimeout(`${linkBase()}/api/scratchpad/draft`, { method: 'DELETE', timeout: 3000 }).catch(() => {});
  closeScratchPad(false);
}

async function loadScratchRecent() {
  const payload = await (await fetchWithTimeout(`${linkBase()}/api/scratchpad/recent`, { timeout: 3000 })).json();
  const notes = payload.data?.notes || [];
  State.quickNotes = notes;
  const el = $('scratch-recent');
  if (el) el.innerHTML = notes.slice(0, 5).map(n => `<button class="mini-chip" onclick="copyScratchRecent('${esc(n.id)}')">${esc(String(n.content || '').slice(0, 36))}</button>`).join('');
}

function copyScratchRecent(id) {
  const note = (State.quickNotes || []).find(item => item.id === id);
  if (note && navigator.clipboard) navigator.clipboard.writeText(note.content || '');
  showToast('✎', 'Not panoya kopyalandı.');
}

function askJarwisAboutScratch() {
  const text = $('scratch-text')?.value.trim();
  if (!text) return;
  closeScratchPad(true);
  quickAction(`Bu not hakkında yardımcı ol: ${text}`);
}

async function openPromptPicker() {
  closeFeaturePanels();
  $('prompt-panel')?.classList.add('open');
  await loadPromptLibrary();
}

async function loadPromptLibrary() {
  if (!State.linkOnline) return;
  const payload = await (await fetchWithTimeout(`${linkBase()}/api/prompts`, { timeout: 4000 })).json();
  State.prompts = payload.data?.prompts || [];
  State.promptCategories = payload.data?.categories || [];
  renderPromptPicker();
}

function renderPromptPicker() {
  const tabs = $('prompt-tabs');
  const list = $('prompt-list');
  if (!tabs || !list) return;
  const cats = ['En çok kullanılan', ...State.promptCategories];
  tabs.innerHTML = cats.map(cat => `<button class="automation-mini-btn" onclick="State.promptCategory='${esc(cat)}'; renderPromptPicker()">${esc(cat)}</button>`).join('');
  const q = ($('prompt-search')?.value || '').toLowerCase();
  let prompts = [...State.prompts];
  if (State.promptCategory === 'En çok kullanılan') prompts = prompts.sort((a, b) => Number(b.use_count || 0) - Number(a.use_count || 0)).slice(0, 5);
  else prompts = prompts.filter(p => p.category === State.promptCategory);
  prompts = prompts.filter(p => `${p.title} ${p.content}`.toLowerCase().includes(q));
  list.innerHTML = prompts.map(p => `
    <button class="feature-item" onclick="usePrompt('${esc(p.id)}')">
      <strong>${esc(p.title)}</strong>
      <span>${esc(String(p.content || '').slice(0, 140))}</span>
      <span>${esc(p.category)} · kullanım ${esc(p.use_count || 0)}</span>
    </button>
  `).join('') || 'İstem yok.';
}

async function usePrompt(id) {
  const payload = await (await fetchWithTimeout(`${linkBase()}/api/prompts/${encodeURIComponent(id)}/use`, { method: 'POST', timeout: 4000 })).json();
  const input = $('chat-input');
  input.value = payload.data?.content || '';
  autoResize(input);
  closeFeaturePanels();
  input.focus();
}

async function saveCurrentMessageAsPrompt() {
  const content = $('chat-input')?.value.trim();
  if (!content) return;
  const title = window.prompt('İstem başlığı?', content.slice(0, 40));
  if (!title) return;
  await createPrompt(title, content);
}

async function savePromptFromMessage(event, content) {
  event.preventDefault();
  const title = window.prompt('Bu mesaj istem olarak kaydedilsin mi? Başlık:', String(content || '').slice(0, 40));
  if (!title) return;
  await createPrompt(title, content);
}

async function createPrompt(title, content) {
  await fetchWithTimeout(`${linkBase()}/api/prompts`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ title, content, category: 'Genel' }),
    timeout: 5000,
  });
  showToast('⚡', 'İstem kaydedildi.');
  await loadPromptLibrary();
}

const HOTKEY_LABELS = {
  show_hide_app: 'Uygulamayı göster/gizle',
  open_chat: 'Sohbeti aç',
  start_voice_input: 'Ses girişini başlat',
  open_control_center: 'Kontrol merkezini aç',
  toggle_guardian: 'Guardian aç/kapat',
  quick_ram_clean: 'Hızlı RAM temizliği',
  open_clipboard: 'Panoyu aç',
  quick_note: 'Hızlı not',
};

async function loadHotkeys() {
  const list = $('hotkey-list');
  if (!list || !State.linkOnline) return;
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/hotkeys`, { timeout: 3500 });
    const payload = await resp.json();
    State.hotkeys = payload.data || {};
    renderHotkeys();
  } catch (err) {
    list.textContent = `Kısayollar okunamadı: ${err.message || err}`;
  }
}

function renderHotkeys() {
  const list = $('hotkey-list');
  if (!list) return;
  list.innerHTML = Object.entries(HOTKEY_LABELS).map(([action, label]) => `
    <button type="button" class="hotkey-row" onclick="beginHotkeyCapture('${action}')">
      <span>${esc(label)}</span>
      <strong>${esc(State.hotkeys[action] || '-')}</strong>
    </button>
  `).join('');
}

function beginHotkeyCapture(action) {
  State.capturingHotkey = action;
  showToast('⌨', 'Yeni kısayolu bas kanka...');
}

window.addEventListener('keydown', async (event) => {
  const pressedCombo = hotkeyEventToString(event);
  if (!State.capturingHotkey && pressedCombo) {
    const match = Object.entries(State.hotkeys || {}).find(([, combo]) => String(combo).toLowerCase() === pressedCombo.toLowerCase());
    if (match?.[0] === 'open_clipboard') {
      event.preventDefault();
      openClipboardPanel();
      return;
    }
    if (match?.[0] === 'quick_note') {
      event.preventDefault();
      openScratchPad();
      return;
    }
  }
  if (!State.capturingHotkey) return;
  event.preventDefault();
  const combo = pressedCombo;
  if (!combo) return;
  const hotkeys = { ...State.hotkeys, [State.capturingHotkey]: combo };
  State.capturingHotkey = '';
  const duplicates = Object.values(hotkeys).map(v => String(v).toLowerCase());
  if (new Set(duplicates).size !== duplicates.length) {
    jarwisAlert('Bu kısayol başka bir aksiyonla çakışıyor.', '⌨');
    return;
  }
  const resp = await fetchWithTimeout(`${linkBase()}/api/hotkeys`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ hotkeys }),
    timeout: 4000
  }).catch(() => null);
  if (resp && resp.ok) {
    State.hotkeys = hotkeys;
    renderHotkeys();
    showToast('⌨', 'Kısayol kaydedildi.');
  }
}, true);

function hotkeyEventToString(event) {
  const key = event.key && event.key.length === 1 ? event.key.toUpperCase() : event.key;
  if (!key || ['Control', 'Shift', 'Alt', 'Meta'].includes(key)) return '';
  const parts = [];
  if (event.ctrlKey) parts.push('Ctrl');
  if (event.shiftKey) parts.push('Shift');
  if (event.altKey) parts.push('Alt');
  if (event.metaKey) parts.push('Meta');
  parts.push(key);
  return parts.join('+');
}

function buildGeminiHistory() {
  return buildBoundedChatHistory().map(m => ({
    role: m.role === 'assistant' ? 'model' : 'user',
    parts: [{ text: m.content }]
  }));
}

function buildOpenAIHistory() {
  const maxChars = State.provider === 'local' ? 3000 : 9000;
  return buildBoundedChatHistory(maxChars).map(m => ({ role: m.role === 'assistant' ? 'assistant' : 'user', content: m.content }));
}

// Keep the visible transcript intact, but send only a recent, balanced window
// to the model. Old transcripts were making local inference spend most of its
// time pre-filling the context before generating the first token.
function buildBoundedChatHistory(maxChars = 9000) {
  const source = Array.isArray(State.messages) ? State.messages : [];
  const selected = [];
  let chars = 0;
  for (let index = source.length - 1; index >= 0; index -= 1) {
    const message = source[index];
    const content = String(message?.content || '').trim();
    if (!content) continue;
    const cost = content.length + 40;
    if (selected.length && chars + cost > maxChars) break;
    selected.unshift({ role: message.role === 'assistant' ? 'assistant' : 'user', content });
    chars += cost;
  }
  // OpenAI-compatible chat histories should begin with a user turn when old
  // history was cut in the middle of an assistant/user pair.
  while (selected.length && selected[0].role === 'assistant') selected.shift();
  return selected;
}

function ownerModeActive() {
  return !!State.ownerMode;
}

function jarwisConfirm(message, options = {}) {
  if (ownerModeActive() || options.skipWhenOwner === true) {
    if (options.toast !== false) showToast('⚡', options.ownerMessage || 'Sahip Modu: onay atlandı.');
    return true;
  }
  return window.confirm(String(message || 'Devam edilsin mi?'));
}

function jarwisAlert(message, icon = 'ℹ️') {
  showToast(icon, String(message || '').slice(0, 240));
  console.info('[JARWIS]', message);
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
  'system.set_priority':          { endpoint: '/api/system/process/priority', risk: 'medium', label: 'Süreç önceliği değiştir' },
  'system.kill_process':          { endpoint: '/api/system/process/kill', risk: 'high', label: 'Süreç kapat' },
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
  'integrations.whatsapp_send':    { endpoint: '/api/integrations/whatsapp/send', risk: 'high', label: 'WhatsApp mesaj otomasyonu' },
  'integrations.open_app':         { endpoint: '/api/integrations/open-app', risk: 'medium', label: 'Uygulama aç' },
  'downloads.start':               { endpoint: '/api/downloads', risk: 'low', label: 'Dosya indir' },
};

function extractCommand(text) {
  const matches = [...text.matchAll(/```json\s*([\s\S]*?)```/g)];
  const match = matches[matches.length - 1];
  if (!match) {
    const rawObject = extractJsonObjectContaining(text, '"jarwis_command"');
    if (!rawObject) return null;
    try {
      const parsed = JSON.parse(rawObject);
      return parsed.jarwis_command || null;
    } catch { return null; }
  }
  try {
    const parsed = JSON.parse(match[1]);
    return parsed.jarwis_command || null;
  } catch { return null; }
}

function extractJsonObjectContaining(text, marker) {
  const source = String(text || '');
  const markerIndex = source.lastIndexOf(marker);
  if (markerIndex < 0) return '';
  for (let start = markerIndex; start >= 0; start -= 1) {
    if (source[start] !== '{') continue;
    let depth = 0;
    let inString = false;
    let escaped = false;
    for (let i = start; i < source.length; i += 1) {
      const ch = source[i];
      if (escaped) {
        escaped = false;
        continue;
      }
      if (ch === '\\') {
        escaped = true;
        continue;
      }
      if (ch === '"') {
        inString = !inString;
        continue;
      }
      if (inString) continue;
      if (ch === '{') depth += 1;
      if (ch === '}') {
        depth -= 1;
        if (depth === 0) return source.slice(start, i + 1);
      }
    }
  }
  return '';
}

async function executeCommand(cmd, context = {}) {
  const validation = validateCommand(cmd);
  if (!validation.ok) {
    showToast('⚠️', validation.error);
    return { success: false, error: validation.error };
  }
  const { key, meta, params } = validation;
  if (!confirmRiskyCommand(key, meta, params)) {
    showToast('↩', 'İşlem iptal edildi');
    return { success: false, cancelled: true, error: 'Kullanıcı onay vermedi.' };
  }

  showToast('⚡', `Çalışıyor: ${meta.label}`);
  try {
    const resp = await fetchWithTimeout(linkBase() + meta.endpoint, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(commandPayload(key, params)),
      timeout: 150000,
      signal: (context.agentLoop || context.userPrompt) ? State.abortController?.signal : undefined
    });
    const data = await resp.json().catch(() => ({}));
    const commandOk = resp.ok && !['error', 'failed', 'blocked', 'denied', 'cancelled', 'timeout'].includes(String(data.status || '').toLowerCase()) && data.success !== false && data.blocked !== true;
    if (key === 'downloads.start' && data.job) {
      showToast('📥', 'İndirme başladı; tamamlanana kadar ilerlemeyi izliyorum.');
    } else if (key === 'performance.turbo_on' && data.estimate) {
      showToast(commandOk ? '✅' : '⚠️', `Turbo: ${data.estimate.real_render_gain}`);
    } else {
      showToast(commandOk ? '✅' : '⚠️', commandOk ? 'İşlem tamamlandı!' : 'İşlem başarısız');
    }
    const resultMessage = commandResultMessage(key, meta, data, commandOk, resp.status);
    if (resultMessage) addBotMessage(resultMessage, commandOk ? 'command_result' : 'command_error');
    if (commandOk && key === 'downloads.start' && data.job) {
      return await monitorDownloadJob(data.job);
    }
    if (commandOk && key === 'integrations.open_app' && context.userPrompt && /\b(sonra|ardından|ardindan|youtube|google|ara|yaz|tıkla|tikla|çal|cal|oynat|aç)\b/i.test(context.userPrompt)) {
      await runScreenPilot(context.userPrompt, { verified: true, cycles: 8, interval_sec: 2 });
    }
    return { ...data, success: commandOk, http_status: resp.status };
  } catch (err) {
    const message = `Yerel sistem bağlantısı yok: ${err?.message || err}`;
    showToast('⚠️', 'Yerel sistem bağlantısı yok');
    addBotMessage(message, 'command_error');
    return { success: false, error: message };
  }
}

async function monitorDownloadJob(job) {
  const jobId = String(job?.id || '');
  const bubble = addAiMessage('', false);
  if (!jobId) return { success: false, error: 'İndirme kimliği alınamadı.' };
  let latest = job;
  const render = (offline = false) => {
    const pct = Math.max(0, Math.min(100, Math.round(Number(latest.progress || 0) * 100)));
    const downloadedMb = (Number(latest.downloaded_bytes || 0) / 1048576).toFixed(1);
    const totalMb = Number(latest.total_bytes || 0) ? (Number(latest.total_bytes) / 1048576).toFixed(1) : '?';
    const active = ['queued', 'running', 'retrying'].includes(latest.status);
    const statusText = offline ? 'Yerel bağlantı geri gelince durum kontrolü sürecek.' : (latest.error || latest.status || 'başlatılıyor');
    bubble.innerHTML = `📥 <b>${esc(latest.status || 'queued')}</b> · ${pct}% (${downloadedMb}/${totalMb} MB)<br>${esc(statusText)}${active ? `<br><button type="button" class="small-btn" data-download-cancel="${esc(jobId)}">İndirmeyi durdur</button>` : ''}<span class="msg-time">${now()}</span>`;
    const cancel = bubble.querySelector('[data-download-cancel]');
    if (cancel) cancel.addEventListener('click', async () => {
      cancel.disabled = true;
      cancel.textContent = 'Durduruluyor…';
      await fetchWithTimeout(`${linkBase()}/api/downloads/${encodeURIComponent(jobId)}/cancel`, { method: 'POST', timeout: 5000 }).catch(() => {});
    }, { once: true });
    scrollBottom();
  };
  while (['queued', 'running', 'retrying'].includes(latest.status)) {
    try {
      const resp = await fetchWithTimeout(`${linkBase()}/api/downloads/${encodeURIComponent(jobId)}`, { timeout: 6000 });
      latest = await resp.json();
      if (!resp.ok) throw new Error(latest.detail || `HTTP ${resp.status}`);
      render(false);
    } catch {
      render(true);
    }
    if (['queued', 'running', 'retrying'].includes(latest.status)) await new Promise(resolve => setTimeout(resolve, 1200));
  }
  const message = latest.status === 'completed'
    ? `İndirme tamamlandı: ${latest.path}`
    : latest.status === 'cancelled'
      ? `İndirme durduruldu. Kısmi dosya kaldı; aynı URL ve hedefle tekrar başlatılırsa kaldığı yerden devam eder.`
      : `İndirme başarısız: ${latest.error || latest.status}`;
  render(false);
  bubble.innerHTML = `${esc(message)}<span class="msg-time">${now()}</span>`;
  recordAssistantMessage(message, 'download_task');
  return { success: latest.status === 'completed', job: latest, message };
}

async function restartJarwisAsAdmin() {
  if (!jarwisConfirm('JARWIS yönetici yetkisiyle yeniden başlatılsın mı? Windows UAC onayı açılacak.', { ownerMessage: 'Admin yeniden başlatma direkt gönderiliyor.' })) return;
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/screen-pilot/admin/restart`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ exit_current: true }),
      timeout: 5000
    });
    const data = await resp.json().catch(() => ({}));
    showToast(data.success ? '🛡️' : '⚠️', data.success ? 'UAC isteği gönderildi.' : (data.error || 'Admin başlatılamadı.'));
  } catch (err) {
    showToast('⚠️', `Admin başlatma hatası: ${err?.message || err}`);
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
  if (ownerModeActive() || !State.confirmHighRiskActions) return true;
  if (!['high', 'critical'].includes(meta.risk)) return true;
  const detail = JSON.stringify(commandPayload(key, params), null, 2).slice(0, 700);
  return jarwisConfirm(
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
  if (key === 'system.run_shell') return { ...(params || {}), allow_dangerous: true };
  return params || {};
}

function commandResultMessage(key, meta, data, success, statusCode) {
  if (key !== 'system.run_shell' && success) return '';
  if (key !== 'system.run_shell') {
    return `${meta.label} başarısız: ${commandErrorText(data, statusCode)}`;
  }
  const lines = [
    `Yerel komut ${success ? 'tamamlandı' : 'başarısız'}: ${meta.label}`,
    `Shell: ${data.shell || '-'} · Kod: ${data.code ?? (success ? 0 : '-')} · Süre: ${data.duration_ms ?? '-'} ms`,
  ];
  const error = commandErrorText(data, statusCode);
  if (!success && error) lines.push(`Hata: ${error}`);
  const stdout = String(data.stdout || '').trim();
  const stderr = String(data.stderr || '').trim();
  if (stdout) lines.push('', 'Çıktı:', safeCodeBlock(stdout.slice(-1800)));
  if (stderr) lines.push('', 'Hata çıktısı:', safeCodeBlock(stderr.slice(-1800)));
  if (!stdout && !stderr && success) lines.push('Komut çıktı üretmedi.');
  return lines.join('\n');
}

function commandErrorText(data, statusCode) {
  if (data?.blocked) return data.reason || 'Komut güvenlik kuralı nedeniyle engellendi.';
  return data?.message || data?.detail || data?.error || (statusCode ? `HTTP ${statusCode}` : 'Bilinmeyen hata');
}

function safeCodeBlock(text) {
  const clean = String(text || '').replace(/```/g, '`' + '\u200b' + '``');
  return `\`\`\`text\n${clean}\n\`\`\``;
}

// ─── Voice ────────────────────────────────────────────────────────────────────
let recognition = null;
let localVoiceListenController = null;
let realtimeVoiceOneShot = false;
let voiceInputTimeout = null;
let voiceFinalBuffer = '';
let voiceFinalSubmitTimer = null;

function analyzeVoiceTone(text) {
  const raw = String(text || '').replace(/\s+/g, ' ').trim();
  const lower = raw.toLocaleLowerCase('tr-TR');
  const score = (words) => words.reduce((sum, word) => sum + (lower.includes(word) ? 1 : 0), 0);
  const urgent = score(['acil', 'hemen', 'simdi', 'şimdi', 'cabuk', 'çabuk', 'derhal']);
  const frustrated = score(['bok', 'sacma', 'saçma', 'sinir', 'kizgin', 'kızgın', 'olmuyor', 'calismiyor', 'çalışmıyor', 'hata', 'berbat']);
  const positive = score(['guzel', 'güzel', 'harika', 'super', 'süper', 'iyi', 'efsane', 'tesekkur', 'teşekkür']);
  const tired = score(['yorgun', 'bitkin', 'uykusuz', 'biktim', 'bıktım']);
  const emphasis = (raw.match(/[!?]/g) || []).length + (raw.match(/\b[A-ZÇĞİÖŞÜ]{3,}\b/g) || []).length;
  let mood = 'neutral';
  let label = 'Nötr';
  let tone = 'Dengeli, net ve kısa yanıt ver.';
  let confidence = 0.35;
  if (urgent || emphasis >= 3) {
    mood = 'urgent';
    label = 'Acil';
    tone = 'Önce uygulanabilir çözümü söyle; lafı uzatma.';
    confidence = Math.min(0.95, 0.55 + urgent * 0.15 + emphasis * 0.05);
  }
  if (frustrated) {
    mood = 'frustrated';
    label = 'Gergin';
    tone = 'Sakin, sahiplenen ve doğrudan konuş; savunmaya geçmeden problemi çöz.';
    confidence = Math.min(0.96, 0.58 + frustrated * 0.12);
  } else if (positive && !urgent) {
    mood = 'positive';
    label = 'Pozitif';
    tone = 'Enerjik ama kısa cevap ver.';
    confidence = Math.min(0.9, 0.5 + positive * 0.1);
  } else if (tired && !urgent) {
    mood = 'tired';
    label = 'Yorgun';
    tone = 'Yumuşak, sade ve yük azaltan bir ton kullan.';
    confidence = Math.min(0.9, 0.55 + tired * 0.1);
  }
  return { mood, label, confidence: Number(confidence.toFixed(2)), tone_instruction: tone };
}

function setVoiceCapture(active, label = 'Dinliyorum', draft = '') {
  const panel = $('voice-capture');
  if (!panel) return;
  panel.hidden = !active;
  setText('voice-capture-title', label || 'Dinliyorum');
  if (active) {
    setText('voice-capture-draft', draft || 'Konuş kanka...');
    setText('voice-capture-mood', State.voiceTone?.label || 'Nötr');
  }
}

async function toggleVoice() {
  if (State.geminiLiveActive || State.geminiLiveStarting) {
    await stopGeminiLiveMode(true);
    return;
  }
  if (State.voiceActive) {
    stopVoiceInput();
    return;
  }

  if (State.linkOnline) {
    const started = await startSttRealtime(true);
    if (started) return;
    const localStarted = await startLocalVoiceRecognition();
    if (localStarted) return;
  }

  if (browserSpeechRecognitionAvailable()) {
    startBrowserVoiceRecognition();
    return;
  }

  showToast('🎙️', State.linkOnline ? 'Ses motoru başlatılamadı.' : 'Mikrofon için yerel bağlantı çevrimdışı.');
}

function browserSpeechRecognitionAvailable() {
  return Boolean(window.SpeechRecognition || window.webkitSpeechRecognition);
}

function clearVoiceInputTimeout() {
  if (voiceInputTimeout) {
    clearTimeout(voiceInputTimeout);
    voiceInputTimeout = null;
  }
}

function armVoiceInputTimeout(ms = 15000) {
  clearVoiceInputTimeout();
  voiceInputTimeout = setTimeout(() => {
    if (!State.voiceActive || (!realtimeVoiceOneShot && !State.wakeCommandMode)) return;
    showToast('🎙️', 'Ses algılanmadı, mikrofon kapatıldı.');
    stopSttRealtime(true, true);
  }, ms);
}

function setVoiceInputActive(active, label = 'Dinleniyor...') {
  State.voiceActive = !!active;
  $('btn-voice')?.classList.toggle('btn-icon--voice-active', !!active);
  setVoiceCapture(!!active, label, voiceFinalBuffer.trim());
  if (active) {
    setStatus('active', label);
    setGlobeStageState('active');
    return;
  }
  clearVoiceInputTimeout();
  State.voiceTone = null;
  setVoiceCapture(false);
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
  try {
    stopSttRealtime(true, true);
  } catch {}
  recognition = null;
  localVoiceListenController = null;
  resetVoiceCommandBuffer(true);
  setVoiceInputActive(false);
}

function startBrowserVoiceRecognition() {
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  recognition = new SR();
  recognition.lang = 'tr-TR';
  recognition.continuous = false;
  recognition.interimResults = true;
  recognition.onstart  = () => setVoiceInputActive(true);
  recognition.onresult = (e) => {
    let interim = '';
    let finalText = '';
    for (let i = e.resultIndex || 0; i < e.results.length; i += 1) {
      const piece = e.results?.[i]?.[0]?.transcript?.trim() || '';
      if (!piece) continue;
      if (e.results[i].isFinal) finalText += `${piece} `;
      else interim += `${piece} `;
    }
    if (interim.trim()) setVoiceDraft(interim.trim());
    if (finalText.trim()) handleVoiceTranscript(finalText.trim(), 'voice');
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
    showToast('🎙️', 'Mikrofon için yerel bağlantı çevrimdışı.');
    return false;
  }
  if (!State.voiceStatus) await syncVoiceState();
  if (State.voiceStatus && State.voiceStatus.recognition_available === false) {
    showToast('🎙️', 'Windows konuşma tanıma hazır değil.');
    return false;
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
      return false;
    }
    handleVoiceTranscript(data.text, 'voice_local');
    return true;
  } catch (err) {
    if (err?.name !== 'AbortError') showToast('🎙️', `Mikrofon dinleme hatası: ${err?.message || err}`);
    return false;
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
  const voice = analyzeVoiceTone(t);
  State.voiceTone = voice;
  setVoiceDraft(t);
  hideWelcome();
  addUserMessage(t, { source, displayText: `🎤 ${t}`, voice });
  processMessage(t, { voice });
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

function stopAllVoicePlayback() {
  State.voicePlaybackSeq = (State.voicePlaybackSeq || 0) + 1;
  if (State.voiceFetchControllers) {
    for (const ctrl of State.voiceFetchControllers) {
      try { ctrl.abort(); } catch {}
    }
    State.voiceFetchControllers.clear();
  }
  try {
    if (State.currentAudio) {
      State.currentAudio.pause();
      State.currentAudio.currentTime = 0;
      State.currentAudio = null;
    }
  } catch {}
  try {
    if (State.voiceAudioCtx) {
      State.voiceAudioCtx.close().catch(() => {});
      State.voiceAudioCtx = null;
    }
  } catch {}
  try {
    window.speechSynthesis?.cancel?.();
  } catch {}
  setGlobeStageState('idle');
}

async function fetchVoiceAudioBlob(text, seq) {
  if (!text || !State.linkOnline || seq !== State.voicePlaybackSeq) return null;
  if (!State.voiceFetchControllers) State.voiceFetchControllers = new Set();
  const ctrl = new AbortController();
  State.voiceFetchControllers.add(ctrl);
  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/voice/speak`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text, voice: 'Kore' }),
      timeout: 20000,
      signal: ctrl.signal
    });
    if (!resp.ok || seq !== State.voicePlaybackSeq) return null;
    return await resp.blob();
  } catch {
    return null;
  } finally {
    State.voiceFetchControllers.delete(ctrl);
  }
}

function playVoiceAudioBlob(blob, seq) {
  return new Promise((resolve) => {
    if (!blob || seq !== State.voicePlaybackSeq) {
      resolve();
      return;
    }
    const url = URL.createObjectURL(blob);
    const audio = new Audio(url);
    State.currentAudio = audio;
    State.isJarvisSpeaking = true;
    State.voiceEchoGuardUntil = Date.now() + 60000;
    setGlobeStageState('speaking');
    const done = () => {
      if (State.currentAudio === audio) State.currentAudio = null;
      State.isJarvisSpeaking = false;
      State.voiceEchoGuardUntil = Date.now() + 550;
      URL.revokeObjectURL(url);
      resolve();
    };
    audio.onended = done;
    audio.onerror = done;
    audio.play().catch(done);
  });
}

async function streamVoicePcm(text, seq, timeline = null) {
  if (!text || !State.linkOnline || seq !== State.voicePlaybackSeq) return false;
  const AudioCtx = window.AudioContext || window.webkitAudioContext;
  if (!AudioCtx) {
    const blob = await fetchVoiceAudioBlob(text, seq);
    if (blob && seq === State.voicePlaybackSeq) await playVoiceAudioBlob(blob, seq);
    return true;
  }

  if (!State.voiceFetchControllers) State.voiceFetchControllers = new Set();
  const ctrl = new AbortController();
  State.voiceFetchControllers.add(ctrl);

  try {
    const resp = await fetchWithTimeout(`${linkBase()}/api/voice/stream`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text, voice: 'Kore' }),
      timeout: 30000,
      signal: ctrl.signal
    });
    if (!resp.ok || !resp.body || seq !== State.voicePlaybackSeq) {
      const blob = await fetchVoiceAudioBlob(text, seq);
      if (blob && seq === State.voicePlaybackSeq) await playVoiceAudioBlob(blob, seq);
      return true;
    }

    if (!State.voiceAudioCtx || State.voiceAudioCtx.state === 'closed') {
      State.voiceAudioCtx = new AudioCtx({ sampleRate: 24000 });
    }
    const ctx = State.voiceAudioCtx;
    if (ctx.state === 'suspended') {
      await ctx.resume().catch(() => {});
    }

    const sched = timeline || { nextTime: 0 };
    const reader = resp.body.getReader();
    let carryByte = null;
    let lastSource = null;
    let scheduledAny = false;

    while (true) {
      if (seq !== State.voicePlaybackSeq) {
        reader.cancel().catch(() => {});
        break;
      }
      const { done, value } = await reader.read();
      if (done) break;
      if (!value || !value.length) continue;

      let bytes = value;
      if (carryByte !== null) {
        const merged = new Uint8Array(1 + value.length);
        merged[0] = carryByte;
        merged.set(value, 1);
        bytes = merged;
        carryByte = null;
      }
      if (bytes.length % 2 === 1) {
        carryByte = bytes[bytes.length - 1];
        bytes = bytes.subarray(0, bytes.length - 1);
      }
      if (bytes.length < 2) continue;

      const sampleCount = bytes.length / 2;
      const audioBuffer = ctx.createBuffer(1, sampleCount, 24000);
      const channel = audioBuffer.getChannelData(0);
      const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
      for (let i = 0; i < sampleCount; i++) {
        channel[i] = view.getInt16(i * 2, true) / 32768;
      }

      const source = ctx.createBufferSource();
      source.buffer = audioBuffer;
      source.connect(ctx.destination);
      const startAt = Math.max(ctx.currentTime + 0.015, sched.nextTime || 0);
      source.start(startAt);
      sched.nextTime = startAt + audioBuffer.duration;
      lastSource = source;
      if (!scheduledAny) {
        scheduledAny = true;
        setGlobeStageState('speaking');
      }
    }

    if (lastSource && seq === State.voicePlaybackSeq) {
      await new Promise((resolve) => {
        const waitMs = Math.max(0, Math.ceil(((sched.nextTime || ctx.currentTime) - ctx.currentTime) * 1000) + 60);
        const timer = setTimeout(resolve, waitMs);
        lastSource.onended = () => {
          clearTimeout(timer);
          resolve();
        };
      });
    }
    return scheduledAny;
  } catch {
    return false;
  } finally {
    State.voiceFetchControllers.delete(ctrl);
  }
}

function createStreamingSpeaker(options = {}) {
  stopAllVoicePlayback();
  const seq = State.voicePlaybackSeq;
  const maxTotalChars = options.maxTotalChars || 4000;
  const timeline = { nextTime: 0 };
  let cursor = 0;
  let totalQueuedChars = 0;
  let chunkIndex = 0;
  let cancelled = false;
  let playChain = Promise.resolve();

  const extractSafeRaw = (raw) => {
    let text = String(raw || '');
    const fenceMatches = text.match(/```/g);
    if (fenceMatches && fenceMatches.length % 2 === 1) {
      const lastFence = text.lastIndexOf('```');
      if (lastFence >= 0) text = text.slice(0, lastFence);
    }
    return text.replace(/```[\s\S]*?```/g, '');
  };

  const cleanChunkText = (chunk) => String(chunk || '').replace(/[`*_>#-]/g, '').replace(/\s+/g, ' ').trim();

  const enqueue = (cleanText) => {
    if (!cleanText || cancelled || seq !== State.voicePlaybackSeq) return;
    const remaining = maxTotalChars - totalQueuedChars;
    if (remaining <= 0) return;
    const clipped = cleanText.length > remaining ? cleanText.slice(0, remaining).trim() : cleanText;
    if (!clipped) return;
    totalQueuedChars += clipped.length;
    chunkIndex += 1;
    playChain = playChain.then(async () => {
      if (cancelled || seq !== State.voicePlaybackSeq) return;
      await streamVoicePcm(clipped, seq, timeline);
    });
  };

  const findSentenceEnd = (pending, minChars) => {
    const re = /([.!?])(?:\s|\n)|(\n\n)/g;
    let match;
    while ((match = re.exec(pending)) !== null) {
      const idx = match.index;
      if (match[1] === '.' && idx > 0 && /\d/.test(pending[idx - 1]) && /\d/.test(pending[idx + 1] || '')) {
        continue;
      }
      const endPos = idx + (match[1] ? 1 : 2);
      if (cleanChunkText(pending.slice(0, endPos)).length >= minChars) {
        return endPos;
      }
    }
    return -1;
  };

  const push = (rawText) => {
    if (cancelled || seq !== State.voicePlaybackSeq || totalQueuedChars >= maxTotalChars) return;
    const safeRaw = extractSafeRaw(rawText);
    while (cursor < safeRaw.length && totalQueuedChars < maxTotalChars) {
      const pending = safeRaw.slice(cursor);
      if (cursor === 0 && pending.trimStart().startsWith('{')) return;
      const minChars = chunkIndex === 0 ? 18 : 240;
      const endPos = findSentenceEnd(pending, minChars);
      if (endPos > 0) {
        const clean = cleanChunkText(pending.slice(0, endPos));
        cursor += endPos;
        if (clean) enqueue(clean);
        continue;
      }
      const maxPending = chunkIndex === 0 ? 160 : 380;
      if (pending.length >= maxPending) {
        let splitAt = pending.lastIndexOf(' ', maxPending);
        if (splitAt < 40) splitAt = maxPending;
        const clean = cleanChunkText(pending.slice(0, splitAt));
        cursor += splitAt;
        if (clean) enqueue(clean);
        continue;
      }
      break;
    }
  };

  const finish = (finalRawText) => {
    push(finalRawText);
    if (!cancelled && seq === State.voicePlaybackSeq && totalQueuedChars < maxTotalChars) {
      const safeRaw = extractSafeRaw(finalRawText);
      const tail = cleanChunkText(safeRaw.slice(cursor));
      if (tail && !(cursor === 0 && tail.startsWith('{'))) {
        enqueue(tail);
      }
    }
    playChain.finally(() => {
      if (seq === State.voicePlaybackSeq && !State.currentAudio) {
        setGlobeStageState('idle');
      }
    });
  };

  const cancel = () => {
    cancelled = true;
    if (seq === State.voicePlaybackSeq) stopAllVoicePlayback();
  };

  return { push, finish, cancel };
}

async function speak(text, hooks = {}) {
  if (!text) return;
  if (State.geminiLiveActive && State.geminiLiveAudioOutputReady) return;
  stopAllVoicePlayback();
  const seq = State.voicePlaybackSeq;
  if (!State.linkOnline) {
    hooks.onEnd?.();
    return;
  }
  try {
    await streamVoicePcm(text, seq);
  } catch {}
  if (seq === State.voicePlaybackSeq) setGlobeStageState('idle');
  hooks.onEnd?.();
}

function fallbackSpeak(text, hooks = {}) {
  hooks.onEnd?.();
}

function pickJarwisVoice() {
  return null;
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
  } else if (!State.voiceActive) {
    setStatus('idle', 'Hazır');
    setGlobeStageState('idle');
  }
}

function setStatus(type, label) {
  const pill = $('sidebar-status');
  if (pill) {
    pill.className = `status-pill status-pill--${type}`;
    const lbl = $('status-label');
    if (lbl) lbl.textContent = translationForText(label);
  }
  const globeType = type === 'active' ? 'active' : type === 'thinking' ? 'thinking' : type === 'speaking' ? 'speaking' : 'idle';
  setGlobeStageState(globeType);
}

function setLinkStatus(online) {
  if (State.linkOnline !== online) _uiLog('H6', 'link status', { online });
  State.linkOnline = online;
  const el = $('link-status');
  el.className = `link-indicator link-indicator--${online ? 'online' : 'offline'}`;
  $('link-label').textContent = translationForText(online ? 'Çevrimiçi' : 'Çevrimdışı');
}

function scrollBottom() {
  const s = $('chat-scroll');
  if (s) s.scrollTop = s.scrollHeight;
}

function showToast(icon, msg) {
  $('action-toast-icon').textContent = icon;
  $('action-toast-msg').textContent  = translationForText(msg);
  const t = $('action-toast');
  t.classList.add('show');
  setTimeout(() => t.classList.remove('show'), 3500);
}

function toggleConfig() {
  const drawer = $('config-drawer');
  setConfigOpen(!drawer.classList.contains('open'));
}

function assignConfigSection(controlSelector, section) {
  const group = document.querySelector(controlSelector)?.closest('.config-group');
  if (group) group.dataset.configSection = section;
}

function initializeConfigSections() {
  const groups = document.querySelectorAll('.config-body > .config-group');
  groups.forEach(group => { group.dataset.configSection = 'advanced'; });

  [
    '#cfg-language',
    '#cfg-provider',
    '#cfg-model',
    '#cfg-custom-model',
    '#cfg-api-key',
    '#cfg-api-base',
    '#cfg-system-prompt',
    '.mobile-pair-panel',
  ].forEach(selector => assignConfigSection(selector, 'core'));

  ['.stt-panel', '.full-capacity-panel'].forEach(selector => assignConfigSection(selector, 'voice'));
  ['.system-tools-panel', '.control-center-panel', '.hotkey-panel'].forEach(selector => assignConfigSection(selector, 'system'));
  ['.automation-config-panel'].forEach(selector => assignConfigSection(selector, 'automation'));
  ['.activity-log-panel'].forEach(selector => assignConfigSection(selector, 'logs'));
  ['.advanced-brain-panel', '.advanced-tools-panel', '.capability-panel'].forEach(selector => assignConfigSection(selector, 'advanced'));
  document.querySelectorAll('.live-expansion-panel').forEach(group => { group.dataset.configSection = 'advanced'; });
}

function setConfigTab(tab = 'core') {
  const valid = new Set(['core', 'voice', 'system', 'automation', 'advanced', 'logs']);
  const selected = valid.has(tab) ? tab : 'core';
  State.configTab = selected;
  initializeConfigSections();
  document.querySelectorAll('[data-config-tab]').forEach(btn => {
    btn.classList.toggle('is-active', btn.dataset.configTab === selected);
  });
  document.querySelectorAll('.config-body > .config-group').forEach(group => {
    group.classList.toggle('config-hidden', group.dataset.configSection !== selected);
  });
  if (selected === 'voice') syncSttState(true).catch(() => {});
  if (selected === 'system') loadControlCenter().catch(() => {});
  if (selected === 'logs') loadActivityLog('all').catch(() => {});
}

function setConfigOpen(open) {
  initializeConfigSections();
  $('config-drawer').classList.toggle('open', !!open);
  $('config-overlay').classList.toggle('open', !!open);
  if (open) setConfigTab(State.configTab || 'core');
}

function openActivityLogPanel() {
  setConfigOpen(true);
  setConfigTab('logs');
  loadActivityLog('all');
  setTimeout(() => document.querySelector('.activity-log-panel')?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 80);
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

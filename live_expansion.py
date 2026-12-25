"""Live expansion registry for production-facing JARWIS features."""

from __future__ import annotations

import json
import time
from copy import deepcopy
from pathlib import Path
from typing import Any


REGISTRY_VERSION = 2

EXCLUDED_FEATURES: tuple[dict[str, Any], ...] = (
    {
        "original_number": 10,
        "id": "admin-required-operation-split",
        "title": "Admin gerektiren işlem ayrımı",
        "reason": "Product decision: this expansion pass keeps admin-permission work out.",
    },
    {
        "original_number": 14,
        "id": "persistent-high-risk-permission-memory",
        "title": "Yüksek riskli aksiyonlarda kalıcı izin politikası",
        "reason": "Product decision: persistent permission memory is intentionally not added.",
    },
)

LIVE_EXPANSION_FEATURES: tuple[dict[str, Any], ...] = (
    {
        "original_number": 1,
        "id": "first-run-setup-wizard",
        "category": "startup",
        "title": "İlk kurulum sihirbazı",
        "module": "settings_store + WebHUD config drawer",
        "status": "wired",
        "priority": "P0",
        "risk": "low",
        "surface": ["backend", "webhud"],
        "existing_support": ["/api/settings", "/api/settings/first-run/complete"],
        "next_action": "Provider, model, voice and default automation checks stay in the first-run flow.",
    },
    {
        "original_number": 2,
        "id": "secure-api-key-vault",
        "category": "startup",
        "title": "Güvenli API key vault sistemi",
        "module": "settings_store",
        "status": "wired",
        "priority": "P0",
        "risk": "low",
        "surface": ["backend"],
        "existing_support": ["Fernet machine-bound secret store", "/api/settings"],
        "next_action": "Keep raw keys out of WebHUD localStorage and expose only api_key_saved metadata.",
    },
    {
        "original_number": 3,
        "id": "provider-model-test-panel",
        "category": "startup",
        "title": "Provider/model bağlantı test paneli",
        "module": "model_router + WebHUD settings",
        "status": "partial",
        "priority": "P1",
        "risk": "low",
        "surface": ["backend", "webhud"],
        "existing_support": ["/api/model/router/status"],
        "next_action": "Add real latency probes per provider adapter before marking this fully wired.",
    },
    {
        "original_number": 4,
        "id": "offline-degraded-mode",
        "category": "startup",
        "title": "Offline/degraded mode ekranı",
        "module": "startup state + WebHUD status",
        "status": "partial",
        "priority": "P0",
        "risk": "low",
        "surface": ["backend", "webhud"],
        "existing_support": ["/api/health", "/api/full-capacity/status"],
        "next_action": "Show degraded reasons directly in startup and settings panels.",
    },
    {
        "original_number": 5,
        "id": "auto-update-rollback",
        "category": "startup",
        "title": "Otomatik güncelleme ve rollback",
        "module": "jarwis_services + rollback_manager",
        "status": "wired",
        "priority": "P1",
        "risk": "medium",
        "surface": ["backend", "webhud"],
        "existing_support": ["/api/updates/check", "/api/rollback", "/api/rollback/undo"],
        "next_action": "Bind installer/channel metadata before enabling unattended update apply.",
    },
    {
        "original_number": 6,
        "id": "settings-profile-backup-restore",
        "category": "startup",
        "title": "Ayar/profil yedekleme ve geri yükleme",
        "module": "BackupManager",
        "status": "wired",
        "priority": "P0",
        "risk": "medium",
        "surface": ["backend", "webhud"],
        "existing_support": ["/api/backup/status", "/api/backup/export", "/api/backup/import"],
        "next_action": "Keep secrets excluded from backup payloads.",
    },
    {
        "original_number": 7,
        "id": "crash-safe-startup",
        "category": "startup",
        "title": "Crash sonrası güvenli başlatma modu",
        "module": "startup health + freeze_rescue",
        "status": "registered",
        "priority": "P1",
        "risk": "low",
        "surface": ["backend"],
        "existing_support": ["/api/freeze/scan"],
        "next_action": "Persist last clean shutdown marker and offer safe-start on repeated crashes.",
    },
    {
        "original_number": 8,
        "id": "versioned-config-migration",
        "category": "startup",
        "title": "Versiyonlu config migration sistemi",
        "module": "settings_store",
        "status": "partial",
        "priority": "P0",
        "risk": "low",
        "surface": ["backend"],
        "existing_support": ["default merging in settings_store"],
        "next_action": "Add explicit schema_version migration steps for destructive config changes.",
    },
    {
        "original_number": 9,
        "id": "action-risk-engine",
        "category": "safety",
        "title": "Risk seviyesi motoru",
        "module": "command parser + live expansion registry",
        "status": "partial",
        "priority": "P0",
        "risk": "low",
        "surface": ["backend", "webhud"],
        "existing_support": ["ACTION_CONFIG risk map", "/api/live-expansion"],
        "next_action": "Move final action risk evaluation to backend schemas.",
    },
    {
        "original_number": 11,
        "id": "local-link-token-validation",
        "category": "safety",
        "title": "Local-Link token doğrulaması",
        "module": "FastAPI bridge",
        "status": "partial",
        "priority": "P0",
        "risk": "low",
        "surface": ["backend"],
        "existing_support": ["startup token generated at runtime", "loopback CORS allowlist"],
        "next_action": "Require the startup token on browser-originated mutation endpoints.",
    },
    {
        "original_number": 12,
        "id": "local-action-audit-log",
        "category": "safety",
        "title": "Her sistem aksiyonu için audit log",
        "module": "ActionLog middleware",
        "status": "wired",
        "priority": "P0",
        "risk": "low",
        "surface": ["backend", "webhud"],
        "existing_support": ["/api/activity-log", "POST/PUT/PATCH/DELETE middleware logging"],
        "next_action": "Attach actor/device metadata to mobile-originated events.",
    },
    {
        "original_number": 13,
        "id": "command-dry-run-preview",
        "category": "safety",
        "title": "Komut çalıştırmadan önce dry-run önizleme",
        "module": "automation + tools",
        "status": "partial",
        "priority": "P0",
        "risk": "medium",
        "surface": ["backend", "webhud"],
        "existing_support": ["automation rule simulate", "smart file dry-run", "browser task dry-run"],
        "next_action": "Expose one shared dry-run endpoint for all high-impact action payloads.",
    },
    {
        "original_number": 15,
        "id": "rollback-records",
        "category": "safety",
        "title": "Firewall/process/service değişiklikleri için geri alma kaydı",
        "module": "rollback_manager",
        "status": "wired",
        "priority": "P0",
        "risk": "medium",
        "surface": ["backend", "webhud"],
        "existing_support": ["/api/rollback", "/api/rollback/undo"],
        "next_action": "Extend rollback records to process priority and firewall profile changes.",
    },
    {
        "original_number": 16,
        "id": "suspicious-command-schema-validator",
        "category": "safety",
        "title": "Şüpheli komutları otomatik engelleyen schema validator",
        "module": "command parser",
        "status": "partial",
        "priority": "P0",
        "risk": "low",
        "surface": ["backend", "webhud"],
        "existing_support": ["shell deny hints", "WebHUD command validation"],
        "next_action": "Centralize command schemas in backend and reject unknown fields.",
    },
    {
        "original_number": 17,
        "id": "game-specific-fps-profiles",
        "category": "gaming",
        "title": "Oyun bazlı FPS profilleri",
        "module": "AutomationEngine + GameOptimizer",
        "status": "wired",
        "priority": "P0",
        "risk": "medium",
        "surface": ["backend", "webhud"],
        "existing_support": ["/api/automation/profiles", "/api/game/status"],
        "next_action": "Tune per-game policy notes for anti-cheat-sensitive games.",
    },
    {
        "original_number": 18,
        "id": "active-game-panel",
        "category": "gaming",
        "title": "Aktif oyun algılama paneli",
        "module": "GameOptimizer + telemetry",
        "status": "wired",
        "priority": "P0",
        "risk": "low",
        "surface": ["backend", "webhud"],
        "existing_support": ["/api/game/status", "/ws/telemetry"],
        "next_action": "Show active profile, turbo state and restore state in one compact panel.",
    },
    {
        "original_number": 19,
        "id": "auto-turbo-on-game-start",
        "category": "gaming",
        "title": "Oyun açılınca otomatik turbo modu",
        "module": "AutomationEngine",
        "status": "wired",
        "priority": "P0",
        "risk": "medium",
        "surface": ["backend"],
        "existing_support": ["default game automation profiles"],
        "next_action": "Keep profile enable/disable toggles visible per game.",
    },
    {
        "original_number": 20,
        "id": "restore-on-game-exit",
        "category": "gaming",
        "title": "Oyun kapanınca restore modu",
        "module": "AutomationEngine + GameOptimizer",
        "status": "wired",
        "priority": "P0",
        "risk": "low",
        "surface": ["backend"],
        "existing_support": ["restore_balanced automation action"],
        "next_action": "Add restore verification details to post-game reports.",
    },
    {
        "original_number": 21,
        "id": "background-priority-manager",
        "category": "gaming",
        "title": "Background process priority yöneticisi",
        "module": "jarwis_core",
        "status": "wired",
        "priority": "P0",
        "risk": "medium",
        "surface": ["backend", "webhud"],
        "existing_support": ["/api/system/background-priority", "/api/system/process/priority"],
        "next_action": "Persist user keep-list and kill-list preferences.",
    },
    {
        "original_number": 22,
        "id": "kill-list-keep-list",
        "category": "gaming",
        "title": "Kullanıcı kontrollü kill list / keep list",
        "module": "performance policy",
        "status": "registered",
        "priority": "P1",
        "risk": "high",
        "surface": ["backend", "webhud"],
        "existing_support": ["/api/live-expansion/performance-policy"],
        "next_action": "Apply keep-list before any automated close/priority action.",
    },
    {
        "original_number": 23,
        "id": "power-plan-manager",
        "category": "gaming",
        "title": "Power plan yönetimi",
        "module": "jarwis_core",
        "status": "wired",
        "priority": "P0",
        "risk": "medium",
        "surface": ["backend", "webhud"],
        "existing_support": ["/api/system/power"],
        "next_action": "Expose active plan drift warnings in Control Center.",
    },
    {
        "original_number": 24,
        "id": "fps-benchmark-gain-report",
        "category": "gaming",
        "title": "FPS benchmark ve kazanç raporu",
        "module": "game_session_tracker",
        "status": "partial",
        "priority": "P1",
        "risk": "low",
        "surface": ["backend", "webhud"],
        "existing_support": ["/api/game/sessions"],
        "next_action": "Accept manual before/after FPS entries and calculate visible gains.",
    },
    {
        "original_number": 25,
        "id": "lossless-scaling-framegen-panel",
        "category": "gaming",
        "title": "Lossless Scaling / Frame Generation entegrasyon paneli",
        "module": "AutomationEngine",
        "status": "partial",
        "priority": "P1",
        "risk": "medium",
        "surface": ["backend", "webhud"],
        "existing_support": ["/api/game/framegen/launch"],
        "next_action": "Detect Steam protocol and installed Lossless Scaling before auto-launch.",
    },
    {
        "original_number": 26,
        "id": "thermal-status-monitoring",
        "category": "gaming",
        "title": "Termal durum izleme",
        "module": "pc_health + gpu_probe",
        "status": "partial",
        "priority": "P1",
        "risk": "low",
        "surface": ["backend"],
        "existing_support": ["/api/pc-health/score"],
        "next_action": "Add optional LibreHardwareMonitor sensor bridge for CPU/GPU temperatures.",
    },
    {
        "original_number": 27,
        "id": "hardware-profile-detection",
        "category": "gaming",
        "title": "Donanım profili çıkarma",
        "module": "system_snapshot + gpu_probe",
        "status": "wired",
        "priority": "P0",
        "risk": "low",
        "surface": ["backend"],
        "existing_support": ["/api/system/snapshot", "/api/full-capacity/status"],
        "next_action": "Cache stable hardware identity for profile-specific recommendations.",
    },
    {
        "original_number": 28,
        "id": "device-class-optimization-policy",
        "category": "gaming",
        "title": "Laptop/desktop’a göre farklı optimizasyon politikası",
        "module": "SystemGuardian",
        "status": "partial",
        "priority": "P1",
        "risk": "medium",
        "surface": ["backend"],
        "existing_support": ["battery health guard", "/api/full-capacity/apply"],
        "next_action": "Split default policy by detected battery/power source.",
    },
    {
        "original_number": 29,
        "id": "automation-profile-editor",
        "category": "automation",
        "title": "Otomasyon profil editörü",
        "module": "AutomationEngine + WebHUD",
        "status": "wired",
        "priority": "P0",
        "risk": "medium",
        "surface": ["backend", "webhud"],
        "existing_support": ["/api/automation/profile", "/api/automation/profiles"],
        "next_action": "Add edit-in-place for existing profiles instead of create-only fields.",
    },
    {
        "original_number": 30,
        "id": "advanced-automation-triggers",
        "category": "automation",
        "title": "Process, zaman, RAM, CPU, ping ve ses tetikleyicileri",
        "module": "AutomationEngine rules",
        "status": "partial",
        "priority": "P0",
        "risk": "medium",
        "surface": ["backend", "webhud"],
        "existing_support": ["/api/automation/rules", "/api/automation/rule"],
        "next_action": "Add ping trigger and voice-command trigger persistence.",
    },
    {
        "original_number": 31,
        "id": "action-chain-builder",
        "category": "automation",
        "title": "Aksiyon zinciri oluşturucu",
        "module": "TaskChainManager + AutomationBuilderV2",
        "status": "wired",
        "priority": "P1",
        "risk": "medium",
        "surface": ["backend", "webhud"],
        "existing_support": ["/api/task-chain/plan", "/api/automation/build"],
        "next_action": "Convert validated task chains into reusable automation templates.",
    },
    {
        "original_number": 32,
        "id": "automation-profile-import-export",
        "category": "automation",
        "title": "Profil import/export",
        "module": "BackupManager + AutomationEngine",
        "status": "partial",
        "priority": "P1",
        "risk": "medium",
        "surface": ["backend"],
        "existing_support": ["/api/backup/export", "/api/backup/import"],
        "next_action": "Add automation-only import/export endpoint with schema validation.",
    },
    {
        "original_number": 33,
        "id": "automation-test-button",
        "category": "automation",
        "title": "Otomasyon test butonu",
        "module": "AutomationEngine",
        "status": "wired",
        "priority": "P0",
        "risk": "low",
        "surface": ["backend", "webhud"],
        "existing_support": ["/api/automation/rule/{rule_id}/simulate"],
        "next_action": "Add profile-level simulation button beside every profile.",
    },
    {
        "original_number": 34,
        "id": "automation-history-error-report",
        "category": "automation",
        "title": "Otomasyon geçmişi ve hata raporu",
        "module": "AutomationEngine + ActionLog",
        "status": "wired",
        "priority": "P0",
        "risk": "low",
        "surface": ["backend", "webhud"],
        "existing_support": ["/api/activity-log", "/api/automation/status"],
        "next_action": "Group automation failures by profile id and last error.",
    },
    {
        "original_number": 35,
        "id": "wake-word-push-to-talk",
        "category": "voice_mobile",
        "title": "Wake word / push-to-talk sistemi",
        "module": "jarwis_voice + WebHUD",
        "status": "partial",
        "priority": "P1",
        "risk": "low",
        "surface": ["desktop", "webhud"],
        "existing_support": ["tray wake listener", "manual voice button"],
        "next_action": "Add configurable global push-to-talk hotkey and offline wake engine option.",
    },
    {
        "original_number": 36,
        "id": "voice-controls",
        "category": "voice_mobile",
        "title": "Ses seçimi, hız, pitch ve efekt paneli",
        "module": "jarwis_voice",
        "status": "partial",
        "priority": "P1",
        "risk": "low",
        "surface": ["backend", "webhud"],
        "existing_support": ["/api/voice/status", "/api/voice/speak"],
        "next_action": "Persist rate, pitch and ambience effect preferences in settings.",
    },
    {
        "original_number": 37,
        "id": "mobile-remote-commands",
        "category": "voice_mobile",
        "title": "Mobil companion üzerinden uzaktan komut",
        "module": "Mobile Companion",
        "status": "wired",
        "priority": "P0",
        "risk": "medium",
        "surface": ["backend", "mobile"],
        "existing_support": ["/api/mobile/command", "/ws/mobile/{device_id}"],
        "next_action": "Keep mobile command allowlist strict and device-scoped.",
    },
    {
        "original_number": 38,
        "id": "clipboard-file-bridge",
        "category": "voice_mobile",
        "title": "Clipboard ve dosya köprüsü",
        "module": "ClipboardManager + Mobile Companion",
        "status": "wired",
        "priority": "P1",
        "risk": "medium",
        "surface": ["backend", "webhud", "mobile"],
        "existing_support": ["/api/clipboard/history", "/api/mobile/clipboard", "/api/mobile/file"],
        "next_action": "Add per-device quota and cleanup policy for transferred files.",
    },
    {
        "original_number": 39,
        "id": "websocket-live-telemetry",
        "category": "voice_mobile",
        "title": "WebSocket canlı telemetri paneli",
        "module": "FastAPI WebSocket telemetry",
        "status": "wired",
        "priority": "P0",
        "risk": "low",
        "surface": ["backend", "webhud"],
        "existing_support": ["/ws/telemetry"],
        "next_action": "Add packet health and reconnect diagnostics to the panel.",
    },
    {
        "original_number": 40,
        "id": "habit-aware-recommendations",
        "category": "voice_mobile",
        "title": "Kullanıcı alışkanlıklarını öğrenen öneri motoru",
        "module": "UsageTracker + CapabilityHub",
        "status": "partial",
        "priority": "P1",
        "risk": "low",
        "surface": ["backend", "webhud"],
        "existing_support": ["/api/usage/insights", "/api/capability/overview"],
        "next_action": "Blend usage patterns, automation history and game sessions into ranked suggestions.",
    },
)

SHOWCASE_FEATURE_ROWS: tuple[tuple[Any, ...], ...] = (
    (1, "jarwis-live-vision", "hero", "JARWIS Live Vision", "Bilgisayar ekranını görür, anlar ve güvenli aksiyon planı çıkarır.", "screen_pilot", "partial", ("screen_pilot",), "Gerçek tıklama/işlem için kullanıcı onayı ve ekran izni gerekir."),
    (2, "jarwis-voice-live", "hero", "JARWIS Voice Live", "Kesilebilir, doğal ve düşük gecikmeli konuşma deneyimi.", "jarwis_voice + STT", "partial", ("voice", "stt"), "Realtime cloud voice için sağlayıcı API key gerekir; yerel TTS/STT ayrı çalışır."),
    (3, "jarwis-recall-lite", "hero", "JARWIS Recall Lite", "PC geçmişini gizlilik öncelikli, yerel aranabilir zaman çizelgesine çevirir.", "usage_tracker + knowledge_base", "partial", ("usage", "knowledge"), "Tam ekran snapshot hafızası bilinçli olarak kullanıcı izniyle tasarlanmalı."),
    (4, "click-to-act", "hero", "Click-to-Act", "Ekranda seçilen metin, hata, dosya veya görsel için anında işlem önerir.", "screen_pilot + command parser", "partial", ("screen_pilot",), "Canlı tıklama otomasyonu güvenlik şemaları tamamlanınca açılmalı."),
    (5, "game-boost-ai", "hero", "Game Boost AI", "Oyunu algılar, FPS profilini uygular ve oturum raporu çıkarır.", "GameOptimizer + GameSessionTracker", "wired", ("game", "automation"), "Gerçek FPS ölçümü oyun overlay verisi veya manuel girişle güçlenir."),
    (6, "one-tap-pc-health", "hero", "One-Tap PC Health", "Bilgisayar neden yavaş sorusuna tanı ve düzeltme planı verir.", "PCHealthMonitor + system analyst", "wired", ("pc_health",), "Donanım sensörleri eklenirse tanı kalitesi artar."),
    (7, "mobile-command-deck", "hero", "Mobile Command Deck", "Telefondan PC komutu, pano ve dosya köprüsü sağlar.", "Mobile Companion", "wired", ("mobile",), "Gerçek cihaz testi için telefon eşleştirme gerekir."),
    (8, "privacy-first-assistant", "hero", "Privacy-First Assistant", "API key vault, yerel log ve izinli aksiyon sistemiyle güven verir.", "settings_store + ActionLog", "wired", ("settings", "action_log"), "Harici AI sağlayıcıya gönderilen içerikler ayrıca kullanıcı tercihiyle yönetilmeli."),
    (9, "automation-marketplace", "hero", "Automation Marketplace", "Oyun, ders, yayın, kodlama ve iş için hazır otomasyon şablonları.", "AutomationEngine templates", "wired", ("automation",), "Online mağaza yerine şu an yerel şablon kütüphanesi olarak çalışır."),
    (10, "memory-brain", "hero", "JARWIS Memory Brain", "Alışkanlıkları öğrenir ve doğru zamanda öneri verir.", "UsageTracker + CapabilityHub", "partial", ("usage", "capability"), "Öneri sıralaması daha fazla kullanım verisiyle kalitelileşir."),
    (11, "smart-file-cleaner", "daily", "Akıllı Dosya Temizleyici", "Büyük, yinelenen, eski ve riskli dosyaları güvenli aday olarak listeler.", "SmartFileCleaner", "wired", ("files",), "Silme yerine dry-run ve karantina güvenli varsayılandır."),
    (12, "downloads-organizer", "daily", "İndirilenler Düzenleyici", "Downloads klasörünü tür, yaş ve boyuta göre analiz eder.", "file insights", "wired", ("files",), "Otomatik taşıma varsayılan kapalı kalmalı."),
    (13, "file-classifier", "daily", "Dosya Sınıflandırıcı", "Dosyanın ne olduğunu ve nereye koyulabileceğini önerir.", "knowledge_base + file analysis", "partial", ("knowledge",), "Dosya taşıma eylemi ayrı onay ister."),
    (14, "document-summarizer", "daily", "PDF/Word/Excel Özetleyici", "Belgeleri özetler ve aksiyon maddelerine böler.", "CapabilityHub productivity", "wired", ("capability",), "Büyük belgelerde token/performans sınırı uygulanmalı."),
    (15, "meeting-summary", "daily", "Toplantı Özeti", "Transkript veya notlardan karar ve aksiyon çıkarır.", "CapabilityHub productivity", "wired", ("capability",), "Canlı toplantı yakalama mikrofon izni ister."),
    (16, "email-draft", "daily", "E-posta Cevap Taslağı", "Kısa maddelerden profesyonel cevap yazar.", "CapabilityHub productivity", "wired", ("capability",), "Gönderme aksiyonu kullanıcı onayına bağlı kalmalı."),
    (17, "messaging-assistant", "daily", "WhatsApp/Telegram Hızlı Mesaj", "Mesaj taslağı ve güvenli bağlantı üretir.", "Integrations", "partial", ("integrations",), "Gerçek gönderim hesap/API ayarı ister."),
    (18, "code-error-explainer", "daily", "Kod Hatası Açıklayıcı", "Hata mesajını neden/çözüm/komut formatında açıklar.", "CapabilityHub code debug", "wired", ("capability",), "Repo context verilirse daha isabetli çalışır."),
    (19, "repo-daily-diff", "daily", "Repo Bugün Ne Değişti", "Projede değişenleri özetler ve riskleri çıkarır.", "knowledge_base + git context", "partial", ("knowledge",), "Git diff analizi için ayrı endpoint güçlendirilebilir."),
    (20, "clipboard-ai", "daily", "Clipboard AI", "Kopyalanan metni özetler, çevirir, düzeltir veya biçimler.", "ClipboardManager", "wired", ("clipboard",), "AI işlemi provider API key durumuna bağlıdır."),
    (21, "focus-mode", "daily", "Odak Modu", "Dikkat dağıtan site/uygulama akışını mola döngüsüyle yönetir.", "FocusManager", "wired", ("focus",), "Hosts tabanlı engelleme admin izni gerektirebilir."),
    (22, "pomodoro-coach", "daily", "Pomodoro + Sesli Mola Koçu", "Odak ve mola döngülerini sesli bildirimle takip eder.", "FocusManager + Voice", "wired", ("focus", "voice"), "Ses motoru olmayan sistemlerde bildirim moduna düşer."),
    (23, "daily-briefing", "daily", "Günlük Brifing", "Hava, görev, sistem ve gündem özetini tek panelde verir.", "CapabilityHub", "wired", ("capability",), "Canlı veri internet bağlantısına bağlıdır."),
    (24, "natural-reminders", "daily", "Akıllı Hatırlatıcı", "Doğal dille alarm, not ve zamanlanmış aksiyon kurar.", "ScheduledActionManager", "wired", ("scheduler",), "Sistem kapatma gibi aksiyonlar risk kontrolünden geçmeli."),
    (25, "app-launch-automation", "daily", "Uygulama Açılınca Otomasyon", "VS Code, Photoshop, oyun veya özel .exe açılınca profil tetikler.", "AutomationEngine", "wired", ("automation",), "Yanlış process eşleşmeleri profil editörüyle düzeltilir."),
    (26, "task-chain", "daily", "Görev Zinciri", "Bir cümleyi çok adımlı iş planına dönüştürür.", "TaskChainManager", "wired", ("task_chain",), "Gerçek çalıştırma öncesi simulate önerilir."),
    (27, "freeze-rescue", "daily", "PC Donma Kurtarıcı", "Donmuş uygulamaları tarar ve güvenli kurtarma seçenekleri sunar.", "FreezeRescue", "wired", ("freeze",), "Terminate aksiyonu dry-run/onay ile kullanılmalı."),
    (28, "startup-analyzer", "daily", "Başlangıç Analizörü", "Windows açılışını yavaşlatan öğeleri analiz eder.", "StartupOptimizer", "wired", ("startup",), "Devre dışı bırakma dry-run sonrası uygulanmalı."),
    (29, "process-map", "daily", "Arka Plan Process Haritası", "Süreçleri ve bağımlılıklarını anlaşılır şekilde gösterir.", "ProcessDependencyMap", "wired", ("process_map",), "Sistem processleri korumalı listede kalır."),
    (30, "battery-health", "daily", "Pil/Laptop Sağlık Önerileri", "Pil, güç planı ve kullanım durumuna göre öneri üretir.", "SystemGuardian + PCHealth", "partial", ("pc_health", "guardian"), "Vendor-specific şarj limiti her cihazda uygulanamaz."),
    (31, "auto-fps-turbo", "gaming", "Oyun Açılınca FPS Turbo", "Oyun başladığında performans profilini otomatik uygular.", "GameOptimizer", "wired", ("game", "automation"), "Anti-cheat hassas oyunlarda agresif kapatma yapılmamalı."),
    (32, "game-exit-restore", "gaming", "Oyun Kapanınca Restore", "Oyun bitince güç ve process ayarlarını geri döndürür.", "GameOptimizer", "wired", ("game",), "Restore sonucu oturum raporuna işlenmeli."),
    (33, "per-game-profiles", "gaming", "Oyun Özel Profilleri", "Valorant, LoL, CS2, Fortnite, Minecraft ve Roblox profilleri.", "AutomationEngine", "wired", ("automation",), "Her oyun için kullanıcı override desteklenmeli."),
    (34, "post-game-report", "gaming", "Oyun Sonrası Karne", "Süre, CPU/RAM/GPU ve performans skorunu özetler.", "GameSessionTracker", "wired", ("game",), "GPU verisi sürücü desteğine bağlıdır."),
    (35, "manual-fps-benchmark", "gaming", "Manuel FPS Benchmark", "Önce/sonra FPS girip gerçek kazancı hesaplar.", "fps benchmark API", "wired", ("game",), "Frame generation ayrı notla raporlanır."),
    (36, "lossless-scaling-panel", "gaming", "Lossless Scaling Paneli", "Frame generation aracını algılama/başlatma akışı sunar.", "AutomationEngine", "partial", ("game",), "Harici uygulama kurulu değilse yalnızca başlatma yönlendirmesi yapılır."),
    (37, "network-gaming-monitor", "gaming", "Ping/Packet-Loss Takibi", "Oyun sırasında bağlantı ve gecikme durumunu izler.", "network telemetry", "partial", ("telemetry",), "Packet loss için ek ağ örnekleme gerekir."),
    (38, "background-priority-tuning", "gaming", "Arka Plan Öncelik Ayarı", "Gereksiz process önceliklerini oyun sırasında düşürür.", "jarwis_core", "wired", ("game",), "Keep-list her zaman önce uygulanmalı."),
    (39, "keep-list-mode", "gaming", "Discord Kalsın, OneDrive Kısılsın", "Kullanıcının koruma ve kısma listesini uygular.", "performance policy", "wired", ("settings",), "Process isimleri sanitize edilir."),
    (40, "thermal-guard", "gaming", "Termal Uyarı", "Sıcaklık yükselirse agresif boost yerine koruma önerir.", "PCHealth + sensors", "partial", ("pc_health",), "Gerçek sıcaklık için LibreHardwareMonitor gibi sensör köprüsü gerekir."),
    (41, "obs-stream-mode", "creator", "OBS/Yayın Modu", "Yayın açılınca performans ve bildirim profilini hazırlar.", "AutomationEngine", "partial", ("automation",), "OBS özel sahne/API entegrasyonu ayrı bağlanabilir."),
    (42, "mic-audio-test", "creator", "Mikrofon/Ses Test Asistanı", "Mikrofon ve ses çıkışı durumunu hızlı test eder.", "jarwis_voice + STT", "partial", ("voice", "stt"), "Gerçek mikrofon testinde cihaz izni gerekir."),
    (43, "video-metadata-writer", "creator", "Video Başlık/Açıklama Üretici", "İçerik fikrinden başlık, açıklama ve etiket çıkarır.", "CapabilityHub media", "wired", ("capability",), "Platforma otomatik yükleme yoktur."),
    (44, "youtube-comment-summary", "creator", "YouTube Yorum/Özet Analizi", "Yorum veya video metnini özetler ve duygu çıkarır.", "CapabilityHub media", "partial", ("capability",), "YouTube veri çekimi API/URL işleyiciyle genişletilmeli."),
    (45, "study-notes", "creator", "Ders Notu Özetleyici", "Ders metnini kısa not ve soru-cevap kartına çevirir.", "CapabilityHub productivity", "wired", ("capability",), "Dosya kaynakları kaliteyi artırır."),
    (46, "exam-study-plan", "creator", "Sınav Çalışma Planı", "Konu, süre ve hedefe göre çalışma programı üretir.", "CapabilityHub tasks", "wired", ("capability",), "Takvime yazma entegrasyonu ayrı onay ister."),
    (47, "screen-math-code-explainer", "creator", "Ekrandaki Matematik/Kod/Hata Açıklaması", "Ekran görüntüsündeki teknik içeriği adım adım açıklar.", "ScreenPilot", "partial", ("screen_pilot",), "OCR/vision provider kalitesi sonucu etkiler."),
    (48, "presentation-outline", "creator", "Sunum Taslağı Üretici", "Konudan sunum akışı, slayt başlıkları ve konuşma notu çıkarır.", "CapabilityHub productivity", "wired", ("capability",), "PPTX üretimi ayrı sunum plugin akışıyla genişletilebilir."),
    (49, "ocr-cleanup", "creator", "Görselden Metin Çıkarma", "Görseldeki metni çıkarır, düzenler ve temizler.", "ScreenPilot + vision", "partial", ("screen_pilot",), "Yerel OCR eklenirse offline çalışabilir."),
    (50, "accessibility-narrator", "creator", "Bu Ekranı Anlat", "Ekranı erişilebilirlik odaklı kısa Türkçe anlatır.", "ScreenPilot + Voice", "partial", ("screen_pilot", "voice"), "Sesli okuma yerel TTS durumuna bağlıdır."),
    (51, "action-log", "security", "Yerel Aksiyon Günlüğü", "Her önemli işlemi zaman ve sonuçla kaydeder.", "ActionLog", "wired", ("action_log",), "Log temizleme kullanıcı kontrolünde kalır."),
    (52, "dry-run-preview", "security", "Riskli Komut Dry-Run", "Komutları çalıştırmadan önce simüle eder veya planlar.", "tool dry-run endpoints", "partial", ("automation", "files"), "Tüm aksiyonlar için merkezi dry-run hâlâ genişletilebilir."),
    (53, "script-safety-scan", "security", "Script/PowerShell Güvenlik Taraması", "Tehlikeli shell kalıplarını engeller.", "run_shell_command guard", "wired", ("scheduler",), "Statik analiz derinleştirilebilir."),
    (54, "encrypted-api-keys", "security", "Şifreli API Anahtarları", "API keyleri yerel, makineye bağlı şifreli vault içinde tutar.", "settings_store", "wired", ("settings",), "Yedeklere secret dahil edilmez."),
    (55, "device-scoped-sharing", "security", "Cihaz Bazlı Pano/Dosya İzni", "Mobil köprü işlemlerini eşleşmiş cihaza bağlar.", "Mobile Companion", "wired", ("mobile",), "Dosya kota/temizlik politikası ayrıca güçlendirilebilir."),
    (56, "secure-mobile-pairing", "security", "Güvenli Mobil Eşleşme", "PIN/QR ile LAN'a gereksiz açılmadan eşleşme başlatır.", "Mobile Companion", "wired", ("mobile",), "LAN gateway phase ayrıca sertleştirilmeli."),
    (57, "rollback-safety", "security", "Firewall/Process/Service Geri Alma", "Riskli değişiklikler için geri alma kayıtları tutar.", "RollbackManager", "wired", ("rollback",), "Firewall ve process priority rollback kapsamı genişletilebilir."),
    (58, "suspicious-connection-alerts", "security", "Şüpheli Bağlantı Bildirimleri", "Aktif bağlantıları ve riskli listener durumlarını gösterir.", "security overview", "wired", ("security",), "Gerçek zamanlı uyarı eşiği kullanıcıya açılabilir."),
    (59, "vpn-ip-leak-check", "security", "VPN/IP Sızıntı Kontrolü", "Public IP ve kill-switch durumunu kontrol eder.", "LeakPreventer", "partial", ("network",), "VPN sağlayıcı entegrasyonu kullanıcı sistemine bağlıdır."),
    (60, "panic-mode", "security", "Panik Modu", "Otomasyonları sakinleştirir, Guardian uygular ve isteğe bağlı kilitler.", "panic payload", "wired", ("guardian", "automation"), "Kilit gibi sistem aksiyonları açık kullanıcı tercihi ister."),
)


def feature_ids() -> list[str]:
    return [feature["id"] for feature in LIVE_EXPANSION_FEATURES]


def showcase_feature_ids() -> list[str]:
    return [str(row[1]) for row in SHOWCASE_FEATURE_ROWS]


def showcase_features(runtime: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    runtime = runtime or {}
    features: list[dict[str, Any]] = []
    for row in SHOWCASE_FEATURE_ROWS:
        number, feature_id, category, title, claim, module, status, checks, note = row
        check_rows = [{"id": str(check), "passed": bool(runtime.get(str(check)))} for check in checks]
        passed = sum(1 for check in check_rows if check["passed"])
        total_checks = len(check_rows)
        quality = _showcase_quality(str(status), passed, total_checks)
        features.append({
            "number": int(number),
            "id": str(feature_id),
            "category": str(category),
            "title": str(title),
            "claim": str(claim),
            "module": str(module),
            "status": str(status),
            "quality": quality,
            "checks": check_rows,
            "passed_checks": passed,
            "total_checks": total_checks,
            "note": str(note),
        })
    return features


def showcase_overview(data_root: Path, runtime: dict[str, Any] | None = None) -> dict[str, Any]:
    state = load_state(data_root)
    enabled = set(state.get("enabled_showcase_features") or showcase_feature_ids())
    features = []
    for feature in showcase_features(runtime):
        feature["enabled"] = feature["id"] in enabled
        features.append(feature)
    by_quality: dict[str, int] = {}
    by_category: dict[str, int] = {}
    for feature in features:
        by_quality[feature["quality"]] = by_quality.get(feature["quality"], 0) + 1
        by_category[feature["category"]] = by_category.get(feature["category"], 0) + 1
    return {
        "success": True,
        "version": REGISTRY_VERSION,
        "total": len(features),
        "enabled_count": sum(1 for feature in features if feature.get("enabled")),
        "counts": {"by_quality": by_quality, "by_category": by_category},
        "features": features,
        "groups": _showcase_groups(features),
        "quality_summary": _showcase_quality_summary(features),
    }


def _showcase_quality(status: str, passed: int, total: int) -> str:
    if total and passed < total:
        return "limited"
    if status == "external":
        return "external_required"
    if status == "partial":
        return "limited"
    if status == "registered":
        return "registered"
    return "passed"


def _showcase_groups(features: list[dict[str, Any]]) -> list[dict[str, Any]]:
    labels = {
        "hero": "Reklamlık Ana Paketler",
        "daily": "Günlük İşe Yarayanlar",
        "gaming": "Oyuncu Paketi",
        "creator": "Creator / Öğrenci Paketi",
        "security": "Güvenlik ve Güven",
    }
    groups = []
    for category, title in labels.items():
        rows = [feature for feature in features if feature["category"] == category]
        groups.append({
            "id": category,
            "title": title,
            "count": len(rows),
            "passed": sum(1 for row in rows if row["quality"] == "passed"),
            "limited": sum(1 for row in rows if row["quality"] == "limited"),
            "external_required": sum(1 for row in rows if row["quality"] == "external_required"),
            "features": rows,
        })
    return groups


def _showcase_quality_summary(features: list[dict[str, Any]]) -> list[str]:
    passed = sum(1 for feature in features if feature["quality"] == "passed")
    limited = sum(1 for feature in features if feature["quality"] == "limited")
    external = sum(1 for feature in features if feature["quality"] == "external_required")
    return [
        f"{passed} reklamlık özellik mevcut modüllerle test kapısından geçiyor.",
        f"{limited} özellik çalışır omurgaya bağlı fakat donanım/API/izin veya ek entegrasyonla tam kaliteye çıkar.",
        f"{external} özellik tamamen harici servis gerektiriyor.",
    ]


def default_state() -> dict[str, Any]:
    now = time.time()
    return {
        "schema_version": REGISTRY_VERSION,
        "enabled": True,
        "installed_at": None,
        "updated_at": now,
        "enabled_features": feature_ids(),
        "enabled_showcase_features": showcase_feature_ids(),
        "notes": {},
    }


def state_path(data_root: Path) -> Path:
    return data_root / "live_expansion_state.json"


def load_state(data_root: Path) -> dict[str, Any]:
    path = state_path(data_root)
    state = default_state()
    try:
        if path.exists():
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                state.update(loaded)
    except (OSError, json.JSONDecodeError):
        pass
    known = set(feature_ids())
    enabled = state.get("enabled_features")
    if not isinstance(enabled, list):
        enabled = feature_ids()
    state["enabled_features"] = [feature_id for feature_id in enabled if feature_id in known]
    missing = [feature_id for feature_id in feature_ids() if feature_id not in state["enabled_features"]]
    state["enabled_features"].extend(missing)
    showcase_known = set(showcase_feature_ids())
    showcase_enabled = state.get("enabled_showcase_features")
    if not isinstance(showcase_enabled, list):
        showcase_enabled = showcase_feature_ids()
    state["enabled_showcase_features"] = [feature_id for feature_id in showcase_enabled if feature_id in showcase_known]
    showcase_missing = [feature_id for feature_id in showcase_feature_ids() if feature_id not in state["enabled_showcase_features"]]
    state["enabled_showcase_features"].extend(showcase_missing)
    state["schema_version"] = REGISTRY_VERSION
    return state


def save_state(data_root: Path, state: dict[str, Any]) -> dict[str, Any]:
    merged = default_state()
    if isinstance(state, dict):
        merged.update(state)
    merged["schema_version"] = REGISTRY_VERSION
    merged["updated_at"] = time.time()
    path = state_path(data_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(merged, indent=2, ensure_ascii=False), encoding="utf-8")
    return merged


def apply_all(data_root: Path) -> dict[str, Any]:
    state = load_state(data_root)
    now = time.time()
    state.update({
        "enabled": True,
        "installed_at": state.get("installed_at") or now,
        "updated_at": now,
        "enabled_features": feature_ids(),
        "enabled_showcase_features": showcase_feature_ids(),
    })
    saved = save_state(data_root, state)
    return {
        "success": True,
        "enabled_count": len(saved["enabled_features"]),
        "excluded": list(EXCLUDED_FEATURES),
        "state": saved,
    }


def update_feature_state(data_root: Path, feature_id: str, enabled: bool) -> dict[str, Any]:
    if feature_id not in feature_ids():
        raise KeyError(feature_id)
    state = load_state(data_root)
    enabled_features = set(state.get("enabled_features") or [])
    if enabled:
        enabled_features.add(feature_id)
    else:
        enabled_features.discard(feature_id)
    state["enabled_features"] = [item["id"] for item in LIVE_EXPANSION_FEATURES if item["id"] in enabled_features]
    return save_state(data_root, state)


def overview(data_root: Path, runtime: dict[str, Any] | None = None) -> dict[str, Any]:
    runtime = runtime or {}
    state = load_state(data_root)
    enabled = set(state.get("enabled_features") or [])
    features = []
    for feature in LIVE_EXPANSION_FEATURES:
        row = deepcopy(feature)
        row["enabled"] = row["id"] in enabled
        row["runtime"] = _runtime_match(row, runtime)
        features.append(row)
    by_status: dict[str, int] = {}
    by_category: dict[str, int] = {}
    for feature in features:
        by_status[feature["status"]] = by_status.get(feature["status"], 0) + 1
        by_category[feature["category"]] = by_category.get(feature["category"], 0) + 1
    return {
        "success": True,
        "version": REGISTRY_VERSION,
        "total": len(features),
        "enabled_count": sum(1 for item in features if item["enabled"]),
        "excluded_count": len(EXCLUDED_FEATURES),
        "excluded": list(EXCLUDED_FEATURES),
        "counts": {
            "by_status": by_status,
            "by_category": by_category,
        },
        "state": state,
        "features": features,
        "groups": _groups(features),
        "next_best_actions": _next_best_actions(features),
    }


def _groups(features: list[dict[str, Any]]) -> list[dict[str, Any]]:
    labels = {
        "startup": "Startup, Setup, Recovery",
        "safety": "Safety, Validation, Logs",
        "gaming": "Gaming And Performance",
        "automation": "Automation",
        "voice_mobile": "Voice, Mobile, Telemetry",
    }
    groups: list[dict[str, Any]] = []
    for category, title in labels.items():
        rows = [feature for feature in features if feature["category"] == category]
        groups.append({
            "id": category,
            "title": title,
            "count": len(rows),
            "wired": sum(1 for row in rows if row["status"] == "wired"),
            "partial": sum(1 for row in rows if row["status"] == "partial"),
            "registered": sum(1 for row in rows if row["status"] == "registered"),
            "features": rows,
        })
    return groups


def _next_best_actions(features: list[dict[str, Any]]) -> list[str]:
    registered = [item for item in features if item.get("status") == "registered"]
    partial = [item for item in features if item.get("status") == "partial"]
    return [
        f"{len(features)} canlı genişleme maddesi kayıt altında; {sum(1 for item in features if item.get('status') == 'wired')} tanesi doğrudan mevcut modüllere bağlı.",
        f"{len(partial)} madde kısmi entegrasyonda; önce provider testleri, dry-run merkezi ve termal sensör köprüsü tamamlanmalı.",
        f"{len(registered)} madde ürün kayıt sisteminde bekliyor; crash-safe startup ve kill/keep list ilk uygulanacaklar.",
    ]


def _runtime_match(feature: dict[str, Any], runtime: dict[str, Any]) -> dict[str, Any]:
    feature_id = feature.get("id")
    if feature_id in {"game-specific-fps-profiles", "auto-turbo-on-game-start", "restore-on-game-exit"}:
        return {"profiles": runtime.get("automation_profiles", 0), "rules": runtime.get("automation_rules", 0)}
    if feature_id == "local-action-audit-log":
        return {"action_log_enabled": bool(runtime.get("services_loaded"))}
    if feature_id == "websocket-live-telemetry":
        return {"telemetry_ws": True}
    if feature_id == "secure-api-key-vault":
        return {"settings_loaded": bool(runtime.get("settings_loaded"))}
    if feature_id == "mobile-remote-commands":
        return {"paired_devices": runtime.get("mobile_devices", 0)}
    if feature_id == "hardware-profile-detection":
        return {"modules_loaded": bool(runtime.get("modules_loaded"))}
    return {}

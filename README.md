# JARWIS OMEGA

JARWIS OMEGA is a portable Windows desktop assistant with a PyQt shell, a local
FastAPI system bridge, a WebHUD interface, voice output, game detection,
automation profiles, and multi-provider AI chat.

Current checkpoint: `v7.0.1 Foundation`

## What Works Now

- PyQt desktop shell opens the WebHUD.
- Local FastAPI system bridge serves the UI and system endpoints.
- RAM, temp, network, firewall, game, performance, automation, system, and
  voice endpoints are wired.
- Capability Hub endpoints cover personalization, memory, habits, tasks,
  projects, meeting summaries, email drafts, code-debug guidance, file analysis,
  realtime weather/market/news/sports lookups, webhook/Telegram/WhatsApp
  helpers, wellness logs, tone analysis, media recommendations, story outlines,
  and trivia.
- WebHUD supports provider/model selection, chat, telemetry, local actions, and
  voice playback.
- WebHUD stores chat sessions locally and mirrors them into `data/chat_history.json`.
- Process automations can watch any `.exe` such as VS Code, Photoshop, Roblox,
  Valorant, or a custom process name and run the selected actions on start/stop.
- Music automations can resolve the first YouTube video into the local Lite
  player and try to launch it in a small background browser window.
- Automations can schedule follow-up actions such as alarms/reminders after a
  chosen delay.
- Guardian mode starts with the local core, learns app/process usage patterns,
  refreshes safe performance optimizations, throttles safe CPU hogs, and reports
  battery-health advice.
- AI provider/model/API settings are saved by the local core instead of relying
  only on WebView localStorage.
- The desktop shell stays alive in the tray and can be brought back with
  `Ctrl+Shift+J`.
- A best-effort local Windows SAPI wake listener can reveal the interface and
  pass "Jarwis/Jarvis" voice commands into the chat while the app is in the tray.
- Safe scheduled actions and confirmed CMD/PowerShell commands are exposed
  through the local API for assistant-driven workflows.
- PyInstaller build exists under `dist_portable/JarwisOmega/JarwisOmega.exe` when built.

## Quick Start

```powershell
python -m pip install -r requirements.txt
python main.py
```

For the packaged app, run:

```powershell
CALISTIR.bat
```

On another Windows PC, extract `JarwisOmega_Portable.zip` and run
`JarwisOmega/JarwisOmega.exe`.

## Build

```powershell
build_exe.bat
```

`build_exe.bat` creates a Python-free portable Windows package under
`dist_portable/JarwisOmega` and a distributable ZIP at
`release/JarwisOmega_Portable.zip`.

Users do not need Python installed on the target PC. Distribute the whole
portable folder or the ZIP, not only `JarwisOmega.exe`; the bundled Python
runtime and native libraries live in `_internal/`.

Full capacity still depends on runtime conditions: internet is required for
weather, markets, news, sports, model downloads, and external AI providers;
Telegram/WhatsApp/Zapier actions require the user's own account/API
configuration; local STT needs microphone permission and a downloaded or
bundled speech model.

`GUNCELLE.bat` only refreshes WebHUD assets inside an existing `dist_portable`
package. Use `build_exe.bat` for release builds.

Create a Windows installer:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build_installer.ps1
```

The installer is written to `release/JarwisOmega_Setup.exe`. It installs per
user under `%LocalAppData%\Programs\JarwisOmega`, creates Desktop and Start Menu
shortcuts, and keeps Python bundled inside the app folder.

## Smoke Test

```powershell
python scripts/smoke_test.py
```

Use this after code changes or a build to verify the important local pieces are
still alive.

## Always-On Behavior

When the desktop shell is running, closing the window hides it to the tray
instead of killing the local core. `Ctrl+Shift+J` reveals the interface again,
and Windows SAPI wake recognition can also reveal it when "Jarwis" or "Jarvis"
is heard on systems where local speech recognition is available. If speech is
recognized after the wake word, JARWIS sends it into the active chat and records
the exchange in the chat history.
Guardian mode keeps running in the background and uses only conservative
Windows-level actions: power plan refresh, safe service trimming, background
process priority lowering, safe CPU hog handling, usage learning, and
battery-health advisory events.

Generic 80% charge cut-off is not forced because Windows cannot safely control
every laptop charger without vendor support. JARWIS reports the condition and
keeps the policy ready for vendor-specific integrations later.

## Repository Size

`build*/`, `dist*/`, Python caches, logs, and voice cache files are generated
artifacts and are ignored by Git. They can make the local folder look huge
because PyInstaller bundles Qt/PyQt WebEngine DLLs into the packaged `dist_*`
folders.

Clean generated artifacts before pushing to GitHub:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\cleanup_artifacts.ps1
```

Recreate the packaged app later with:

```powershell
build_exe.bat
```

## Safety Rules

- JARWIS should not perform uncontrolled voltage, fan, BIOS, or overclock
  changes.
- Admin-only operations must be visible to the user and degrade gracefully when
  the app is not elevated.
- Risky actions such as process kill, firewall changes, service changes, and
  script execution should require explicit confirmation.
- API keys should move out of browser storage into an encrypted local vault in a
  future phase.

## Roadmap

The detailed implementation roadmap lives in `docs/ROADMAP.md`.

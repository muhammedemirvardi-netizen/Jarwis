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
- WebHUD supports provider/model selection, chat, telemetry, local actions, and
  voice playback.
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
- A best-effort local Windows SAPI wake listener can reveal the interface when
  it recognizes "Jarvis" while the app is running in the tray.
- Safe scheduled actions and confirmed CMD/PowerShell commands are exposed
  through the local API for assistant-driven workflows.
- PyInstaller build exists under `dist_ready/JarwisOmega/JarwisOmega.exe` when built.

## Quick Start

```powershell
python -m pip install -r requirements.txt
python main.py
```

For the packaged app, run:

```powershell
CALISTIR.bat
```

## Build

```powershell
build_exe.bat
GUNCELLE.bat
```

`GUNCELLE.bat` copies the latest WebHUD assets into the PyInstaller output.

## Smoke Test

```powershell
python scripts/smoke_test.py
```

Use this after code changes or a build to verify the important local pieces are
still alive.

## Always-On Behavior

When the desktop shell is running, closing the window hides it to the tray
instead of killing the local core. `Ctrl+Shift+J` reveals the interface again,
and Windows SAPI wake recognition can also reveal it when "Jarvis" is heard on
systems where local speech recognition is available.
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
GUNCELLE.bat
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

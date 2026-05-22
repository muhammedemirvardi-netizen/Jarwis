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
- PyInstaller build exists under `dist/JarwisOmega/JarwisOmega.exe` when built.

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

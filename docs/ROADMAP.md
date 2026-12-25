# JARWIS OMEGA Roadmap

This roadmap is the implementation order for turning the current standalone
build into a safer, more polished product.

## Phase 0 - Foundation

- Create the first Git checkpoint.
- Keep generated build/runtime files out of source control.
- Add central version metadata.
- Add README and smoke test.
- Make local health/version endpoints lightweight and reliable.

## Phase 1 - Startup And Local Core

- Make port selection robust when 8888 is occupied or slow.
- Hide local bridge URLs from normal users.
- Show simple startup states: preparing, ready, degraded, admin required.
- Make `/api/health` fast and independent from heavy telemetry.

## Phase 2 - First Run Setup

- Add first-run wizard.
- Configure AI provider, model, API key, voice, and default automation profiles.
- Store first-run state in a local settings file.

## Phase 3 - Provider And Secret Safety

- Move API keys out of browser localStorage.
- Add a backend provider adapter layer.
- Add real provider test calls and clear error messages.

## Phase 4 - Command Risk And Permissions

- Validate AI command JSON with strict schemas.
- Assign every action a risk level.
- Require confirmation for high-risk actions.
- Log every local system action.

## Phase 5 - Admin Flow

- Mark admin-only endpoints.
- Show limited mode when not elevated.
- Add optional UAC restart as administrator.
- Report skipped admin-only optimization steps.

## Phase 6 - FPS Turbo v2

- Add game-specific profiles for Valorant, League of Legends, Roblox, CS2,
  Fortnite, Minecraft, and custom games.
- Separate priority lowering, process kill lists, service optimization, and
  restore behavior.
- Add session reports and benchmark notes.

## Phase 7 - Automation v2

- Add UI editor for profiles and rules.
- Support triggers for process, game state, CPU, RAM, time, voice command, and
  manual buttons.
- Support safe import/export.

## Phase 8 - Panels And UX

- Add FPS, automation, voice, logs, and system panels.
- Keep the main screen clean and move advanced controls into tabs.
- Improve user-facing errors.

## Phase 9 - Tests And Packaging

- Add unit tests for command parsing and automation validation.
- Add FastAPI integration tests.
- Add UI smoke tests for the config drawer and model list.
- Improve PyInstaller build checks and installer/portable workflows.

## Live Expansion Backlog

These features extend JARWIS OMEGA toward a live, production-ready assistant
without adding the excluded admin-permission items from the brainstorm list.

Excluded by product decision:

- Admin-required operation split from the original item 10.
- Persistent permission memory for high-risk actions from the original item 14.

### Startup, Setup, And Recovery

- Add first-run setup wizard.
- Add secure API key vault.
- Add provider and model connection test panel.
- Add offline and degraded-mode screen.
- Add automatic update and rollback flow.
- Add settings and profile backup/restore.
- Add crash-safe startup mode.
- Add versioned config migration system.

### Safety, Validation, And Logs

- Add action risk-level engine.
- Add Local-Link token validation.
- Add audit log for every local system action.
- Add dry-run preview before executable commands.
- Add rollback records for firewall, process, and service changes.
- Add schema validator that blocks suspicious commands automatically.

### Gaming And Performance

- Add game-specific FPS profiles.
- Add active-game detection panel.
- Add automatic turbo mode when a game starts.
- Add restore mode when a game exits.
- Add background process priority manager.
- Add user-controlled kill list and keep list.
- Add power-plan manager.
- Add FPS benchmark and gain report.
- Add Lossless Scaling and frame-generation integration panel.
- Add thermal status monitoring.
- Add hardware profile detection.
- Add laptop/desktop-specific optimization policy.

### Automation

- Add automation profile editor.
- Add process, time, RAM, CPU, ping, and voice triggers.
- Add action-chain builder.
- Add automation profile import/export.
- Add automation test button.
- Add automation history and error report.

### Voice, Mobile, And Telemetry

- Add wake-word and push-to-talk flow.
- Add voice, speed, pitch, and effect controls.
- Add remote commands through Mobile Companion.
- Add clipboard and file bridge.
- Add WebSocket live telemetry panel.
- Add habit-aware recommendation engine.

# 🪐 JARWIS NEXT-GEN DUAL-ENGINE ARCHITECTURE DESIGN SPECIFICATION
*This document acts as the structural blueprint for Claude 4.6 to build the next-generation Jarwis client system.*

---

## 1. Architectural Topology Overview

To deliver **60 FPS visual excellence**, smooth CSS transition curves, and advanced WebGL particle animations, the system is decoupled into two separate, interconnected layers:

```
+------------------------------------------------------------+
|                       CLIENT LEVEL                         |
|  JARWIS WebHUD (HTML5, Vanilla CSS3, JS, Three.js/Canvas)  |
+------------------------------------------------------------+
       |                                              ^
       | HTTP REST / WebSockets                       | Real-Time Telemetry
       v                                              | & Action Responses
+------------------------------------------------------------+
|                       SYSTEM LEVEL                         |
|  Local-Link Companion API (FastAPI / Websockets Server)    |
+------------------------------------------------------------+
       |
       +---> [jarwis_core.py] RAMManager / TempCleaner
       +---> [jarwis_core.py] BandwidthPrioritizer / WifiOptimizer
       +---> [jarwis_core.py] DPIFirewall / ServiceOptimizer
       +---> [jarwis_core.py] GameOptimizer / AutomationEngine
```

---

## 2. Frontend Client System (JARWIS WebHUD)

### 2.1 UI Theme & Visual Tokens (index.css)
- **Background**: Deep void void black (`#020617` with subtle radial gradient matching `#0f172a` in center).
- **Cards & Panes**: Frosted glassmorphism background:
  ```css
  background: rgba(15, 23, 42, 0.45);
  backdrop-filter: blur(24px);
  border: 1px solid rgba(6, 182, 212, 0.12);
  box-shadow: 0 8px 32px 0 rgba(0, 0, 0, 0.37);
  ```
- **Text Primary**: Crisp off-white (`#f8fafc`).
- **Text Muted**: Lavender-gray (`#94a3b8`).
- **Status Indicators (Neon Glow)**:
  - Cyan (Idle): `#06b6d4`
  - Violet (Active / Voice): `#8b5cf6`
  - Amber (Thinking / Processing): `#f59e0b`
  - Emerald (Online / Complete): `#10b981`
  - Rose (Error / Warning): `#f43f5e`

### 2.2 Holographic WebGL Core Motion States (app.js)
The WebHUD uses a `canvas` rendered via **Three.js** (or pure canvas particle physics) that acts as Jarwis's main cognitive hologram core. It operates across five responsive states:

1. **IDLE (Idle State)**:
   - Slowly breathing, deep cyan particle globe.
   - Smooth orbital rotation around the Y-axis.
   - Particles wave gently using a simple sinusoidal Y-offset: `y += sin(time + x) * 0.05`.
2. **ACTIVE (Listening / Recording)**:
   - The microphone stream is parsed via Web Audio API `AnalyserNode`.
   - The particles swirl inwards toward the center sphere forming a gravity-well vortex.
   - Sound frequency amplitudes alter particle color dynamically from cyan to electric violet.
3. **THINKING (Processing Request)**:
   - The core transforms into two concentric golden rings spinning in opposite directions.
   - Particles travel rapidly along the circular paths, emitting light pulses.
4. **SPEAKING (Synthesizing Speech)**:
   - Dynamic radial waves explode outward from the center core in teal and terminal green.
   - The frequency of wave emission syncs with the duration of the audio response.
5. **ERROR / LEAK DETECTED**:
   - The core expands and flashes high-frequency crimson and rose rings, alarming the user visually of unauthorized connection attempts or VPN leaks.

---

## 3. System Level Bridge (Local-Link Python Companion)

A lightweight local python script (`main_link.py`) runs in the background. It maps incoming JSON request payloads to the internal library modules.

### 3.1 REST API Routes
- **`GET /api/system/status`**: Gathers hardware health:
  - RAM virtual memory utilization `%`.
  - Storage size of Temp folders in Megabytes.
  - Active firewall rules count & blocked IP list size.
  - WiFi connection latency ping in milliseconds.
- **`POST /api/ram/clean`**: Triggers `RAMManager.force_clean()`.
- **`POST /api/temp/clean`**: Triggers `TempCleaner.clean_all()`.
- **`POST /api/network/qos`**: Triggers `BandwidthPrioritizer.apply()` to speed up games.
- **`POST /api/network/killswitch`**: Toggles VPN / Outbound Killswitch rule.
- **`POST /api/firewall/block`**: Blocks target IP via Windows netsh firewall rule.

### 3.2 WebSocket Streaming (`/ws/telemetry`)
- Streams real-time network traffic connections fetched from the internal `jarwis_core.DPIFirewall` tracker.
- Sends 1-second interval packets to update the live cybernetic connection grid inside WebHUD.

---

## 4. Claude 4.6 Implementation Checklist

When coding this application, ensure the following constraints are met:
- [ ] **Decoupled API Key Validation**: The interface must feature a premium key management dashboard. Validate key connections on the fly by checking connection latency directly to the target AI endpoint.
- [ ] **No Complex Bulky Libraries**: Keep the UI light, vanilla, and blazing fast. Rely on GSAP (GreenSock) or standard CSS transitions for micro-animations, and pure WebGL/Three.js or Canvas API for the 3D Hologram core.
- [ ] **Silent JSON Action Command Parser**: Establish a robust regex listener in the chatbot streaming queue. When the backend streams an answer containing the ```json command block, intercept it *before* rendering it to the client, extract the command parameters, and pipe it directly to the Local Link server.
- [ ] **System Telemetry Injector**: Right before piping the user's prompt to the LLM API, fetch local system parameters from `/api/system/status` and inject them as an invisible metadata block at the top of the prompt. This keeps Jarwis fully conscious of hardware performance at all times!

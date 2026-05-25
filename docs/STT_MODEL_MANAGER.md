# JARWIS Local STT Model Manager

This module adds a production-oriented local speech-to-text management layer for
Windows-first desktop builds while keeping Linux compatibility.

## Architecture

```text
stt/
  catalog.py          model catalog, supported engines, estimates
  hardware.py         torch.cuda, psutil, GPUtil, platform detection
  recommendation.py   adaptive engine/model recommendation rules
  settings.py         JSON settings persistence
  downloads.py        HuggingFace downloader with progress, pause/resume, checksums
  engines.py          runtime adapters for faster-whisper, whisper.cpp, openai-whisper
  realtime.py         microphone -> VAD -> chunking -> STT -> stream events
  service.py          facade used by FastAPI routes
```

Runtime flow:

```text
Microphone
  -> sounddevice 16 kHz mono PCM
  -> silero-vad when torch hub is available, RMS fallback otherwise
  -> utterance chunk buffer
  -> selected STT runtime
  -> WebSocket partial/final events
  -> WebHUD chat input
```

## API Routes

- `GET /api/stt/overview`
- `GET /api/stt/hardware`
- `GET /api/stt/recommendation?mode=balanced`
- `GET /api/stt/catalog`
- `GET /api/stt/models`
- `POST /api/stt/models/download`
- `POST /api/stt/downloads/{job_id}/pause`
- `POST /api/stt/downloads/{job_id}/resume`
- `POST /api/stt/downloads/{job_id}/cancel`
- `DELETE /api/stt/models/{model_id}`
- `GET /api/stt/settings`
- `POST /api/stt/settings`
- `POST /api/stt/recommendation/apply`
- `POST /api/stt/runtime/load`
- `POST /api/stt/runtime/unload`
- `POST /api/stt/realtime/start`
- `POST /api/stt/realtime/stop`
- `WS /ws/stt/realtime`

## Supported Engines

- `faster-whisper`
- `whisper.cpp`
- `openai-whisper`

Supported sizes:

- `tiny`
- `base`
- `small`
- `medium`
- `large-v3`

## Recommendation Rules

Low-end:

- No CUDA GPU or less than 8 GB RAM
- Recommends `whisper.cpp:tiny` or `whisper.cpp:base`
- CPU fallback enabled

Mid-range:

- CUDA GPU with roughly 4-8 GB VRAM and at least 12-16 GB RAM
- Recommends `faster-whisper:small` or `faster-whisper:medium`

High-end:

- RTX 4070 class or better, roughly 10 GB+ VRAM, 32 GB RAM
- Recommends `faster-whisper:large-v3`

Each recommendation returns latency, RAM, VRAM, quality, and realtime factor
estimates for the current performance mode.

## Install

Base app:

```powershell
python -m pip install -r requirements.txt
```

Optional STT stack:

```powershell
python -m pip install -r requirements-stt.txt
```

CUDA builds should use the official PyTorch wheel index for the user's installed
CUDA runtime. Example for CUDA 12.1:

```powershell
python -m pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu121
python -m pip install -r requirements-stt.txt
```

Linux:

```bash
python -m pip install -r requirements.txt
python -m pip install -r requirements-stt.txt
sudo apt-get install -y portaudio19-dev
```

## whisper.cpp

Set the executable path in `data/stt_settings.json` or via environment:

```powershell
$env:WHISPER_CPP_BIN="C:\tools\whisper.cpp\build\bin\Release\whisper-cli.exe"
```

On Linux:

```bash
export WHISPER_CPP_BIN=/opt/whisper.cpp/build/bin/whisper-cli
```

## Model Storage

Models are stored under:

```text
models/
  whisper/
  faster-whisper/
  gguf/
```

Each completed download writes `jarwis_model_manifest.json` with SHA-256 hashes.
On startup/listing, installed models are verified against this manifest.

## Production Notes

- Heavy ML libraries are optional and imported only when an engine is loaded.
- CUDA absence automatically routes recommendations to CPU-safe models.
- Downloads are resumable through `.part` files and pause/resume job flags.
- Real-time STT uses bounded queues to avoid unbounded memory growth.
- Settings writes are atomic through a temporary file and `os.replace`.
- The WebHUD never blocks on model load/download; it polls job/runtime state.

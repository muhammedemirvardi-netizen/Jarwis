"""
Local JARWIS-inspired voice renderer.

This does not clone or imitate a copyrighted dub performance. It uses installed
Windows SAPI voices and adds a light echo/space effect so JARWIS sounds less
flat than the browser's default speech synthesis.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import sys
import threading
import time
import wave
from array import array
from pathlib import Path
from typing import Any

from jarwis_core import data_dir


IS_WINDOWS = sys.platform == "win32"
TURKISH_LANG_CODES = {"41f", "041f"}
TURKISH_HINTS = ("turkish", "türk", "turk", "tolga", "ahmet", "emel", "seda", "tr-tr")


class JarwisVoiceEngine:
    def __init__(self) -> None:
        self.cache_dir = data_dir() / "voice_cache"
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._recognition_lock = threading.Lock()
        self._genai_client = None
        self._genai_client_key = ""

    def gemini_available(self) -> bool:
        try:
            from settings_store import load_settings

            ai = load_settings(include_secrets=True).get("ai") or {}
            return bool(str(ai.get("api_key") or "").strip())
        except Exception:
            return False

    def available(self) -> bool:
        return self.gemini_available()

    def list_voices(self) -> list[dict[str, Any]]:
        if not self.available():
            return []
        import pythoncom
        import win32com.client

        pythoncom.CoInitialize()
        try:
            speaker = win32com.client.Dispatch("SAPI.SpVoice")
            voices = speaker.GetVoices()
            rows = []
            for i in range(voices.Count):
                voice = voices.Item(i)
                desc = voice.GetDescription()
                lang = voice_attribute(voice, "Language")
                rows.append({
                    "index": i,
                    "name": desc,
                    "language": lang,
                    "turkish": is_turkish_voice(desc, lang),
                })
                del voice
            del voices
            del speaker
            return rows
        finally:
            pythoncom.CoUninitialize()

    def turkish_available(self) -> bool:
        return any(v.get("turkish") for v in self.list_voices())

    def preferred_voice_name(self) -> str:
        voices = self.list_voices()
        for voice in voices:
            if voice.get("turkish"):
                return str(voice.get("name") or "")
        return str((voices[0] if voices else {}).get("name") or "")

    def recognition_available(self) -> bool:
        if not self.available():
            return False
        try:
            import pythoncom
            import win32com.client

            pythoncom.CoInitialize()
            try:
                context = win32com.client.Dispatch("SAPI.SpSharedRecoContext")
                grammar = context.CreateGrammar()
                grammar.DictationLoad()
                grammar.DictationSetState(0)
                del grammar
                del context
                return True
            finally:
                pythoncom.CoUninitialize()
        except Exception:
            return False

    def listen_once(self, timeout: float = 8.0) -> dict[str, Any]:
        if not self.available():
            return {"success": False, "text": "", "error": "Windows SAPI / pywin32 is not available"}
        try:
            import pythoncom
            import win32com.client
        except Exception:
            return {"success": False, "text": "", "error": "Windows SAPI / pywin32 is not available"}

        result: dict[str, Any] = {"success": False, "text": "", "error": ""}
        done = threading.Event()
        try:
            timeout = float(timeout or 8.0)
        except (TypeError, ValueError):
            timeout = 8.0
        timeout = max(2.0, min(timeout, 15.0))
        if not self._recognition_lock.acquire(blocking=False):
            return {"success": False, "text": "", "error": "Mikrofon zaten dinlemede"}

        grammar = None
        context = None

        try:
            pythoncom.CoInitialize()
            class ListenEvents:
                def OnRecognition(self, StreamNumber, StreamPosition, RecognitionType, Result):
                    try:
                        text = str(Result.PhraseInfo.GetText() or "").strip()
                    except Exception:
                        text = ""
                    if text:
                        result.update({"success": True, "text": text, "error": "", "engine": "windows_sapi"})
                        done.set()

            context = win32com.client.DispatchWithEvents("SAPI.SpSharedRecoContext", ListenEvents)
            grammar = context.CreateGrammar()
            grammar.DictationLoad()
            grammar.DictationSetState(1)

            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline and not done.is_set():
                pythoncom.PumpWaitingMessages()
                time.sleep(0.03)

            if not result["text"]:
                result["error"] = "Ses algılanmadı"
            return result
        except Exception as exc:
            return {"success": False, "text": "", "error": friendly_recognition_error(exc)}
        finally:
            try:
                if grammar is not None:
                    grammar.DictationSetState(0)
            except Exception:
                pass
            del grammar
            del context
            try:
                pythoncom.CoUninitialize()
            except Exception:
                pass
            self._recognition_lock.release()

    def synthesize(self, text: str, voice_name: str = "", rate: int = -1) -> Path:
        return self.synthesize_gemini(text, voice_name=voice_name or self._configured_gemini_voice())

    def _configured_gemini_voice(self) -> str:
        try:
            settings = load_settings(include_secrets=False)
            voice_cfg = settings.get("voice") if isinstance(settings.get("voice"), dict) else {}
            name = str(voice_cfg.get("gemini_voice_name") or "").strip()
            if name in {"Kore", "Aoede", "Zephyr", "Leda", "Charon", "Fenrir", "Orus", "Puck"}:
                return name
        except Exception:
            pass
        return "Kore"

    def synthesize_gemini(self, text: str, voice_name: str = "") -> Path:
        clean = normalize_text(text)
        if not clean:
            raise ValueError("text is required")
        clean = clean[:1400]
        selected_voice = str(voice_name or self._configured_gemini_voice()).strip() or "Kore"

        key = hashlib.sha1(f"gemini|{selected_voice}|{clean}|v1".encode("utf-8")).hexdigest()
        out_path = self.cache_dir / f"{key}.gemini.wav"
        if out_path.exists() and out_path.stat().st_size > 44:
            return out_path

        from settings_store import load_settings

        ai = load_settings(include_secrets=True).get("ai") or {}
        api_key = str(ai.get("api_key") or "").strip()
        if not api_key:
            raise RuntimeError("Gemini API anahtarı bulunamadı")

        import asyncio

        pcm = asyncio.run(self._gemini_tts_pcm(api_key, clean, selected_voice))
        if not pcm:
            raise RuntimeError("Gemini ses verisi üretilemedi")

        tmp_path = self.cache_dir / f"{key}.gemini.tmp"
        with wave.open(str(tmp_path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(24000)
            wf.writeframes(pcm)
        os.replace(tmp_path, out_path)
        return out_path

    def _get_genai_client(self, api_key: str):
        from google import genai

        if self._genai_client is None or self._genai_client_key != api_key:
            self._genai_client = genai.Client(api_key=api_key, http_options={"api_version": "v1beta"})
            self._genai_client_key = api_key
        return self._genai_client

    async def stream_gemini_pcm(self, text: str, voice_name: str = "Kore"):
        """Yield raw 24kHz 16-bit mono PCM chunks immediately as Gemini Live generates them."""
        clean = normalize_text(text)
        if not clean:
            raise ValueError("text is required")
        clean = clean[:4000]
        selected_voice = str(voice_name or self._configured_gemini_voice()).strip() or "Kore"

        from settings_store import load_settings
        from google.genai import types

        ai = load_settings(include_secrets=True).get("ai") or {}
        api_key = str(ai.get("api_key") or "").strip()
        if not api_key:
            raise RuntimeError("Gemini API anahtarı bulunamadı")

        client = self._get_genai_client(api_key)
        cfg = types.LiveConnectConfig(
            response_modalities=[types.Modality.AUDIO],
            speech_config={"voice_config": {"prebuilt_voice_config": {"voice_name": selected_voice}}},
            system_instruction=types.Content(
                parts=[
                    types.Part(
                        text=(
                            "Kullanıcının verdiği metni doğal Türkçe ile "
                            "kelimesi kelimesine sesli oku. Ekstra yorum veya cümle ekleme."
                        )
                    )
                ]
            ),
        )
        async with client.aio.live.connect(model="gemini-3.8-live", config=cfg) as session:
            await session.send_client_content(
                turns=[types.Content(role="user", parts=[types.Part(text=clean)])],
                turn_complete=True,
            )
            async for resp in session.receive():
                sc = getattr(resp, "server_content", None)
                if sc and sc.model_turn:
                    for part in sc.model_turn.parts or []:
                        inline = getattr(part, "inline_data", None)
                        if inline and getattr(inline, "data", None):
                            yield bytes(inline.data)
                if sc and sc.turn_complete:
                    break

    async def _gemini_tts_pcm(self, api_key: str, text: str, voice_name: str) -> bytes:
        from google.genai import types

        client = self._get_genai_client(api_key)
        cfg = types.LiveConnectConfig(
            response_modalities=[types.Modality.AUDIO],
            speech_config={"voice_config": {"prebuilt_voice_config": {"voice_name": voice_name}}},
            system_instruction=types.Content(
                parts=[
                    types.Part(
                        text=(
                            "Kullanıcının verdiği metni doğal Türkçe ile "
                            "kelimesi kelimesine sesli oku. Ekstra yorum veya cümle ekleme."
                        )
                    )
                ]
            ),
        )
        pcm = bytearray()
        async with client.aio.live.connect(model="gemini-3.8-live", config=cfg) as session:
            await session.send_client_content(
                turns=[types.Content(role="user", parts=[types.Part(text=text)])],
                turn_complete=True,
            )
            async for resp in session.receive():
                sc = getattr(resp, "server_content", None)
                if sc and sc.model_turn:
                    for part in sc.model_turn.parts or []:
                        inline = getattr(part, "inline_data", None)
                        if inline and getattr(inline, "data", None):
                            pcm.extend(inline.data)
                if sc and sc.turn_complete:
                    break
        return bytes(pcm)

    def _sapi_to_wav(self, text: str, path: Path, voice_name: str, rate: int) -> None:
        import pythoncom
        import win32com.client

        pythoncom.CoInitialize()
        try:
            speaker = win32com.client.Dispatch("SAPI.SpVoice")
            selected = select_voice(speaker, voice_name)
            if selected is None:
                raise RuntimeError("No Windows SAPI voice is installed")
            if selected is not None:
                speaker.Voice = selected
            speaker.Rate = max(min(int(rate), 4), -4)
            speaker.Volume = 100

            stream = win32com.client.Dispatch("SAPI.SpFileStream")
            # SSFMCreateForWrite = 3
            stream.Open(str(path), 3, False)
            speaker.AudioOutputStream = stream
            speaker.Speak(text)
            stream.Close()
            del stream
            del selected
            del speaker
        finally:
            pythoncom.CoUninitialize()


def select_voice(speaker: Any, preferred: str = "") -> Any:
    voices = speaker.GetVoices()
    preferred_l = preferred.lower()
    best = None
    best_score = -1
    for i in range(voices.Count):
        voice = voices.Item(i)
        desc = voice.GetDescription()
        lang = voice_attribute(voice, "Language")
        text = desc.lower()
        score = 0
        if is_turkish_voice(desc, lang):
            score += 100
        if preferred_l and preferred_l in text:
            score += 30
        if "tolga" in text or "ahmet" in text or "seda" in text or "emel" in text:
            score += 6
        if "natural" in text or "neural" in text:
            score += 4
        if "microsoft" in text:
            score += 2
        if best is None:
            score += 1
        if score > best_score:
            best = voice
            best_score = score
    return best


def voice_attribute(voice: Any, name: str) -> str:
    try:
        return str(voice.GetAttribute(name) or "")
    except Exception:
        return ""


def is_turkish_voice(description: str, language: str = "") -> bool:
    text = f"{description} {language}".lower()
    lang = language.lower().replace("0x", "").strip()
    return lang in TURKISH_LANG_CODES or any(hint in text for hint in TURKISH_HINTS)


def friendly_recognition_error(exc: Exception) -> str:
    raw = str(exc) or type(exc).__name__
    if "0x80045077" in raw or "-2147200905" in raw:
        return "Windows konuşma tanıma dikte modu bu PC'de hazır değil. Yerel STT kullan veya Windows konuşma tanımayı yapılandır."
    return raw


def normalize_text(text: str) -> str:
    clean = re.sub(r"```[\s\S]*?```", "", text or "")
    clean = re.sub(r"<[^>]+>", "", clean)
    clean = clean.replace("*", "").replace("_", "")
    return re.sub(r"\s+", " ", clean).strip()


def apply_jarwis_effect(input_path: Path, output_path: Path) -> None:
    with wave.open(str(input_path), "rb") as src:
        params = src.getparams()
        frames = src.readframes(params.nframes)

    if params.sampwidth != 2:
        shutil.copyfile(input_path, output_path)
        return

    samples = array("h")
    samples.frombytes(frames)
    channels = max(params.nchannels, 1)
    rate = params.framerate
    delay_1 = int(rate * 0.052) * channels
    delay_2 = int(rate * 0.118) * channels
    delay_3 = int(rate * 0.181) * channels
    out = array("h", [0]) * len(samples)

    for i, sample in enumerate(samples):
        val = sample * 0.94
        if i >= delay_1:
            val += samples[i - delay_1] * 0.12
        if i >= delay_2:
            val += samples[i - delay_2] * 0.06
        if i >= delay_3:
            val += samples[i - delay_3] * 0.03
        out[i] = clamp_16(val)

    with wave.open(str(output_path), "wb") as dst:
        dst.setparams(params)
        dst.writeframes(out.tobytes())


def clamp_16(value: float) -> int:
    if value > 32767:
        return 32767
    if value < -32768:
        return -32768
    return int(value)

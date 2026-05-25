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

    def available(self) -> bool:
        if not IS_WINDOWS:
            return False
        try:
            import pythoncom  # noqa: F401
            import win32com.client  # noqa: F401
            return True
        except Exception:
            return False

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
        return self.available()

    def listen_once(self, timeout: float = 8.0) -> dict[str, Any]:
        if not self.recognition_available():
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

        pythoncom.CoInitialize()
        try:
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
            return {"success": False, "text": "", "error": str(exc) or type(exc).__name__}
        finally:
            try:
                if grammar is not None:
                    grammar.DictationSetState(0)
            except Exception:
                pass
            del grammar
            del context
            pythoncom.CoUninitialize()
            self._recognition_lock.release()

    def synthesize(self, text: str, voice_name: str = "", rate: int = -1) -> Path:
        if not self.available():
            raise RuntimeError("Windows SAPI / pywin32 is not available")

        clean = normalize_text(text)
        if not clean:
            raise ValueError("text is required")
        clean = clean[:1400]

        key = hashlib.sha1(f"{clean}|{voice_name}|{rate}|v4".encode("utf-8")).hexdigest()
        raw_path = self.cache_dir / f"{key}.raw.wav"
        out_path = self.cache_dir / f"{key}.jarwis.wav"
        if out_path.exists():
            return out_path

        self._sapi_to_wav(clean, raw_path, voice_name, rate)
        try:
            apply_jarwis_effect(raw_path, out_path)
        except Exception:
            shutil.copyfile(raw_path, out_path)
        return out_path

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

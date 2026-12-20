import os
import re
from dataclasses import dataclass
from pathlib import Path

from veriframe.state.models import ScriptSpec


@dataclass(frozen=True)
class TTSRoute:
    backend: str       # vibevoice | edge_tts | pyttsx3 | none
    language: str      # en | te | hi | other
    device: str        # cuda | cpu
    reason: str


def detect_language(text: str) -> str:
    """Lightweight Unicode script detector for routing TTS safely."""
    if re.search(r"[\u0C00-\u0C7F]", text):
        return "te"  # Telugu
    if re.search(r"[\u0900-\u097F]", text):
        return "hi"  # Devanagari / Hindi
    return "en"


def detect_compute_device() -> tuple[str, float]:
    """Returns ('cuda', vram_gb) if a CUDA GPU is available, else ('cpu', 0.0)."""
    try:
        import torch

        if torch.cuda.is_available():
            props = torch.cuda.get_device_properties(0)
            vram_gb = round(props.total_memory / (1024 ** 3), 2)
            return "cuda", vram_gb
    except Exception:
        pass
    return "cpu", 0.0


def _module_available(name: str) -> bool:
    try:
        __import__(name)
        return True
    except Exception:
        return False


def select_tts_route(text: str, forced_backend: str | None = None) -> TTSRoute:
    """
    Automatically selects the best TTS backend based on:
    - Prompt/script language (e.g. English vs Telugu/Hindi)
    - Available compute device (CUDA GPU vs CPU)
    - Installed local packages
    """
    lang = detect_language(text)
    device, vram_gb = detect_compute_device()
    backend_pref = (forced_backend or os.getenv("TTS_BACKEND", "auto")).lower()

    if backend_pref != "auto":
        if backend_pref == "vibevoice" and lang != "en":
            return TTSRoute("edge_tts" if _module_available("edge_tts") else "pyttsx3", lang, device,
                            f"VibeVoice-Realtime-0.5B is English-only; falling back for '{lang}'.")
        return TTSRoute(backend_pref, lang, device, f"Explicitly forced via TTS_BACKEND={backend_pref}.")

    # Auto mode: English + CUDA GPU (>= 4 GB VRAM) + vibevoice installed -> VibeVoice
    if lang == "en" and device == "cuda" and vram_gb >= 4.0 and _module_available("vibevoice"):
        return TTSRoute("vibevoice", lang, device, f"CUDA GPU ({vram_gb} GB) + English detected.")

    # Auto mode: Non-English (Telugu/Hindi) -> prefer edge_tts for natural script pronunciation
    if lang != "en" and _module_available("edge_tts"):
        return TTSRoute("edge_tts", lang, device, f"Non-English script '{lang}' detected; using multilingual edge-tts.")

    # Auto mode: Offline CPU default (HP 15s Ryzen 5 / Vega 8)
    if _module_available("pyttsx3"):
        return TTSRoute("pyttsx3", lang, device, f"CPU-only/offline fallback ({device}, lang={lang}).")

    if _module_available("edge_tts"):
        return TTSRoute("edge_tts", lang, device, f"pyttsx3 unavailable; using edge-tts ({lang}).")

    return TTSRoute("none", lang, device, "No TTS backend installed; rendering silent video.")


def _synth_pyttsx3(text: str, wav_path: Path) -> bool:
    try:
        import pyttsx3

        engine = pyttsx3.init()
        engine.setProperty("rate", 165)
        engine.save_to_file(text, str(wav_path))
        engine.runAndWait()
        return wav_path.exists() and wav_path.stat().st_size > 0
    except Exception:
        return False


def _synth_edge_tts(text: str, out_path: Path, lang: str) -> bool:
    voice_map = {
        "en": "en-IN-NeerjaNeural",
        "te": "te-IN-ShrutiNeural",
        "hi": "hi-IN-SwaraNeural",
    }
    voice = voice_map.get(lang, "en-IN-NeerjaNeural")
    try:
        import asyncio
        import edge_tts

        async def _run() -> None:
            communicate = edge_tts.Communicate(text, voice)
            await communicate.save(str(out_path))

        asyncio.run(_run())
        return out_path.exists() and out_path.stat().st_size > 0
    except Exception:
        return False


def _synth_vibevoice(text: str, wav_path: Path) -> bool:
    """
    Hook for Microsoft VibeVoice on CUDA GPUs (e.g., Google Colab T4).
    Expects optional `vibevoice` package installed in the GPU runtime.
    """
    try:
        import vibevoice  # type: ignore  # noqa: F401

        # Runtime hook: invoke your Colab/GPU VibeVoice inference wrapper here
        return False
    except Exception:
        return False


def synthesize_script_audio(script: ScriptSpec, output_dir: str) -> str | None:
    if not script.beats:
        return None

    full_text = " ".join(b.narration.strip() for b in script.beats if b.narration.strip())
    if not full_text:
        return None

    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    route = select_tts_route(full_text)
    print(f"[TTS] backend={route.backend} | lang={route.language} | device={route.device} | {route.reason}")

    if route.backend == "vibevoice":
        wav_path = out / "narration.wav"
        if _synth_vibevoice(full_text, wav_path):
            return str(wav_path)
        # Fallback if hook not configured yet
        if _synth_pyttsx3(full_text, wav_path):
            return str(wav_path)

    if route.backend == "edge_tts":
        mp3_path = out / "narration.mp3"
        if _synth_edge_tts(full_text, mp3_path, route.language):
            return str(mp3_path)
        # Offline fallback if no internet
        wav_path = out / "narration.wav"
        if _synth_pyttsx3(full_text, wav_path):
            return str(wav_path)

    if route.backend == "pyttsx3":
        wav_path = out / "narration.wav"
        if _synth_pyttsx3(full_text, wav_path):
            return str(wav_path)

    return None

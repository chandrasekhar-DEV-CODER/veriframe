import asyncio
import logging
import os
import subprocess
import tempfile
import wave
from pathlib import Path

import edge_tts
import pyttsx3

from veriframe.state.models import ScriptSpec

logger = logging.getLogger(__name__)

_EDGE_VOICES = {
    "en": "en-IN-NeerjaNeural",
    "hi": "hi-IN-SwaraNeural",
    "te": "te-IN-ShrutiNeural",
}


def detect_device() -> str:
    try:
        import torch

        if torch.cuda.is_available():
            return "cuda"
    except Exception:
        pass
    return "cpu"


def _select_edge_voice(lang: str) -> str:
    override = os.getenv("VERIFRAME_EDGE_VOICE", "").strip()
    if override:
        return override
    key = (lang or "en").lower().split("-")[0]
    return _EDGE_VOICES.get(key, "en-US-AndrewNeural")


def _wav_duration_sec(path: Path) -> float:
    if not path.exists() or path.stat().st_size <= 44:
        return 0.0
    try:
        with wave.open(str(path), "rb") as wf:
            frames = wf.getnframes()
            rate = wf.getframerate() or 22050
            return round(frames / float(rate), 3)
    except Exception:
        return 0.0


async def _synth_edge_to_mp3(text: str, voice: str, out_mp3: Path, rate: str = "+0%", pitch: str = "+0Hz") -> bool:
    communicate = edge_tts.Communicate(text=text, voice=voice, rate=rate, pitch=pitch)
    await communicate.save(str(out_mp3))
    return out_mp3.exists() and out_mp3.stat().st_size > 0


def _convert_audio_to_wav(src_audio: Path, dst_wav: Path) -> bool:
    cmd = [
        "ffmpeg", "-y", "-i", src_audio.resolve().as_posix(),
        "-ar", "22050", "-ac", "1", "-c:a", "pcm_s16le",
        dst_wav.resolve().as_posix(),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return dst_wav.exists() and dst_wav.stat().st_size > 44


def _synth_pyttsx3_wav(text: str, out_wav: Path, rate: int = 165) -> bool:
    engine = pyttsx3.init()
    engine.setProperty("rate", rate)
    engine.save_to_file(text, str(out_wav))
    engine.runAndWait()
    return out_wav.exists() and out_wav.stat().st_size > 44


def _concat_wavs(wav_paths: list[Path], out_wav: Path) -> str:
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    valid = [p for p in wav_paths if p.exists() and p.stat().st_size > 44]
    if not valid:
        with wave.open(str(out_wav), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(22050)
            wf.writeframes(b"\x00\x00" * 22050)
        return str(out_wav)

    with wave.open(str(valid[0]), "rb") as first:
        params = first.getparams()
        frames = [first.readframes(first.getnframes())]

    for p in valid[1:]:
        with wave.open(str(p), "rb") as cur:
            if cur.getparams()[:3] == params[:3]:
                frames.append(cur.readframes(cur.getnframes()))

    with wave.open(str(out_wav), "wb") as out:
        out.setparams(params)
        for chunk in frames:
            out.writeframes(chunk)

    return str(out_wav)


def synthesize_script_audio_with_durations(
    script: ScriptSpec, output_dir: str, lang: str = "en"
) -> tuple[str, list[float]]:
    out_dir_path = Path(output_dir)
    out_dir_path.mkdir(parents=True, exist_ok=True)
    final_wav = out_dir_path / "narration.wav"

    device = detect_device()
    voice = _select_edge_voice(lang)
    beat_wavs: list[Path] = []
    durations: list[float] = []
    used_backend = "edge-tts"

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        for idx, beat in enumerate(script.beats):
            line = (beat.narration or "").strip()
            if not line:
                durations.append(float(beat.duration_sec))
                continue
            seg_wav = tmp_dir / f"beat_{idx:02d}.wav"
            seg_mp3 = tmp_dir / f"beat_{idx:02d}.mp3"

            synthesized = False
            try:
                ok_mp3 = asyncio.run(_synth_edge_to_mp3(line, voice=voice, out_mp3=seg_mp3))
                if ok_mp3 and _convert_audio_to_wav(seg_mp3, seg_wav):
                    beat_wavs.append(seg_wav)
                    durations.append(max(1.5, _wav_duration_sec(seg_wav)))
                    synthesized = True
            except Exception as exc:
                logger.warning("edge-tts failed for beat %s (%s); falling back to pyttsx3: %s", beat.beat_id, voice, exc)

            if not synthesized:
                used_backend = "pyttsx3"
                if _synth_pyttsx3_wav(line, seg_wav):
                    beat_wavs.append(seg_wav)
                    durations.append(max(1.5, _wav_duration_sec(seg_wav)))
                else:
                    durations.append(float(beat.duration_sec))

        _concat_wavs(beat_wavs, final_wav)

    print(f"[TTS] backend={used_backend} | lang={lang} | device={device} | voice={voice} | beat_durations={durations}")
    return str(final_wav), durations


def synthesize_script_audio(script: ScriptSpec, output_dir: str, lang: str = "en") -> str:
    wav_path, _ = synthesize_script_audio_with_durations(script, output_dir, lang=lang)
    return wav_path


from dataclasses import dataclass as _dataclass

@_dataclass
class TTSRoute:
    language: str
    backend: str
    voice: str


def detect_language(text: str) -> str:
    """Detect primary language code from Unicode script ranges (defaults to 'en')."""
    if not text or not text.strip():
        return "en"
    for ch in text:
        code = ord(ch)
        if 0x0C00 <= code <= 0x0C7F:
            return "te"
        if 0x0900 <= code <= 0x097F:
            return "hi"
        if 0x0B80 <= code <= 0x0BFF:
            return "ta"
        if 0x0C80 <= code <= 0x0CFF:
            return "kn"
        if 0x0D00 <= code <= 0x0D7F:
            return "ml"
    return "en"


def select_tts_route(text_or_lang: str, forced_backend: str | None = None) -> TTSRoute:
    """Select TTS backend, language, and voice for text or a language code."""
    raw = (text_or_lang or "en").strip()
    lang = raw.lower() if raw.lower() in {"en", "te", "hi", "ta", "kn", "ml"} else detect_language(raw)
    voices = {
        "te": "te-IN-ShrutiNeural",
        "hi": "hi-IN-SwaraNeural",
        "ta": "ta-IN-PallaviNeural",
        "kn": "kn-IN-SapnaNeural",
        "ml": "ml-IN-SobhanaNeural",
        "en": "en-IN-NeerjaNeural",
    }
    backend = (forced_backend or "edge-tts").strip()
    return TTSRoute(language=lang, backend=backend, voice=voices.get(lang, voices["en"]))

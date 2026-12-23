from __future__ import annotations

import shutil
import subprocess
from pathlib import Path


def _ffmpeg_bin() -> str | None:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg  # type: ignore
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def measure_audio_duration(path: Path) -> float:
    ff = _ffmpeg_bin()
    if not ff or not path.exists():
        return 0.0
    try:
        out = subprocess.check_output(
            [ff, "-i", str(path), "-f", "null", "-"],
            stderr=subprocess.STDOUT,
            text=True,
            timeout=15,
        )
        import re
        m = re.search(r"time=(\d+):(\d+):(\d+\.\d+)", out)
        if m:
            h, mi, s = int(m.group(1)), int(m.group(2)), float(m.group(3))
            return round(h * 3600 + mi * 60 + s, 2)
    except subprocess.CalledProcessError as exc:
        import re
        m = re.search(r"time=(\d+):(\d+):(\d+\.\d+)", exc.output or "")
        if m:
            h, mi, s = int(m.group(1)), int(m.group(2)), float(m.group(3))
            return round(h * 3600 + mi * 60 + s, 2)
    except Exception:
        pass
    return 0.0


def synthesize_tts(text: str, out_wav: Path, voice: str = "en-IN-NeerjaNeural") -> Path:
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    mp3_tmp = out_wav.with_suffix(".mp3")
    try:
        subprocess.run(
            ["edge-tts", "--voice", voice, "--text", text, "--write-media", str(mp3_tmp)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=30,
        )
        ff = _ffmpeg_bin()
        if ff and mp3_tmp.exists():
            subprocess.run(
                [ff, "-y", "-i", str(mp3_tmp), "-ar", "44100", "-ac", "2", str(out_wav)],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=20,
            )
            mp3_tmp.unlink(missing_ok=True)
            return out_wav
    except Exception:
        pass

    # Fallback: offline silence placeholder if TTS tool isn't installed
    ff = _ffmpeg_bin()
    if ff:
        dur = max(3.0, min(12.0, len(text.split()) * 0.42))
        subprocess.run(
            [
                ff, "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
                "-t", str(dur), str(out_wav),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=15,
        )
    return out_wav


def mix_narration_ambience_sfx(
    narration_wav: Path,
    out_wav: Path,
    ambience_file: Path | None = None,
    sfx_file: Path | None = None,
) -> Path:
    ff = _ffmpeg_bin()
    if not ff:
        return narration_wav

    dur = max(2.0, measure_audio_duration(narration_wav))
    out_wav.parent.mkdir(parents=True, exist_ok=True)

    # Subtle newsroom room-tone bed via filtered pink noise if no asset file is provided
    amb_input = (
        ["-stream_loop", "-1", "-i", str(ambience_file)]
        if ambience_file and ambience_file.exists()
        else [
            "-f", "lavfi",
            "-i", f"anoisesrc=color=pink:amplitude=0.015:duration={dur}",
        ]
    )
    sfx_input = (
        ["-i", str(sfx_file)]
        if sfx_file and sfx_file.exists()
        else [
            "-f", "lavfi",
            "-i", "sine=frequency=520:duration=0.14",
        ]
    )

    cmd = [
        ff, "-y",
        "-i", str(narration_wav),
        *amb_input,
        *sfx_input,
        "-filter_complex",
        "[0:a]volume=1.0[vox];"
        "[1:a]lowpass=f=400,volume=0.28[amb];"
        "[2:a]afade=t=out:st=0.02:d=0.12,volume=0.12[sfx];"
        "[vox][amb][sfx]amix=inputs=3:duration=first:dropout_transition=2[outa]",
        "-map", "[outa]",
        "-t", str(dur),
        "-ar", "44100",
        "-ac", "2",
        str(out_wav),
    ]
    try:
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
        return out_wav
    except Exception:
        return narration_wav

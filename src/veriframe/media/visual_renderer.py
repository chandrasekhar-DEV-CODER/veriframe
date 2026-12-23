from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from veriframe.agents.deep_crawler import is_clean_fact_line
from veriframe.config.router import BackendPlan
from veriframe.media.audio_mixer import (
    measure_audio_duration,
    mix_narration_ambience_sfx,
    synthesize_tts,
)
from veriframe.state.evidence_graph import UnifiedEvidenceGraph


def _ffmpeg_bin() -> str | None:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg  # type: ignore

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def _is_valid_image(path: Path | None) -> bool:
    if not path or not path.exists() or path.stat().st_size < 1024:
        return False
    try:
        from PIL import Image  # type: ignore

        with Image.open(path) as im:
            im.verify()
        return True
    except Exception:
        pass
    header = path.read_bytes()[:16]
    if header.startswith(b"\xff\xd8\xff"):
        return True
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return True
    if header.startswith(b"RIFF") and b"WEBP" in header:
        return True
    return False


def _find_font_file() -> str | None:
    candidates = [
        Path("C:/Windows/Fonts/arial.ttf"),
        Path("C:/Windows/Fonts/segoeui.ttf"),
        Path("C:/Windows/Fonts/calibri.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    ]
    for p in candidates:
        if p.exists():
            return p.as_posix().replace(":", r"\:")
    return None


def _fmt_srt_time(seconds: float) -> str:
    ms = int(round((seconds - int(seconds)) * 1000))
    total = int(seconds)
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _escape_drawtext(txt: str) -> str:
    return (
        txt.replace("\\", "/")
        .replace(":", r"\:")
        .replace("'", "")
        .replace('"', "")
        .replace("%", "%%")[:72]
    )


def _render_image_beat(
    image_path: Path | None,
    audio_path: Path,
    label_top: str,
    label_bottom: str,
    out_mp4: Path,
    is_presenter: bool = False,
) -> Path:
    ff = _ffmpeg_bin()
    if not ff:
        raise RuntimeError("FFmpeg not found. Install ffmpeg or imageio-ffmpeg.")

    dur = max(2.5, measure_audio_duration(audio_path))
    fps = 24
    font_arg = _find_font_file()
    has_img = _is_valid_image(image_path)

    t_top = _escape_drawtext(label_top)
    t_bot = _escape_drawtext(label_bottom)
    badge_color = "0xD9381E@0.92" if is_presenter else "0x111827@0.82"

    vf_parts = []
    if has_img and image_path is not None:
        vf_parts.append(
            "scale=1280:720:force_original_aspect_ratio=increase,"
            "crop=1280:720,"
            "format=yuv420p"
        )
    else:
        vf_parts.append("format=yuv420p")

    vf_parts.append("drawbox=x=36:y=588:w=1208:h=96:color=0x0B0F19@0.78:t=fill")
    vf_parts.append(f"drawbox=x=36:y=588:w=10:h=96:color={badge_color}:t=fill")
    if font_arg:
        vf_parts.append(
            f"drawtext=fontfile='{font_arg}':text='{t_top}':x=64:y=602:fontsize=20:fontcolor=0xF59E0B"
        )
        vf_parts.append(
            f"drawtext=fontfile='{font_arg}':text='{t_bot}':x=64:y=634:fontsize=28:fontcolor=white"
        )
    vf = ",".join(vf_parts)

    inputs = (
        ["-loop", "1", "-i", str(image_path)]
        if has_img and image_path is not None
        else ["-f", "lavfi", "-i", f"color=c=0x111827:s=1280x720:r={fps}:d={dur}"]
    )

    cmd = [
        ff, "-y",
        *inputs,
        "-i", str(audio_path),
        "-vf", vf,
        "-t", str(dur),
        "-r", str(fps),
        "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k",
        "-shortest",
        str(out_mp4),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
    if res.returncode != 0:
        err_tail = "\n".join((res.stderr or "").splitlines()[-20:])
        raise RuntimeError(f"FFmpeg beat render failed ({res.returncode}):\n{err_tail}")
    return out_mp4


def render_evidence_video(
    graph: UnifiedEvidenceGraph,
    plan: BackendPlan,
    out_dir: Path,
) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    work_dir = out_dir / "beats"
    work_dir.mkdir(parents=True, exist_ok=True)

    # Prefer highest-relevance clean images across OK sources
    scored_pool: list[tuple[float, str, Path]] = []
    for t in graph.source_trees:
        if t.status != "OK":
            continue
        for m in t.media:
            p = Path(m.local_path)
            if m.media_type == "image" and _is_valid_image(p) and m.relevance_score >= 0:
                scored_pool.append((m.relevance_score, t.domain, p))
    scored_pool.sort(key=lambda x: x[0], reverse=True)
    visual_pool = [(dom, p) for _, dom, p in scored_pool]

    clean_claims = [
        c.statement
        for c in graph.verified_claims
        if is_clean_fact_line(c.statement)
        and not c.statement.lower().startswith(("he ", "she ", "they ", "it ", "this "))
    ]
    if len(clean_claims) < 3:
        clean_claims = [
            c.statement for c in graph.verified_claims if is_clean_fact_line(c.statement)
        ]

    beats = [
        {
            "id": "beat_01_host",
            "is_presenter": True,
            "tag": f"AI HOST INTRO | {plan.style_preset.upper()}",
            "caption": graph.topic,
            "narration": f"Welcome to Veriframe. Today we investigate {graph.topic} — covering what happened, why it arose, its timeline, budgets, and cross-source facts.",
        },
        {
            "id": "beat_02_what",
            "is_presenter": False,
            "tag": "VERIFIED DEVELOPMENTS",
            "caption": "Key findings across sources",
            "narration": clean_claims[0]
            if len(clean_claims) > 0
            else f"Multiple independent outlets reported on {graph.topic}.",
        },
        {
            "id": "beat_03_why",
            "is_presenter": False,
            "tag": "ROOT CAUSES & TIMELINE",
            "caption": "Why it arose & context",
            "narration": clean_claims[1]
            if len(clean_claims) > 1
            else "Here is the underlying background and drivers behind this development.",
        },
        {
            "id": "beat_04_outro",
            "is_presenter": False,
            "tag": "CROSS-SOURCE CHECK",
            "caption": f"{len([t for t in graph.source_trees if t.status == 'OK'])} sources cross-checked",
            "narration": clean_claims[2]
            if len(clean_claims) > 2
            else "That concludes this multi-source briefing from Veriframe.",
        },
    ]

    beat_mp4s: list[Path] = []
    srt_lines: list[str] = []
    cursor = 0.0

    for idx, b in enumerate(beats):
        raw_wav = work_dir / f"{b['id']}_raw.wav"
        mix_wav = work_dir / f"{b['id']}_mix.wav"
        beat_mp4 = work_dir / f"{b['id']}.mp4"

        synthesize_tts(b["narration"], raw_wav)
        mix_narration_ambience_sfx(raw_wav, mix_wav)
        dur = max(2.5, measure_audio_duration(mix_wav))

        img_path: Path | None = None
        if visual_pool:
            src_dom, img_path = visual_pool[idx % len(visual_pool)]
            if not b["is_presenter"]:
                b["tag"] = f"{b['tag']} | {src_dom}"

        _render_image_beat(
            image_path=img_path,
            audio_path=mix_wav,
            label_top=b["tag"],
            label_bottom=b["caption"],
            out_mp4=beat_mp4,
            is_presenter=b["is_presenter"],
        )
        beat_mp4s.append(beat_mp4)

        srt_lines.append(
            f"{idx + 1}\n{_fmt_srt_time(cursor)} --> {_fmt_srt_time(cursor + dur)}\n{b['narration']}\n"
        )
        cursor += dur

    srt_path = out_dir / "veriframe_briefing.srt"
    srt_path.write_text("\n".join(srt_lines), encoding="utf-8")

    concat_txt = work_dir / "concat.txt"
    concat_txt.write_text(
        "\n".join(f"file '{p.resolve().as_posix()}'" for p in beat_mp4s),
        encoding="utf-8",
    )
    final_mp4 = out_dir / "veriframe_briefing.mp4"
    ff = _ffmpeg_bin()
    if ff:
        res = subprocess.run(
            [
                ff, "-y", "-f", "concat", "-safe", "0",
                "-i", str(concat_txt), "-c", "copy", str(final_mp4),
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )
        if res.returncode != 0:
            err_tail = "\n".join((res.stderr or "").splitlines()[-20:])
            raise RuntimeError(f"FFmpeg concat failed ({res.returncode}):\n{err_tail}")
    return final_mp4, srt_path

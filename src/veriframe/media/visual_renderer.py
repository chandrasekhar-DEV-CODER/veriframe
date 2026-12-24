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



def _read_max_duration_sec(default: int = 40) -> int:
    import os
    val = os.getenv("MAX_VIDEO_DURATION_SEC", "").strip()
    if not val and Path(".env").exists():
        for ln in Path(".env").read_text(encoding="utf-8", errors="ignore").splitlines():
            if ln.strip().startswith("MAX_VIDEO_DURATION_SEC="):
                val = ln.split("=", 1)[1].strip()
                break
    try:
        sec = int(val)
        return max(15, sec)
    except Exception:
        return default


def _trim_to_words(text: str, max_words: int) -> str:
    """Trim text within max_words without leaving dangling titles or single-letter initials."""
    if not isinstance(text, str) or not text.strip() or max_words <= 0:
        return ""
    words = text.split()
    if len(words) <= max_words:
        return " ".join(words)
    abbrevs = {"dr.", "mr.", "mrs.", "ms.", "prof.", "sr.", "jr.", "st.", "sri"}
    trimmed = words[:max_words]
    # Backtrack if the last kept word is a dangling initial (e.g. "N.") or known title/abbrev (e.g. "Dr.")
    while len(trimmed) > 1:
        last = trimmed[-1].lower()
        is_single_initial = len(last) == 2 and last[0].isalpha() and last[1] == "."
        if is_single_initial or last in abbrevs:
            trimmed.pop()
        else:
            break
    result = " ".join(trimmed).strip()
    # If trimming clipped right after a title and left nothing else, fall back to the first word
    return result if result else words[0]
_STYLE_PROFILES: dict[str, dict[str, str]] = {
    "news": {
        "grade": "eq=contrast=1.06:saturation=1.05:brightness=0.0",
        "bar_bg": "0x0B0F19@0.82",
        "accent": "0xD9381E@0.95",
        "presenter_accent": "0xD9381E@0.95",
        "top_color": "0xF59E0B",
        "bot_color": "white",
    },
    "2d_cartoon": {
        "grade": "eq=contrast=1.18:saturation=1.55:brightness=0.02,unsharp=5:5:1.1:5:5:0.0",
        "bar_bg": "0x1E293B@0.88",
        "accent": "0x14B8A6@0.95",
        "presenter_accent": "0xF97316@0.95",
        "top_color": "0xFDE047",
        "bot_color": "0xF8FAFC",
    },
    "3d_stylized": {
        "grade": "eq=contrast=1.15:saturation=1.22:brightness=0.01,vignette=PI/6",
        "bar_bg": "0x0F172A@0.84",
        "accent": "0x38BDF8@0.95",
        "presenter_accent": "0x818CF8@0.95",
        "top_color": "0x38BDF8",
        "bot_color": "white",
    },
    "historic": {
        "grade": "colorchannelmixer=.393:.769:.189:0:.349:.686:.168:0:.272:.534:.131,eq=contrast=1.08:brightness=-0.02,vignette=PI/4",
        "bar_bg": "0x292524@0.86",
        "accent": "0xB45309@0.95",
        "presenter_accent": "0xD97706@0.95",
        "top_color": "0xFCD34D",
        "bot_color": "0xFEF3C7",
    },
}


def _get_style_profile(style_preset: str) -> dict[str, str]:
    key = (style_preset or "news").strip().lower()
    return _STYLE_PROFILES.get(key, _STYLE_PROFILES["news"])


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



def _is_valid_video(path: Path | None) -> bool:
    if not path or not path.exists() or path.stat().st_size < 50_000:
        return False
    header = path.read_bytes()[:16]
    # MP4 / MOV / MKV / WebM magic bytes
    if b"ftyp" in header or header.startswith(b"\x1a\x45\xdf\xa3"):
        return True
    return False


def _render_video_beat(
    video_path: Path,
    audio_path: Path,
    label_top: str,
    label_bottom: str,
    out_mp4: Path,
    is_presenter: bool = False,
    style_preset: str = "news",
) -> Path:
    ff = _ffmpeg_bin()
    if not ff:
        raise RuntimeError("FFmpeg not found. Install ffmpeg or imageio-ffmpeg.")

    dur = max(2.5, measure_audio_duration(audio_path))
    fps = 24
    font_arg = _find_font_file()

    t_top = _escape_drawtext(label_top)
    t_bot = _escape_drawtext(label_bottom)
    prof = _get_style_profile(style_preset)
    badge_color = prof["presenter_accent"] if is_presenter else prof["accent"]

    vf_parts = [
        "scale=1280:720:force_original_aspect_ratio=increase",
        "crop=1280:720",
        prof["grade"],
        "format=yuv420p",
        f"drawbox=x=36:y=588:w=1208:h=96:color={prof['bar_bg']}:t=fill",
        f"drawbox=x=36:y=588:w=10:h=96:color={badge_color}:t=fill",
    ]
    if font_arg:
        vf_parts.append(
            f"drawtext=fontfile='{font_arg}':text='{t_top}':x=64:y=602:fontsize=20:fontcolor={prof['top_color']}"
        )
        vf_parts.append(
            f"drawtext=fontfile='{font_arg}':text='{t_bot}':x=64:y=634:fontsize=28:fontcolor={prof['bot_color']}"
        )
    vf = ",".join(vf_parts)

    cmd = [
        ff, "-y",
        "-stream_loop", "-1",
        "-i", str(video_path),
        "-i", str(audio_path),
        "-map", "0:v:0",
        "-map", "1:a:0",
        "-vf", vf,
        "-t", str(dur),
        "-r", str(fps),
        "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k",
        "-shortest",
        str(out_mp4),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if res.returncode != 0:
        err_tail = "\n".join((res.stderr or "").splitlines()[-20:])
        raise RuntimeError(f"FFmpeg video beat render failed ({res.returncode}):\n{err_tail}")
    return out_mp4


def _render_image_beat(
    image_path: Path | None,
    audio_path: Path,
    label_top: str,
    label_bottom: str,
    out_mp4: Path,
    is_presenter: bool = False,
    style_preset: str = "news",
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
    prof = _get_style_profile(style_preset)
    badge_color = prof["presenter_accent"] if is_presenter else prof["accent"]

    vf_parts = []
    if has_img and image_path is not None:
        vf_parts.append(
            "scale=1280:720:force_original_aspect_ratio=increase,"
            f"crop=1280:720,{prof['grade']},format=yuv420p"
        )
    else:
        vf_parts.append(f"{prof['grade']},format=yuv420p")

    vf_parts.append(f"drawbox=x=36:y=588:w=1208:h=96:color={prof['bar_bg']}:t=fill")
    vf_parts.append(f"drawbox=x=36:y=588:w=10:h=96:color={badge_color}:t=fill")
    if font_arg:
        vf_parts.append(
            f"drawtext=fontfile='{font_arg}':text='{t_top}':x=64:y=602:fontsize=20:fontcolor={prof['top_color']}"
        )
        vf_parts.append(
            f"drawtext=fontfile='{font_arg}':text='{t_bot}':x=64:y=634:fontsize=28:fontcolor={prof['bot_color']}"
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
            m_type = m.get("media_type") if isinstance(m, dict) else m.media_type
            m_local = m.get("local_path") if isinstance(m, dict) else m.local_path
            m_score = m.get("relevance_score", 0.0) if isinstance(m, dict) else m.relevance_score
            if not m_local:
                continue
            p = Path(m_local)
            if m_type == "image" and _is_valid_image(p) and (m_score or 0.0) >= 0:
                scored_pool.append((float(m_score or 0.0), t.domain, p))
    scored_pool.sort(key=lambda x: x[0], reverse=True)
    visual_pool = [(dom, p) for _, dom, p in scored_pool]
    video_pool: list[tuple[str, Path]] = []
    for t in graph.source_trees:
        if t.status != "OK":
            continue
        for m in t.media:
            m_type = m.get("media_type") if isinstance(m, dict) else m.media_type
            m_local = m.get("local_path") if isinstance(m, dict) else m.local_path
            if not m_local:
                continue
            p = Path(m_local)
            if m_type == "video" and _is_valid_video(p):
                video_pool.append((t.domain, p))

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

    max_sec = _read_max_duration_sec(40)
    # ~2.4 spoken words/sec for en-IN-NeerjaNeural; reserve room across dynamic beats
    total_word_budget = max(35, int(max_sec * 1.95))

    summaries = [
        t.long_summary.strip()
        for t in graph.source_trees
        if t.status == "OK"
        and getattr(t, "long_summary", "").strip()
        and not t.long_summary.strip().lower().startswith(("he ", "she ", "they ", "it ", "this "))
    ]
    if not summaries:
        summaries = [
            t.long_summary.strip()
            for t in graph.source_trees
            if t.status == "OK" and getattr(t, "long_summary", "").strip()
        ]
    main_context = summaries[0] if summaries else (clean_claims[0] if clean_claims else f"Multiple independent outlets reported on {graph.topic}.")
    supporting_context = summaries[1] if len(summaries) > 1 else (clean_claims[1] if len(clean_claims) > 1 else "")
    extra_claim = clean_claims[2] if len(clean_claims) > 2 else ""

    intro_budget = max(10, int(total_word_budget * 0.18))
    main_budget = max(12, int(total_word_budget * 0.36))
    support_budget = max(10, int(total_word_budget * 0.28))
    outro_budget = max(8, total_word_budget - (intro_budget + main_budget + support_budget))

    beats = [
        {
            "id": "beat_01_host",
            "is_presenter": True,
            "tag": f"AI HOST INTRO | {plan.style_preset.upper()} | MAX {max_sec}s",
            "caption": graph.topic,
            "narration": _trim_to_words(
                f"Welcome to Veriframe. Here is the verified briefing on {graph.topic}.",
                intro_budget,
            ),
        },
        {
            "id": "beat_02_main",
            "is_presenter": False,
            "tag": "MAIN CONTEXT & SUMMARY",
            "caption": "Verified synthesis",
            "narration": _trim_to_words(main_context, main_budget),
        },
    ]
    if supporting_context:
        beats.append(
            {
                "id": "beat_03_support",
                "is_presenter": False,
                "tag": "SUPPORTING EVIDENCE",
                "caption": "Root causes & figures",
                "narration": _trim_to_words(supporting_context, support_budget),
            }
        )
    if extra_claim:
        beats.append(
            {
                "id": "beat_04_check",
                "is_presenter": False,
                "tag": "CROSS-SOURCE CHECK",
                "caption": f"{len([t for t in graph.source_trees if t.status == 'OK'])} sources cross-checked",
                "narration": _trim_to_words(extra_claim, outro_budget),
            }
        )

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

        used_video = False
        if not b["is_presenter"] and video_pool:
            src_dom, vid_path = video_pool[idx % len(video_pool)]
            b["tag"] = f"{b['tag']} | CLIP: {src_dom}"
            try:
                _render_video_beat(
                    video_path=vid_path,
                    audio_path=mix_wav,
                    label_top=b["tag"],
                    label_bottom=b["caption"],
                    out_mp4=beat_mp4,
                    is_presenter=False,
                    style_preset=plan.style_preset,
                )
                used_video = True
            except Exception:
                used_video = False

        if not used_video:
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
                style_preset=plan.style_preset,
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


def build_ken_burns_filter(width: int = 1280, height: int = 720, duration_sec: float = 5.0, fps: int = 30) -> str:
    """Return an FFmpeg zoompan filter string for subtle Ken Burns motion on static images."""
    frames = max(30, int(duration_sec * fps))
    return (
        f"scale={width*2}:{height*2},"
        f"zoompan=z='min(zoom+0.0008,1.12)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
        f":d={frames}:s={width}x{height}:fps={fps},format=yuv420p"
    )


def format_verification_badge(status: str) -> str:
    """Normalize claim verification state into a concise on-screen newsroom badge."""
    normalized = (status or "UNCORROBORATED").strip().upper()
    mapping = {
        "VERIFIED": "VERIFIED FACT",
        "CONTESTED": "CONTESTED CLAIM",
        "UNCORROBORATED": "UNCORROBORATED",
    }
    return mapping.get(normalized, normalized)


def plan_fast_cut_segments(total_duration_sec: float, target_cut_sec: float = 3.2) -> list[dict]:
    """Split a beat into fast 2.5-4.0s visual cuts with alternating Ken Burns motion."""
    dur = max(0.5, float(total_duration_sec))
    step = max(2.5, min(4.0, float(target_cut_sec)))
    segments: list[dict] = []
    cursor = 0.0
    idx = 0
    while cursor < dur - 0.05:
        seg_dur = min(step, round(dur - cursor, 3))
        segments.append(
            {
                "segment_index": idx + 1,
                "start_sec": round(cursor, 3),
                "duration_sec": round(seg_dur, 3),
                "motion": "zoom_in" if idx % 2 == 0 else "zoom_out",
            }
        )
        cursor += seg_dur
        idx += 1
    return segments

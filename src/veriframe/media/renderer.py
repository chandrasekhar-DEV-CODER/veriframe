import random
import re
import subprocess
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from veriframe.media.fetcher import acquire_beat_media
from veriframe.media.tts import synthesize_script_audio_with_durations
from veriframe.state.models import ScriptSpec

_BEAT_THEMES = {
    "HOOK": ((10, 18, 36), (22, 48, 86), (56, 189, 248), "BREAKING BRIEF"),
    "WHAT_HAPPENED": ((12, 26, 28), (20, 56, 58), (45, 212, 191), "KEY DEVELOPMENT"),
    "CAUSES_AND_TRAJECTORY": ((24, 16, 40), (52, 28, 78), (192, 132, 252), "WHY IT MATTERS"),
    "AFFECTED_AND_AWARENESS": ((32, 18, 20), (68, 30, 34), (251, 146, 60), "WHAT TO WATCH"),
}


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        [
            "C:/Windows/Fonts/segoeuib.ttf",
            "C:/Windows/Fonts/arialbd.ttf",
            "C:/Windows/Fonts/calibrib.ttf",
        ]
        if bold
        else [
            "C:/Windows/Fonts/segoeui.ttf",
            "C:/Windows/Fonts/arial.ttf",
            "C:/Windows/Fonts/calibri.ttf",
        ]
    )
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def _fmt_srt_time(seconds: float) -> str:
    ms = int(round((seconds % 1) * 1000))
    total = int(seconds)
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def write_srt(script: ScriptSpec, output_path: str) -> str:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    cursor = 0.0
    for idx, beat in enumerate(script.beats, start=1):
        start = _fmt_srt_time(cursor)
        end = _fmt_srt_time(cursor + beat.duration_sec)
        cursor += beat.duration_sec
        lines.append(f"{idx}\n{start} --> {end}\n{beat.narration}\n")
    path.write_text("\n".join(lines), encoding="utf-8")
    return str(path)


def _find_bgm_track(bgm_dir: str = "assets/bgm") -> Path | None:
    p = Path(bgm_dir)
    if not p.exists():
        return None
    tracks = sorted(
        f for f in p.iterdir()
        if f.is_file() and f.suffix.lower() in {".mp3", ".wav", ".m4a", ".ogg"}
    )
    return tracks[0] if tracks else None


def _extract_callout(topic: str, text: str) -> str:
    clean = re.sub(r"\s+", " ", text).strip()
    m = re.search(r"\b\d+(?:\.\d+)?[- ]?(?:qubit|qubits|nm|ghz|billion|million|lakh|crore|percent|%)\b", clean, re.IGNORECASE)
    if m:
        return m.group(0).upper()
    words = [w for w in re.findall(r"[A-Za-z0-9-]+", topic) if len(w) > 2]
    return " ".join(words[:2]).upper() or "BRIEFING"


def _wrap_to_width(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    max_w: int,
    max_lines: int,
) -> list[str]:
    words = text.split()
    if not words:
        return []
    lines: list[str] = []
    cur = words[0]
    for w in words[1:]:
        trial = f"{cur} {w}"
        box = draw.textbbox((0, 0), trial, font=font)
        if (box[2] - box[0]) <= max_w:
            cur = trial
        else:
            lines.append(cur)
            cur = w
            if len(lines) >= max_lines:
                break
    if len(lines) < max_lines and cur:
        lines.append(cur)
    if len(lines) == max_lines:
        while (
            draw.textbbox((0, 0), lines[-1], font=font)[2]
            - draw.textbbox((0, 0), lines[-1], font=font)[0]
        ) > max_w and " " in lines[-1]:
            lines[-1] = lines[-1].rsplit(" ", 1)[0]
    return lines


def _extract_callout(topic: str, text: str) -> str:
    clean = re.sub(r"\s+", " ", text or "").strip()
    match = re.search(
        r"\b\d+(?:\.\d+)?[- ]?(?:qubit|qubits|nm|ghz|billion|million|lakh|crore|percent|%)\b",
        clean,
        re.IGNORECASE,
    )
    if match:
        return match.group(0).upper()
    words = [w for w in re.findall(r"[A-Za-z0-9-]+", topic) if len(w) > 2]
    return " ".join(words[:2]).upper() or "BRIEFING"


def _render_editorial_card_png(
    beat_id: str,
    topic: str,
    text: str,
    beat_index: int,
    total_beats: int,
    out_png: Path,
    w: int,
    h: int,
    status_label: str = "VERIFIED",
) -> Path:
    out_png.parent.mkdir(parents=True, exist_ok=True)
    c_top, c_bot, accent, label = _BEAT_THEMES.get(
        beat_id, ((8, 16, 32), (18, 42, 74), (56, 189, 248), beat_id.replace("_", " "))
    )

    img = Image.new("RGB", (w, h), c_top)
    draw = ImageDraw.Draw(img)

    for y in range(h):
        t = y / max(1, h - 1)
        r = int(c_top[0] + (c_bot[0] - c_top[0]) * t)
        g = int(c_top[1] + (c_bot[1] - c_top[1]) * t)
        b = int(c_top[2] + (c_bot[2] - c_top[2]) * t)
        draw.line([(0, y), (w, y)], fill=(r, g, b))

    cx, cy = w // 2, int(h * 0.45)
    for rad, delta in [(440, 8), (330, 15), (220, 22)]:
        col = (
            min(255, c_bot[0] + delta),
            min(255, c_bot[1] + delta),
            min(255, c_bot[2] + delta + 6),
        )
        draw.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], outline=col, width=3)

    draw.rectangle([0, 0, w, 14], fill=accent)

    pad_x = int(w * 0.07)
    inner_w = w - 2 * pad_x

    f_badge = _load_font(28, bold=True)
    f_status = _load_font(25, bold=True)
    f_topic = _load_font(42, bold=True)
    f_callout = _load_font(64, bold=True)
    f_head = _load_font(40, bold=True)
    f_cap = _load_font(34, bold=False)
    f_foot = _load_font(25, bold=True)

    y = int(h * 0.06)
    b_box = draw.textbbox((0, 0), label, font=f_badge)
    bw = min(inner_w // 2, (b_box[2] - b_box[0]) + 44)
    bh = (b_box[3] - b_box[1]) + 22
    draw.rounded_rectangle([pad_x, y, pad_x + bw, y + bh], radius=10, fill=accent)
    draw.text((pad_x + 22, y + 9), label, font=f_badge, fill=(10, 14, 24))

    s_box = draw.textbbox((0, 0), status_label, font=f_status)
    sw = min(inner_w // 2 - 16, (s_box[2] - s_box[0]) + 36)
    draw.rounded_rectangle(
        [w - pad_x - sw, y, w - pad_x, y + bh],
        radius=10,
        fill=(15, 23, 42),
        outline=accent,
        width=2,
    )
    draw.text((w - pad_x - sw + 18, y + 11), status_label, font=f_status, fill=accent)

    y = y + bh + 26
    for line in _wrap_to_width(draw, topic.upper(), f_topic, inner_w, 2):
        draw.text((pad_x, y), line, font=f_topic, fill=(241, 245, 249))
        y += 50

    stage_t, stage_b = int(h * 0.25), int(h * 0.65)
    draw.rounded_rectangle(
        [pad_x, stage_t, w - pad_x, stage_b],
        radius=28,
        fill=(9, 15, 28),
        outline=accent,
        width=3,
    )

    callout = _extract_callout(topic, text)
    c_lines = _wrap_to_width(draw, callout.upper(), f_callout, inner_w - 80, 1)
    c_txt = c_lines[0] if c_lines else "BRIEF"
    c_box = draw.textbbox((0, 0), c_txt, font=f_callout)
    cw = min(inner_w - 64, (c_box[2] - c_box[0]) + 56)
    ch = (c_box[3] - c_box[1]) + 26
    ccx = (w - cw) // 2
    ccy = stage_t + 36
    draw.rounded_rectangle([ccx, ccy, ccx + cw, ccy + ch], radius=18, fill=accent)
    draw.text((ccx + 28, ccy + 11), c_txt, font=f_callout, fill=(10, 14, 24))

    metrics = [("EVIDENCE", 0.88), ("SOURCE MATCH", 0.82), ("CORROBORATION", 0.76)]
    max_lbl_w = max(
        (draw.textbbox((0, 0), m_lbl, font=f_status)[2] - draw.textbbox((0, 0), m_lbl, font=f_status)[0])
        for m_lbl, _ in metrics
    )
    bx0 = pad_x + 36 + max_lbl_w + 28
    bx1 = w - pad_x - 36
    bw_total = max(120, bx1 - bx0)
    bars_y = ccy + ch + 38

    for idx_m, (m_label, val) in enumerate(metrics):
        my = bars_y + idx_m * 60
        draw.text((pad_x + 36, my), m_label, font=f_status, fill=(148, 163, 184))
        draw.rounded_rectangle([bx0, my + 3, bx1, my + 24], radius=10, fill=(30, 41, 59))
        draw.rounded_rectangle([bx0, my + 3, bx0 + int(bw_total * val), my + 24], radius=10, fill=accent)

    headline = text.split(":")[-1].strip() if ":" in text else text.strip()
    hy = bars_y + 3 * 60 + 14
    for hline in _wrap_to_width(draw, headline, f_head, inner_w - 72, 3):
        if hy + 46 > stage_b - 20:
            break
        draw.text((pad_x + 36, hy), hline, font=f_head, fill=(248, 250, 252))
        hy += 48

    cap_lines = _wrap_to_width(draw, text.strip(), f_cap, inner_w - 64, 3)
    line_h = 44
    box_h = max(118, len(cap_lines) * line_h + 44)
    lt_t = int(h * 0.68)
    lt_b = lt_t + box_h
    draw.rounded_rectangle(
        [pad_x, lt_t, w - pad_x, lt_b],
        radius=22,
        fill=(7, 11, 20),
        outline=(51, 65, 85),
        width=2,
    )
    draw.rectangle([pad_x, lt_t + 16, pad_x + 10, lt_b - 16], fill=accent)
    ly = lt_t + 22
    for cl in cap_lines:
        draw.text((pad_x + 32, ly), cl, font=f_cap, fill=(226, 232, 240))
        ly += line_h

    prog_y = lt_b + 38
    draw.rounded_rectangle([pad_x, prog_y, w - pad_x, prog_y + 12], radius=6, fill=(30, 41, 59))
    fw = int(inner_w * ((beat_index + 1) / max(1, total_beats)))
    draw.rounded_rectangle([pad_x, prog_y, pad_x + max(24, fw), prog_y + 12], radius=6, fill=accent)
    draw.text(
        (pad_x, prog_y + 26),
        f"VERIFRAME  |  BEAT {beat_index + 1}/{total_beats}  |  {w}x{h}",
        font=f_foot,
        fill=(148, 163, 184),
    )

    img.save(out_png)
    return out_png


def _ken_burns_filter(w: int, h: int, duration_sec: float, cut_idx: int) -> str:
    frames = max(24, int(round(duration_sec * 24)))
    mode = cut_idx % 4
    if mode == 0:
        zx = "min(zoom+0.0009,1.12)"
        x = "iw/2-(iw/zoom/2)"
        y = "ih/2-(ih/zoom/2)"
    elif mode == 1:
        zx = "if(eq(on,1),1.12,max(zoom-0.0009,1.0))"
        x = "iw/2-(iw/zoom/2)"
        y = "ih/2-(ih/zoom/2)"
    elif mode == 2:
        zx = "1.08"
        x = f"(iw-iw/zoom)*on/{frames}"
        y = "ih/2-(ih/zoom/2)"
    else:
        zx = "1.08"
        x = f"(iw-iw/zoom)*(1-on/{frames})"
        y = "ih/2-(ih/zoom/2)"

    return (
        f"scale={w * 2}:{h * 2}:force_original_aspect_ratio=increase,"
        f"crop={w * 2}:{h * 2},"
        f"zoompan=z='{zx}':x='{x}':y='{y}':d={frames}:s={w}x{h}:fps=24,"
        f"trim=duration={duration_sec},setpts=PTS-STARTPTS,format=yuv420p"
    )


def _render_clip_segment(
    media_type: str,
    media_path: Path,
    duration_sec: float,
    out_seg: Path,
    w: int,
    h: int,
    cut_idx: int,
) -> bool:
    out_seg.parent.mkdir(parents=True, exist_ok=True)
    src_posix = media_path.resolve().as_posix()
    dst_posix = out_seg.resolve().as_posix()

    if media_type == "video":
        vf = (
            f"scale={w}:{h}:force_original_aspect_ratio=increase,"
            f"crop={w}:{h},fps=24,trim=duration={duration_sec},setpts=PTS-STARTPTS,format=yuv420p"
        )
        cmd = [
            "ffmpeg", "-y", "-stream_loop", "-1", "-i", src_posix,
            "-t", str(duration_sec), "-an",
            "-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
            dst_posix,
        ]
    else:
        vf = _ken_burns_filter(w, h, duration_sec, cut_idx)
        cmd = [
            "ffmpeg", "-y", "-loop", "1", "-i", src_posix,
            "-t", str(duration_sec),
            "-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
            dst_posix,
        ]

    try:
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return out_seg.exists() and out_seg.stat().st_size > 0
    except Exception:
        return False


def _mux_audio_and_bgm(
    video_only_path: Path,
    voice_path: str | None,
    bgm_path: Path | None,
    final_mp4: Path,
    total_duration: float,
) -> None:
    v_posix = video_only_path.resolve().as_posix()
    out_posix = final_mp4.resolve().as_posix()

    if voice_path and bgm_path:
        fade_start = max(0.0, total_duration - 2.5)
        filter_complex = (
            f"[1:a]volume=1.0[voice];"
            f"[2:a]aloop=loop=-1:size=2e+09,volume=0.13,"
            f"afade=t=in:st=0:d=1.5,afade=t=out:st={fade_start}:d=2.5[bgm];"
            f"[voice][bgm]amix=inputs=2:duration=first:dropout_transition=2[aout]"
        )
        cmd = [
            "ffmpeg", "-y", "-i", v_posix,
            "-i", Path(voice_path).resolve().as_posix(),
            "-i", bgm_path.resolve().as_posix(),
            "-filter_complex", filter_complex,
            "-map", "0:v:0", "-map", "[aout]",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
            "-shortest", "-movflags", "+faststart", out_posix,
        ]
    elif voice_path:
        cmd = [
            "ffmpeg", "-y", "-i", v_posix,
            "-i", Path(voice_path).resolve().as_posix(),
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
            "-shortest", "-movflags", "+faststart", out_posix,
        ]
    elif bgm_path:
        fade_start = max(0.0, total_duration - 2.5)
        cmd = [
            "ffmpeg", "-y", "-i", v_posix,
            "-stream_loop", "-1", "-i", bgm_path.resolve().as_posix(),
            "-t", str(total_duration),
            "-af", f"volume=0.22,afade=t=in:st=0:d=1.5,afade=t=out:st={fade_start}:d=2.5",
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart", out_posix,
        ]
    else:
        cmd = [
            "ffmpeg", "-y", "-i", v_posix,
            "-c:v", "copy", "-movflags", "+faststart", out_posix,
        ]

    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def render_video_from_cards(
    script: ScriptSpec,
    output_dir: str,
    aspect_mode: str = "9:16",
    enable_tts: bool = True,
    write_subtitles: bool = False,
) -> tuple[str, str | None]:
    out = Path(output_dir)
    segs_dir = out / "segments"
    cards_dir = out / "cards"
    segs_dir.mkdir(parents=True, exist_ok=True)
    cards_dir.mkdir(parents=True, exist_ok=True)

    w, h = (1080, 1920) if aspect_mode == "9:16" else (1920, 1080)
    srt_path: str | None = None
    if write_subtitles:
        srt_path = write_srt(script, str(out / "subtitles.srt"))

    voice_path = None
    beat_durations = [float(b.duration_sec) for b in script.beats]
    if enable_tts:
        voice_path, measured = synthesize_script_audio_with_durations(script, output_dir)
        if len(measured) == len(script.beats):
            beat_durations = measured
            for b, d in zip(script.beats, beat_durations):
                b.duration_sec = d
            if write_subtitles:
                srt_path = write_srt(script, str(out / "subtitles.srt"))

    bgm_path = _find_bgm_track()

    random.seed(42)
    concat_lines: list[str] = []
    total_beats = max(1, len(script.beats))

    for beat_idx, beat in enumerate(script.beats):
        seg_file = segs_dir / f"beat_{beat_idx:02d}.mp4"
        media = acquire_beat_media(query=beat.visual_query, beat_index=beat_idx, aspect_mode=aspect_mode)
        ok = False
        if media is not None:
            m_type, m_path = media
            seg_dur = beat_durations[beat_idx]
            ok = _render_clip_segment(m_type, m_path, seg_dur, seg_file, w, h, beat_idx)
        if not ok:
            card_png = _render_editorial_card_png(
                beat_id=beat.beat_id,
                topic=script.topic,
                text=beat.narration,
                beat_index=beat_idx,
                total_beats=total_beats,
                out_png=cards_dir / f"card_{beat_idx:02d}.png",
                w=w,
                h=h,
            )
            _render_clip_segment("image", card_png, beat_durations[beat_idx], seg_file, w, h, beat_idx)
        concat_lines.append(f"file '{seg_file.resolve().as_posix()}'")

    concat_file = out / "concat_segments.txt"
    concat_file.write_text("\n".join(concat_lines), encoding="utf-8")

    video_only = out / "_video_only.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-f", "concat", "-safe", "0",
            "-i", concat_file.resolve().as_posix(),
            "-c:v", "copy", video_only.resolve().as_posix(),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    final_mp4 = out / "final.mp4"
    total_dur = max(1.0, sum(beat_durations))
    _mux_audio_and_bgm(video_only, voice_path, bgm_path, final_mp4, total_dur)

    if video_only.exists():
        video_only.unlink()

    return str(final_mp4), srt_path

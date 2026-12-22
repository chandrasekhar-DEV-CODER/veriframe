import random
import subprocess
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from veriframe.media.fetcher import acquire_beat_media
from veriframe.media.tts import synthesize_script_audio_with_durations
from veriframe.state.models import ScriptSpec

_BEAT_THEMES = {
    "HOOK": ((12, 22, 44), (24, 52, 92), (56, 189, 248), "BREAKING BRIEF"),
    "WHAT_HAPPENED": ((18, 24, 38), (30, 48, 72), (52, 211, 153), "WHAT HAPPENED"),
    "CAUSES_AND_TRAJECTORY": ((28, 20, 42), (56, 32, 82), (192, 132, 252), "CAUSES & TRAJECTORY"),
    "AFFECTED_AND_AWARENESS": ((34, 22, 24), (72, 34, 38), (251, 146, 60), "IMPACT & TAKEAWAY"),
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


def _render_editorial_card_png(
    beat_id: str,
    topic: str,
    text: str,
    beat_index: int,
    total_beats: int,
    out_png: Path,
    w: int,
    h: int,
) -> Path:
    out_png.parent.mkdir(parents=True, exist_ok=True)
    c_top, c_bot, accent, label = _BEAT_THEMES.get(
        beat_id, ((15, 23, 42), (30, 41, 59), (56, 189, 248), beat_id.replace("_", " "))
    )

    img = Image.new("RGB", (w, h), c_top)
    draw = ImageDraw.Draw(img)

    for y in range(h):
        t = y / max(1, h - 1)
        r = int(c_top[0] + (c_bot[0] - c_top[0]) * t)
        g = int(c_top[1] + (c_bot[1] - c_top[1]) * t)
        b = int(c_top[2] + (c_bot[2] - c_top[2]) * t)
        draw.line([(0, y), (w, y)], fill=(r, g, b))

    step = 90
    grid_color = (min(255, c_bot[0] + 18), min(255, c_bot[1] + 18), min(255, c_bot[2] + 22))
    for x in range(0, w, step):
        draw.line([(x, 0), (x, h)], fill=grid_color, width=1)
    for y in range(0, h, step):
        draw.line([(0, y), (w, y)], fill=grid_color, width=1)

    pad_x = int(w * 0.08)
    top_y = int(h * 0.14)

    draw.rectangle([0, 0, w, 14], fill=accent)

    badge_font = _load_font(int(w * 0.032), bold=True)
    topic_font = _load_font(int(w * 0.036), bold=True)
    body_font = _load_font(int(w * 0.056), bold=True)
    meta_font = _load_font(int(w * 0.028), bold=False)

    bbox = draw.textbbox((0, 0), label, font=badge_font)
    bw, bh = bbox[2] - bbox[0] + 44, bbox[3] - bbox[1] + 24
    draw.rounded_rectangle([pad_x, top_y, pad_x + bw, top_y + bh], radius=12, fill=accent)
    draw.text((pad_x + 22, top_y + 9), label, font=badge_font, fill=(10, 14, 24))

    topic_y = top_y + bh + 44
    topic_wrapped = textwrap.fill(topic.upper(), width=26)
    draw.text((pad_x, topic_y), topic_wrapped, font=topic_font, fill=(180, 198, 224))

    panel_top = int(h * 0.34)
    panel_bot = int(h * 0.74)
    draw.rounded_rectangle(
        [pad_x - 16, panel_top, w - pad_x + 16, panel_bot],
        radius=24,
        fill=(10, 15, 28),
        outline=accent,
        width=4,
    )

    body_lines = textwrap.wrap(text.strip(), width=24)[:8]
    line_y = panel_top + 64
    line_gap = int(w * 0.078)
    for line in body_lines:
        draw.text((pad_x + 24, line_y), line, font=body_font, fill=(244, 247, 252))
        line_y += line_gap

    prog_y = int(h * 0.84)
    prog_w = w - 2 * pad_x
    draw.rounded_rectangle([pad_x, prog_y, pad_x + prog_w, prog_y + 12], radius=6, fill=(45, 58, 80))
    fill_w = int(prog_w * ((beat_index + 1) / max(1, total_beats)))
    draw.rounded_rectangle([pad_x, prog_y, pad_x + fill_w, prog_y + 12], radius=6, fill=accent)

    footer_text = f"VERIFRAME BRIEFING  |  PART {beat_index + 1} OF {total_beats}"
    draw.text((pad_x, prog_y + 34), footer_text, font=meta_font, fill=(165, 180, 204))

    img.save(out_png, format="PNG")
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

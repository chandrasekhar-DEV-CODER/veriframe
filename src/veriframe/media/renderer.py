import random
import subprocess
from pathlib import Path

from veriframe.media.fetcher import acquire_beat_media
from veriframe.media.tts import synthesize_script_audio
from veriframe.state.models import ScriptSpec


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


def _ken_burns_filter(w: int, h: int, duration_sec: float, cut_idx: int) -> str:
    frames = max(24, int(round(duration_sec * 24)))
    mode = cut_idx % 4
    if mode == 0:
        zx = "min(zoom+0.0012,1.18)"
        x = "iw/2-(iw/zoom/2)"
        y = "ih/2-(ih/zoom/2)"
    elif mode == 1:
        zx = "if(eq(on,1),1.18,max(zoom-0.0012,1.0))"
        x = "iw/2-(iw/zoom/2)"
        y = "ih/2-(ih/zoom/2)"
    elif mode == 2:
        zx = "1.14"
        x = f"(iw-iw/zoom)*on/{frames}"
        y = "ih/2-(ih/zoom/2)"
    else:
        zx = "1.14"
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


def _render_motion_fallback_segment(
    duration_sec: float,
    out_seg: Path,
    w: int,
    h: int,
    cut_idx: int,
) -> None:
    out_seg.parent.mkdir(parents=True, exist_ok=True)
    palette = [
        ("0x0f172a", "0x1e293b"),
        ("0x111827", "0x1f2937"),
        ("0x0c192c", "0x16324f"),
        ("0x18181b", "0x27272a"),
    ]
    c1, _ = palette[cut_idx % len(palette)]
    expr = (
        f"geq=r='lerp(red(X,Y),min(255,red(X,Y)+18),0.5*sin(2*PI*T/{max(2.0, duration_sec)}))':"
        f"g='lerp(green(X,Y),min(255,green(X,Y)+18),0.5*sin(2*PI*T/{max(2.0, duration_sec)}))':"
        f"b='lerp(blue(X,Y),min(255,blue(X,Y)+24),0.5*sin(2*PI*T/{max(2.0, duration_sec)}))'"
    )
    cmd = [
        "ffmpeg", "-y", "-f", "lavfi", "-i", f"color=c={c1}:s={w}x{h}:r=24:d={duration_sec}",
        "-vf", f"{expr},format=yuv420p",
        "-c:v", "libx264", "-preset", "ultrafast",
        out_seg.resolve().as_posix(),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _build_cut_plan(script: ScriptSpec, cut_sec: float = 4.0) -> list[tuple[int, str, float]]:
    cuts: list[tuple[int, str, float]] = []
    cut_idx = 0
    for beat in script.beats:
        remaining = float(beat.duration_sec)
        while remaining > 0.25:
            seg_dur = round(min(cut_sec, remaining), 2)
            if seg_dur >= 0.5:
                cuts.append((cut_idx, beat.visual_query, seg_dur))
                cut_idx += 1
            remaining = round(remaining - seg_dur, 2)
    return cuts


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
    segs_dir.mkdir(parents=True, exist_ok=True)

    w, h = (1080, 1920) if aspect_mode == "9:16" else (1920, 1080)
    srt_path: str | None = None
    if write_subtitles:
        srt_path = write_srt(script, str(out / "subtitles.srt"))

    voice_path = synthesize_script_audio(script, output_dir) if enable_tts else None
    bgm_path = _find_bgm_track()

    cuts = _build_cut_plan(script, cut_sec=4.0)
    random.seed(42)
    concat_lines: list[str] = []

    for cut_idx, query, seg_dur in cuts:
        seg_file = segs_dir / f"cut_{cut_idx:03d}.mp4"
        media = acquire_beat_media(query=query, beat_index=cut_idx, aspect_mode=aspect_mode)
        ok = False
        if media is not None:
            m_type, m_path = media
            ok = _render_clip_segment(m_type, m_path, seg_dur, seg_file, w, h, cut_idx)
        if not ok:
            _render_motion_fallback_segment(seg_dur, seg_file, w, h, cut_idx)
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
    total_dur = max(1.0, sum(dur for _, _, dur in cuts))
    _mux_audio_and_bgm(video_only, voice_path, bgm_path, final_mp4, total_dur)

    if video_only.exists():
        video_only.unlink()

    return str(final_mp4), srt_path

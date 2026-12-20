import subprocess
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from veriframe.media.tts import synthesize_script_audio
from veriframe.state.models import ScriptBeat, ScriptSpec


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
        lines.append(f"{idx}\n{start} --> {end}\n[{beat.source_badge}] {beat.narration}\n")
    path.write_text("\n".join(lines), encoding="utf-8")
    return str(path)


def render_beat_card(
    beat: ScriptBeat,
    topic: str,
    out_path: str,
    aspect_mode: str = "9:16",
) -> str:
    w, h = (720, 1280) if aspect_mode == "9:16" else (1280, 720)
    img = Image.new("RGB", (w, h), color=(15, 23, 42))
    draw = ImageDraw.Draw(img)

    font_lg = ImageFont.load_default()
    draw.rectangle([36, 36, w - 36, h - 36], outline=(56, 189, 248), width=3)
    draw.text((64, 72), f"VERIFRAME  |  {beat.beat_id} ({beat.target_window})", fill=(56, 189, 248), font=font_lg)
    draw.text((64, 112), f"TOPIC: {topic}", fill=(226, 232, 240), font=font_lg)

    wrapped = textwrap.wrap(beat.narration, width=52 if aspect_mode == "9:16" else 84)
    y = 220
    for line in wrapped:
        if y > h - 160:
            break
        draw.text((64, y), line, fill=(248, 250, 252), font=font_lg)
        y += 28

    draw.rectangle([64, h - 120, w - 64, h - 64], fill=(30, 41, 59))
    draw.text((80, h - 100), f"BADGE: {beat.source_badge}", fill=(74, 222, 128), font=font_lg)

    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(path))
    return str(path)


def render_video_from_cards(
    script: ScriptSpec,
    output_dir: str,
    aspect_mode: str = "9:16",
    enable_tts: bool = True,
) -> tuple[str, str]:
    out = Path(output_dir)
    cards_dir = out / "cards"
    cards_dir.mkdir(parents=True, exist_ok=True)

    srt_path = write_srt(script, str(out / "subtitles.srt"))
    audio_path = synthesize_script_audio(script, output_dir) if enable_tts else None
    concat_lines: list[str] = []

    for idx, beat in enumerate(script.beats):
        card_path = render_beat_card(
            beat,
            topic=script.topic,
            out_path=str(cards_dir / f"beat_{idx + 1}_{beat.beat_id.lower()}.png"),
            aspect_mode=aspect_mode,
        )
        posix_card = Path(card_path).resolve().as_posix()
        concat_lines.append(f"file '{posix_card}'")
        concat_lines.append(f"duration {beat.duration_sec}")

    if script.beats:
        last_card = (
            cards_dir
            / f"beat_{len(script.beats)}_{script.beats[-1].beat_id.lower()}.png"
        ).resolve().as_posix()
        concat_lines.append(f"file '{last_card}'")

    concat_file = out / "concat.txt"
    concat_file.write_text("\n".join(concat_lines), encoding="utf-8")

    video_path = str(out / "final.mp4")
    cmd = [
        "ffmpeg",
        "-y",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(concat_file),
    ]
    if audio_path:
        cmd.extend(["-i", audio_path])

    cmd.extend([
        "-vf",
        "fps=24,format=yuv420p",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
    ])
    if audio_path:
        cmd.extend(["-c:a", "aac", "-shortest"])

    cmd.extend(["-movflags", "+faststart", video_path])
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return video_path, srt_path

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

from captions import generate_captions_for_approved, load_caption_style, write_ass_captions
from generate_background import generate_backgrounds_for_approved


def render_approved_videos(
    candidates_path: Path,
    config: dict[str, Any] | None = None,
) -> list[Path]:
    generate_backgrounds_for_approved(candidates_path, config=config)
    generate_captions_for_approved(candidates_path, config=config)

    data = load_candidates(candidates_path)
    approved = [
        clip for clip in data.get("clips", [])
        if clip.get("render", {}).get("approved") is True
    ]
    if not approved:
        raise RuntimeError("No approved clips found. Set render.approved to true first.")

    ffmpeg_path = shutil.which("ffmpeg")
    if not ffmpeg_path:
        raise RuntimeError("FFmpeg is required to render approved videos.")

    written = []
    for clip in approved:
        output_path = render_clip(ffmpeg_path, clip, config=config)
        written.append(output_path)
    return written


def load_candidates(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"Clip candidates file does not exist: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Clip candidates JSON must be an object.")
    return data


def render_clip(ffmpeg_path: str, clip: dict[str, Any], config: dict[str, Any] | None = None) -> Path:
    render = clip.get("render", {})
    background_image = Path(render.get("background_image") or f"output/backgrounds/{clip['id']}.png")
    output_audio = Path(render["output_audio"])
    output_video = Path(render["output_video"])
    subtitles = Path(render.get("subtitles") or f"output/subtitles/{clip['id']}.ass")

    if not background_image.exists():
        raise FileNotFoundError(f"Background image does not exist: {background_image}")
    if not output_audio.exists():
        raise FileNotFoundError(f"Approved audio clip does not exist: {output_audio}")
    if not subtitles.exists():
        captions_path = Path(render.get("captions") or f"output/captions/{clip['id']}.json")
        if not captions_path.exists():
            raise FileNotFoundError(f"Subtitle file does not exist: {subtitles}")
        captions = json.loads(captions_path.read_text(encoding="utf-8"))
        if not isinstance(captions, list):
            raise ValueError(f"Caption file must contain a list: {captions_path}")
        write_ass_captions(captions, subtitles, load_caption_style(config or {}))

    output_video.parent.mkdir(parents=True, exist_ok=True)
    video_filter = (
        "scale=1080:1920:force_original_aspect_ratio=increase,"
        "crop=1080:1920,"
        f"ass={escape_filter_path(subtitles)}:fontsdir={escape_filter_path(Path('assets/fonts'))},"
        "format=yuv420p"
    )
    command = [
        ffmpeg_path,
        "-y",
        "-loop",
        "1",
        "-i",
        str(background_image),
        "-i",
        str(output_audio),
        "-vf",
        video_filter,
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-tune",
        "stillimage",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-shortest",
        str(output_video),
    ]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(
            f"FFmpeg failed for {clip['id']}: {result.stderr.strip()}"
        )
    return output_video


def escape_filter_path(path: Path) -> str:
    value = str(path)
    return value.replace("\\", "\\\\").replace(":", "\\:").replace("'", r"\'")

from __future__ import annotations

import json
import shutil
import subprocess
from datetime import date
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from background_templates import (
    background_template_palette,
    background_template_source_path,
    load_project_settings,
)
from generate_background import (
    LOGO_PATH,
    find_font_path,
    line_block_height,
    recolor_logo,
    trim_near_white,
    wrap_title,
)
from time_utils import seconds_to_timestamp


OUTPUT_DIR = Path("output/full_sermon")
TRANSCRIPT_CORRECTED = Path("output/transcript_corrected.json")
TRANSCRIPT_RAW = Path("output/transcript.json")
CANDIDATES_PATH = Path("output/clip_candidates.json")
VIDEO_SIZE = (1920, 1080)
THUMBNAIL_SIZE = (1280, 720)


def render_full_sermon(config: dict[str, Any], template_name: str | None = None) -> list[Path]:
    settings = full_sermon_settings(config)
    output_dir = Path(str(settings.get("output_dir", OUTPUT_DIR)))
    output_dir.mkdir(parents=True, exist_ok=True)
    project_settings = load_project_settings(config)
    if template_name is None:
        template_name = str(project_settings.get("full_sermon", {}).get("background_template", ""))
    else:
        template_name = str(template_name).strip() or str(
            project_settings.get("full_sermon", {}).get("background_template", "")
        )

    transcript = load_transcript()
    sermon = load_sermon_meta(transcript, config)
    audio_path = Path(str(sermon.get("audio_file") or transcript.get("audio_file") or ""))
    if not audio_path.exists():
        raise FileNotFoundError(f"Full sermon audio does not exist: {audio_path}")

    title_slide = output_dir / "full_sermon_title_slide.png"
    thumbnail = output_dir / "full_sermon_thumbnail.png"
    srt = output_dir / "full_sermon.srt"
    description = output_dir / "youtube_description.md"
    chapters = output_dir / "youtube_chapters.txt"
    video = output_dir / "full_sermon.mp4"

    generate_full_sermon_image(
        sermon,
        title_slide,
        VIDEO_SIZE,
        subtitle="Sunday Worship Sermon",
        template_name=template_name,
    )
    if bool(settings.get("generate_thumbnail", True)):
        generate_full_sermon_image(
            sermon,
            thumbnail,
            THUMBNAIL_SIZE,
            subtitle="",
            template_name=template_name,
        )
    if bool(settings.get("generate_srt", True)):
        write_srt(transcript, srt)
    if bool(settings.get("generate_chapters", True)):
        write_chapters(transcript, chapters)
    write_youtube_description(sermon, transcript, description, chapters)
    render_video(audio_path, title_slide, video, settings)

    written = [title_slide, video, description]
    if thumbnail.exists():
        written.append(thumbnail)
    if srt.exists():
        written.append(srt)
    if chapters.exists():
        written.append(chapters)
    return written


def full_sermon_settings(config: dict[str, Any]) -> dict[str, Any]:
    defaults = {
        "enabled": True,
        "width": 1920,
        "height": 1080,
        "output_dir": str(OUTPUT_DIR),
        "burn_in_captions": False,
        "generate_srt": True,
        "generate_chapters": True,
        "generate_thumbnail": True,
    }
    value = config.get("full_sermon", {})
    if value is None:
        value = {}
    if not isinstance(value, dict):
        raise ValueError("full_sermon must be a mapping in config.yaml.")
    return {**defaults, **value}


def load_transcript() -> dict[str, Any]:
    path = TRANSCRIPT_CORRECTED if TRANSCRIPT_CORRECTED.exists() else TRANSCRIPT_RAW
    if not path.exists():
        raise FileNotFoundError("Transcript does not exist. Upload or transcribe sermon first.")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Transcript JSON must be an object.")
    return data


def load_sermon_meta(transcript: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    if CANDIDATES_PATH.exists():
        candidates = json.loads(CANDIDATES_PATH.read_text(encoding="utf-8"))
        sermon = dict(candidates.get("sermon", {}))
    else:
        sermon = {}
    sermon.setdefault("title", config.get("sermon_title") or "Sunday Worship Sermon")
    sermon.setdefault("passage", config.get("sermon_passage") or "")
    sermon.setdefault("church_name", config.get("church_name") or "Light and Love Church")
    sermon.setdefault("audio_file", transcript.get("audio_file"))
    sermon.setdefault("date", date.today().isoformat())
    return sermon


def generate_full_sermon_image(
    sermon: dict[str, Any],
    output_path: Path,
    size: tuple[int, int],
    subtitle: str,
    template_name: str | None = None,
) -> None:
    palette = background_template_palette("full_sermon", template_name)
    template_source = background_template_source_path("full_sermon", template_name)
    image = load_full_base(size, palette, template_source)
    draw = ImageDraw.Draw(image)
    fonts = load_full_fonts(size)

    if not template_source:
        draw_full_brand_marks(image, size, palette)
        draw_full_logo(image, size, palette)

    title = str(sermon.get("title") or "Sunday Worship Sermon").strip()
    passage = str(sermon.get("passage") or "").strip()
    church_name = str(sermon.get("church_name") or "Light and Love Church").strip()

    max_width = int(size[0] * 0.72)
    title_lines = wrap_title(draw, title, fonts["title"], max_width)
    title_height = line_block_height(draw, title_lines, fonts["title"], spacing=18)
    title_y = int(size[1] * 0.36) - title_height // 2

    draw_full_text_block_centered_with_shadow(
        draw,
        title_lines,
        title_y,
        size[0],
        fonts["title"],
        fill=palette["title_fill"],
        shadow_fill=palette["shadow_fill"],
        shadow_offset=(0, 4),
        spacing=18,
    )

    divider_y = title_y + title_height + int(size[1] * 0.075)
    draw_full_centered_line(draw, divider_y, int(size[0] * 0.1), size[0], palette["divider_fill"], line_width=3)
    if passage:
        draw_full_center_text(
            draw,
            passage,
            divider_y + int(size[1] * 0.05),
            size[0],
            fonts["passage"],
            fill=palette["passage_fill"],
            max_width=max_width,
        )
    if subtitle:
        draw_full_center_text(
            draw,
            subtitle,
            int(size[1] * 0.79),
            size[0],
            fonts["subtitle"],
            fill=palette["footer_fill"],
            max_width=max_width,
        )
    draw_full_center_text(
        draw,
        church_name,
        int(size[1] * 0.88),
        size[0],
        fonts["church"],
        fill=palette["footer_fill"],
        max_width=max_width,
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    image.save(output_path)


def draw_full_center_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    y: int,
    canvas_width: int,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    fill: tuple[int, int, int],
    max_width: int,
) -> None:
    lines = wrap_title(draw, text, font, max_width)
    draw_full_text_block_centered(draw, lines, y, canvas_width, font, fill, spacing=12)


def draw_full_text_block_centered(
    draw: ImageDraw.ImageDraw,
    lines: list[str],
    y: int,
    canvas_width: int,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    fill: tuple[int, int, int],
    spacing: int,
) -> None:
    current_y = y
    for line in lines:
        bbox = draw.textbbox((0, 0), line, font=font)
        line_width = bbox[2] - bbox[0]
        line_height = bbox[3] - bbox[1]
        x = (canvas_width - line_width) // 2
        draw.text((x, current_y), line, font=font, fill=fill)
        current_y += line_height + spacing


def draw_full_text_block_centered_with_shadow(
    draw: ImageDraw.ImageDraw,
    lines: list[str],
    y: int,
    canvas_width: int,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    fill: tuple[int, int, int],
    shadow_fill: tuple[int, int, int],
    shadow_offset: tuple[int, int],
    spacing: int,
) -> None:
    current_y = y
    for line in lines:
        bbox = draw.textbbox((0, 0), line, font=font)
        line_width = bbox[2] - bbox[0]
        line_height = bbox[3] - bbox[1]
        x = (canvas_width - line_width) // 2
        draw.text((x + shadow_offset[0], current_y + shadow_offset[1]), line, font=font, fill=shadow_fill)
        draw.text((x, current_y), line, font=font, fill=fill)
        current_y += line_height + spacing


def draw_full_centered_line(
    draw: ImageDraw.ImageDraw,
    y: int,
    width: int,
    canvas_width: int,
    fill: tuple[int, int, int],
    line_width: int = 3,
) -> None:
    x1 = (canvas_width - width) // 2
    draw.line((x1, y, x1 + width, y), fill=fill, width=line_width)


def create_full_base(size: tuple[int, int], palette: dict[str, Any]) -> Image.Image:
    return create_full_base_image(size, palette)


def load_full_base(
    size: tuple[int, int],
    palette: dict[str, Any],
    template_source: Path | None,
) -> Image.Image:
    if template_source and template_source.exists():
        base = Image.open(template_source).convert("RGB")
        return fit_image_cover(base, size)
    return create_full_base_image(size, palette)


def create_full_base_image(size: tuple[int, int], palette: dict[str, Any]) -> Image.Image:
    width, height = size
    image = Image.new("RGB", size)
    pixels = image.load()
    left = palette["top"]
    right = palette["mid"]
    bottom = palette["bottom"]
    for y in range(height):
        vertical = y / (height - 1)
        for x in range(width):
            horizontal = x / (width - 1)
            base = tuple(
                int(left[i] * (1 - horizontal) + right[i] * horizontal)
                for i in range(3)
            )
            warm = max(0, (vertical - 0.62) / 0.38)
            color = tuple(int(base[i] * (1 - warm) + bottom[i] * warm) for i in range(3))
            pixels[x, y] = color
    return image.filter(ImageFilter.GaussianBlur(radius=0.3))


def fit_image_cover(image: Image.Image, size: tuple[int, int]) -> Image.Image:
    target_width, target_height = size
    source_width, source_height = image.size
    scale = max(target_width / source_width, target_height / source_height)
    resized = image.resize((int(source_width * scale), int(source_height * scale)), Image.Resampling.LANCZOS)
    left = max(0, (resized.width - target_width) // 2)
    top = max(0, (resized.height - target_height) // 2)
    return resized.crop((left, top, left + target_width, top + target_height))


def draw_full_brand_marks(image: Image.Image, size: tuple[int, int], palette: dict[str, Any]) -> None:
    overlay = Image.new("RGBA", size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    width, height = size
    mark = palette["mark"]
    draw.rounded_rectangle((int(width * 0.06), int(height * 0.24), int(width * 0.1), int(height * 0.78)), radius=0, fill=mark)
    draw.rounded_rectangle((int(width * 0.06), int(height * 0.72), int(width * 0.36), int(height * 0.78)), radius=34, fill=mark)
    draw.rounded_rectangle((int(width * 0.82), int(height * 0.42), int(width * 0.86), int(height * 0.94)), radius=0, fill=mark)
    draw.rounded_rectangle((int(width * 0.82), int(height * 0.88), int(width * 1.08), int(height * 0.94)), radius=34, fill=mark)
    image.paste(Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB"))


def draw_full_logo(image: Image.Image, size: tuple[int, int], palette: dict[str, Any]) -> None:
    if not LOGO_PATH.exists():
        return
    logo = Image.open(LOGO_PATH).convert("RGBA")
    logo = trim_near_white(logo)
    logo = recolor_logo(logo, fill=palette["logo_fill"], accent=palette["logo_accent"])
    target_width = int(size[0] * 0.33)
    scale = target_width / logo.width
    logo = logo.resize((target_width, int(logo.height * scale)), Image.Resampling.LANCZOS)
    x = (size[0] - logo.width) // 2
    y = int(size[1] * 0.08)
    image.paste(logo, (x, y), logo)


def load_full_fonts(size: tuple[int, int]) -> dict[str, ImageFont.FreeTypeFont | ImageFont.ImageFont]:
    regular = find_font_path(bold=False)
    bold = find_font_path(bold=True) or regular
    scale = size[0] / 1920
    return {
        "title": load_font(bold, int(96 * scale)),
        "passage": load_font(regular, int(46 * scale)),
        "subtitle": load_font(regular, int(34 * scale)),
        "church": load_font(regular, int(30 * scale)),
    }


def load_font(path: str | None, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    if path:
        return ImageFont.truetype(path, size=size)
    return ImageFont.load_default()


def write_srt(transcript: dict[str, Any], output_path: Path) -> None:
    lines = []
    for idx, segment in enumerate(transcript.get("segments", []), start=1):
        text = str(segment.get("text", "")).strip()
        if not text:
            continue
        lines.append(str(idx))
        lines.append(
            f"{srt_time(float(segment.get('start_seconds', 0)))} --> "
            f"{srt_time(float(segment.get('end_seconds', segment.get('start_seconds', 0))))}"
        )
        lines.append(text)
        lines.append("")
    output_path.write_text("\n".join(lines).strip() + "\n", encoding="utf-8")


def srt_time(seconds: float) -> str:
    timestamp = seconds_to_timestamp(seconds)
    return timestamp.replace(".", ",")


def write_chapters(transcript: dict[str, Any], output_path: Path) -> None:
    duration = float(transcript.get("duration_seconds") or 0)
    chapter_points = [
        (0, "Sermon"),
        (max(0, duration * 0.25), "Main Point 1"),
        (max(0, duration * 0.5), "Main Point 2"),
        (max(0, duration * 0.75), "Application"),
    ]
    lines = [f"{youtube_time(seconds)} {title}" for seconds, title in chapter_points]
    output_path.write_text("\n".join(lines).strip() + "\n", encoding="utf-8")


def youtube_time(seconds: float) -> str:
    total = int(max(0, seconds))
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def write_youtube_description(
    sermon: dict[str, Any],
    transcript: dict[str, Any],
    output_path: Path,
    chapters_path: Path,
) -> None:
    title = str(sermon.get("title") or "Sunday Worship Sermon")
    passage = str(sermon.get("passage") or "")
    church_name = str(sermon.get("church_name") or "Light and Love Church")
    chapters = chapters_path.read_text(encoding="utf-8") if chapters_path.exists() else ""
    description = f"""# {title}

{passage}

{church_name}

## Sermon

This sermon was prepared from the weekly worship audio.

## Chapters

{chapters.strip()}

## Captions

Upload `full_sermon.srt` to YouTube for captions.

#Sermon #Church #Bible #Gospel
"""
    output_path.write_text(description.strip() + "\n", encoding="utf-8")


def render_video(
    audio_path: Path,
    title_slide: Path,
    output_path: Path,
    settings: dict[str, Any],
) -> None:
    ffmpeg_path = shutil.which("ffmpeg")
    if not ffmpeg_path:
        raise RuntimeError("FFmpeg is required to render the full sermon video.")

    width = int(settings.get("width", 1920))
    height = int(settings.get("height", 1080))
    temp_path = output_path.with_suffix(".tmp.mp4")
    if temp_path.exists():
        temp_path.unlink()
    command = [
        ffmpeg_path,
        "-y",
        "-framerate",
        "1",
        "-loop",
        "1",
        "-i",
        str(title_slide),
        "-i",
        str(audio_path),
        "-vf",
        f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},format=yuv420p",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-tune",
        "stillimage",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-shortest",
        "-movflags",
        "+faststart",
        str(temp_path),
    ]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        if temp_path.exists():
            temp_path.unlink()
        raise RuntimeError(f"FFmpeg failed to render full sermon: {result.stderr.strip()}")
    temp_path.replace(output_path)

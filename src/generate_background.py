from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFilter, ImageFont


CANVAS_SIZE = (1080, 1920)
BACKGROUND_DIR = Path("output/backgrounds")
TITLE_MAX_WIDTH = 820
SAFE_MARGIN = 96
LOGO_PATH = Path("assets/images/two words in ko.png")


def generate_backgrounds_for_approved(
    candidates_path: Path,
    output_dir: Path = BACKGROUND_DIR,
) -> list[Path]:
    data = load_candidates(candidates_path)
    approved = get_approved_clips(data)
    if not approved:
        raise RuntimeError("No approved clips found. Set render.approved to true first.")

    output_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for clip in approved:
        output_path = output_dir / f"{clip['id']}.png"
        generate_background(
            sermon=data["sermon"],
            clip=clip,
            output_path=output_path,
        )
        clip.setdefault("render", {})["background_image"] = str(output_path)
        written.append(output_path)

    save_candidates(data, candidates_path)
    return written


def generate_background(
    sermon: dict[str, Any],
    clip: dict[str, Any],
    output_path: Path,
) -> None:
    image = create_base_image()
    draw = ImageDraw.Draw(image)
    fonts = load_fonts()

    church_name = str(sermon.get("church_name") or "Light and Love Church").strip()
    passage = str(sermon.get("passage") or "").strip()
    title = str(clip.get("title") or clip.get("id") or "Sermon Short").strip()
    draw_brand_marks(image)
    draw_logo(image)

    title_lines = wrap_title(draw, title, fonts["display"], TITLE_MAX_WIDTH)
    title_height = line_block_height(draw, title_lines, fonts["display"], spacing=20)
    title_y = 610 if len(title_lines) <= 2 else 560
    draw_text_block_centered_with_shadow(
        draw,
        lines=title_lines,
        y=title_y,
        font=fonts["display"],
        fill=(250, 247, 238),
        shadow_fill=(20, 31, 45),
        shadow_offset=(0, 5),
        spacing=20,
    )

    divider_y = title_y + title_height + 82
    draw_centered_line(draw, y=divider_y, width=126, fill=(205, 169, 96), line_width=4)

    if passage:
        center_text(
            draw,
            text=passage,
            y=divider_y + 54,
            font=fonts["passage"],
            fill=(218, 184, 117),
            max_width=CANVAS_SIZE[0] - SAFE_MARGIN * 2,
        )

    draw_centered_line(draw, y=1572, width=210, fill=(199, 160, 83), line_width=2)
    draw_cross(draw, x=CANVAS_SIZE[0] // 2, y=1642, fill=(198, 157, 80))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    image.save(output_path)


def load_candidates(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"Clip candidates file does not exist: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Clip candidates JSON must be an object.")
    return data


def save_candidates(data: dict[str, Any], path: Path) -> None:
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def get_approved_clips(data: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        clip for clip in data.get("clips", [])
        if clip.get("render", {}).get("approved") is True
    ]


def create_base_image() -> Image.Image:
    width, height = CANVAS_SIZE
    image = Image.new("RGB", CANVAS_SIZE)
    pixels = image.load()
    top = (7, 25, 39)
    mid = (43, 76, 86)
    bottom = (235, 218, 184)
    for y in range(height):
        ratio = y / (height - 1)
        if ratio < 0.62:
            local = ratio / 0.62
            row_color = tuple(
                int(top[channel] * (1 - local) + mid[channel] * local)
                for channel in range(3)
            )
        else:
            local = (ratio - 0.62) / 0.38
            row_color = tuple(
                int(mid[channel] * (1 - local) + bottom[channel] * local)
                for channel in range(3)
            )
        for x in range(width):
            vignette = 1 - 0.18 * abs((x / (width - 1)) - 0.5) * 2
            pixels[x, y] = tuple(max(0, int(channel * vignette)) for channel in row_color)
    return image.filter(ImageFilter.GaussianBlur(radius=0.4))


def draw_brand_marks(image: Image.Image) -> None:
    overlay = Image.new("RGBA", CANVAS_SIZE, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    draw.rounded_rectangle((96, 320, 170, 950), radius=0, fill=(235, 245, 248, 42))
    draw.rounded_rectangle((96, 890, 540, 960), radius=36, fill=(235, 245, 248, 42))
    draw.rounded_rectangle((870, 1210, 944, 1776), radius=0, fill=(255, 255, 255, 46))
    draw.rounded_rectangle((870, 1710, 1240, 1782), radius=36, fill=(255, 255, 255, 46))
    image.alpha_composite(overlay) if image.mode == "RGBA" else image.paste(Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB"))


def draw_logo(image: Image.Image) -> None:
    if not LOGO_PATH.exists():
        return
    logo = Image.open(LOGO_PATH).convert("RGBA")
    logo = trim_near_white(logo)
    logo = recolor_logo(logo, fill=(245, 247, 250), accent=(205, 169, 96))
    target_width = 560
    scale = target_width / logo.width
    logo = logo.resize((target_width, int(logo.height * scale)), Image.Resampling.LANCZOS)
    x = (CANVAS_SIZE[0] - logo.width) // 2
    image.paste(logo, (x, 170), logo)


def trim_near_white(image: Image.Image) -> Image.Image:
    alpha = Image.new("L", image.size, 0)
    source = image.load()
    mask = alpha.load()
    width, height = image.size
    min_x, min_y = width, height
    max_x = max_y = 0
    for y in range(height):
        for x in range(width):
            red, green, blue, _ = source[x, y]
            darkness = 255 - min(255, max(red, green, blue))
            if darkness > 18:
                mask[x, y] = min(255, darkness * 3)
                min_x = min(min_x, x)
                min_y = min(min_y, y)
                max_x = max(max_x, x)
                max_y = max(max_y, y)
    if max_x <= min_x or max_y <= min_y:
        return image
    result = Image.new("RGBA", image.size, (0, 0, 0, 0))
    result.putalpha(alpha)
    return result.crop((min_x, min_y, max_x + 1, max_y + 1))


def recolor_logo(
    image: Image.Image,
    fill: tuple[int, int, int],
    accent: tuple[int, int, int],
) -> Image.Image:
    result = Image.new("RGBA", image.size, (0, 0, 0, 0))
    pixels = result.load()
    source = image.load()
    for y in range(image.height):
        for x in range(image.width):
            _red, _green, _blue, alpha = source[x, y]
            if alpha == 0:
                continue
            color = accent if x < image.width * 0.34 else fill
            pixels[x, y] = (*color, alpha)
    return result


def draw_cross(
    draw: ImageDraw.ImageDraw,
    x: int,
    y: int,
    fill: tuple[int, int, int],
) -> None:
    draw.line((x, y - 54, x, y + 54), fill=fill, width=5)
    draw.line((x - 32, y - 18, x + 32, y - 18), fill=fill, width=5)


def load_fonts() -> dict[str, ImageFont.FreeTypeFont | ImageFont.ImageFont]:
    font_path = find_font_path(bold=False)
    bold_font_path = find_font_path(bold=True) or font_path
    return {
        "display": load_font(bold_font_path, 104),
        "passage": load_font(font_path, 48),
        "caption": load_font(font_path, 44),
        "small": load_font(font_path, 34),
        "footer": load_font(font_path, 28),
    }


def find_font_path(bold: bool) -> str | None:
    bundled_name = "GmarketSansTTFBold.ttf" if bold else "NotoSansCJKkr-Regular.otf"
    candidates = [
        bundled_name,
        "NotoSansCJKkr-Bold.otf" if bold else "NotoSansCJKkr-Regular.otf",
        "NotoSansCJK-Regular.ttc",
        "NotoSansCJK-Bold.ttc" if bold else "NotoSansCJK-Regular.ttc",
        "NotoSansCJKkr-Bold.otf" if bold else "NotoSansCJKkr-Regular.otf",
        "NotoSansKR-Regular.otf",
        "NanumGothic.ttf",
        "AppleGothic.ttf",
        "Malgun.ttf",
        "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf",
    ]
    for name in candidates:
        resolved = resolve_font(name)
        if resolved:
            return resolved
    return None


def resolve_font(name: str) -> str | None:
    direct_paths = [
        Path("assets/fonts") / name,
        Path("/usr/share/fonts/opentype/noto") / name,
        Path("/usr/share/fonts/truetype/noto") / name,
        Path("/usr/share/fonts/truetype/nanum") / name,
        Path("/usr/share/fonts/truetype/dejavu") / name,
        Path("/System/Library/Fonts") / name,
        Path("C:/Windows/Fonts") / name,
    ]
    for path in direct_paths:
        if path.exists():
            return str(path)

    fc_match = shutil.which("fc-match")
    if not fc_match:
        return None
    result = subprocess.run(
        [fc_match, "-f", "%{file}", name],
        capture_output=True,
        text=True,
        check=False,
    )
    path = Path(result.stdout.strip())
    if result.returncode == 0 and path.exists():
        return str(path)
    return None


def load_font(path: str | None, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    if path:
        return ImageFont.truetype(path, size=size)
    return ImageFont.load_default()


def label_for_language(language: str) -> str:
    if language.lower().startswith("ko"):
        return "설교 쇼츠"
    return "Sermon Short"


def wrap_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    max_width: int,
) -> list[str]:
    words = text.split()
    if words:
        lines = wrap_words(draw, words, font, max_width)
    else:
        lines = []

    if not lines:
        lines = wrap_characters(draw, text, font, max_width)

    return lines[:5]


def wrap_title(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    max_width: int,
) -> list[str]:
    lines = wrap_text(draw, text, font, max_width)
    if len(lines) <= 4:
        return lines

    compact_font = font.font_variant(size=max(78, font.size - 14)) if hasattr(font, "font_variant") else font
    compact_lines = wrap_text(draw, text, compact_font, max_width)
    return compact_lines[:4]


def wrap_words(
    draw: ImageDraw.ImageDraw,
    words: list[str],
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    max_width: int,
) -> list[str]:
    lines = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if text_width(draw, candidate, font) <= max_width:
            current = candidate
            continue
        if current:
            lines.append(current)
        if text_width(draw, word, font) <= max_width:
            current = word
        else:
            lines.extend(wrap_characters(draw, word, font, max_width))
            current = ""
    if current:
        lines.append(current)
    return lines


def wrap_characters(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    max_width: int,
) -> list[str]:
    lines = []
    current = ""
    for char in text:
        candidate = current + char
        if text_width(draw, candidate, font) <= max_width:
            current = candidate
        else:
            if current:
                lines.append(current)
            current = char
    if current:
        lines.append(current)
    return lines


def center_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    y: int,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    fill: tuple[int, int, int],
    max_width: int,
) -> None:
    lines = wrap_text(draw, text, font, max_width)
    draw_text_block_centered(draw, lines, y, font, fill, spacing=12)


def draw_text_block_centered(
    draw: ImageDraw.ImageDraw,
    lines: list[str],
    y: int,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    fill: tuple[int, int, int],
    spacing: int,
) -> None:
    current_y = y
    for line in lines:
        bbox = draw.textbbox((0, 0), line, font=font)
        line_width = bbox[2] - bbox[0]
        line_height = bbox[3] - bbox[1]
        x = (CANVAS_SIZE[0] - line_width) // 2
        draw.text((x, current_y), line, font=font, fill=fill)
        current_y += line_height + spacing


def draw_text_block_centered_with_shadow(
    draw: ImageDraw.ImageDraw,
    lines: list[str],
    y: int,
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
        x = (CANVAS_SIZE[0] - line_width) // 2
        shadow_x = x + shadow_offset[0]
        shadow_y = current_y + shadow_offset[1]
        draw.text((shadow_x, shadow_y), line, font=font, fill=shadow_fill)
        draw.text((x, current_y), line, font=font, fill=fill)
        current_y += line_height + spacing


def line_block_height(
    draw: ImageDraw.ImageDraw,
    lines: list[str],
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    spacing: int,
) -> int:
    if not lines:
        return 0
    total = 0
    for line in lines:
        bbox = draw.textbbox((0, 0), line, font=font)
        total += bbox[3] - bbox[1]
    return total + spacing * (len(lines) - 1)


def draw_centered_line(
    draw: ImageDraw.ImageDraw,
    y: int,
    width: int,
    fill: tuple[int, int, int],
    line_width: int = 3,
) -> None:
    x1 = (CANVAS_SIZE[0] - width) // 2
    draw.line((x1, y, x1 + width, y), fill=fill, width=line_width)


def text_width(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
) -> int:
    bbox = draw.textbbox((0, 0), text, font=font)
    return bbox[2] - bbox[0]

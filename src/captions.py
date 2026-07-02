from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from time_utils import seconds_to_timestamp, timestamp_to_seconds


CAPTIONS_DIR = Path("output/captions")
SUBTITLES_DIR = Path("output/subtitles")
CORRECTED_TRANSCRIPT_PATH = Path("output/transcript_corrected.json")
RAW_TRANSCRIPT_PATH = Path("output/transcript.json")

GENERIC_CHURCH_WORDS = {
    "예수",
    "예수님",
    "복음",
    "은혜",
    "하나님",
    "말씀",
    "그리스도",
}


@dataclass(frozen=True)
class CaptionStyle:
    max_chars_per_line_ko: int = 12
    max_lines: int = 2
    min_duration_seconds: float = 1.2
    max_duration_seconds: float = 3.2
    gap_close_threshold_seconds: float = 0.4
    fade_in_ms: int = 80
    fade_out_ms: int = 100
    highlight_color: str = "#FFC857"
    base_color: str = "#FFFFFF"
    outline_color: str = "#000000"
    highlight_mode: str = "contextual"
    caption_y: int = 1220
    font_name: str = "Noto Sans CJK KR"
    font_size: int = 82
    highlight_model: str = "gpt-4.1-mini"


def generate_captions_for_approved(
    candidates_path: Path,
    transcript_path: Path | None = None,
    captions_dir: Path = CAPTIONS_DIR,
    subtitles_dir: Path = SUBTITLES_DIR,
    config: dict[str, Any] | None = None,
    overwrite: bool = True,
) -> list[Path]:
    candidates = load_json(candidates_path)
    transcript = load_json(transcript_path or preferred_transcript_path())
    style = load_caption_style(config or {})
    approved = [
        clip for clip in candidates.get("clips", [])
        if clip.get("render", {}).get("approved") is True
    ]
    if not approved:
        raise RuntimeError("No approved clips found. Set render.approved to true first.")

    captions_dir.mkdir(parents=True, exist_ok=True)
    subtitles_dir.mkdir(parents=True, exist_ok=True)

    written = []
    for clip in approved:
        captions_path = captions_dir / f"{clip['id']}.json"
        subtitles_path = subtitles_dir / f"{clip['id']}.ass"
        render = clip.setdefault("render", {})

        if not overwrite and captions_path.exists():
            captions = json.loads(captions_path.read_text(encoding="utf-8"))
            if not isinstance(captions, list):
                raise ValueError(f"Caption file must contain a list: {captions_path}")
            if not subtitles_path.exists():
                write_ass_captions(captions, subtitles_path, style)
                written.append(subtitles_path)
            render["captions"] = str(captions_path)
            render["subtitles"] = str(subtitles_path)
            continue

        captions = build_clip_captions(clip, transcript.get("segments", []), style)
        captions = add_contextual_highlights(captions, style)

        captions_path.write_text(
            json.dumps(captions, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        write_ass_captions(captions, subtitles_path, style)

        render["captions"] = str(captions_path)
        render["subtitles"] = str(subtitles_path)
        written.extend([captions_path, subtitles_path])

    save_json(candidates, candidates_path)
    return written


def preferred_transcript_path() -> Path:
    if CORRECTED_TRANSCRIPT_PATH.exists():
        return CORRECTED_TRANSCRIPT_PATH
    return RAW_TRANSCRIPT_PATH


def load_caption_style(config: dict[str, Any]) -> CaptionStyle:
    style_config = config.get("caption_style", {})
    if style_config is None:
        style_config = {}
    if not isinstance(style_config, dict):
        raise ValueError("caption_style must be a mapping in config.yaml.")

    return CaptionStyle(
        max_chars_per_line_ko=int(style_config.get("max_chars_per_line_ko", 12)),
        max_lines=int(style_config.get("max_lines", 2)),
        min_duration_seconds=float(style_config.get("min_duration_seconds", 1.2)),
        max_duration_seconds=float(style_config.get("max_duration_seconds", 3.2)),
        gap_close_threshold_seconds=float(style_config.get("gap_close_threshold_seconds", 0.4)),
        fade_in_ms=int(style_config.get("fade_in_ms", 80)),
        fade_out_ms=int(style_config.get("fade_out_ms", 100)),
        highlight_color=str(style_config.get("highlight_color", "#FFC857")),
        base_color=str(style_config.get("base_color", "#FFFFFF")),
        outline_color=str(style_config.get("outline_color", "#000000")),
        highlight_mode=str(style_config.get("highlight_mode", "contextual")),
        caption_y=int(style_config.get("caption_y", 1220)),
        font_name=str(style_config.get("font_name", "Noto Sans CJK KR")),
        font_size=int(style_config.get("font_size", 82)),
        highlight_model=str(style_config.get("highlight_model", config.get("clip_model", "gpt-4.1-mini"))),
    )


def build_clip_captions(
    clip: dict[str, Any],
    segments: list[dict[str, Any]],
    style: CaptionStyle,
) -> list[dict[str, str]]:
    clip_start = timestamp_to_seconds(str(clip["start_time"]))
    clip_end = timestamp_to_seconds(str(clip["end_time"]))
    clip_duration = max(0.1, clip_end - clip_start)
    events = build_caption_events(segments, clip_start, clip_end, style)
    events = normalize_caption_timings(events, clip_duration, style)
    return [
        {
            "start_time": seconds_to_timestamp(start),
            "end_time": seconds_to_timestamp(end),
            "text": text.replace(r"\N", "\n"),
            "highlight_text": "",
            "highlight_reason": "",
        }
        for start, end, text in events
    ]


def write_ass_captions(
    captions: list[dict[str, str]],
    output_path: Path,
    style: CaptionStyle,
) -> None:
    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        "PlayResX: 1080",
        "PlayResY: 1920",
        "WrapStyle: 2",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Default,{style.font_name},{style.font_size},{ass_color(style.base_color)},{ass_color(style.base_color)},{ass_color(style.outline_color)},&H99000000,1,0,0,0,100,100,0,0,1,6,1,5,70,70,0,1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for caption in captions:
        start = timestamp_to_seconds(caption["start_time"])
        end = timestamp_to_seconds(caption["end_time"])
        text = caption["text"].replace("\n", r"\N")
        fade = caption_fade(start, end, style)
        ass_text = (
            rf"{{{fade}\pos(540,{style.caption_y})}}"
            + apply_highlight(text, caption.get("highlight_text", ""), style)
        )
        lines.append(
            f"Dialogue: 0,{ass_time(start)},{ass_time(end)},Default,,0,0,0,,{ass_text}"
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_caption_events(
    segments: list[dict[str, Any]],
    clip_start: float,
    clip_end: float,
    style: CaptionStyle,
) -> list[tuple[float, float, str]]:
    source_parts = []
    for segment in segments:
        segment_start = float(segment.get("start_seconds", 0))
        segment_end = float(segment.get("end_seconds", segment_start))
        if segment_end <= clip_start or segment_start >= clip_end:
            continue
        text = normalize_caption_text(str(segment.get("text", "")))
        if not text:
            continue
        source_parts.append(
            {
                "start": max(segment_start, clip_start) - clip_start,
                "end": min(segment_end, clip_end) - clip_start,
                "chunks": chunk_caption_text(text, style),
            }
        )

    events = []
    for part in source_parts:
        chunks = part["chunks"]
        if not chunks:
            continue
        duration = max(0.1, part["end"] - part["start"])
        chunk_duration = duration / len(chunks)
        if chunk_duration < style.min_duration_seconds and len(chunks) > 1:
            chunk_duration = style.min_duration_seconds
        chunk_duration = min(chunk_duration, style.max_duration_seconds)

        for idx, chunk in enumerate(chunks):
            start = part["start"] + chunk_duration * idx
            end = min(part["end"], start + chunk_duration)
            if end - start < 0.35:
                continue
            events.append((start, max(end, start + 0.35), chunk))

    return smooth_event_boundaries(events)


def chunk_caption_text(text: str, style: CaptionStyle) -> list[str]:
    phrases = split_into_phrases(text, style)
    chunks = []
    current = ""
    max_chars = style.max_chars_per_line_ko * style.max_lines

    for phrase in phrases:
        candidate = f"{current} {phrase}".strip()
        if korean_length(candidate) <= max_chars:
            current = candidate
            continue
        if current:
            chunks.append(format_caption_lines(current, style))
        if korean_length(phrase) > max_chars:
            chunks.extend(format_caption_lines(part, style) for part in split_long_phrase(phrase, style))
            current = ""
        else:
            current = phrase

    if current:
        chunks.append(format_caption_lines(current, style))
    return chunks


def split_into_phrases(text: str, style: CaptionStyle) -> list[str]:
    normalized = normalize_caption_text(text)
    if not normalized:
        return []

    raw_parts = re.split(r"(?<=[.!?。！？,，])\s+|\s+(?=(?:그리고|그러나|하지만|그래서|그런데|왜냐하면)\b)", normalized)
    phrases = []
    for part in raw_parts:
        part = part.strip()
        if not part:
            continue
        phrases.extend(split_long_phrase(part, style))
    return phrases


def split_long_phrase(text: str, style: CaptionStyle) -> list[str]:
    words = text.split()
    if len(words) <= 1:
        return split_long_token(text, style.max_chars_per_line_ko * style.max_lines)

    parts = []
    current = ""
    max_chars = style.max_chars_per_line_ko * style.max_lines
    for word in words:
        candidate = f"{current} {word}".strip()
        if korean_length(candidate) <= max_chars:
            current = candidate
            continue
        if current:
            parts.append(current)
        current = word
    if current:
        parts.append(current)
    return parts


def format_caption_lines(text: str, style: CaptionStyle) -> str:
    words = text.split()
    if not words:
        return ""

    lines = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if korean_length(candidate) <= style.max_chars_per_line_ko:
            current = candidate
            continue
        if current:
            lines.append(current)
        current = word
    if current:
        lines.append(current)

    if len(lines) <= style.max_lines:
        return r"\N".join(lines)

    balanced = balance_two_lines(text, style)
    return r"\N".join(balanced)


def balance_two_lines(text: str, style: CaptionStyle) -> list[str]:
    words = text.split()
    best = [" ".join(words[:1]), " ".join(words[1:])]
    best_score = 999
    for idx in range(1, len(words)):
        left = " ".join(words[:idx]).strip()
        right = " ".join(words[idx:]).strip()
        score = abs(korean_length(left) - korean_length(right))
        if korean_length(left) > style.max_chars_per_line_ko + 4:
            score += 20
        if korean_length(right) > style.max_chars_per_line_ko + 4:
            score += 20
        if score < best_score:
            best = [left, right]
            best_score = score
    return best


def split_long_token(text: str, max_chars: int) -> list[str]:
    parts = []
    current = ""
    for char in text:
        if korean_length(current + char) <= max_chars:
            current += char
        else:
            if current:
                parts.append(current)
            current = char
    if current:
        parts.append(current)
    return parts


def smooth_event_boundaries(
    events: list[tuple[float, float, str]],
) -> list[tuple[float, float, str]]:
    if not events:
        return []

    events.sort(key=lambda item: item[0])
    smoothed = []
    for start, end, text in events:
        if smoothed:
            prev_start, prev_end, prev_text = smoothed[-1]
            if start < prev_end:
                start = prev_end
            elif start - prev_end < 0.08:
                start = prev_end
            smoothed[-1] = (prev_start, min(prev_end, start), prev_text)
        if end <= start:
            end = start + 0.35
        smoothed.append((start, end, text))
    return smoothed


def normalize_caption_timings(
    events: list[tuple[float, float, str]],
    clip_duration: float,
    style: CaptionStyle,
) -> list[tuple[float, float, str]]:
    if not events:
        return []

    normalized = []
    sorted_events = sorted(events, key=lambda item: item[0])
    for idx, (start, end, text) in enumerate(sorted_events):
        next_start = sorted_events[idx + 1][0] if idx + 1 < len(sorted_events) else None
        start = max(0.0, min(start, clip_duration))
        end = max(start, min(end, clip_duration))

        if end - start < style.min_duration_seconds:
            end = min(clip_duration, start + style.min_duration_seconds)

        if next_start is not None:
            gap = next_start - end
            if gap <= style.gap_close_threshold_seconds:
                end = max(end, next_start)
            elif end - start > style.max_duration_seconds:
                end = min(end, start + style.max_duration_seconds)
        else:
            final_end = max(start + 0.35, clip_duration - 0.15)
            end = max(end, min(clip_duration, final_end))

        normalized.append((start, min(end, clip_duration), text))

    for idx in range(1, len(normalized)):
        prev_start, prev_end, prev_text = normalized[idx - 1]
        start, end, text = normalized[idx]
        if start - prev_end <= style.gap_close_threshold_seconds:
            normalized[idx - 1] = (prev_start, start, prev_text)

    return normalized


def add_contextual_highlights(
    captions: list[dict[str, str]],
    style: CaptionStyle,
) -> list[dict[str, str]]:
    if style.highlight_mode != "contextual":
        return captions

    selected = choose_highlights_with_ai(captions, style)
    selected = fill_missing_highlights(captions, selected)

    for caption in captions:
        choice = selected.get(caption["start_time"], {})
        highlight_text = normalize_highlight_text(caption["text"], str(choice.get("highlight_text", "")))
        caption["highlight_text"] = highlight_text
        caption["highlight_reason"] = str(choice.get("highlight_reason", "")).strip() if highlight_text else ""
    return captions


def choose_highlights_with_ai(
    captions: list[dict[str, str]],
    style: CaptionStyle,
) -> dict[str, dict[str, str]]:
    if not os.getenv("OPENAI_API_KEY"):
        return {}
    try:
        from openai import OpenAI
    except ModuleNotFoundError:
        return {}

    items = [
        {
            "start_time": caption["start_time"],
            "text": caption["text"],
        }
        for caption in captions
    ]
    prompt = build_highlight_prompt(items)

    try:
        client = OpenAI()
        response = client.responses.create(
            model=style.highlight_model,
            input=[
                {
                    "role": "system",
                    "content": (
                        "You choose restrained Korean sermon subtitle highlight phrases. "
                        "Return valid JSON only."
                    ),
                },
                {"role": "user", "content": prompt},
            ],
            text={"format": {"type": "json_object"}},
        )
        data = json.loads(response.output_text)
    except Exception:
        return {}

    highlights = data.get("highlights")
    if not isinstance(highlights, list):
        return {}

    by_start = {}
    for item in highlights:
        if not isinstance(item, dict):
            continue
        start_time = str(item.get("start_time", ""))
        by_start[start_time] = {
            "highlight_text": str(item.get("highlight_text", "")).strip(),
            "highlight_reason": str(item.get("highlight_reason", "")).strip(),
        }
    return by_start


def build_highlight_prompt(items: list[dict[str, str]]) -> str:
    return f"""
Choose contextual highlight phrases for these Korean sermon captions.

Return JSON only with this exact shape:
{{"highlights": [{{"start_time": "00:00:00.000", "highlight_text": "", "highlight_reason": ""}}]}}

Rules:
- Choose 0 or 1 highlight phrase per caption.
- highlight_text must be an exact substring of caption text.
- If the desired phrase crosses a line break, include the line break exactly as it appears in caption text or choose a shorter exact substring.
- Do not automatically highlight generic church words such as 예수, 복음, 하나님, 은혜, 말씀.
- Prefer the phrase that carries the main emphasis, contrast, tension, gospel turn, or application.
- Prefer short phrases, not full sentences.
- Avoid highlighting the same word repeatedly.
- For meaningful claim, contrast, action, or application captions, choose a highlight. Leave blank only for setup, filler, or purely navigational captions.
- Aim for a visible but restrained rhythm: roughly 35-60% of substantial captions should have a highlight.
- Useful Korean sermon markers include 하지만, 그러나, 그런데, 문제는, 중요한 것은, 진짜, 오직, 바로, 결국, 그 이유는. Often the focus comes after these markers.

Captions:
{json.dumps(items, ensure_ascii=False, indent=2)}
""".strip()


def fill_missing_highlights(
    captions: list[dict[str, str]],
    selected: dict[str, dict[str, str]],
) -> dict[str, dict[str, str]]:
    filled = dict(selected)
    valid_count = 0
    for caption in captions:
        choice = filled.get(caption["start_time"], {})
        highlight = normalize_highlight_text(caption["text"], str(choice.get("highlight_text", "")))
        if highlight:
            valid_count += 1
            filled[caption["start_time"]] = {
                "highlight_text": highlight,
                "highlight_reason": str(choice.get("highlight_reason", "")).strip(),
            }
        else:
            filled[caption["start_time"]] = {"highlight_text": "", "highlight_reason": ""}

    target_count = max(1, min(len(captions) // 2, len(captions) // 3))
    if valid_count >= target_count:
        return filled

    last_highlights = {
        str(choice.get("highlight_text", ""))
        for choice in filled.values()
        if choice.get("highlight_text")
    }
    for caption in captions:
        if valid_count >= target_count:
            break
        if filled[caption["start_time"]]["highlight_text"]:
            continue
        highlight = choose_contextual_fallback_phrase(caption["text"], last_highlights)
        if not highlight:
            continue
        filled[caption["start_time"]] = {
            "highlight_text": highlight,
            "highlight_reason": "문장 안에서 초점이 되는 주장이나 동작 구절입니다.",
        }
        last_highlights.add(highlight)
        valid_count += 1
    return filled


def choose_contextual_fallback_phrase(text: str, used: set[str]) -> str:
    markers = (
        "문제는",
        "중요한 것은",
        "그 이유는",
        "하지만",
        "그러나",
        "그런데",
        "오직",
        "결국",
        "진짜",
    )
    if is_navigation_caption(text):
        return ""

    for marker in markers:
        idx = text.find(marker)
        if idx == -1:
            continue
        after = text[idx + len(marker):].strip(" ,.;:!?")
        highlight = first_focus_phrase(after)
        if is_good_highlight(highlight, text, used):
            return highlight

    candidates = score_highlight_candidates(text)
    for candidate, _score in candidates:
        if is_good_highlight(candidate, text, used):
            return candidate
    return ""


def first_focus_phrase(text: str) -> str:
    line = text.split("\n", 1)[0]
    words = [word.strip(" ,.;:!?") for word in line.split() if word.strip(" ,.;:!?")]
    if not words:
        return ""
    phrase_words = []
    for word in words:
        phrase_words.append(word)
        if len("".join(phrase_words)) >= 4 or len(phrase_words) >= 3:
            break
    phrase = " ".join(phrase_words).strip()
    if len(phrase) > 18:
        phrase = " ".join(phrase_words[:2]).strip()
    return phrase


def score_highlight_candidates(text: str) -> list[tuple[str, int]]:
    candidates = []
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    for line in lines:
        words = [word.strip(" ,.;:!?") for word in line.split() if word.strip(" ,.;:!?")]
        for size in (3, 2, 1):
            for idx in range(0, max(0, len(words) - size + 1)):
                phrase = " ".join(words[idx:idx + size])
                score = score_phrase(phrase)
                if score > 0:
                    candidates.append((phrase, score))
    candidates.sort(key=lambda item: item[1], reverse=True)
    return candidates


def score_phrase(phrase: str) -> int:
    if not phrase:
        return 0
    compact = re.sub(r"\s+", "", phrase)
    if len(compact) < 4 or len(compact) > 16:
        return 0
    if phrase in GENERIC_CHURCH_WORDS:
        return 0

    score = len(compact)
    emphasis_patterns = (
        "아닙니다",
        "보았노라",
        "증언",
        "분명",
        "기뻐",
        "살아나",
        "못 박히",
        "두려",
        "믿지",
        "대신",
        "죽으",
        "문제",
        "중요",
    )
    if any(pattern in phrase for pattern in emphasis_patterns):
        score += 12
    if any(generic in phrase for generic in GENERIC_CHURCH_WORDS):
        score -= 6
    if phrase.endswith(("그리고", "그러니까", "그런데", "하지만", "그러나")):
        score -= 10
    return score


def is_navigation_caption(text: str) -> bool:
    navigation_markers = (
        "보십시오",
        "함께 보겠습니다",
        "오늘 우리는",
        "이렇게 대답합니다",
    )
    return any(marker in text for marker in navigation_markers)


def is_good_highlight(phrase: str, text: str, used: set[str]) -> bool:
    if not phrase or phrase in used:
        return False
    if phrase not in text:
        return False
    compact = re.sub(r"\s+", "", phrase)
    if len(compact) < 4 or len(compact) > 16:
        return False
    if phrase in GENERIC_CHURCH_WORDS:
        return False
    return True


def normalize_highlight_text(caption_text: str, highlight_text: str) -> str:
    highlight_text = highlight_text.strip()
    if not highlight_text:
        return ""
    if highlight_text in caption_text:
        return highlight_text
    return ""


def normalize_caption_text(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return text.strip("\"'“”‘’")


def korean_length(text: str) -> int:
    cleaned = text.replace(r"\N", "").replace(" ", "")
    return len(cleaned)


def apply_highlight(text: str, highlight_text: str, style: CaptionStyle) -> str:
    if not highlight_text:
        return escape_ass_text(text)

    display_text = text.replace(r"\N", "\n")
    highlight = normalize_highlight_text(display_text, highlight_text)
    if not highlight:
        return escape_ass_text(text)

    escaped_parts = []
    flat_text = display_text
    start = flat_text.find(highlight)
    if start == -1:
        return escape_ass_text(text)
    end = start + len(highlight)

    escaped_parts.append(escape_ass_text(flat_text[:start]))
    escaped_parts.append(
        r"{\1c"
        + ass_color(style.highlight_color)
        + "}"
        + escape_ass_text(flat_text[start:end])
        + r"{\1c"
        + ass_color(style.base_color)
        + "}"
    )
    escaped_parts.append(escape_ass_text(flat_text[end:]))
    return "".join(escaped_parts).replace("\n", r"\N")


def caption_fade(start: float, end: float, style: CaptionStyle) -> str:
    duration = end - start
    if duration < 1.5:
        fade_in = min(30, style.fade_in_ms)
        fade_out = min(30, style.fade_out_ms)
    else:
        fade_in = style.fade_in_ms
        fade_out = style.fade_out_ms
    if fade_in <= 0 and fade_out <= 0:
        return ""
    return rf"\fad({fade_in},{fade_out})"


def ass_color(hex_color: str) -> str:
    color = hex_color.strip().lstrip("#")
    if len(color) != 6:
        raise ValueError(f"Invalid hex color: {hex_color!r}")
    red = color[0:2]
    green = color[2:4]
    blue = color[4:6]
    return f"&H00{blue}{green}{red}&"


def ass_time(seconds: float) -> str:
    seconds = max(0, seconds)
    centiseconds_total = int(round(seconds * 100))
    hours, remainder = divmod(centiseconds_total, 360_000)
    minutes, remainder = divmod(remainder, 6_000)
    secs, centiseconds = divmod(remainder, 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{centiseconds:02d}"


def escape_ass_text(text: str) -> str:
    return text.replace("{", r"\{").replace("}", r"\}")


def load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"JSON file does not exist: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"JSON file must be an object: {path}")
    return data


def save_json(data: dict[str, Any], path: Path) -> None:
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import yaml


DEFAULT_INPUT = Path("output/transcript.json")
DEFAULT_JSON_OUTPUT = Path("output/transcript_corrected.json")
DEFAULT_TXT_OUTPUT = Path("output/transcript_corrected.txt")
DEFAULT_GLOSSARY = Path("config/transcription_glossary.yaml")
DEFAULT_CANDIDATES = Path("output/clip_candidates.json")

PRESERVED_SEGMENT_FIELDS = {
    "id",
    "start_time",
    "end_time",
    "start_seconds",
    "end_seconds",
}


def correct_transcript(
    transcript_path: Path = DEFAULT_INPUT,
    output_json_path: Path = DEFAULT_JSON_OUTPUT,
    output_txt_path: Path = DEFAULT_TXT_OUTPUT,
    glossary_path: Path = DEFAULT_GLOSSARY,
    model: str = "gpt-4.1-mini",
) -> list[Path]:
    if not transcript_path.exists():
        raise FileNotFoundError(f"Transcript JSON does not exist: {transcript_path}")
    if not os.getenv("OPENAI_API_KEY"):
        raise RuntimeError(
            "OPENAI_API_KEY is not set. Export it first, then rerun this command."
        )

    try:
        from openai import OpenAI
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "The openai package is not installed. Run: pip install -r requirements.txt"
        ) from exc

    transcript = load_transcript(transcript_path)
    segments = transcript.get("segments", [])
    if not isinstance(segments, list) or not segments:
        raise ValueError("Transcript JSON must contain a non-empty segments list.")

    glossary = load_glossary(glossary_path)
    prompt = build_correction_prompt(segments, glossary)

    client = OpenAI()
    response = client.responses.create(
        model=model,
        input=[
            {
                "role": "system",
                "content": (
                    "You correct Korean sermon transcription text and return valid JSON only. "
                    "You must preserve meaning and never alter timestamps."
                ),
            },
            {"role": "user", "content": prompt},
        ],
        text={"format": {"type": "json_object"}},
    )

    corrected_payload = json.loads(response.output_text)
    corrected_segments = corrected_payload.get("segments")
    if not isinstance(corrected_segments, list):
        raise ValueError("Correction response did not contain a segments list.")

    corrected_by_id = {
        str(item.get("id")): str(item.get("text", "")).strip()
        for item in corrected_segments
        if isinstance(item, dict) and item.get("id") is not None
    }

    corrected_transcript = dict(transcript)
    new_segments = []
    for segment in segments:
        if not isinstance(segment, dict):
            continue
        segment_id = str(segment.get("id"))
        corrected_text = corrected_by_id.get(
            segment_id,
            str(segment.get("text", "")).strip(),
        )
        new_segment = dict(segment)
        for field in PRESERVED_SEGMENT_FIELDS:
            if segment.get(field) != new_segment.get(field):
                raise ValueError(f"Segment {segment_id} changed preserved field: {field}")
        new_segment["text"] = corrected_text
        new_segments.append(new_segment)

    corrected_transcript["segments"] = new_segments
    corrected_transcript["text"] = " ".join(
        str(segment.get("text", "")).strip()
        for segment in new_segments
        if str(segment.get("text", "")).strip()
    )
    corrected_transcript["correction"] = {
        "model": model,
        "glossary": str(glossary_path) if glossary_path.exists() else None,
        "rules": (
            "Preserved timestamps and segment IDs; corrected only obvious "
            "transcription text issues."
        ),
    }

    output_json_path.parent.mkdir(parents=True, exist_ok=True)
    output_txt_path.parent.mkdir(parents=True, exist_ok=True)
    output_json_path.write_text(
        json.dumps(corrected_transcript, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    output_txt_path.write_text(transcript_to_text(new_segments), encoding="utf-8")
    return [output_json_path, output_txt_path]


def correct_approved_transcript(
    transcript_path: Path = DEFAULT_JSON_OUTPUT,
    fallback_transcript_path: Path = DEFAULT_INPUT,
    candidates_path: Path = DEFAULT_CANDIDATES,
    output_json_path: Path = DEFAULT_JSON_OUTPUT,
    output_txt_path: Path = DEFAULT_TXT_OUTPUT,
    glossary_path: Path = DEFAULT_GLOSSARY,
    model: str = "gpt-4.1-mini",
) -> list[Path]:
    if not candidates_path.exists():
        raise FileNotFoundError(f"Clip candidates JSON does not exist: {candidates_path}")
    source_path = transcript_path if transcript_path.exists() else fallback_transcript_path
    if not source_path.exists():
        raise FileNotFoundError(f"Transcript JSON does not exist: {source_path}")
    if not os.getenv("OPENAI_API_KEY"):
        raise RuntimeError(
            "OPENAI_API_KEY is not set. Export it first, then rerun this command."
        )

    try:
        from openai import OpenAI
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "The openai package is not installed. Run: pip install -r requirements.txt"
        ) from exc

    transcript = load_transcript(source_path)
    segments = transcript.get("segments", [])
    if not isinstance(segments, list) or not segments:
        raise ValueError("Transcript JSON must contain a non-empty segments list.")

    candidates = load_json(candidates_path)
    selected_segments = select_segments_for_approved_clips(segments, candidates)
    if not selected_segments:
        raise RuntimeError("No transcript segments overlap approved clips.")

    glossary = load_glossary(glossary_path)
    client = OpenAI()
    corrected_by_id: dict[str, str] = {}
    for batch in chunk_segments(selected_segments, max_chars=7000):
        prompt = build_targeted_correction_prompt(batch, glossary)
        response = client.responses.create(
            model=model,
            input=[
                {
                    "role": "system",
                    "content": (
                        "You correct Korean sermon transcription text and return valid JSON only. "
                        "Preserve meaning, timestamps, segment IDs, and spoken-sermon style."
                    ),
                },
                {"role": "user", "content": prompt},
            ],
            text={"format": {"type": "json_object"}},
        )
        corrected_payload = json.loads(response.output_text)
        corrected_segments = corrected_payload.get("segments")
        if not isinstance(corrected_segments, list):
            raise ValueError("Correction response did not contain a segments list.")
        for item in corrected_segments:
            if isinstance(item, dict) and item.get("id") is not None:
                corrected_by_id[str(item.get("id"))] = str(item.get("text", "")).strip()

    new_segments = []
    for segment in segments:
        if not isinstance(segment, dict):
            continue
        new_segment = dict(segment)
        segment_id = str(segment.get("id"))
        if segment_id in corrected_by_id:
            new_segment["text"] = corrected_by_id[segment_id]
        new_segments.append(new_segment)

    corrected_transcript = dict(transcript)
    corrected_transcript["segments"] = new_segments
    corrected_transcript["text"] = " ".join(
        str(segment.get("text", "")).strip()
        for segment in new_segments
        if str(segment.get("text", "")).strip()
    )
    corrected_transcript["correction"] = {
        "model": model,
        "scope": "approved_clips",
        "segments_corrected": len(corrected_by_id),
        "glossary": str(glossary_path) if glossary_path.exists() else None,
        "rules": (
            "Preserved timestamps and segment IDs; corrected only selected approved-clip "
            "transcript segment text."
        ),
    }

    output_json_path.parent.mkdir(parents=True, exist_ok=True)
    output_txt_path.parent.mkdir(parents=True, exist_ok=True)
    output_json_path.write_text(
        json.dumps(corrected_transcript, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    output_txt_path.write_text(transcript_to_text(new_segments), encoding="utf-8")
    return [output_json_path, output_txt_path]


def load_transcript(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Transcript JSON must be an object.")
    return data


def load_json(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"JSON file must be an object: {path}")
    return data


def load_glossary(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise ValueError("Glossary YAML must contain a mapping at the top level.")
    return data


def build_correction_prompt(
    segments: list[dict[str, Any]],
    glossary: dict[str, Any],
) -> str:
    correction_items = [
        {"id": segment.get("id"), "text": str(segment.get("text", "")).strip()}
        for segment in segments
        if isinstance(segment, dict)
    ]

    return f"""
Correct this Korean sermon transcript segment text.

Rules:
- Return JSON only with this exact shape: {{"segments": [{{"id": 1, "text": "corrected text"}}]}}.
- Include every segment id exactly once.
- Preserve the preacher's meaning, tone, and spoken-sermon style.
- Do not summarize, shorten, expand, or make the sermon more literary.
- Correct only obvious transcription mistakes, Korean spacing, punctuation, Bible book names, church terms, and theological terms.
- Do not change timestamps because timestamps are not provided to you.
- If a segment is already correct, return it unchanged except for minor spacing or punctuation.

Glossary guidance:
{json.dumps(glossary, ensure_ascii=False, indent=2)}

Segments:
{json.dumps(correction_items, ensure_ascii=False, indent=2)}
""".strip()


def build_targeted_correction_prompt(
    segments: list[dict[str, Any]],
    glossary: dict[str, Any],
) -> str:
    correction_items = [
        {
            "id": segment.get("id"),
            "start_time": segment.get("start_time"),
            "end_time": segment.get("end_time"),
            "text": str(segment.get("text", "")).strip(),
        }
        for segment in segments
        if isinstance(segment, dict)
    ]

    return f"""
Correct only obvious Korean sermon transcription errors in these approved-clip segments.

Return JSON only with this exact shape:
{{"segments": [{{"id": 1, "text": "corrected text"}}]}}

Rules:
- Include every provided segment id exactly once.
- highlight no text; this is transcript correction only.
- Preserve the preacher's meaning, tone, and spoken-sermon style.
- Do not summarize, shorten, expand, modernize, or make the sermon more literary.
- Do not alter timestamps.
- Correct obvious speech-to-text mistakes, Korean spacing, punctuation, Bible book names, church terms, and theological terms.
- Common likely corrections in this sermon include:
  - 성교 여러분 -> 성도 여러분
  - 성교들에게 -> 성도들에게
  - 복대도다 -> 복되도다
  - 그에게를 대해 -> 그에게 말하되
  - 하일드베르그 문담 -> 하이델베르크 요리문답
- If a segment is already correct, return it unchanged except for minor spacing or punctuation.

Glossary guidance:
{json.dumps(glossary, ensure_ascii=False, indent=2)}

Segments:
{json.dumps(correction_items, ensure_ascii=False, indent=2)}
""".strip()


def select_segments_for_approved_clips(
    segments: list[dict[str, Any]],
    candidates: dict[str, Any],
) -> list[dict[str, Any]]:
    from time_utils import timestamp_to_seconds

    ranges = []
    for clip in candidates.get("clips", []):
        if clip.get("render", {}).get("approved") is not True:
            continue
        ranges.append(
            (
                timestamp_to_seconds(str(clip["start_time"])),
                timestamp_to_seconds(str(clip["end_time"])),
            )
        )

    selected = []
    seen_ids = set()
    for segment in segments:
        segment_start = float(segment.get("start_seconds", 0))
        segment_end = float(segment.get("end_seconds", segment_start))
        segment_id = str(segment.get("id"))
        for clip_start, clip_end in ranges:
            if segment_end <= clip_start or segment_start >= clip_end:
                continue
            if segment_id not in seen_ids:
                selected.append(segment)
                seen_ids.add(segment_id)
            break
    return selected


def chunk_segments(
    segments: list[dict[str, Any]],
    max_chars: int,
) -> list[list[dict[str, Any]]]:
    batches = []
    current = []
    current_chars = 0
    for segment in segments:
        text_len = len(str(segment.get("text", "")))
        if current and current_chars + text_len > max_chars:
            batches.append(current)
            current = []
            current_chars = 0
        current.append(segment)
        current_chars += text_len
    if current:
        batches.append(current)
    return batches


def transcript_to_text(segments: list[dict[str, Any]]) -> str:
    lines = []
    for segment in segments:
        lines.append(
            f"[{segment['start_time']} - {segment['end_time']}] {segment.get('text', '')}"
        )
    return "\n".join(lines).strip() + "\n"

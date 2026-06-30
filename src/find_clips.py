from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from time_utils import normalize_timestamp, timestamp_to_seconds


def find_clip_candidates(
    transcript: dict[str, Any],
    sermon_meta: dict[str, Any],
    clip_count: int,
    config: dict[str, Any],
) -> dict[str, Any]:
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

    client = OpenAI()
    prompt = build_clip_prompt(transcript, sermon_meta, clip_count, config)
    response = client.responses.create(
        model=str(config.get("clip_model", "gpt-4.1-mini")),
        input=[
            {
                "role": "system",
                "content": "You select faithful sermon clips and return valid JSON only.",
            },
            {"role": "user", "content": prompt},
        ],
        text={"format": {"type": "json_object"}},
    )

    content = response.output_text
    parsed = json.loads(content)
    clips = parsed.get("clips", parsed if isinstance(parsed, list) else [])
    if not isinstance(clips, list):
        raise ValueError("AI response did not contain a clips list.")

    return build_candidate_document(clips, sermon_meta, config)


def build_clip_prompt(
    transcript: dict[str, Any],
    sermon_meta: dict[str, Any],
    clip_count: int,
    config: dict[str, Any],
) -> str:
    min_len = int(config.get("short_length_min", 45))
    max_len = int(config.get("short_length_max", 90))
    transcript_text = transcript_to_prompt_text(transcript)

    return f"""
You are helping select sermon clips for short-form church videos.

Your goal is not to choose the most viral or emotional moments.
Your goal is to choose clips that are faithful, clear, pastorally helpful, and understandable without the full sermon.

Sermon metadata:
- Title: {sermon_meta["title"]}
- Passage: {sermon_meta["passage"]}
- Language: {sermon_meta["language"]}
- Church: {sermon_meta["church_name"]}

Select {clip_count} clip candidates using these priorities:
1. Gospel clarity: prefer moments that clearly show Christ, grace, redemption, repentance, faith, hope, or the work of God.
2. Complete thought: the clip must make sense by itself.
3. Pastoral usefulness: prefer moments that help a listener worship, repent, trust Christ, endure suffering, or understand Scripture.
4. Biblical faithfulness: do not select a clip if cutting it would distort the preacher's meaning.
5. Context integrity: do not cut Bible quotations in the middle and do not choose a shocking line if the explanation comes before or after it.
6. Emotional clarity: emotion is good only when it serves truth.
7. Length: prefer {min_len}-{max_len} seconds.

Before finalizing each clip, ask: "Would this clip still be faithful if someone saw only this part?"
Reject the clip if the answer is no.

Return JSON only with this shape:
{{
  "clips": [
    {{
      "title": "Short human title",
      "start_time": "HH:MM:SS.mmm",
      "end_time": "HH:MM:SS.mmm",
      "duration_seconds": 69,
      "hook": "Opening phrase or hook from the clip",
      "summary": "One-sentence summary",
      "reason": "Why this is faithful and useful",
      "suggested_caption": "Short caption for the rendered video"
    }}
  ]
}}

Transcript:
{transcript_text}
""".strip()


def transcript_to_prompt_text(transcript: dict[str, Any]) -> str:
    segments = transcript.get("segments", [])
    if not segments:
        return transcript.get("text", "")

    lines = []
    for segment in segments:
        lines.append(
            f"[{segment['start_time']} - {segment['end_time']}] {segment['text']}"
        )
    return "\n".join(lines)


def build_candidate_document(
    clips: list[dict[str, Any]],
    sermon_meta: dict[str, Any],
    config: dict[str, Any],
) -> dict[str, Any]:
    normalized_clips = []
    for idx, clip in enumerate(clips, start=1):
        start_time = normalize_timestamp(str(clip["start_time"]))
        end_time = normalize_timestamp(str(clip["end_time"]))
        duration = round(timestamp_to_seconds(end_time) - timestamp_to_seconds(start_time), 3)
        if duration <= 0:
            raise ValueError(f"Clip {idx} has end_time before start_time.")

        title = str(clip["title"]).strip()
        slug = slugify(title) or f"short-{idx:02d}"
        clip_id = f"short_{idx:02d}"
        normalized_clips.append(
            {
                "id": clip_id,
                "title": title,
                "slug": slug,
                "start_time": start_time,
                "end_time": end_time,
                "duration_seconds": duration,
                "hook": str(clip.get("hook", "")).strip(),
                "summary": str(clip.get("summary", "")).strip(),
                "reason": str(clip.get("reason", "")).strip(),
                "suggested_caption": str(clip.get("suggested_caption", "")).strip(),
                "render": {
                    "approved": False,
                    "background_image": "assets/background.png",
                    "output_audio": f"output/clips/audio/{clip_id}.mp3",
                    "output_video": f"output/shorts/{clip_id}_{slug}.mp4",
                },
            }
        )

    return {
        "sermon": {
            "title": sermon_meta["title"],
            "passage": sermon_meta["passage"],
            "language": sermon_meta["language"],
            "audio_file": sermon_meta["audio_file"],
            "church_name": sermon_meta["church_name"],
        },
        "settings": {
            "short_length_min": int(config.get("short_length_min", 45)),
            "short_length_max": int(config.get("short_length_max", 90)),
        },
        "clips": normalized_clips,
    }


def save_clip_candidates(candidate_doc: dict[str, Any], output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "clip_candidates.json").write_text(
        json.dumps(candidate_doc, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", value.lower()).strip("-")
    return re.sub(r"-{2,}", "-", slug)

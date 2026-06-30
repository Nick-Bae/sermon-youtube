from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

from time_utils import seconds_to_timestamp


SUPPORTED_AUDIO_SUFFIXES = {".mp3", ".m4a", ".wav", ".aac", ".flac", ".ogg", ".webm"}
TIMESTAMP_TRANSCRIPTION_MODELS = {"whisper-1"}
MAX_UPLOAD_BYTES = 25 * 1024 * 1024
UPLOAD_TARGET_BYTES = 24 * 1024 * 1024


def transcribe_audio(
    audio_path: Path,
    language: str | None,
    model: str,
    output_dir: Path,
) -> dict[str, Any]:
    if not audio_path.exists():
        raise FileNotFoundError(f"Audio file does not exist: {audio_path}")
    if audio_path.suffix.lower() not in SUPPORTED_AUDIO_SUFFIXES:
        raise ValueError(
            f"Unsupported audio type {audio_path.suffix!r}. Use one of: {', '.join(sorted(SUPPORTED_AUDIO_SUFFIXES))}"
        )
    if not os.getenv("OPENAI_API_KEY"):
        raise RuntimeError(
            "OPENAI_API_KEY is not set. Export it first, then rerun this command."
        )
    try:
        from openai import OpenAI
        from openai import BadRequestError
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "The openai package is not installed. Run: pip install -r requirements.txt"
        ) from exc

    if model not in TIMESTAMP_TRANSCRIPTION_MODELS:
        raise ValueError(
            f"Configured transcription_model={model!r} does not support timestamped verbose_json in this tool. "
            "Use transcription_model: \"whisper-1\" in config.yaml."
        )

    upload_path = prepare_audio_for_upload(audio_path, output_dir)

    client = OpenAI()
    with upload_path.open("rb") as audio_file:
        try:
            response = client.audio.transcriptions.create(
                model=model,
                file=audio_file,
                language=language or None,
                response_format="verbose_json",
                timestamp_granularities=["segment"],
            )
        except BadRequestError as exc:
            raise RuntimeError(
                "OpenAI rejected the timestamped transcription request. "
                "This MVP requires segment timestamps, so set transcription_model to \"whisper-1\" in config.yaml."
            ) from exc

    raw = response.model_dump() if hasattr(response, "model_dump") else dict(response)
    segments = []
    for idx, segment in enumerate(raw.get("segments", []), start=1):
        start = float(segment.get("start", 0))
        end = float(segment.get("end", start))
        text = str(segment.get("text", "")).strip()
        segments.append(
            {
                "id": idx,
                "start_time": seconds_to_timestamp(start),
                "end_time": seconds_to_timestamp(end),
                "start_seconds": start,
                "end_seconds": end,
                "text": text,
            }
        )

    return {
        "audio_file": str(audio_path),
        "transcription_upload_file": str(upload_path),
        "language": raw.get("language") or language,
        "duration_seconds": raw.get("duration"),
        "text": str(raw.get("text", "")).strip(),
        "segments": segments,
    }


def prepare_audio_for_upload(audio_path: Path, output_dir: Path) -> Path:
    size = audio_path.stat().st_size
    if size <= UPLOAD_TARGET_BYTES:
        return audio_path

    ffmpeg_path = shutil.which("ffmpeg")
    if not ffmpeg_path:
        raise RuntimeError(
            f"Audio file is {size / 1024 / 1024:.1f} MB, but OpenAI transcription uploads must be under 25 MB. "
            "Install FFmpeg so this tool can auto-compress it, or manually export a smaller mono MP3 under 25 MB."
        )

    tmp_dir = output_dir / ".tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    compressed_path = tmp_dir / f"{audio_path.stem}_transcription_32k.mp3"

    command = [
        ffmpeg_path,
        "-y",
        "-i",
        str(audio_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-b:a",
        "32k",
        str(compressed_path),
    ]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg failed to compress audio: {result.stderr.strip()}")

    compressed_size = compressed_path.stat().st_size
    if compressed_size > MAX_UPLOAD_BYTES:
        raise RuntimeError(
            f"Compressed audio is still too large ({compressed_size / 1024 / 1024:.1f} MB). "
            "Export a shorter audio file or split the sermon before transcription."
        )

    print(
        f"Compressed audio for transcription: {size / 1024 / 1024:.1f} MB -> "
        f"{compressed_size / 1024 / 1024:.1f} MB"
    )
    return compressed_path


def save_transcript_outputs(transcript: dict[str, Any], output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)

    transcript_json = output_dir / "transcript.json"
    transcript_txt = output_dir / "transcript.txt"

    transcript_json.write_text(
        json.dumps(transcript, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    lines = []
    for segment in transcript.get("segments", []):
        lines.append(
            f"[{segment['start_time']} - {segment['end_time']}] {segment['text']}"
        )
    transcript_txt.write_text("\n".join(lines).strip() + "\n", encoding="utf-8")

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any


def cut_approved_clips(candidates_path: Path) -> list[Path]:
    if not candidates_path.exists():
        raise FileNotFoundError(f"Clip candidates file does not exist: {candidates_path}")

    ffmpeg_path = shutil.which("ffmpeg")
    if not ffmpeg_path:
        raise RuntimeError("FFmpeg is required to cut approved clips.")

    data = json.loads(candidates_path.read_text(encoding="utf-8"))
    audio_file = Path(data["sermon"]["audio_file"])
    if not audio_file.exists():
        raise FileNotFoundError(f"Original audio file does not exist: {audio_file}")

    approved = [
        clip for clip in data.get("clips", [])
        if clip.get("render", {}).get("approved") is True
    ]
    if not approved:
        raise RuntimeError("No approved clips found. Set render.approved to true first.")

    written = []
    for clip in approved:
        output_audio = Path(clip["render"]["output_audio"])
        output_audio.parent.mkdir(parents=True, exist_ok=True)
        command = [
            ffmpeg_path,
            "-y",
            "-ss",
            clip["start_time"],
            "-to",
            clip["end_time"],
            "-i",
            str(audio_file),
            "-vn",
            "-c:a",
            "libmp3lame",
            "-b:a",
            "192k",
            str(output_audio),
        ]
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        if result.returncode != 0:
            raise RuntimeError(
                f"FFmpeg failed for {clip['id']}: {result.stderr.strip()}"
            )
        written.append(output_audio)

    return written

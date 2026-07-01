from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

import yaml

from captions import generate_captions_for_approved
from correct_transcript import correct_approved_transcript, correct_transcript
from cut_audio import cut_approved_clips
from find_clips import find_clip_candidates, save_clip_candidates
from generate_background import generate_backgrounds_for_approved
from render_full_sermon import render_full_sermon
from render_video import render_approved_videos
from transcribe import save_transcript_outputs, transcribe_audio


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Transcribe sermon audio and find Shorts clip candidates."
    )
    parser.add_argument("--audio", help="Path to local MP3/M4A sermon audio.")
    parser.add_argument("--title", help="Sermon title.")
    parser.add_argument("--passage", help="Bible passage.")
    parser.add_argument("--language", help="Language code, for example ko or en.")
    parser.add_argument("--clips", type=int, default=5, help="Number of clip candidates.")
    parser.add_argument("--config", default="config.yaml", help="Path to config YAML.")
    parser.add_argument(
        "--transcript-json",
        help="Optional existing transcript JSON. Skips audio transcription.",
    )
    parser.add_argument(
        "--cut-approved",
        action="store_true",
        help="Cut approved clips from output/clip_candidates.json and exit.",
    )
    parser.add_argument(
        "--generate-backgrounds",
        action="store_true",
        help="Generate branded background PNGs for approved clips and exit.",
    )
    parser.add_argument(
        "--correct-transcript",
        action="store_true",
        help="Correct output/transcript.json and write output/transcript_corrected.*.",
    )
    parser.add_argument(
        "--correct-approved-transcript",
        action="store_true",
        help="Correct only transcript segments overlapping approved clips.",
    )
    parser.add_argument(
        "--render-approved",
        action="store_true",
        help="Generate backgrounds, captions, and MP4s for approved clips and exit.",
    )
    parser.add_argument(
        "--render-full-sermon",
        action="store_true",
        help="Render full horizontal sermon video, thumbnail, SRT, and YouTube metadata.",
    )
    parser.add_argument(
        "--generate-captions",
        action="store_true",
        help="Generate ASS caption files for approved clips and exit.",
    )
    parser.add_argument(
        "--candidates-json",
        default="output/clip_candidates.json",
        help="Path to clip candidates JSON for --cut-approved.",
    )
    parser.add_argument(
        "--web-dashboard",
        action="store_true",
        help="Start the local sermon review dashboard.",
    )
    parser.add_argument(
        "--open-dashboard",
        action="store_true",
        help="Start the local sermon review dashboard and open it in a browser.",
    )
    return parser.parse_args()


def load_config(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"Config file does not exist: {path}")
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise ValueError("Config YAML must contain a mapping at the top level.")
    return data


def load_existing_transcript(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"Transcript JSON does not exist: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Transcript JSON must be an object.")
    return data


def load_local_env() -> None:
    env_path = Path(".env")
    if not env_path.exists():
        return

    for line in env_path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        key = key.strip()
        value = value.strip().strip("'\"")
        os.environ.setdefault(key, value)


def main() -> None:
    args = parse_args()
    load_local_env()

    if args.web_dashboard or args.open_dashboard:
        from web_server import main as run_web_dashboard

        run_web_dashboard(open_browser=args.open_dashboard)
        return

    if args.cut_approved:
        written = cut_approved_clips(Path(args.candidates_json))
        for path in written:
            print(f"Wrote {path}")
        return

    if args.generate_backgrounds:
        config = load_config(Path(args.config))
        written = generate_backgrounds_for_approved(Path(args.candidates_json), config=config)
        for path in written:
            print(f"Wrote {path}")
        return

    if args.correct_transcript:
        config = load_config(Path(args.config))
        written = correct_transcript(
            model=str(config.get("correction_model", config.get("clip_model", "gpt-4.1-mini"))),
        )
        for path in written:
            print(f"Wrote {path}")
        return

    if args.correct_approved_transcript:
        config = load_config(Path(args.config))
        written = correct_approved_transcript(
            candidates_path=Path(args.candidates_json),
            model=str(config.get("correction_model", config.get("clip_model", "gpt-4.1-mini"))),
        )
        for path in written:
            print(f"Wrote {path}")
        return

    if args.generate_captions:
        config = load_config(Path(args.config))
        written = generate_captions_for_approved(Path(args.candidates_json), config=config)
        for path in written:
            print(f"Wrote {path}")
        return

    if args.render_approved:
        config = load_config(Path(args.config))
        written = render_approved_videos(Path(args.candidates_json), config=config)
        for path in written:
            print(f"Wrote {path}")
        return

    if args.render_full_sermon:
        config = load_config(Path(args.config))
        written = render_full_sermon(config)
        for path in written:
            print(f"Wrote {path}")
        return

    missing = [
        name for name in ("audio", "title", "passage")
        if getattr(args, name) is None
    ]
    if missing:
        raise ValueError(
            "Missing required argument(s): "
            + ", ".join(f"--{name}" for name in missing)
        )

    config_path = Path(args.config)
    config = load_config(config_path)
    output_dir = Path(str(config.get("output_dir", "output")))
    language = args.language or str(config.get("default_language", "ko"))
    audio_path = Path(args.audio)

    sermon_meta = {
        "title": args.title,
        "passage": args.passage,
        "language": language,
        "audio_file": str(audio_path),
        "church_name": str(config.get("church_name", "")),
    }

    if args.transcript_json:
        transcript = load_existing_transcript(Path(args.transcript_json))
    else:
        transcript = transcribe_audio(
            audio_path=audio_path,
            language=language,
            model=str(config.get("transcription_model", "whisper-1")),
            output_dir=output_dir,
        )
    save_transcript_outputs(transcript, output_dir)

    candidates = find_clip_candidates(
        transcript=transcript,
        sermon_meta=sermon_meta,
        clip_count=args.clips,
        config=config,
    )
    save_clip_candidates(candidates, output_dir)

    print(f"Wrote {output_dir / 'transcript.txt'}")
    print(f"Wrote {output_dir / 'transcript.json'}")
    print(f"Wrote {output_dir / 'clip_candidates.json'}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc

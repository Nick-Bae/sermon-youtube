from __future__ import annotations

import json
import mimetypes
import os
import re
import shutil
import subprocess
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

import yaml
from dotenv import load_dotenv

from background_templates import (
    background_template_options,
    load_project_settings,
    update_project_setting,
)
from captions import generate_captions_for_approved, load_caption_style, write_ass_captions
from cut_audio import cut_approved_clips
from generate_background import generate_backgrounds_for_approved
from render_full_sermon import OUTPUT_DIR as FULL_SERMON_DIR
from render_full_sermon import render_full_sermon
from render_video import load_candidates, render_clip
from sermon_library import update_sermon_library_row


ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT / "web"
OUTPUT_DIR = ROOT / "output"
CANDIDATES_PATH = OUTPUT_DIR / "clip_candidates.json"
TRANSCRIPT_PATH = OUTPUT_DIR / "transcript_corrected.json"
RAW_TRANSCRIPT_PATH = OUTPUT_DIR / "transcript.json"
PROJECT_SETTINGS_PATH = OUTPUT_DIR / "project_settings.json"
PROJECT_METADATA_PATH = OUTPUT_DIR / "project_metadata.json"


class DashboardHandler(BaseHTTPRequestHandler):
    server_version = "SermonDashboard/0.1"

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            if path == "/":
                self.send_file(WEB_DIR / "index.html")
            elif path.startswith("/static/"):
                self.send_file(WEB_DIR / path.removeprefix("/static/"))
            elif path.startswith("/media/"):
                self.send_media(path.removeprefix("/media/"))
            elif path == "/api/state":
                self.send_json(build_state())
            elif path == "/api/transcript":
                self.send_json(load_transcript())
            elif path == "/api/captions":
                query = parse_qs(parsed.query)
                clip_id = str(query.get("clip_id", [""])[0])
                self.send_json(load_captions(clip_id))
            elif path == "/api/settings":
                self.send_json(
                    {
                        "settings": load_project_settings(load_config()),
                        "template_options": {
                            "shorts": background_template_options("shorts"),
                            "full_sermon": background_template_options("full_sermon"),
                        },
                    }
                )
            else:
                self.send_error(HTTPStatus.NOT_FOUND, "Not found")
        except (BrokenPipeError, ConnectionResetError):
            return
        except Exception as exc:
            self.safe_send_json({"ok": False, "error": str(exc)}, status=500)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            if path == "/api/upload":
                result = handle_upload(self)
                self.send_json(result)
                return
            payload = self.read_json()
            if path == "/api/transcript/segment":
                result = update_transcript_segment(payload)
            elif path == "/api/clip":
                result = update_clip(payload)
            elif path == "/api/caption":
                result = update_caption(payload)
            elif path == "/api/settings":
                result = update_settings(payload)
            elif path == "/api/project-metadata":
                result = update_project_metadata(payload)
            elif path == "/api/action":
                result = run_action(payload)
            else:
                self.send_error(HTTPStatus.NOT_FOUND, "Not found")
                return
            self.safe_send_json(result)
        except (BrokenPipeError, ConnectionResetError):
            return
        except Exception as exc:
            self.safe_send_json({"ok": False, "error": str(exc)}, status=500)

    def read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("content-length", "0"))
        if length <= 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8")
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("Request body must be a JSON object.")
        return data

    def send_json(self, data: Any, status: int = 200) -> None:
        raw = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def safe_send_json(self, data: Any, status: int = 200) -> None:
        try:
            self.send_json(data, status=status)
        except (BrokenPipeError, ConnectionResetError):
            return

    def send_file(self, path: Path) -> None:
        resolved = path.resolve()
        if not str(resolved).startswith(str(WEB_DIR.resolve())) or not resolved.exists():
            self.send_error(HTTPStatus.NOT_FOUND, "File not found")
            return
        content_type = mimetypes.guess_type(str(resolved))[0] or "application/octet-stream"
        raw = resolved.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        try:
            self.wfile.write(raw)
        except (BrokenPipeError, ConnectionResetError):
            return

    def send_media(self, relative: str) -> None:
        requested = (ROOT / unquote(relative)).resolve()
        allowed_roots = [
            (ROOT / "output").resolve(),
            (ROOT / "input").resolve(),
            (ROOT / "assets").resolve(),
        ]
        if not any(str(requested).startswith(str(root)) for root in allowed_roots):
            self.send_error(HTTPStatus.FORBIDDEN, "Forbidden")
            return
        if not requested.exists() or not requested.is_file():
            self.send_error(HTTPStatus.NOT_FOUND, "Media not found")
            return
        content_type = mimetypes.guess_type(str(requested))[0] or "application/octet-stream"
        raw = requested.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        try:
            self.wfile.write(raw)
        except (BrokenPipeError, ConnectionResetError):
            return

    def log_message(self, format: str, *args: Any) -> None:
        return


def build_state() -> dict[str, Any]:
    candidates = load_json(CANDIDATES_PATH) if CANDIDATES_PATH.exists() else {"sermon": {}, "clips": []}
    transcript = load_transcript() if active_transcript_path().exists() else {"segments": []}
    clips = candidates.get("clips", [])
    return {
        "has_project": CANDIDATES_PATH.exists(),
        "sermon": candidates.get("sermon", {}),
        "clips": [
            {
                **clip,
                "media": build_clip_media(clip),
                "caption_count": caption_count(str(clip.get("id", ""))),
            }
            for clip in clips
        ],
        "transcript": {
            "path": str(active_transcript_path().relative_to(ROOT)),
            "segment_count": len(transcript.get("segments", [])),
        },
        "full_sermon": build_full_sermon_media(),
        "project_metadata": load_project_metadata(candidates.get("sermon", {})),
        "settings": load_project_settings(load_config()),
        "template_options": {
            "shorts": background_template_options("shorts"),
            "full_sermon": background_template_options("full_sermon"),
        },
    }


def build_clip_media(clip: dict[str, Any]) -> dict[str, str]:
    render = clip.get("render", {})
    media = {}
    for key in ("background_image", "output_audio", "output_video", "captions", "subtitles"):
        value = str(render.get(key, ""))
        if value:
            path = (ROOT / value).resolve()
            if path.exists():
                media[key] = media_url(path)
    return media


def build_full_sermon_media() -> dict[str, str]:
    media = {}
    files = {
        "video": FULL_SERMON_DIR / "full_sermon.mp4",
        "thumbnail": FULL_SERMON_DIR / "full_sermon_thumbnail.png",
        "title_slide": FULL_SERMON_DIR / "full_sermon_title_slide.png",
        "srt": FULL_SERMON_DIR / "full_sermon.srt",
        "description": FULL_SERMON_DIR / "youtube_description.md",
        "chapters": FULL_SERMON_DIR / "youtube_chapters.txt",
    }
    for key, path in files.items():
        resolved = path.resolve()
        if resolved.exists():
            media[key] = media_url(resolved)
    return media


def media_url(path: Path) -> str:
    resolved = path.resolve()
    rel = str(resolved.relative_to(ROOT)).replace(os.sep, "/")
    try:
        stamp = int(resolved.stat().st_mtime_ns)
    except FileNotFoundError:
        stamp = 0
    return f"/media/{rel}?v={stamp}"


def caption_count(clip_id: str) -> int:
    path = OUTPUT_DIR / "captions" / f"{clip_id}.json"
    if not path.exists():
        return 0
    data = json.loads(path.read_text(encoding="utf-8"))
    return len(data) if isinstance(data, list) else 0


def active_transcript_path() -> Path:
    if TRANSCRIPT_PATH.exists():
        return TRANSCRIPT_PATH
    return RAW_TRANSCRIPT_PATH


def load_transcript() -> dict[str, Any]:
    return load_json(active_transcript_path())


def update_transcript_segment(payload: dict[str, Any]) -> dict[str, Any]:
    segment_id = payload.get("id")
    text = str(payload.get("text", "")).strip()
    if segment_id is None:
        raise ValueError("Missing segment id.")
    ensure_corrected_transcript()
    transcript = load_json(TRANSCRIPT_PATH)
    updated = False
    for segment in transcript.get("segments", []):
        if segment.get("id") == segment_id:
            segment["text"] = text
            updated = True
            break
    if not updated:
        raise ValueError(f"Segment not found: {segment_id}")
    refresh_transcript_text(transcript)
    save_json(transcript, TRANSCRIPT_PATH)
    write_transcript_txt(transcript)
    return {"ok": True, "path": str(TRANSCRIPT_PATH.relative_to(ROOT))}


def ensure_corrected_transcript() -> None:
    if TRANSCRIPT_PATH.exists():
        return
    transcript = load_json(RAW_TRANSCRIPT_PATH)
    save_json(transcript, TRANSCRIPT_PATH)
    write_transcript_txt(transcript)


def refresh_transcript_text(transcript: dict[str, Any]) -> None:
    transcript["text"] = " ".join(
        str(segment.get("text", "")).strip()
        for segment in transcript.get("segments", [])
        if str(segment.get("text", "")).strip()
    )


def write_transcript_txt(transcript: dict[str, Any]) -> None:
    lines = [
        f"[{segment['start_time']} - {segment['end_time']}] {segment.get('text', '')}"
        for segment in transcript.get("segments", [])
    ]
    (OUTPUT_DIR / "transcript_corrected.txt").write_text(
        "\n".join(lines).strip() + "\n",
        encoding="utf-8",
    )


def update_clip(payload: dict[str, Any]) -> dict[str, Any]:
    clip_id = str(payload.get("id", ""))
    if not clip_id:
        raise ValueError("Missing clip id.")
    candidates = load_json(CANDIDATES_PATH)
    for clip in candidates.get("clips", []):
        if clip.get("id") != clip_id:
            continue
        for field in ("title", "start_time", "end_time", "hook", "summary", "suggested_caption"):
            if field in payload:
                clip[field] = payload[field]
        if "approved" in payload:
            clip.setdefault("render", {})["approved"] = bool(payload["approved"])
        save_json(candidates, CANDIDATES_PATH)
        return {"ok": True}
    raise ValueError(f"Clip not found: {clip_id}")


def load_captions(clip_id: str) -> dict[str, Any]:
    if not clip_id:
        raise ValueError("Missing clip_id.")
    path = OUTPUT_DIR / "captions" / f"{clip_id}.json"
    if not path.exists():
        return {"clip_id": clip_id, "captions": []}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError(f"Caption file must contain a list: {path}")
    return {"clip_id": clip_id, "captions": data}


def update_caption(payload: dict[str, Any]) -> dict[str, Any]:
    clip_id = str(payload.get("clip_id", ""))
    index = int(payload.get("index", -1))
    if not clip_id or index < 0:
        raise ValueError("Missing clip_id or caption index.")
    path = OUTPUT_DIR / "captions" / f"{clip_id}.json"
    captions = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(captions, list) or index >= len(captions):
        raise ValueError("Caption index is out of range.")
    caption = captions[index]
    for field in ("start_time", "end_time", "text", "highlight_text", "highlight_reason"):
        if field in payload:
            caption[field] = str(payload[field])
    text = str(caption.get("text", ""))
    highlight = str(caption.get("highlight_text", "")).strip()
    caption["highlight_text"] = highlight
    if highlight and highlight not in text:
        raise ValueError("highlight_text must be an exact substring of caption text.")
    path.write_text(json.dumps(captions, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    regenerate_subtitle_file(clip_id, captions)
    return {"ok": True}


def run_action(payload: dict[str, Any]) -> dict[str, Any]:
    action = str(payload.get("action", ""))
    if action == "render-approved":
        return render_existing_approved()
    if action == "render-full-sermon":
        written = render_full_sermon(
            load_config(),
            template_name=str(payload.get("background_template", "")).strip() or None,
        )
        return {
            "ok": True,
            "returncode": 0,
            "stdout": "\n".join(f"Wrote {path}" for path in written),
            "stderr": "",
        }
    if action == "update-sermon-library":
        metadata_payload = payload.get("metadata", {})
        if not isinstance(metadata_payload, dict):
            raise ValueError("metadata must be an object.")
        metadata = save_project_metadata(metadata_payload)
        result = update_sermon_library_row(metadata)
        return {
            "ok": True,
            "returncode": 0,
            "stdout": result.message(),
            "stderr": "",
            "updated": result.updated,
            "skipped": result.skipped,
            "row": result.row,
        }

    commands = {
        "correct-approved-transcript": [".venv/bin/python", "src/main.py", "--correct-approved-transcript"],
        "generate-captions": [".venv/bin/python", "src/main.py", "--generate-captions"],
        "cut-approved": [".venv/bin/python", "src/main.py", "--cut-approved"],
        "generate-backgrounds": [".venv/bin/python", "src/main.py", "--generate-backgrounds"],
    }
    command = commands.get(action)
    if not command:
        raise ValueError(f"Unknown action: {action}")
    env = os.environ.copy()
    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=False, env=env)
    return {
        "ok": result.returncode == 0,
        "returncode": result.returncode,
        "stdout": result.stdout,
        "stderr": result.stderr,
    }


def regenerate_subtitle_file(clip_id: str, captions: list[dict[str, str]]) -> None:
    config = load_config()
    style = load_caption_style(config)
    subtitles_path = OUTPUT_DIR / "subtitles" / f"{clip_id}.ass"
    write_ass_captions(captions, subtitles_path, style)


def render_existing_approved() -> dict[str, Any]:
    config = load_config()
    candidates = load_candidates(CANDIDATES_PATH)
    approved = [
        clip for clip in candidates.get("clips", [])
        if clip.get("render", {}).get("approved") is True
    ]
    if not approved:
        raise RuntimeError("No approved clips found.")

    messages = []
    missing_audio = []
    for clip in approved:
        output_audio = str(clip.get("render", {}).get("output_audio", "")).strip()
        if not output_audio or not Path(output_audio).exists():
            missing_audio.append(output_audio or f"output/clips/audio/{clip.get('id', 'clip')}.mp3")
    if missing_audio:
        written_audio = cut_approved_clips(CANDIDATES_PATH)
        messages.extend(f"Wrote {path}" for path in written_audio)

    written_captions = generate_captions_for_approved(CANDIDATES_PATH, config=config, overwrite=False)
    messages.extend(f"Wrote {path}" for path in written_captions)

    written_backgrounds = generate_backgrounds_for_approved(CANDIDATES_PATH, config=config)
    messages.extend(f"Wrote {path}" for path in written_backgrounds)

    candidates = load_candidates(CANDIDATES_PATH)
    approved = [
        clip for clip in candidates.get("clips", [])
        if clip.get("render", {}).get("approved") is True
    ]
    ffmpeg_path = shutil.which("ffmpeg")
    if not ffmpeg_path:
        raise RuntimeError("FFmpeg is required to render approved videos.")

    written = []
    for clip in approved:
        output_path = render_clip(ffmpeg_path, clip, config=config)
        written.append(str(output_path))
    messages.extend(f"Wrote {path}" for path in written)
    return {
        "ok": True,
        "returncode": 0,
        "stdout": "\n".join(messages),
        "stderr": "",
    }


def load_config() -> dict[str, Any]:
    path = ROOT / "config.yaml"
    if not path.exists():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise ValueError("config.yaml must contain a mapping.")
    return data


def update_settings(payload: dict[str, Any]) -> dict[str, Any]:
    scope = str(payload.get("scope", "")).strip()
    background_template = str(payload.get("background_template", "")).strip()
    if scope not in {"shorts", "full_sermon"}:
        raise ValueError("Unknown settings scope.")
    if not background_template:
        raise ValueError("Missing background template.")
    settings = update_project_setting(scope, "background_template", background_template, config=load_config())
    return {"ok": True, "settings": settings}


def update_project_metadata(payload: dict[str, Any]) -> dict[str, Any]:
    metadata = save_project_metadata(payload)
    return {"ok": True, "project_metadata": metadata}


def load_project_metadata(sermon: dict[str, Any] | None = None) -> dict[str, Any]:
    defaults = default_project_metadata(sermon or {})
    if not PROJECT_METADATA_PATH.exists():
        save_json(defaults, PROJECT_METADATA_PATH)
        return defaults
    data = load_json(PROJECT_METADATA_PATH)
    merged = {**defaults, **data}
    return normalize_project_metadata(merged)


def save_project_metadata(payload: dict[str, Any]) -> dict[str, Any]:
    current = load_project_metadata()
    next_value = normalize_project_metadata({**current, **payload})
    save_json(next_value, PROJECT_METADATA_PATH)
    return next_value


def default_project_metadata(sermon: dict[str, Any]) -> dict[str, Any]:
    return {
        "sermon_library_row": "",
        "sermon_doc_url": str(sermon.get("sermon_doc_url") or sermon.get("doc_url") or ""),
        "title": str(sermon.get("title") or ""),
        "passage": str(sermon.get("passage") or ""),
        "audio_url": "",
        "transcript_url": "",
        "youtube_url": "",
        "shorts_urls": [],
    }


def normalize_project_metadata(value: dict[str, Any]) -> dict[str, Any]:
    shorts_urls = value.get("shorts_urls", [])
    if isinstance(shorts_urls, str):
        shorts_urls = [line.strip() for line in shorts_urls.replace(",", "\n").splitlines() if line.strip()]
    elif isinstance(shorts_urls, list):
        shorts_urls = [str(item).strip() for item in shorts_urls if str(item).strip()]
    else:
        shorts_urls = []
    return {
        "sermon_library_row": str(value.get("sermon_library_row", "")).strip(),
        "sermon_doc_url": str(value.get("sermon_doc_url", "")).strip(),
        "title": str(value.get("title", "")).strip(),
        "passage": str(value.get("passage", "")).strip(),
        "audio_url": str(value.get("audio_url", "")).strip(),
        "transcript_url": str(value.get("transcript_url", "")).strip(),
        "youtube_url": str(value.get("youtube_url", "")).strip(),
        "shorts_urls": shorts_urls,
    }


def load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"Missing file: {path.relative_to(ROOT)}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"JSON file must contain an object: {path.relative_to(ROOT)}")
    return data


def save_json(data: dict[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def handle_upload(handler: DashboardHandler) -> dict[str, Any]:
    content_type = handler.headers.get("content-type", "")
    boundary_match = re.search(r"boundary=(?P<boundary>[^;]+)", content_type)
    if "multipart/form-data" not in content_type or not boundary_match:
        raise ValueError("Upload must use multipart/form-data.")

    length = int(handler.headers.get("content-length", "0"))
    raw = handler.rfile.read(length)
    fields, files = parse_multipart(raw, boundary_match.group("boundary").strip('"'))
    upload = files.get("audio")
    if not upload:
        raise ValueError("Missing audio file.")

    title = fields.get("title", "").strip() or Path(upload["filename"]).stem
    passage = fields.get("passage", "").strip() or "John 20:24-31"
    language = fields.get("language", "").strip() or "ko"
    clips = fields.get("clips", "").strip() or "5"

    input_dir = ROOT / "input"
    input_dir.mkdir(parents=True, exist_ok=True)
    filename = safe_filename(upload["filename"] or "sermon.mp3")
    audio_path = input_dir / filename
    audio_path.write_bytes(upload["content"])

    clear_project_outputs()
    command = [
        ".venv/bin/python",
        "src/main.py",
        "--audio",
        str(audio_path.relative_to(ROOT)),
        "--title",
        title,
        "--passage",
        passage,
        "--language",
        language,
        "--clips",
        clips,
    ]
    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=False, env=os.environ.copy())
    return {
        "ok": result.returncode == 0,
        "returncode": result.returncode,
        "audio_file": str(audio_path.relative_to(ROOT)),
        "stdout": result.stdout,
        "stderr": result.stderr,
    }


def parse_multipart(raw: bytes, boundary: str) -> tuple[dict[str, str], dict[str, dict[str, Any]]]:
    fields: dict[str, str] = {}
    files: dict[str, dict[str, Any]] = {}
    marker = b"--" + boundary.encode("utf-8")
    for part in raw.split(marker):
        part = part.strip(b"\r\n")
        if not part or part == b"--":
            continue
        headers_raw, _, body = part.partition(b"\r\n\r\n")
        if not headers_raw:
            continue
        headers = headers_raw.decode("utf-8", errors="replace").split("\r\n")
        disposition = next((line for line in headers if line.lower().startswith("content-disposition:")), "")
        name_match = re.search(r'name="([^"]+)"', disposition)
        if not name_match:
            continue
        name = name_match.group(1)
        filename_match = re.search(r'filename="([^"]*)"', disposition)
        body = body.removesuffix(b"\r\n")
        if filename_match:
            files[name] = {
                "filename": filename_match.group(1),
                "content": body,
            }
        else:
            fields[name] = body.decode("utf-8", errors="replace")
    return fields, files


def safe_filename(value: str) -> str:
    name = Path(value).name
    name = re.sub(r"[^a-zA-Z0-9._-]+", "-", name).strip("-")
    return name or "sermon.mp3"


def clear_project_outputs() -> None:
    for path in [
        OUTPUT_DIR / "transcript.json",
        OUTPUT_DIR / "transcript.txt",
        OUTPUT_DIR / "transcript_corrected.json",
        OUTPUT_DIR / "transcript_corrected.txt",
        OUTPUT_DIR / "clip_candidates.json",
        PROJECT_SETTINGS_PATH,
        PROJECT_METADATA_PATH,
    ]:
        if path.exists():
            path.unlink()
    for folder in ["captions", "subtitles", "backgrounds", "clips/audio", "shorts", "full_sermon"]:
        target = OUTPUT_DIR / folder
        if not target.exists():
            continue
        for child in target.iterdir():
            if child.is_file():
                child.unlink()


def main(open_browser: bool = False) -> None:
    load_dotenv(ROOT / ".env")
    port = int(os.getenv("SERMON_DASHBOARD_PORT", "8765"))
    url = f"http://127.0.0.1:{port}"
    server = ThreadingHTTPServer(("127.0.0.1", port), DashboardHandler)
    print(f"Sermon dashboard: {url}")
    if open_browser:
        threading.Timer(0.5, open_dashboard_url, args=(url,)).start()
    server.serve_forever()


def open_dashboard_url(url: str) -> None:
    commands = [
        ["powershell.exe", "-NoProfile", "-Command", f"Start-Process '{url}'"],
        ["cmd.exe", "/c", "start", "", url],
        ["xdg-open", url],
        ["open", url],
    ]
    for command in commands:
        if shutil.which(command[0]):
            subprocess.Popen(
                command,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return


if __name__ == "__main__":
    main()

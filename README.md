# Sermon Shorts Assistant

Local sermon post-production dashboard and CLI.

Current scope:

1. Take a local sermon audio file, or an existing timestamped transcript JSON.
2. Save `output/transcript.txt` and `output/transcript.json`.
3. Ask AI to find faithful sermon Short candidates.
4. Save `output/clip_candidates.json` for review.
5. Let a human review transcript segments, clips, captions, highlights, and renders in a local web dashboard.
6. Render approved Shorts with generated backgrounds and burned-in captions.

Audio uploads over 25 MB are automatically compressed for transcription when FFmpeg is installed.

## Web Dashboard

Start the local review dashboard:

```bash
./dashboard.sh
```

This starts the local server and opens the page automatically. If the browser does not open, visit:

```text
http://127.0.0.1:8765
```

Equivalent Python command:

```bash
python src/main.py --open-dashboard
```

The dashboard is a semi-automatic sermon editing control panel, not a full video editor. It edits the same files used by the CLI:

```text
output/transcript_corrected.json
output/clip_candidates.json
output/captions/{clip_id}.json
output/subtitles/{clip_id}.ass
output/shorts/{clip_id}_{slug}.mp4
```

Current dashboard features:

```text
Upload sermon audio/video to start a new project
Render full horizontal sermon video, thumbnail, SRT captions, and YouTube metadata
Review and edit transcript segments
Approve or reject Shorts candidates
Edit clip title, start/end time, and thumbnail caption
Preview rendered MP4, cut audio, and background image
Edit caption text, timing, highlight phrase, and highlight reason
Run targeted transcript correction, caption generation, audio cutting, background generation, and rendering
```

Template images are auto-discovered from common image files on disk:

```text
assets/templates/shorts/*
assets/templates/full_sermon/*
```
Supported formats include PNG, JPG, JPEG, WEBP, BMP, and GIF.

Uploading a new sermon writes the media file into `input/`, runs transcription and clip selection, and replaces the current single-project files under `output/`.

Dashboard render preserves manual caption edits. If you click `Generate Captions`, caption JSON is regenerated from the transcript and existing manual caption edits may be replaced.

## Sermon Library Update

After uploading the final full sermon video or Shorts to YouTube manually, paste the final URLs in the Full Sermon tab and click `Update Sermon Library`.

The dashboard saves those fields in:

```text
output/project_metadata.json
```

Required `.env` values:

```text
SERMON_LIBRARY_SPREADSHEET_ID=your-google-sheet-id
SERMON_LIBRARY_SHEET_NAME=Sermon Library
GOOGLE_APPLICATION_CREDENTIALS=/absolute/path/to/google-service-account.json
```

`SERMON_LIBRARY_SPREADSHEET_ID` may be either the raw spreadsheet ID or the full Google Sheets URL.

The Google service account must have edit access to the Sermon Library spreadsheet. The update writes only provided values:

```text
YouTube = full sermon URL
Shorts = one clickable link per line
Transcript = transcript URL
Audio = audio URL, if provided
Status = Published when YouTube or Shorts URLs exist, otherwise Processing
Last Updated = current timestamp, only if that column exists
```

YouTube, Shorts, Transcript, and Audio URLs are written as Google Sheets `HYPERLINK` formulas when they start with `http://` or `https://`.

Planned phases:

```text
Phase 1: human-controlled review UI
Phase 2: AI suggestions for titles, captions, highlights, summaries, thumbnails
Phase 3: mostly automatic draft generation with human approval
```

## Render Full Sermon

The full sermon path is separate from Shorts. It does not use clip approval or Shorts captions.

```bash
python src/main.py --render-full-sermon
```

Generated files:

```text
output/full_sermon/full_sermon.mp4
output/full_sermon/full_sermon_title_slide.png
output/full_sermon/full_sermon_thumbnail.png
output/full_sermon/full_sermon.srt
output/full_sermon/youtube_description.md
output/full_sermon/youtube_chapters.txt
```

Full sermon settings are in `config.yaml`:

```yaml
full_sermon:
  enabled: true
  width: 1920
  height: 1080
  output_dir: "output/full_sermon"
  burn_in_captions: false
  generate_srt: true
  generate_chapters: true
  generate_thumbnail: true
```

## Setup

```bash
cd sermon-shorts-assistant
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
```

Install FFmpeg if your sermon audio files are larger than 25 MB:

```bash
sudo apt install ffmpeg
```

Create a local `.env` file:

```bash
cp .env.example .env
```

Then edit `.env`:

```text
OPENAI_API_KEY=your-openai-api-key
```

`.env` is ignored by git.

## Run With Audio

```bash
python src/main.py \
  --audio input/sermon.mp3 \
  --title "Christ Our Mediator" \
  --passage "Hebrews 2:14-18" \
  --language ko \
  --clips 5
```

Generated files:

```text
output/transcript.txt
output/transcript.json
output/clip_candidates.json
```

## Run With An Existing Transcript

Use this when you already have a transcript JSON and want to test clip selection without retranscribing audio.

```bash
python src/main.py \
  --audio input/sermon.mp3 \
  --transcript-json output/transcript.json \
  --title "Christ Our Mediator" \
  --passage "Hebrews 2:14-18" \
  --language ko \
  --clips 5
```

A small sample transcript is included at `input/sample_transcript.json` for a quick smoke test:

```bash
python src/main.py \
  --audio input/sermon.mp3 \
  --transcript-json input/sample_transcript.json \
  --title "Christ Our Mediator" \
  --passage "Hebrews 2:14-18" \
  --language ko \
  --clips 2
```

Expected transcript JSON shape:

```json
{
  "audio_file": "input/sermon.mp3",
  "language": "ko",
  "duration_seconds": 3600,
  "text": "Full transcript text...",
  "segments": [
    {
      "id": 1,
      "start_time": "00:00:00.000",
      "end_time": "00:00:05.000",
      "start_seconds": 0,
      "end_seconds": 5,
      "text": "Segment text..."
    }
  ]
}
```

## `clip_candidates.json`

The output is designed for both human review and later automatic rendering.

```json
{
  "sermon": {
    "title": "Christ Our Mediator",
    "passage": "Hebrews 2:14-18",
    "language": "ko",
    "audio_file": "input/sermon.mp3",
    "church_name": "Light and Love Church"
  },
  "settings": {
    "short_length_min": 45,
    "short_length_max": 90
  },
  "clips": [
    {
      "id": "short_01",
      "title": "Why We Fear Death",
      "slug": "why-we-fear-death",
      "start_time": "00:08:14.000",
      "end_time": "00:09:23.000",
      "duration_seconds": 69,
      "hook": "We are not only afraid of dying...",
      "summary": "The preacher explains how fear of death reveals our need for Christ.",
      "reason": "This is a complete gospel-centered thought with emotional clarity.",
      "suggested_caption": "Christ entered death to free us from fear.",
      "render": {
        "approved": false,
        "background_image": "assets/background.png",
        "output_audio": "output/clips/audio/short_01.mp3",
        "output_video": "output/shorts/short_01_why-we-fear-death.mp4"
      }
    }
  ]
}
```

Review the candidates by editing `render.approved` to `true` later when audio cutting and MP4 rendering are added.

## Cut Approved Audio Clips

After reviewing `output/clip_candidates.json`, set the clips you want to use:

```json
"approved": true
```

Then run:

```bash
python src/main.py --cut-approved
```

Approved clips are written to:

```text
output/clips/audio/
```

## Generate Backgrounds For Approved Clips

After reviewing `output/clip_candidates.json`, generate one branded 1080x1920 PNG per approved clip:

```bash
python src/main.py --generate-backgrounds
```

Generated backgrounds are written to:

```text
output/backgrounds/
```

The command also updates each approved clip's `render.background_image` path.

Korean text rendering uses the bundled Noto Sans CJK Korean font files in `assets/fonts/`.

## Correct Transcript

Before generating large burned-in captions, correct obvious transcription errors:

```bash
python src/main.py --correct-transcript
```

This reads:

```text
output/transcript.json
```

And writes:

```text
output/transcript_corrected.json
output/transcript_corrected.txt
```

The correction step preserves each segment's `id`, `start_time`, `end_time`, `start_seconds`, and `end_seconds`. It only asks the model to correct obvious typos, Korean spacing, punctuation, Bible book names, church terms, and theological terms. Recurring terms can be added to:

```text
config/transcription_glossary.yaml
```

To correct only transcript segments used by approved Shorts, use the faster targeted command:

```bash
python src/main.py --correct-approved-transcript
```

This updates `output/transcript_corrected.json` and `output/transcript_corrected.txt` only for segments that overlap clips marked with `render.approved: true`.

## Generate Captions For Approved Clips

After approving clips and correcting the transcript, generate short caption chunks and styled ASS subtitles:

```bash
python src/main.py --generate-captions
```

The command prefers `output/transcript_corrected.json` when it exists, then falls back to `output/transcript.json`.

Caption JSON files are written to:

```text
output/captions/
```

Styled ASS subtitle files are written to:

```text
output/subtitles/
```

Caption style rules:

```text
1-2 lines per caption
about 10-14 Korean characters per line
large Korean font
white text, black outline, subtle shadow
center-lower position around y=1220
short fade in/out
0 or 1 contextual highlight phrase per caption
no automatic generic theology-word highlighting
```

Caption timing and highlight behavior are controlled in `config.yaml`:

```yaml
caption_style:
  max_chars_per_line_ko: 12
  max_lines: 2
  min_duration_seconds: 1.2
  max_duration_seconds: 3.2
  gap_close_threshold_seconds: 0.4
  fade_in_ms: 80
  fade_out_ms: 100
  highlight_color: "#FFC857"
  base_color: "#FFFFFF"
  outline_color: "#000000"
  highlight_mode: "contextual"
```

`highlight_mode: "contextual"` asks the model to choose an exact `highlight_text` substring for each caption when `OPENAI_API_KEY` is available. If no strong phrase exists, `highlight_text` stays blank. Captions are normalized so short gaps are closed and the final caption stays visible until near the clip end.

## Render Approved Shorts

After cutting approved audio clips and generating captions, render vertical MP4s with generated branded backgrounds and burned-in ASS subtitles:

```bash
python src/main.py --render-approved
```

Rendered videos are written to:

```text
output/shorts/
```

Current render pipeline:

```text
approved MP3 + generated background PNG + short caption JSON + styled ASS subtitles = vertical MP4
```

## Later FFmpeg Commands

Cut one approved audio clip:

```bash
ffmpeg -y \
  -i input/sermon.mp3 \
  -ss 00:08:14.000 \
  -to 00:09:23.000 \
  -c:a libmp3lame \
  -b:a 192k \
  output/clips/audio/short_01.mp3
```

Create a simple vertical Shorts MP4 from a background image and audio:

```bash
ffmpeg -y \
  -loop 1 \
  -i assets/background.png \
  -i output/clips/audio/short_01.mp3 \
  -vf "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,format=yuv420p" \
  -c:v libx264 \
  -preset medium \
  -tune stillimage \
  -c:a aac \
  -b:a 192k \
  -shortest \
  output/shorts/short_01_why-we-fear-death.mp4
```

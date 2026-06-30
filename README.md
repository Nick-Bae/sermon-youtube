# Sermon Shorts Assistant

Local CLI MVP for sermon post-production.

Current scope:

1. Take a local sermon audio file, or an existing timestamped transcript JSON.
2. Save `output/transcript.txt` and `output/transcript.json`.
3. Ask AI to find faithful sermon Short candidates.
4. Save `output/clip_candidates.json` for review and later MP4 rendering.

Video rendering, captions, YouTube upload, thumbnails, and web UI are intentionally out of scope for this first version.

Audio uploads over 25 MB are automatically compressed for transcription when FFmpeg is installed.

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

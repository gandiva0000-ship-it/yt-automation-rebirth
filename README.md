# Rebirth of Nalanda

Fully automated Hindi YouTube Shorts generation and publishing system dedicated to **Ancient Nalanda University**, Indian civilisation, lost knowledge, ancient scholars, manuscripts, and historical mysteries.

## Architecture

- **Topic Research (`agents/topic_researcher.py`):** 30-topic curated taxonomy + dynamic expansion, Wikipedia REST/Search grounding, separating verified evidence from legends, persisted in `storage/topic_history.json`.
- **Hindi Scriptwriting (`agents/scriptwriter.py`):** Gemini Free Tier (`gemini-3.8-flash` / `gemini-3.5-flash-lite`) writing <2s hooks, natural spoken documentary Hindi, and 9:16 visual prompts.
- **Modular Image Generation (`providers/image/providers.py`):** Cloudflare Workers AI (`flux-1-schnell`) → Pollinations → AI Horde → Wikimedia Commons archival fallback, normalized to 1080×1920.
- **Modular Hindi Voice (`providers/voice/providers.py`):** `edge-tts` (`hi-IN-MadhurNeural` + word boundaries) → Gemini TTS Free Tier (`gemini-3.8-flash-lite-tts`) → Piper TTS offline fallback, normalized to `-14 LUFS`.
- **Cinematic Motion & Assembly (`video/`):** FFmpeg 2× oversampled Ken Burns zoom/pan, `xfade` transitions, Devanagari `.ass` subtitles, copyright-safe ambient tanpura music, and Pillow cover thumbnails.
- **Quality Control Gate (`agents/qa_validator.py`):** Validates MP4 streams, 1080×1920 ratio, audio loudness, black frames, subtitles, thumbnail, metadata, citations, and duplicate checks before any upload.
- **YouTube Uploader & CI (`youtube/uploader.py`, `.github/workflows/`):** OAuth 2.0 resumable upload + daily 9:00 AM IST GitHub Actions (`30 3 * * *` UTC) and manual workflow dispatch.

## Quick Start

```powershell
.\.venv\Scripts\Activate.ps1
python main.py --check-env
pytest -v
python main.py --dry-run
```

See [docs/SETUP_GUIDE.md](docs/SETUP_GUIDE.md) for Google Cloud, OAuth 2.0, and GitHub Secrets configuration.

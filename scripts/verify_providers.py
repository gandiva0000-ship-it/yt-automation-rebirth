"""Phase 2 diagnostic script to verify free-tier providers, quotas, and local tools.

Never prints API keys, OAuth secrets, or tokens.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import edge_tts
import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env", override=False)

HEADERS = {
    "User-Agent": "RebirthOfNalanda/0.1 (https://github.com/gandiva0000-ship-it/yt-automation-rebirth; educational-bot)",
    "Accept": "application/json",
}


def check_env_presence() -> dict[str, bool]:
    keys = [
        "GEMINI_API_KEY",
        "CLOUDFLARE_ACCOUNT_ID",
        "CLOUDFLARE_API_TOKEN",
        "POLLINATIONS_API_KEY",
        "PIXABAY_API_KEY",
        "YOUTUBE_CLIENT_ID",
        "YOUTUBE_CLIENT_SECRET",
        "YOUTUBE_REFRESH_TOKEN",
    ]
    return {k: bool(os.getenv(k, "").strip()) for k in keys}


def check_wikipedia_and_commons() -> dict[str, object]:
    out: dict[str, object] = {}
    with httpx.Client(timeout=15.0, headers=HEADERS, follow_redirects=True) as client:
        r = client.get("https://en.wikipedia.org/api/rest_v1/page/summary/Nalanda_Mahavihara")
        out["wikipedia_status"] = r.status_code
        if r.status_code == 200:
            data = r.json()
            out["wikipedia_title"] = data.get("title")
            out["wikipedia_extract_chars"] = len(data.get("extract", ""))

        r2 = client.get(
            "https://commons.wikimedia.org/w/api.php",
            params={
                "action": "query",
                "generator": "search",
                "gsrsearch": "Nalanda ruins",
                "gsrnamespace": 6,
                "gsrlimit": 3,
                "prop": "imageinfo",
                "iiprop": "url|mime|extmetadata",
                "format": "json",
            },
        )
        out["commons_status"] = r2.status_code
        if r2.status_code == 200:
            pages = r2.json().get("query", {}).get("pages", {})
            out["commons_hits"] = len(pages)
    return out


def check_ai_horde() -> dict[str, object]:
    with httpx.Client(timeout=15.0, headers=HEADERS) as client:
        r = client.get("https://aihorde.net/api/v2/status/models?type=image")
        result: dict[str, object] = {"status": r.status_code}
        if r.status_code == 200:
            models = r.json()
            models_sorted = sorted(models, key=lambda m: m.get("count", 0), reverse=True)
            result["total_active_models"] = len(models)
            result["top_models"] = [
                {"name": m.get("name"), "workers": m.get("count"), "queued": m.get("queued")}
                for m in models_sorted[:8]
            ]
        return result


def check_pollinations() -> dict[str, object]:
    results: dict[str, object] = {}
    with httpx.Client(timeout=15.0, headers=HEADERS, follow_redirects=True) as client:
        for name, url in (
            (
                "legacy_image",
                "https://image.pollinations.ai/prompt/ancient%20indian%20university%20brick%20ruins?width=512&height=512&nologo=true",
            ),
            (
                "gen_api",
                "https://gen.pollinations.ai/image/ancient%20indian%20university?width=512&height=512",
            ),
        ):
            try:
                r = client.get(url)
                results[name] = {
                    "status": r.status_code,
                    "content_type": r.headers.get("content-type", ""),
                    "bytes": len(r.content) if r.status_code == 200 else 0,
                }
            except Exception as exc:
                results[name] = {"error": f"{type(exc).__name__}: {exc}"}
    return results


async def check_edge_tts() -> dict[str, object]:
    voice = os.getenv("EDGE_TTS_VOICE", "hi-IN-MadhurNeural")
    text = "प्राचीन नालंदा विश्वविद्यालय ज्ञान का महासागर था।"
    communicate = edge_tts.Communicate(
        text,
        voice,
        rate=os.getenv("EDGE_TTS_RATE", "-4%"),
        pitch=os.getenv("EDGE_TTS_PITCH", "-3Hz"),
        boundary="WordBoundary",
    )
    audio_bytes = bytearray()
    boundaries = 0
    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            audio_bytes.extend(chunk["data"])
        elif chunk["type"] in ("WordBoundary", "SentenceBoundary"):
            boundaries += 1
    return {
        "voice": voice,
        "audio_bytes": len(audio_bytes),
        "boundary_events": boundaries,
    }


def check_ffmpeg() -> dict[str, object]:
    ffmpeg = shutil.which(os.getenv("FFMPEG_BIN", "ffmpeg"))
    ffprobe = shutil.which(os.getenv("FFPROBE_BIN", "ffprobe"))
    out: dict[str, object] = {"ffmpeg_found": bool(ffmpeg), "ffprobe_found": bool(ffprobe)}
    if ffmpeg:
        proc = subprocess.run([ffmpeg, "-hide_banner", "-filters"], capture_output=True, text=True, check=False)
        filters = proc.stdout
        out["has_zoompan"] = " zoompan " in filters
        out["has_xfade"] = " xfade " in filters
        out["has_ass"] = " ass " in filters
        out["has_loudnorm"] = " loudnorm " in filters
        enc = subprocess.run([ffmpeg, "-hide_banner", "-encoders"], capture_output=True, text=True, check=False)
        out["has_libx264"] = "libx264" in enc.stdout
    return out


def main() -> int:
    report: dict[str, object] = {
        "env_keys_populated": check_env_presence(),
        "ffmpeg": check_ffmpeg(),
        "wikipedia_commons": check_wikipedia_and_commons(),
        "ai_horde": check_ai_horde(),
        "pollinations": check_pollinations(),
        "edge_tts": asyncio.run(check_edge_tts()),
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

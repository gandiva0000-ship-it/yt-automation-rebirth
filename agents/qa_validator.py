"""Pre-upload Quality Control Gate ensuring no incomplete or invalid video is ever uploaded."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from agents.schemas import QACheckItem, QAReport, ResearchBrief, VideoMetadata
from storage.history import PublishLedgerStore, TopicHistoryStore
from video.thumbnail import validate_thumbnail_image


class QAGateValidator:
    """Validates rendered MP4, audio presence, duration, subtitles, thumbnail, metadata, and dedup."""

    def __init__(self, ffmpeg_bin: str = "ffmpeg", ffprobe_bin: str = "ffprobe") -> None:
        self.ffmpeg_bin = ffmpeg_bin
        self.ffprobe_bin = ffprobe_bin

    def validate(
        self,
        *,
        video_path: Path,
        ass_path: Path,
        thumbnail_path: Path,
        brief: ResearchBrief,
        metadata: VideoMetadata,
        history: TopicHistoryStore,
        ledger: PublishLedgerStore,
        ist_date: str,
        expected_width: int = 1080,
        expected_height: int = 1920,
        min_duration_sec: float = 15.0,
        max_duration_sec: float = 180.0,
        check_dedup: bool = True,
    ) -> QAReport:
        checks: list[QACheckItem] = []
        width = 0
        height = 0
        duration = 0.0
        has_audio = False
        file_size = video_path.stat().st_size if video_path.exists() else 0

        # 1. File existence & size
        checks.append(
            QACheckItem(
                name="mp4_exists",
                passed=video_path.exists() and file_size > 100_000,
                detail=f"size={file_size} bytes",
            )
        )

        # 2. FFprobe stream inspection
        if video_path.exists():
            proc = subprocess.run(
                [
                    self.ffprobe_bin,
                    "-v",
                    "error",
                    "-show_streams",
                    "-show_format",
                    "-of",
                    "json",
                    str(video_path),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            if proc.returncode == 0:
                info = json.loads(proc.stdout)
                duration = float(info.get("format", {}).get("duration", 0.0) or 0.0)
                for s in info.get("streams", []):
                    if s.get("codec_type") == "video":
                        width = int(s.get("width", 0) or 0)
                        height = int(s.get("height", 0) or 0)
                    elif s.get("codec_type") == "audio":
                        has_audio = True

        checks.append(
            QACheckItem(
                name="aspect_ratio_9_16",
                passed=(width == expected_width and height == expected_height),
                detail=f"{width}x{height} (expected {expected_width}x{expected_height})",
            )
        )
        checks.append(
            QACheckItem(
                name="audio_stream_present",
                passed=has_audio,
                detail=f"has_audio={has_audio}",
            )
        )
        checks.append(
            QACheckItem(
                name="shorts_duration_valid",
                passed=(min_duration_sec <= duration <= max_duration_sec),
                detail=f"duration={duration:.2f}s (range {min_duration_sec}-{max_duration_sec}s)",
            )
        )

        # 3. Audio non-silence check & black-frame-only check
        if video_path.exists() and has_audio:
            vol = subprocess.run(
                [
                    self.ffmpeg_bin,
                    "-i",
                    str(video_path),
                    "-af",
                    "volumedetect",
                    "-vn",
                    "-f",
                    "null",
                    "-",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            m = re.search(r"mean_volume:\s*(-?[\d.]+)\s*dB", vol.stderr)
            mean_db = float(m.group(1)) if m else -99.0
            checks.append(
                QACheckItem(
                    name="audio_not_silent",
                    passed=mean_db > -45.0,
                    detail=f"mean_volume={mean_db:.1f} dB",
                )
            )

        if video_path.exists() and duration > 0:
            blk = subprocess.run(
                [
                    self.ffmpeg_bin,
                    "-i",
                    str(video_path),
                    "-vf",
                    "blackdetect=d=1.5:pix_th=0.10",
                    "-an",
                    "-f",
                    "null",
                    "-",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            has_long_black = "black_duration:" in blk.stderr
            checks.append(
                QACheckItem(
                    name="no_long_black_frames",
                    passed=not has_long_black,
                    detail="clean" if not has_long_black else "black segment >=1.5s detected",
                )
            )

        # 4. Subtitle presence
        ass_ok = ass_path.exists() and "Dialogue:" in ass_path.read_text(encoding="utf-8", errors="ignore")
        checks.append(
            QACheckItem(
                name="subtitles_present",
                passed=ass_ok,
                detail=str(ass_path),
            )
        )

        # 5. Thumbnail availability, 9:16 dimensions, <=50 MiB, Devanagari typography & topic relevance
        thumb_val = validate_thumbnail_image(
            thumbnail_path=thumbnail_path,
            headline_hindi=metadata.thumbnail_headline_hindi,
            topic_title=brief.topic_title,
            thumbnail_prompt_en=metadata.thumbnail_prompt_en,
            expected_width=expected_width,
            expected_height=expected_height,
        )
        checks.append(
            QACheckItem(
                name="thumbnail_valid",
                passed=thumb_val.valid,
                detail=(
                    f"{thumb_val.width}x{thumb_val.height}, size={thumb_val.file_size_bytes} bytes"
                    if thumb_val.valid
                    else "; ".join(thumb_val.reasons)
                ),
            )
        )

        # 6. Metadata completeness
        meta_ok = bool(
            metadata.hindi_title.strip()
            and metadata.hindi_description.strip()
            and len(metadata.tags) >= 5
            and len(metadata.hashtags) >= 3
        )
        checks.append(
            QACheckItem(
                name="metadata_complete",
                passed=meta_ok,
                detail=f"title_len={len(metadata.hindi_title)}, tags={len(metadata.tags)}",
            )
        )

        # 7. Historical grounding check
        grounded_ok = len(brief.verified_facts) >= 3 and all(
            f.source_url.startswith("http") for f in brief.verified_facts
        )
        checks.append(
            QACheckItem(
                name="historical_sources_grounded",
                passed=grounded_ok,
                detail=f"facts={len(brief.verified_facts)}",
            )
        )

        # 8. Duplicate topic / daily upload checks
        if check_dedup:
            dup_topic = history.is_duplicate(brief.topic_slug, brief.topic_title)
            already_today = ledger.has_published_for_date(ist_date)
            checks.append(
                QACheckItem(
                    name="topic_not_duplicate",
                    passed=not dup_topic,
                    detail=f"slug={brief.topic_slug}",
                )
            )
            checks.append(
                QACheckItem(
                    name="not_already_published_today",
                    passed=not already_today,
                    detail=f"ist_date={ist_date}",
                )
            )

        return QAReport(
            passed=all(c.passed for c in checks),
            checks=checks,
            duration_seconds=duration,
            width=width,
            height=height,
            has_audio=has_audio,
            file_size_bytes=file_size,
        )

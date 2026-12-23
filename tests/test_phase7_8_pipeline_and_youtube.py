"""Unit tests for Phase 7 & 8: YouTube uploader, pipeline orchestration, and GitHub workflows."""

from __future__ import annotations

import shutil
from io import BytesIO
from pathlib import Path
from unittest.mock import MagicMock

import yaml
from PIL import Image

from agents.schemas import (
    HindiScript,
    ResearchBrief,
    ResearchFact,
    SceneSpec,
    VideoMetadata,
)
from pipeline.runner import PipelineRunner
from providers.image.base import ImageGenResult, save_vertical_frame
from providers.image.providers import ImageProviderRouter
from providers.llm.base import LLMResponse
from providers.voice.base import SceneAudioResult
from providers.voice.providers import EdgeTTSProvider, VoiceoverRouter
from youtube.uploader import YouTubeUploader


class FakeLLM:
    def __init__(self, brief: ResearchBrief, script: HindiScript, meta: VideoMetadata) -> None:
        self._map = {
            "ResearchBrief": brief,
            "HindiScript": script,
            "VideoMetadata": meta,
        }

    def generate_structured(self, *, prompt, response_model, system_instruction="", cache_dir=None, temperature=0.4):
        return LLMResponse(data=self._map[response_model.__name__], model="fake-gemini")


class FakeImageProvider:
    name = "fake_image"

    def is_configured(self) -> bool:
        return True

    def generate(self, *, prompt, negative_prompt, width, height, output_path: Path):
        buf = BytesIO()
        Image.new("RGB", (540, 960), (150, 95, 50)).save(buf, format="PNG")
        w, h = save_vertical_frame(buf.getvalue(), output_path, width=width, height=height)
        return ImageGenResult(
            file_path=output_path,
            provider=self.name,
            width=w,
            height=h,
            license_note="test",
        )


def test_github_workflows_are_valid_yaml():
    root = Path(__file__).resolve().parent.parent
    daily = yaml.safe_load((root / ".github/workflows/daily_upload.yml").read_text(encoding="utf-8"))
    manual = yaml.safe_load((root / ".github/workflows/manual_run.yml").read_text(encoding="utf-8"))

    # PyYAML parses `on:` as boolean True if unquoted
    daily_on = daily.get("on") or daily.get(True)
    assert daily_on["schedule"][0]["cron"] == "30 3 * * *"
    assert "workflow_dispatch" in (manual.get("on") or manual.get(True))


def test_youtube_uploader_builds_resumable_private_payload(tmp_path: Path):
    mp4 = tmp_path / "short.mp4"
    mp4.write_bytes(b"0" * 2048)
    thumb = tmp_path / "thumb.jpg"
    thumb.write_bytes(b"1" * 2048)

    mock_service = MagicMock()
    insert_req = MagicMock()
    insert_req.next_chunk.return_value = (None, {"id": "yt_test_123"})
    mock_service.videos.return_value.insert.return_value = insert_req

    uploader = YouTubeUploader(client_id="cid", client_secret="csec", refresh_token="rtok")
    meta = VideoMetadata(
        hindi_title="नालंदा विश्वविद्यालय का रहस्य #Shorts",
        hindi_description="इतिहास की सच्ची कहानी।",
        tags=["Nalanda", "History", "Hindi", "Shorts", "India"],
        hashtags=["#Shorts", "#Nalanda", "#RebirthOfNalanda"],
        thumbnail_headline_hindi="नालंदा का रहस्य",
        thumbnail_prompt_en="Nalanda ruins",
    )
    res = uploader.upload_short(
        video_path=mp4,
        thumbnail_path=thumb,
        metadata=meta,
        privacy_status="private",
        youtube_service=mock_service,
    )
    assert res.video_id == "yt_test_123"
    assert res.privacy_status == "private"
    assert res.thumbnail_uploaded is True
    call_kwargs = mock_service.videos.return_value.insert.call_args.kwargs
    assert call_kwargs["body"]["status"]["privacyStatus"] == "private"
    assert call_kwargs["body"]["status"]["containsSyntheticMedia"] is True


def test_pipeline_runner_dry_run_end_to_end(tmp_path: Path, monkeypatch):
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        return

    from agents.topic_researcher import TopicResearchAgent
    from config.settings import load_settings

    settings = load_settings()
    settings = settings.model_copy(update={"root_dir": tmp_path})
    (tmp_path / "storage").mkdir()
    (tmp_path / "assets" / "music").mkdir(parents=True)

    brief = ResearchBrief(
        topic_slug="nalanda-dharmaganja-nine-story-library",
        topic_title="Dharmaganja: The Lost Libraries of Ancient Nalanda",
        pillar="Lost knowledge",
        summary_en="Nalanda housed Dharmaganja library.",
        verified_facts=[
            ResearchFact(
                statement=f"Verified historical fact {i}.",
                source_title="Nalanda mahavihara",
                source_url="https://en.wikipedia.org/wiki/Nalanda_mahavihara",
                evidence_type="textual",
            )
            for i in range(3)
        ],
        sources=["https://en.wikipedia.org/wiki/Nalanda_mahavihara"],
    )
    script = HindiScript(
        topic_slug="nalanda-dharmaganja-nine-story-library",
        hook_hindi="क्या नालंदा का पुस्तकालय सच में महीनों तक जलता रहा?",
        scenes=[
            SceneSpec(
                scene_number=i,
                narration_hindi=f"दृश्य {i} में प्राचीन नालंदा के ज्ञान की झलक दिखाई देती है।",
                subtitle_hindi=f"प्राचीन नालंदा दृश्य {i}",
                visual_prompt_en="Ancient Indian brick monastery",
                motion_type="slow_zoom_in",
                estimated_seconds=4.0,
            )
            for i in range(1, 6)
        ],
        ending_takeaway_hindi="ज्ञान को मिटाया नहीं जा सकता।",
        historical_notes_en="Grounded",
    )
    meta = VideoMetadata(
        hindi_title="नालंदा की खोई हुई लाइब्रेरी #Shorts",
        hindi_description="धर्मगंज पुस्तकालय का इतिहास।",
        tags=["Nalanda", "Dharmaganja", "History", "Hindi", "Shorts"],
        hashtags=["#Shorts", "#Nalanda", "#RebirthOfNalanda"],
        thumbnail_headline_hindi="खोई हुई लाइब्रेरी",
        thumbnail_prompt_en="Ancient library",
    )

    monkeypatch.setattr(
        TopicResearchAgent,
        "fetch_wikipedia_context",
        staticmethod(
            lambda q: [{"title": "Nalanda mahavihara", "url": "https://en.wikipedia.org/wiki/Nalanda_mahavihara", "extract": "Nalanda"}]
        ),
    )

    runner = PipelineRunner(
        settings,
        llm=FakeLLM(brief, script, meta),
        image_router=ImageProviderRouter([FakeImageProvider()]),
        voice_router=VoiceoverRouter([EdgeTTSProvider()]),
    )
    res = runner.run(dry_run=True, ist_date="2026-12-24")
    assert res.qa_report.passed
    assert res.video_path.exists()
    assert res.thumbnail_path.exists()
    assert res.upload_result is None
    # Dry-run must NOT mutate persistent publish ledger
    assert not runner.ledger.has_published_for_date("2026-12-24")

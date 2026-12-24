"""Unit tests for Phase 7 & 8: YouTube uploader, thumbnail regeneration, pipeline, and workflows."""

from __future__ import annotations

import shutil
from io import BytesIO
from pathlib import Path
from unittest.mock import MagicMock

import yaml
from googleapiclient.errors import HttpError
from PIL import Image, ImageDraw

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
from providers.voice.providers import EdgeTTSProvider, VoiceoverRouter
from scripts import generate_youtube_token
from youtube.uploader import YOUTUBE_SCOPES, YouTubeUploader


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
        img = Image.new("RGB", (540, 960), (150, 95, 50))
        draw = ImageDraw.Draw(img)
        draw.rectangle([(90, 180), (450, 780)], fill=(70, 42, 20))
        buf = BytesIO()
        img.save(buf, format="PNG")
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

    daily_on = daily.get("on") or daily.get(True)
    assert daily_on["schedule"][0]["cron"] == "30 3 * * *"
    assert "workflow_dispatch" in (manual.get("on") or manual.get(True))


def test_oauth_scopes_include_upload_and_readonly():
    assert "https://www.googleapis.com/auth/youtube.upload" in YOUTUBE_SCOPES
    assert "https://www.googleapis.com/auth/youtube.readonly" in YOUTUBE_SCOPES
    assert generate_youtube_token.SCOPES == YOUTUBE_SCOPES


def test_youtube_uploader_waits_for_processing_then_sets_thumbnail(tmp_path: Path):
    mp4 = tmp_path / "short.mp4"
    mp4.write_bytes(b"0" * 2048)
    thumb = tmp_path / "thumb.jpg"
    Image.new("RGB", (1080, 1920), (120, 80, 40)).save(thumb, format="JPEG")

    mock_service = MagicMock()
    insert_req = MagicMock()
    insert_req.next_chunk.return_value = (None, {"id": "yt_test_123"})
    mock_service.videos.return_value.insert.return_value = insert_req

    # First poll: processing, second poll: succeeded
    mock_service.videos.return_value.list.return_value.execute.side_effect = [
        {"items": [{"processingDetails": {"processingStatus": "processing"}}]},
        {"items": [{"processingDetails": {"processingStatus": "succeeded"}}]},
    ]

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
        poll_interval_sec=0.01,
    )
    assert res.video_id == "yt_test_123"
    assert res.privacy_status == "private"
    assert res.thumbnail_uploaded is True
    assert mock_service.videos.return_value.list.call_count == 2
    assert mock_service.thumbnails.return_value.set.called


def test_youtube_uploader_handles_403_and_processing_failure_without_failing_upload(tmp_path: Path):
    mp4 = tmp_path / "short.mp4"
    mp4.write_bytes(b"0" * 2048)
    thumb = tmp_path / "thumb.jpg"
    Image.new("RGB", (1080, 1920), (120, 80, 40)).save(thumb, format="JPEG")

    uploader = YouTubeUploader(client_id="cid", client_secret="csec", refresh_token="rtok")
    meta = VideoMetadata(
        hindi_title="नालंदा विश्वविद्यालय का रहस्य #Shorts",
        hindi_description="इतिहास की सच्ची कहानी।",
        tags=["Nalanda", "History", "Hindi", "Shorts", "India"],
        hashtags=["#Shorts", "#Nalanda", "#RebirthOfNalanda"],
        thumbnail_headline_hindi="नालंदा का रहस्य",
        thumbnail_prompt_en="Nalanda ruins",
    )

    # Case 1: processingStatus succeeded, but thumbnails.set returns 403 Forbidden
    mock_service = MagicMock()
    insert_req = MagicMock()
    insert_req.next_chunk.return_value = (None, {"id": "yt_403_case"})
    mock_service.videos.return_value.insert.return_value = insert_req
    mock_service.videos.return_value.list.return_value.execute.return_value = {
        "items": [{"processingDetails": {"processingStatus": "succeeded"}}]
    }
    resp_403 = MagicMock()
    resp_403.status = 403
    mock_service.thumbnails.return_value.set.return_value.execute.side_effect = HttpError(
        resp=resp_403, content=b"forbidden"
    )
    res1 = uploader.upload_short(
        video_path=mp4,
        thumbnail_path=thumb,
        metadata=meta,
        privacy_status="private",
        youtube_service=mock_service,
        poll_interval_sec=0.01,
    )
    assert res1.video_id == "yt_403_case"
    assert res1.thumbnail_uploaded is False
    assert "403" in res1.thumbnail_status_detail

    # Case 2: processingStatus failed
    mock_service2 = MagicMock()
    insert_req2 = MagicMock()
    insert_req2.next_chunk.return_value = (None, {"id": "yt_proc_fail"})
    mock_service2.videos.return_value.insert.return_value = insert_req2
    mock_service2.videos.return_value.list.return_value.execute.return_value = {
        "items": [{"processingDetails": {"processingStatus": "failed"}}]
    }
    res2 = uploader.upload_short(
        video_path=mp4,
        thumbnail_path=thumb,
        metadata=meta,
        privacy_status="private",
        youtube_service=mock_service2,
        poll_interval_sec=0.01,
    )
    assert res2.video_id == "yt_proc_fail"
    assert res2.thumbnail_uploaded is False
    assert not mock_service2.thumbnails.return_value.set.called


def test_pipeline_runner_dry_run_generates_independent_thumbnail_and_regenerates(tmp_path: Path, monkeypatch):
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        return

    from agents.topic_researcher import TopicResearchAgent
    from config.settings import load_settings

    settings = load_settings().model_copy(update={"root_dir": tmp_path})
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
        thumbnail_headline_hindi="धर्मगंज की खोई हुई लाइब्रेरी",
        thumbnail_prompt_en="Ancient Dharmaganja library at Nalanda with glowing oil lamps, 9:16 vertical cinematic",
    )

    monkeypatch.setattr(
        TopicResearchAgent,
        "fetch_wikipedia_context",
        staticmethod(
            lambda q: [{"title": "Nalanda mahavihara", "url": "https://en.wikipedia.org/wiki/Nalanda_mahavihara", "extract": "Nalanda"}]
        ),
    )

    class CountingRouter(ImageProviderRouter):
        def __init__(self) -> None:
            super().__init__([FakeImageProvider()])
            self.single_calls = 0

        def generate_single_image(self, **kwargs):
            self.single_calls += 1
            return super().generate_single_image(**kwargs)

    img_router = CountingRouter()
    runner = PipelineRunner(
        settings,
        llm=FakeLLM(brief, script, meta),
        image_router=img_router,
        voice_router=VoiceoverRouter([EdgeTTSProvider()]),
    )
    res = runner.run(dry_run=True, ist_date="2026-12-24")
    assert res.qa_report.passed
    assert res.video_path.exists()
    assert res.thumbnail_path.exists()
    # Independent raw thumbnail created separately from the 5 video scene images
    assert (tmp_path / "output" / "2026-12-24" / "thumbnail_raw.png").exists()
    assert img_router.single_calls >= 6
    assert res.upload_result is None
    assert not runner.ledger.has_published_for_date("2026-12-24")


def test_thumbnail_validation_triggers_regeneration(tmp_path: Path, monkeypatch):
    from agents.qa_validator import QAGateValidator
    from config.settings import load_settings
    from video import thumbnail as thumb_mod

    settings = load_settings().model_copy(update={"root_dir": tmp_path})
    (tmp_path / "storage").mkdir()
    (tmp_path / "assets" / "music").mkdir(parents=True)

    # Stub heavy stages so we exercise thumbnail regeneration deterministically
    brief = ResearchBrief(
        topic_slug="nalanda-dharmaganja-nine-story-library",
        topic_title="Dharmaganja: The Lost Libraries of Ancient Nalanda",
        pillar="Lost knowledge",
        summary_en="Nalanda housed Dharmaganja library.",
        verified_facts=[
            ResearchFact(
                statement=f"Fact {i}.",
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
        hook_hindi="क्या नालंदा का पुस्तकालय सच में जलता रहा?",
        scenes=[
            SceneSpec(
                scene_number=i,
                narration_hindi="नालंदा की कहानी।",
                subtitle_hindi="नालंदा",
                visual_prompt_en="Nalanda",
                estimated_seconds=4.0,
            )
            for i in range(1, 6)
        ],
        ending_takeaway_hindi="अद्भुत इतिहास।",
        historical_notes_en="ok",
    )
    meta = VideoMetadata(
        hindi_title="नालंदा की लाइब्रेरी #Shorts",
        hindi_description="इतिहास।",
        tags=["Nalanda", "History", "Hindi", "Shorts", "India"],
        hashtags=["#Shorts", "#Nalanda", "#RebirthOfNalanda"],
        thumbnail_headline_hindi="धर्मगंज की खोई लाइब्रेरी",
        thumbnail_prompt_en="Ancient Dharmaganja library at Nalanda",
    )

    from agents.schemas import GeneratedImage, QAReport, VoiceoverResult
    from agents.topic_researcher import TopicResearchAgent

    monkeypatch.setattr(TopicResearchAgent, "fetch_wikipedia_context", staticmethod(lambda q: [{"title": "Nalanda", "url": "https://en.wikipedia.org/wiki/Nalanda_mahavihara", "extract": "Nalanda"}]))

    class StubImgRouter(ImageProviderRouter):
        def __init__(self) -> None:
            super().__init__([FakeImageProvider()])
            self.thumb_calls = 0

        def generate_for_script(self, script, *, output_dir, width=1080, height=1920):
            return [
                GeneratedImage(scene_number=i, file_path=str(output_dir / f"s{i}.png"), provider="stub", width=1080, height=1920, license_note="t")
                for i in range(1, 6)
            ]

        def generate_single_image(self, **kwargs):
            self.thumb_calls += 1
            return super().generate_single_image(**kwargs)

    class StubVoiceRouter:
        def generate_for_script(self, script, *, output_dir):
            wav = output_dir / "n.wav"
            wav.parent.mkdir(parents=True, exist_ok=True)
            wav.write_bytes(b"RIFF")
            return VoiceoverResult(audio_path=str(wav), provider="stub", voice_id="v", duration_seconds=20.0), [4.0] * 5

    runner = PipelineRunner(
        settings,
        llm=FakeLLM(brief, script, meta),
        image_router=StubImgRouter(),
        voice_router=StubVoiceRouter(),
    )
    monkeypatch.setattr(runner.assembler, "assemble", lambda **kw: kw["output_mp4_path"])
    monkeypatch.setattr(runner.qa_validator, "validate", lambda **kw: QAReport(passed=True, checks=[], duration_seconds=20.0, width=1080, height=1920, has_audio=True, file_size_bytes=1234))

    orig_val = thumb_mod.validate_thumbnail_image
    attempts = {"count": 0}

    def flaky_validate(**kwargs):
        attempts["count"] += 1
        if attempts["count"] == 1:
            return thumb_mod.ThumbnailValidationResult(valid=False, reasons=["simulated first-pass defect"])
        return orig_val(**kwargs)

    monkeypatch.setattr("pipeline.runner.validate_thumbnail_image", flaky_validate)
    res = runner.run(dry_run=True, ist_date="2026-12-24")
    assert res.qa_report.passed
    assert attempts["count"] == 2
    assert runner.image_router.thumb_calls == 2

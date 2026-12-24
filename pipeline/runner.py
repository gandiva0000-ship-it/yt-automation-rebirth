"""End-to-end daily YouTube Shorts orchestration pipeline with stage caching and strict QA."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path

from agents.metadata import MetadataAgent
from agents.qa_validator import QAGateValidator
from agents.schemas import QAReport, TopicSeed
from agents.scriptwriter import HindiScriptwriterAgent
from agents.topic_researcher import TOPIC_CATALOG, TopicResearchAgent
from config.settings import Settings, load_settings
from providers.image.providers import ImageProviderRouter, build_default_image_router
from providers.llm.base import LLMProvider
from providers.llm.gemini_provider import GeminiLLMProvider
from providers.voice.providers import VoiceoverRouter, build_default_voice_router
from storage.history import PublishLedgerStore, TopicHistoryStore, current_ist_date
from video.assembler import VideoAssembler
from video.music import resolve_or_generate_bgm
from video.subtitles import generate_ass_subtitles
from video.thumbnail import generate_cover_thumbnail, validate_thumbnail_image
from youtube.uploader import YouTubeUploader, YouTubeUploadResult

logger = logging.getLogger(__name__)


@dataclass
class PipelineRunResult:
    ist_date: str
    topic_slug: str
    video_path: Path
    thumbnail_path: Path
    qa_report: QAReport
    upload_result: YouTubeUploadResult | None = None
    skipped_duplicate_today: bool = False


class PipelineRunner:
    """Runs the 7-stage Rebirth of Nalanda Shorts pipeline with strict QA and deduplication."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        llm: LLMProvider | None = None,
        image_router: ImageProviderRouter | None = None,
        voice_router: VoiceoverRouter | None = None,
        uploader: YouTubeUploader | None = None,
    ) -> None:
        self.settings = settings or load_settings()
        env = self.settings.env

        self.llm: LLMProvider = llm or GeminiLLMProvider(
            api_key=env.gemini_api_key,
            primary_model=env.gemini_model_primary,
            fallback_models=(env.gemini_model_fallback, "gemini-4-hydrogen"),
        )
        self.image_router: ImageProviderRouter = image_router or build_default_image_router(
            preferred_provider=env.image_provider,
            cloudflare_account_id=env.cloudflare_account_id,
            cloudflare_api_token=env.cloudflare_api_token,
            cloudflare_model=env.cloudflare_image_model,
            ai_horde_api_key=env.ai_horde_api_key,
            pollinations_api_key=env.pollinations_api_key,
        )
        self.voice_router: VoiceoverRouter = voice_router or build_default_voice_router(
            preferred_provider=env.tts_provider,
            edge_voice=env.edge_tts_voice,
            edge_rate=env.edge_tts_rate,
            edge_pitch=env.edge_tts_pitch,
            gemini_api_key=env.gemini_api_key,
            ffmpeg_bin=env.ffmpeg_bin,
            ffprobe_bin=env.ffprobe_bin,
        )
        self.uploader: YouTubeUploader = uploader or YouTubeUploader(
            client_id=env.youtube_client_id,
            client_secret=env.youtube_client_secret,
            refresh_token=env.youtube_refresh_token,
        )

        self.history = TopicHistoryStore(self.settings.storage_dir / "topic_history.json")
        self.ledger = PublishLedgerStore(self.settings.storage_dir / "publish_ledger.json")
        self.researcher = TopicResearchAgent(self.llm, self.history)
        self.scriptwriter = HindiScriptwriterAgent(self.llm)
        self.metadata_agent = MetadataAgent(self.llm)
        self.assembler = VideoAssembler(ffmpeg_bin=env.ffmpeg_bin)
        self.qa_validator = QAGateValidator(
            ffmpeg_bin=env.ffmpeg_bin,
            ffprobe_bin=env.ffprobe_bin,
        )

    @staticmethod
    def _find_seed_by_slug(slug: str) -> TopicSeed | None:
        norm = slug.strip().lower()
        for seed in TOPIC_CATALOG:
            if seed.slug.lower() == norm:
                return seed
        return None

    def run(
        self,
        *,
        dry_run: bool = True,
        privacy_status: str | None = None,
        topic_slug: str | None = None,
        ist_date: str | None = None,
    ) -> PipelineRunResult:
        run_date = ist_date or current_ist_date()
        run_dir = self.settings.output_dir / run_date
        cache_dir = run_dir / "cache"
        run_dir.mkdir(parents=True, exist_ok=True)

        if not dry_run and self.ledger.has_published_for_date(run_date):
            logger.info("Already published a Short for IST date %s; skipping to prevent duplicate.", run_date)
            return PipelineRunResult(
                ist_date=run_date,
                topic_slug="",
                video_path=run_dir / "final_short.mp4",
                thumbnail_path=run_dir / "thumbnail.jpg",
                qa_report=QAReport(passed=True, checks=[]),
                skipped_duplicate_today=True,
            )

        seed = self._find_seed_by_slug(topic_slug) if topic_slug else None
        logger.info("[1/7] Researching historical topic for %s...", run_date)
        brief = self.researcher.research(seed=seed, cache_dir=cache_dir)
        (run_dir / "research_brief.json").write_text(
            brief.model_dump_json(indent=2), encoding="utf-8"
        )

        logger.info("[2/7] Writing Hindi documentary script for '%s'...", brief.topic_slug)
        script = self.scriptwriter.write_script(brief, cache_dir=cache_dir)
        (run_dir / "script_hi.json").write_text(
            script.model_dump_json(indent=2), encoding="utf-8"
        )

        logger.info("[3/7] Generating %d vertical 9:16 scene visuals...", len(script.scenes))
        ch = self.settings.app.channel
        images = self.image_router.generate_for_script(
            script,
            output_dir=run_dir / "images",
            width=ch.width,
            height=ch.height,
        )

        logger.info("[4/7] Synthesizing Hindi male narration...")
        vo_res, scene_durations = self.voice_router.generate_for_script(
            script,
            output_dir=run_dir / "audio",
        )

        logger.info("[5/7] Generating Devanagari subtitles & ambient music...")
        ass_path = generate_ass_subtitles(
            script=script,
            word_timings=vo_res.word_timings,
            scene_durations=scene_durations,
            output_ass_path=run_dir / "subtitles.ass",
            width=ch.width,
            height=ch.height,
        )
        bgm_path = resolve_or_generate_bgm(
            music_dir=self.settings.assets_dir / "music",
            output_wav_path=run_dir / "audio" / "bgm_ambient.wav",
            duration_sec=vo_res.duration_seconds + 2.0,
        )

        logger.info("[6/7] Assembling final 1080x1920 MP4 & cover thumbnail...")
        final_mp4 = self.assembler.assemble(
            script=script,
            images=images,
            scene_durations=scene_durations,
            narration_wav=Path(vo_res.audio_path),
            bgm_path=bgm_path,
            ass_path=ass_path,
            output_mp4_path=run_dir / "final_short.mp4",
            work_dir=run_dir / "clips",
            width=ch.width,
            height=ch.height,
            fps=ch.fps,
        )

        metadata = self.metadata_agent.generate(
            brief=brief,
            script=script,
            category_id=ch.category_id,
            cache_dir=cache_dir,
        )
        (run_dir / "metadata.json").write_text(
            metadata.model_dump_json(indent=2), encoding="utf-8"
        )

        thumb_raw_path = run_dir / "thumbnail_raw.png"
        thumb_path = run_dir / "thumbnail.jpg"
        thumb_provider = "unknown"
        skip_thumb_providers: set[str] = set()

        for thumb_attempt in range(1, 3):
            raw_thumb = self.image_router.generate_single_image(
                prompt=metadata.thumbnail_prompt_en,
                negative_prompt=(
                    "modern objects, modern clothes, text, letters, watermark, signature, blurry, cartoon"
                ),
                output_path=thumb_raw_path,
                width=ch.width,
                height=ch.height,
                force_refresh=(thumb_attempt > 1),
                skip_providers=skip_thumb_providers if thumb_attempt > 1 else None,
            )
            thumb_provider = raw_thumb.provider
            generate_cover_thumbnail(
                base_image_path=Path(raw_thumb.file_path),
                headline_hindi=metadata.thumbnail_headline_hindi,
                output_jpg_path=thumb_path,
            )
            tval = validate_thumbnail_image(
                thumbnail_path=thumb_path,
                headline_hindi=metadata.thumbnail_headline_hindi,
                topic_title=brief.topic_title,
                thumbnail_prompt_en=metadata.thumbnail_prompt_en,
                expected_width=ch.width,
                expected_height=ch.height,
            )
            if tval.valid:
                break
            logger.warning(
                "Thumbnail validation failed (attempt %d/2): %s; regenerating...",
                thumb_attempt,
                "; ".join(tval.reasons),
            )
            if raw_thumb.provider not in ("cached", "unknown"):
                skip_thumb_providers.add(raw_thumb.provider)

        logger.info("[7/7] Running pre-upload Quality Control Gate...")
        qa_report = self.qa_validator.validate(
            video_path=final_mp4,
            ass_path=ass_path,
            thumbnail_path=thumb_path,
            brief=brief,
            metadata=metadata,
            history=self.history,
            ledger=self.ledger,
            ist_date=run_date,
            expected_width=ch.width,
            expected_height=ch.height,
            max_duration_sec=float(ch.youtube_max_seconds),
            check_dedup=not bool(topic_slug),
        )
        (run_dir / "qa_report.json").write_text(
            qa_report.model_dump_json(indent=2), encoding="utf-8"
        )

        if not qa_report.passed:
            failed = [f"{c.name}: {c.detail}" for c in qa_report.checks if not c.passed]
            raise RuntimeError(f"QA Gate failed; upload aborted. Failures: {failed}")

        upload_result: YouTubeUploadResult | None = None
        if not dry_run:
            target_privacy = (
                privacy_status
                or self.settings.env.youtube_privacy_status
                or self.settings.app.publishing.default_privacy_status
            )
            logger.info("Uploading Short to YouTube (privacy=%s)...", target_privacy)
            upload_result = self.uploader.upload_short(
                video_path=final_mp4,
                thumbnail_path=thumb_path,
                metadata=metadata,
                privacy_status=target_privacy,
                contains_synthetic_media=self.settings.app.publishing.contains_synthetic_media,
            )
            self.history.record_topic(
                slug=brief.topic_slug,
                title=brief.topic_title,
                pillar=brief.pillar,
                ist_date=run_date,
                sources=brief.sources,
            )
            self.ledger.record_upload(
                ist_date=run_date,
                topic_slug=brief.topic_slug,
                hindi_title=metadata.hindi_title,
                video_id=upload_result.video_id,
                privacy_status=upload_result.privacy_status,
            )

        summary = {
            "ist_date": run_date,
            "topic_slug": brief.topic_slug,
            "hindi_title": metadata.hindi_title,
            "duration_seconds": qa_report.duration_seconds,
            "thumbnail_provider": thumb_provider,
            "qa_passed": qa_report.passed,
            "dry_run": dry_run,
            "youtube_video_id": upload_result.video_id if upload_result else None,
            "youtube_privacy": upload_result.privacy_status if upload_result else None,
            "thumbnail_uploaded": upload_result.thumbnail_uploaded if upload_result else None,
        }
        (run_dir / "run_summary.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return PipelineRunResult(
            ist_date=run_date,
            topic_slug=brief.topic_slug,
            video_path=final_mp4,
            thumbnail_path=thumb_path,
            qa_report=qa_report,
            upload_result=upload_result,
        )

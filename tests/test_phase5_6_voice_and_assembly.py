"""Integration tests for Phase 5 & 6: Hindi voiceover, ASS subtitles, music, video assembly, thumbnail, and QA."""

from __future__ import annotations

import shutil
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw

from agents.qa_validator import QAGateValidator
from agents.schemas import (
    GeneratedImage,
    HindiScript,
    ResearchBrief,
    ResearchFact,
    SceneSpec,
    VideoMetadata,
)
from providers.image.base import save_vertical_frame
from providers.voice.providers import EdgeTTSProvider, VoiceoverRouter
from storage.history import PublishLedgerStore, TopicHistoryStore
from video.assembler import VideoAssembler
from video.music import resolve_or_generate_bgm
from video.subtitles import generate_ass_subtitles
from video.thumbnail import generate_cover_thumbnail, validate_thumbnail_image


def _make_sample_png(path: Path, color: tuple[int, int, int]) -> Path:
    img = Image.new("RGB", (1080, 1920), color)
    draw = ImageDraw.Draw(img)
    # Add geometric historical arch pattern for realistic contrast/stddev
    draw.rectangle([(180, 350), (900, 1550)], fill=(color[0] // 2, color[1] // 2, color[2] // 2))
    buf = BytesIO()
    img.save(buf, format="PNG")
    save_vertical_frame(buf.getvalue(), path, width=1080, height=1920)
    return path


def test_full_local_voice_assembly_and_qa(tmp_path: Path):
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        return

    script = HindiScript(
        topic_slug="nalanda-qa-test",
        hook_hindi="क्या प्राचीन नालंदा दुनिया का पहला आवासीय विश्वविद्यालय था?",
        scenes=[
            SceneSpec(
                scene_number=1,
                narration_hindi="क्या प्राचीन नालंदा दुनिया का पहला बड़ा आवासीय विश्वविद्यालय था?",
                subtitle_hindi="प्राचीन नालंदा विश्वविद्यालय",
                visual_prompt_en="Nalanda courtyard",
                motion_type="slow_zoom_in",
                estimated_seconds=6.0,
            ),
            SceneSpec(
                scene_number=2,
                narration_hindi="सातवीं सदी में ह्वेनसांग ने यहाँ के विशाल पुस्तकालय का वर्णन किया था।",
                subtitle_hindi="ह्वेनसांग और धर्मगंज पुस्तकालय",
                visual_prompt_en="Ancient palm-leaf manuscripts",
                motion_type="pan_left_to_right",
                estimated_seconds=6.0,
            ),
            SceneSpec(
                scene_number=3,
                narration_hindi="यहाँ प्रवेश के लिए द्वारपाल कठिन मौखिक प्रश्न पूछते थे।",
                subtitle_hindi="प्रवेश की कठिन परीक्षा",
                visual_prompt_en="Scholars debating at brick gate",
                motion_type="slow_zoom_out",
                estimated_seconds=6.0,
            ),
            SceneSpec(
                scene_number=4,
                narration_hindi="एशिया भर से विद्यार्थी गणित, खगोल और दर्शन पढ़ने आते थे।",
                subtitle_hindi="एशिया भर से विद्यार्थी",
                visual_prompt_en="Monks studying astronomy",
                motion_type="tilt_up",
                estimated_seconds=6.0,
            ),
            SceneSpec(
                scene_number=5,
                narration_hindi="आज भी नालंदा के खंडहर भारत की गौरवशाली ज्ञान परंपरा की याद दिलाते हैं।",
                subtitle_hindi="भारत की गौरवशाली परंपरा",
                visual_prompt_en="Nalanda ruins at golden hour",
                motion_type="slow_zoom_in",
                estimated_seconds=6.0,
            ),
        ],
        ending_takeaway_hindi="नालंदा की कहानी हमेशा प्रेरित करती है।",
        historical_notes_en="Test grounded script",
    )

    vo_router = VoiceoverRouter([EdgeTTSProvider()])
    vo_res, scene_durations = vo_router.generate_for_script(script, output_dir=tmp_path / "audio")
    assert Path(vo_res.audio_path).exists()
    assert len(scene_durations) == 5
    assert vo_res.duration_seconds > 15.0

    colors = [(160, 90, 45), (120, 75, 40), (145, 95, 55), (110, 65, 35), (170, 110, 60)]
    images: list[GeneratedImage] = []
    for idx, col in enumerate(colors, start=1):
        p = _make_sample_png(tmp_path / f"scene_{idx:02d}.png", col)
        images.append(
            GeneratedImage(
                scene_number=idx,
                file_path=str(p),
                provider="test",
                width=1080,
                height=1920,
            )
        )

    ass_path = generate_ass_subtitles(
        script=script,
        word_timings=vo_res.word_timings,
        scene_durations=scene_durations,
        output_ass_path=tmp_path / "subtitles.ass",
    )
    assert ass_path.exists()

    bgm_path = resolve_or_generate_bgm(
        music_dir=tmp_path / "music",
        output_wav_path=tmp_path / "bgm.wav",
        duration_sec=vo_res.duration_seconds + 2.0,
    )
    assert bgm_path.exists()

    final_mp4 = VideoAssembler().assemble(
        script=script,
        images=images,
        scene_durations=scene_durations,
        narration_wav=Path(vo_res.audio_path),
        bgm_path=bgm_path,
        ass_path=ass_path,
        output_mp4_path=tmp_path / "final_short.mp4",
        work_dir=tmp_path / "clips",
    )
    assert final_mp4.exists()

    thumb_path = generate_cover_thumbnail(
        base_image_path=Path(images[0].file_path),
        headline_hindi="नालंदा का रहस्य",
        output_jpg_path=tmp_path / "thumbnail.jpg",
    )
    assert thumb_path.exists()

    brief = ResearchBrief(
        topic_slug="nalanda-qa-test",
        topic_title="Nalanda QA Test",
        pillar="Ancient Nalanda",
        summary_en="Summary",
        verified_facts=[
            ResearchFact(
                statement=f"Fact {i}",
                source_title="Wikipedia",
                source_url="https://en.wikipedia.org/wiki/Nalanda_mahavihara",
                evidence_type="historical_consensus",
            )
            for i in range(3)
        ],
        sources=["https://en.wikipedia.org/wiki/Nalanda_mahavihara"],
    )
    meta = VideoMetadata(
        hindi_title="प्राचीन नालंदा का रहस्य #Shorts",
        hindi_description="नालंदा विश्वविद्यालय का इतिहास।",
        tags=["Nalanda", "History", "Hindi", "Shorts", "AncientIndia"],
        hashtags=["#Shorts", "#Nalanda", "#RebirthOfNalanda"],
        thumbnail_headline_hindi="नालंदा का अनसुना रहस्य",
        thumbnail_prompt_en="Nalanda mahavihara brick courtyard at sunrise, central composition",
    )

    tval = validate_thumbnail_image(
        thumbnail_path=thumb_path,
        headline_hindi=meta.thumbnail_headline_hindi,
        topic_title=brief.topic_title,
        thumbnail_prompt_en=meta.thumbnail_prompt_en,
    )
    assert tval.valid, f"Thumbnail validation failed: {tval.reasons}"

    bad_flat = tmp_path / "flat.jpg"
    Image.new("RGB", (1080, 1920), (20, 20, 20)).save(bad_flat, format="JPEG")
    bad_val = validate_thumbnail_image(
        thumbnail_path=bad_flat,
        headline_hindi="English Only",
        topic_title="Nalanda QA Test",
        thumbnail_prompt_en="Unrelated futuristic spaceship",
    )
    assert not bad_val.valid and len(bad_val.reasons) >= 3

    qa = QAGateValidator().validate(
        video_path=final_mp4,
        ass_path=ass_path,
        thumbnail_path=thumb_path,
        brief=brief,
        metadata=meta,
        history=TopicHistoryStore(tmp_path / "history.json"),
        ledger=PublishLedgerStore(tmp_path / "ledger.json"),
        ist_date="2026-12-24",
    )
    assert qa.passed, f"QA failed: {qa.checks}"
    assert qa.width == 1080 and qa.height == 1920 and qa.has_audio

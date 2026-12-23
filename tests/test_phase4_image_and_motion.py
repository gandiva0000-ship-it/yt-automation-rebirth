"""Unit & FFmpeg integration tests for Phase 4: image normalization, provider router, and motion engine."""

from __future__ import annotations

import shutil
import subprocess
from io import BytesIO
from pathlib import Path

from PIL import Image

from agents.schemas import HindiScript, SceneSpec
from providers.image.base import ImageGenResult, save_vertical_frame
from providers.image.providers import ImageProviderRouter
from video.motion import CinematicMotionEngine, build_motion_filter


def _make_png_bytes(width: int, height: int, color: tuple[int, int, int]) -> bytes:
    buf = BytesIO()
    Image.new("RGB", (width, height), color).save(buf, format="PNG")
    return buf.getvalue()


class FailingProvider:
    name = "failing"

    def is_configured(self) -> bool:
        return True

    def generate(self, **kwargs):
        raise RuntimeError("Simulated outage")


class StubSuccessProvider:
    name = "stub_success"

    def is_configured(self) -> bool:
        return True

    def generate(self, *, prompt, negative_prompt, width, height, output_path: Path):
        raw = _make_png_bytes(600, 600, (140, 82, 45))
        w, h = save_vertical_frame(raw, output_path, width=width, height=height)
        return ImageGenResult(
            file_path=output_path,
            provider=self.name,
            width=w,
            height=h,
            license_note="test",
        )


def test_save_vertical_frame_resizes_to_1080x1920(tmp_path: Path):
    out = tmp_path / "frame.png"
    w, h = save_vertical_frame(_make_png_bytes(1600, 900, (100, 60, 30)), out)
    assert (w, h) == (1080, 1920)
    with Image.open(out) as img:
        assert img.size == (1080, 1920)


def test_image_router_falls_back_on_error(tmp_path: Path):
    script = HindiScript(
        topic_slug="test-slug",
        hook_hindi="हुक",
        scenes=[
            SceneSpec(
                scene_number=i,
                narration_hindi="वाक्य।",
                subtitle_hindi="वाक्य",
                visual_prompt_en="Ancient Nalanda brick library",
                motion_type="slow_zoom_in",
                estimated_seconds=6.0,
            )
            for i in range(1, 6)
        ],
        ending_takeaway_hindi="निष्कर्ष।",
        historical_notes_en="ok",
    )
    router = ImageProviderRouter([FailingProvider(), StubSuccessProvider()])
    images = router.generate_for_script(script, output_dir=tmp_path / "images")
    assert len(images) == 5
    assert all(img.provider == "stub_success" and img.width == 1080 and img.height == 1920 for img in images)


def test_motion_engine_renders_valid_9_16_clip(tmp_path: Path):
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        return
    img_path = tmp_path / "scene_01.png"
    save_vertical_frame(_make_png_bytes(1080, 1920, (160, 95, 50)), img_path)

    engine = CinematicMotionEngine()
    clip = engine.render_scene_clip(
        image_path=img_path,
        output_clip_path=tmp_path / "clip_01.mp4",
        duration_sec=2.0,
        motion_type="pan_left_to_right",
    )
    assert clip.exists() and clip.stat().st_size > 5_000
    assert "zoompan=" in build_motion_filter("tilt_up", duration_sec=2.0)

    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(clip)],
        capture_output=True,
        text=True,
        check=True,
    )
    assert probe.stdout.strip() == "1080,1920"

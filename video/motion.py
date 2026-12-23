"""Cinematic Motion Engine: converts still historical images into smooth 9:16 motion clips."""

from __future__ import annotations

import subprocess
from pathlib import Path

from agents.schemas import MotionType


def build_motion_filter(
    motion_type: MotionType,
    *,
    duration_sec: float,
    width: int = 1080,
    height: int = 1920,
    fps: int = 30,
) -> str:
    """Build an FFmpeg filtergraph with 2x oversampling to eliminate Ken Burns jitter."""
    total_frames = max(int(round(duration_sec * fps)), fps)
    den = max(total_frames - 1, 1)

    if motion_type == "slow_zoom_in":
        z_expr = f"1.0+0.12*(on/{den})"
        x_expr = "iw/2-(iw/zoom/2)"
        y_expr = "ih/2-(ih/zoom/2)"
    elif motion_type == "slow_zoom_out":
        z_expr = f"1.12-0.12*(on/{den})"
        x_expr = "iw/2-(iw/zoom/2)"
        y_expr = "ih/2-(ih/zoom/2)"
    elif motion_type == "pan_left_to_right":
        z_expr = "1.12"
        x_expr = f"(iw-iw/zoom)*(on/{den})"
        y_expr = "ih/2-(ih/zoom/2)"
    elif motion_type == "pan_right_to_left":
        z_expr = "1.12"
        x_expr = f"(iw-iw/zoom)*(1-on/{den})"
        y_expr = "ih/2-(ih/zoom/2)"
    elif motion_type == "tilt_up":
        z_expr = "1.12"
        x_expr = "iw/2-(iw/zoom/2)"
        y_expr = f"(ih-ih/zoom)*(1-on/{den})"
    else:  # tilt_down
        z_expr = "1.12"
        x_expr = "iw/2-(iw/zoom/2)"
        y_expr = f"(ih-ih/zoom)*(on/{den})"

    hi_w, hi_h = width * 2, height * 2
    return (
        f"scale={hi_w}:{hi_h}:flags=lanczos,"
        f"zoompan=z='{z_expr}':x='{x_expr}':y='{y_expr}':d={total_frames}:s={width}x{height}:fps={fps},"
        f"vignette=PI/6,"
        f"format=yuv420p"
    )


class CinematicMotionEngine:
    """Renders individual animated scene clips from static PNG frames via FFmpeg."""

    def __init__(self, ffmpeg_bin: str = "ffmpeg") -> None:
        self.ffmpeg_bin = ffmpeg_bin

    def render_scene_clip(
        self,
        *,
        image_path: Path,
        output_clip_path: Path,
        duration_sec: float,
        motion_type: MotionType,
        width: int = 1080,
        height: int = 1920,
        fps: int = 30,
    ) -> Path:
        if output_clip_path.exists() and output_clip_path.stat().st_size > 10_000:
            return output_clip_path

        output_clip_path.parent.mkdir(parents=True, exist_ok=True)
        vf = build_motion_filter(
            motion_type,
            duration_sec=duration_sec,
            width=width,
            height=height,
            fps=fps,
        )
        cmd = [
            self.ffmpeg_bin,
            "-y",
            "-loop",
            "1",
            "-i",
            str(image_path),
            "-vf",
            vf,
            "-t",
            f"{duration_sec:.3f}",
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            "-an",
            str(output_clip_path),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise RuntimeError(f"FFmpeg motion render failed: {proc.stderr[-600:]}")
        return output_clip_path

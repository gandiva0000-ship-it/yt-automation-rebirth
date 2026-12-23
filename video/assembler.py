"""Final FFmpeg Video Assembly Engine combining motion clips, transitions, narration, BGM, and subtitles."""

from __future__ import annotations

import subprocess
from pathlib import Path

from agents.schemas import GeneratedImage, HindiScript
from video.motion import CinematicMotionEngine


def _escape_ffmpeg_filter_path(path: Path) -> str:
    # Escape backslashes and colons for FFmpeg `ass=` filter on Windows & Linux
    posix = path.resolve().as_posix()
    return posix.replace(":", r"\:")


class VideoAssembler:
    """Combines scene motion clips, xfade transitions, ducked BGM, and burned-in Hindi subtitles."""

    def __init__(self, ffmpeg_bin: str = "ffmpeg") -> None:
        self.ffmpeg_bin = ffmpeg_bin
        self.motion_engine = CinematicMotionEngine(ffmpeg_bin=ffmpeg_bin)

    def assemble(
        self,
        *,
        script: HindiScript,
        images: list[GeneratedImage],
        scene_durations: list[float],
        narration_wav: Path,
        bgm_path: Path,
        ass_path: Path,
        output_mp4_path: Path,
        work_dir: Path,
        width: int = 1080,
        height: int = 1920,
        fps: int = 30,
        fade_sec: float = 0.35,
    ) -> Path:
        if len(images) != len(script.scenes) or len(scene_durations) != len(script.scenes):
            raise ValueError("Scene count mismatch between script, images, and durations.")

        work_dir.mkdir(parents=True, exist_ok=True)
        output_mp4_path.parent.mkdir(parents=True, exist_ok=True)

        clips: list[Path] = []
        render_durations: list[float] = []
        for idx, (scene, img, dur) in enumerate(zip(script.scenes, images, scene_durations)):
            # Extend intermediate clips slightly so xfade overlap keeps exact total narration sync
            overlap_pad = fade_sec if idx < len(script.scenes) - 1 else 0.0
            clip_dur = max(dur + overlap_pad, 1.5)
            render_durations.append(clip_dur)
            clip_path = work_dir / f"clip_{scene.scene_number:02d}.mp4"
            self.motion_engine.render_scene_clip(
                image_path=Path(img.file_path),
                output_clip_path=clip_path,
                duration_sec=clip_dur,
                motion_type=scene.motion_type,
                width=width,
                height=height,
                fps=fps,
            )
            clips.append(clip_path)

        # Build FFmpeg filter_complex with chained xfade + ass subtitles + ducked BGM mix
        cmd: list[str] = [self.ffmpeg_bin, "-y"]
        for c in clips:
            cmd.extend(["-i", str(c)])
        audio_narration_idx = len(clips)
        audio_bgm_idx = len(clips) + 1
        cmd.extend(["-i", str(narration_wav)])
        cmd.extend(["-stream_loop", "-1", "-i", str(bgm_path)])

        filter_parts: list[str] = []
        if len(clips) == 1:
            last_v = "[0:v]"
        else:
            prev_label = "[0:v]"
            offset = render_durations[0] - fade_sec
            for idx in range(1, len(clips)):
                out_label = f"[v{idx}]"
                filter_parts.append(
                    f"{prev_label}[{idx}:v]xfade=transition=fade:duration={fade_sec:.3f}:offset={max(offset, 0.1):.3f}{out_label}"
                )
                prev_label = out_label
                offset += render_durations[idx] - fade_sec
            last_v = prev_label

        ass_escaped = _escape_ffmpeg_filter_path(ass_path)
        filter_parts.append(f"{last_v}ass='{ass_escaped}'[vout]")

        total_audio_dur = sum(scene_durations)
        filter_parts.append(
            f"[{audio_narration_idx}:a]aresample=48000,volume=1.0[narr];"
            f"[{audio_bgm_idx}:a]aresample=48000,atrim=0:{total_audio_dur:.3f},volume=0.14,"
            f"afade=t=out:st={max(total_audio_dur - 1.5, 0.0):.3f}:d=1.5[bgm];"
            f"[narr][bgm]amix=inputs=2:duration=first:dropout_transition=2[aout]"
        )

        cmd.extend(
            [
                "-filter_complex",
                ";".join(filter_parts),
                "-map",
                "[vout]",
                "-map",
                "[aout]",
                "-c:v",
                "libx264",
                "-preset",
                "medium",
                "-crf",
                "19",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-movflags",
                "+faststart",
                "-shortest",
                str(output_mp4_path),
            ]
        )

        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise RuntimeError(f"FFmpeg assembly failed: {proc.stderr[-900:]}")
        return output_mp4_path

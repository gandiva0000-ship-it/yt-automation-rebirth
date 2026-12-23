"""Abstract voice synthesis protocol and audio inspection helpers."""

from __future__ import annotations

import subprocess
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from agents.schemas import WordTiming


@dataclass
class SceneAudioResult:
    scene_number: int
    audio_path: Path
    duration_seconds: float
    provider: str
    voice_id: str
    word_timings: list[WordTiming]


class TTSProvider(Protocol):
    name: str
    voice_id: str

    def is_configured(self) -> bool: ...

    def synthesize_scene(
        self,
        *,
        scene_number: int,
        text: str,
        output_wav_path: Path,
    ) -> SceneAudioResult: ...


def measure_audio_duration(path: Path, ffprobe_bin: str = "ffprobe") -> float:
    if path.suffix.lower() == ".wav":
        try:
            with wave.open(str(path), "rb") as wf:
                frames = wf.getnframes()
                rate = wf.getframerate()
                if rate > 0:
                    return frames / float(rate)
        except wave.Error:
            pass

    proc = subprocess.run(
        [
            ffprobe_bin,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return float(proc.stdout.strip())


def convert_to_standard_wav(
    src_path: Path,
    dst_wav_path: Path,
    *,
    ffmpeg_bin: str = "ffmpeg",
) -> Path:
    dst_wav_path.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [
            ffmpeg_bin,
            "-y",
            "-i",
            str(src_path),
            "-ar",
            "48000",
            "-ac",
            "2",
            "-c:a",
            "pcm_s16le",
            str(dst_wav_path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg WAV conversion failed: {proc.stderr[-500:]}")
    return dst_wav_path

"""Copyright-safe background music selector with procedural ambient tanpura fallback."""

from __future__ import annotations

import math
import struct
import wave
from pathlib import Path


def resolve_or_generate_bgm(
    *,
    music_dir: Path,
    output_wav_path: Path,
    duration_sec: float,
) -> Path:
    """Use any user-supplied track in assets/music/ or synthesize a copyright-free ambient drone."""
    for ext in ("*.wav", "*.mp3", "*.m4a", "*.aac"):
        tracks = sorted(music_dir.glob(ext))
        if tracks:
            return tracks[0]

    # Synthesize warm copyright-free D-tanpura / meditative historical documentary drone
    sample_rate = 48000
    total_samples = max(int(duration_sec * sample_rate), sample_rate)
    output_wav_path.parent.mkdir(parents=True, exist_ok=True)

    # Fundamental D2 (73.42 Hz), A2 (110.0 Hz), D3 (146.83 Hz), F#3 subtle shimmer
    freqs = (73.42, 110.0, 146.83, 220.0)
    amps = (0.30, 0.25, 0.22, 0.10)

    with wave.open(str(output_wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)

        chunk_size = 4800
        for start in range(0, total_samples, chunk_size):
            end = min(start + chunk_size, total_samples)
            frames = bytearray()
            for i in range(start, end):
                t = i / sample_rate
                env = 1.0
                if t < 1.2:
                    env = t / 1.2
                elif t > duration_sec - 1.5:
                    env = max(0.0, (duration_sec - t) / 1.5)
                lfo = 0.82 + 0.18 * math.sin(2.0 * math.pi * 0.14 * t)
                val = sum(
                    a * math.sin(2.0 * math.pi * f * t)
                    for f, a in zip(freqs, amps)
                )
                left = int(max(-1.0, min(1.0, val * env * lfo * 0.35)) * 32767)
                right = int(max(-1.0, min(1.0, val * env * (1.05 - 0.1 * lfo) * 0.35)) * 32767)
                frames.extend(struct.pack("<hh", left, right))
            wf.writeframes(bytes(frames))

    return output_wav_path

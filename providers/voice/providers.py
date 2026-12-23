"""Modular Hindi TTS providers (edge-tts primary, Gemini TTS free-tier fallback, Piper offline)."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import shutil
import subprocess
from pathlib import Path

import edge_tts
from google import genai

from agents.schemas import HindiScript, VoiceoverResult, WordTiming
from providers.voice.base import (
    SceneAudioResult,
    TTSProvider,
    convert_to_standard_wav,
    measure_audio_duration,
)

logger = logging.getLogger(__name__)


def _approximate_word_timings(text: str, duration_sec: float) -> list[WordTiming]:
    words = [w for w in text.split() if w.strip()]
    if not words or duration_sec <= 0:
        return []
    total_chars = sum(max(len(w), 1) for w in words)
    cursor = 0.0
    timings: list[WordTiming] = []
    for w in words:
        share = (max(len(w), 1) / total_chars) * duration_sec
        timings.append(WordTiming(text=w, start_sec=cursor, end_sec=cursor + share))
        cursor += share
    return timings


class EdgeTTSProvider:
    """Free neural male Hindi voiceover via edge-tts (hi-IN-MadhurNeural)."""

    name = "edge_tts"

    def __init__(
        self,
        *,
        voice: str = "hi-IN-MadhurNeural",
        rate: str = "-4%",
        pitch: str = "-3Hz",
        ffmpeg_bin: str = "ffmpeg",
        ffprobe_bin: str = "ffprobe",
    ) -> None:
        self.voice_id = voice
        self.rate = rate
        self.pitch = pitch
        self.ffmpeg_bin = ffmpeg_bin
        self.ffprobe_bin = ffprobe_bin

    def is_configured(self) -> bool:
        return True

    async def _synth_async(self, text: str, mp3_path: Path) -> list[WordTiming]:
        communicate = edge_tts.Communicate(
            text,
            self.voice_id,
            rate=self.rate,
            pitch=self.pitch,
            boundary="WordBoundary",
        )
        audio_chunks = bytearray()
        timings: list[WordTiming] = []
        async for chunk in communicate.stream():
            ctype = chunk["type"]
            if ctype == "audio":
                audio_chunks.extend(chunk["data"])
            elif ctype == "WordBoundary":
                start_sec = float(chunk["offset"]) / 10_000_000.0
                dur_sec = float(chunk["duration"]) / 10_000_000.0
                timings.append(
                    WordTiming(
                        text=str(chunk["text"]),
                        start_sec=start_sec,
                        end_sec=start_sec + max(dur_sec, 0.08),
                    )
                )
        if not audio_chunks:
            raise RuntimeError("edge-tts returned empty audio.")
        mp3_path.parent.mkdir(parents=True, exist_ok=True)
        mp3_path.write_bytes(bytes(audio_chunks))
        return timings

    def synthesize_scene(
        self,
        *,
        scene_number: int,
        text: str,
        output_wav_path: Path,
    ) -> SceneAudioResult:
        mp3_path = output_wav_path.with_suffix(".mp3")
        timings = asyncio.run(self._synth_async(text, mp3_path))
        convert_to_standard_wav(mp3_path, output_wav_path, ffmpeg_bin=self.ffmpeg_bin)
        mp3_path.unlink(missing_ok=True)
        dur = measure_audio_duration(output_wav_path, self.ffprobe_bin)
        if not timings:
            timings = _approximate_word_timings(text, dur)
        return SceneAudioResult(
            scene_number=scene_number,
            audio_path=output_wav_path,
            duration_seconds=dur,
            provider=self.name,
            voice_id=self.voice_id,
            word_timings=timings,
        )


class GeminiTTSProvider:
    """Gemini Free-Tier TTS fallback (`gemini-3.8-flash-lite-tts`)."""

    name = "gemini_tts"

    def __init__(
        self,
        *,
        api_key: str,
        model: str = "gemini-3.8-flash-lite-tts",
        voice_id: str = "Charon",
        ffmpeg_bin: str = "ffmpeg",
        ffprobe_bin: str = "ffprobe",
    ) -> None:
        self._api_key = api_key.strip()
        self.model = model
        self.voice_id = voice_id
        self.ffmpeg_bin = ffmpeg_bin
        self.ffprobe_bin = ffprobe_bin

    def is_configured(self) -> bool:
        return bool(self._api_key)

    def synthesize_scene(
        self,
        *,
        scene_number: int,
        text: str,
        output_wav_path: Path,
    ) -> SceneAudioResult:
        if not self.is_configured():
            raise RuntimeError("GEMINI_API_KEY is missing for Gemini TTS.")
        client = genai.Client(api_key=self._api_key, http_options={"api_version": "v1beta"})
        interaction = client.interactions.create(
            model=self.model,
            input=[
                {
                    "type": "user_input",
                    "content": [
                        {
                            "type": "text",
                            "text": text,
                            "annotations": [
                                {
                                    "type": "speech_metadata",
                                    "style": "deep, authoritative male Hindi historical documentary narrator, measured pace",
                                }
                            ],
                        }
                    ],
                }
            ],
            response_format={"type": "audio"},
            generation_config={"speech_config": [{"voice": self.voice_id}]},
        )
        raw_audio = base64.b64decode(interaction.output_audio.data)
        raw_path = output_wav_path.with_suffix(".raw.wav")
        raw_path.parent.mkdir(parents=True, exist_ok=True)
        raw_path.write_bytes(raw_audio)
        convert_to_standard_wav(raw_path, output_wav_path, ffmpeg_bin=self.ffmpeg_bin)
        raw_path.unlink(missing_ok=True)
        dur = measure_audio_duration(output_wav_path, self.ffprobe_bin)
        return SceneAudioResult(
            scene_number=scene_number,
            audio_path=output_wav_path,
            duration_seconds=dur,
            provider=self.name,
            voice_id=self.voice_id,
            word_timings=_approximate_word_timings(text, dur),
        )


class PiperTTSProvider:
    """Optional offline Piper TTS fallback when local Hindi ONNX model is installed."""

    name = "piper_tts"

    def __init__(
        self,
        *,
        model_path: str = "",
        ffmpeg_bin: str = "ffmpeg",
        ffprobe_bin: str = "ffprobe",
    ) -> None:
        self.model_path = model_path.strip()
        self.voice_id = Path(model_path).stem if model_path else "piper-hindi"
        self.ffmpeg_bin = ffmpeg_bin
        self.ffprobe_bin = ffprobe_bin

    def is_configured(self) -> bool:
        return bool(shutil.which("piper") and self.model_path and Path(self.model_path).exists())

    def synthesize_scene(
        self,
        *,
        scene_number: int,
        text: str,
        output_wav_path: Path,
    ) -> SceneAudioResult:
        raw_path = output_wav_path.with_suffix(".piper.wav")
        raw_path.parent.mkdir(parents=True, exist_ok=True)
        proc = subprocess.run(
            ["piper", "--model", self.model_path, "--output_file", str(raw_path)],
            input=text,
            text=True,
            capture_output=True,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"Piper TTS failed: {proc.stderr[-400:]}")
        convert_to_standard_wav(raw_path, output_wav_path, ffmpeg_bin=self.ffmpeg_bin)
        raw_path.unlink(missing_ok=True)
        dur = measure_audio_duration(output_wav_path, self.ffprobe_bin)
        return SceneAudioResult(
            scene_number=scene_number,
            audio_path=output_wav_path,
            duration_seconds=dur,
            provider=self.name,
            voice_id=self.voice_id,
            word_timings=_approximate_word_timings(text, dur),
        )


class VoiceoverRouter:
    """Synthesizes scene-by-scene Hindi narration, normalizes loudness, and concatenates cleanly."""

    def __init__(
        self,
        providers: list[TTSProvider],
        *,
        ffmpeg_bin: str = "ffmpeg",
        ffprobe_bin: str = "ffprobe",
        inter_scene_pause_sec: float = 0.25,
    ) -> None:
        self.providers = [p for p in providers if p.is_configured()]
        self.ffmpeg_bin = ffmpeg_bin
        self.ffprobe_bin = ffprobe_bin
        self.inter_scene_pause_sec = inter_scene_pause_sec

    def generate_for_script(
        self,
        script: HindiScript,
        *,
        output_dir: Path,
    ) -> tuple[VoiceoverResult, list[float]]:
        """Generate narration WAV and return (VoiceoverResult, exact per-scene durations)."""
        output_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = output_dir / "voice_manifest.json"
        final_wav = output_dir / "narration_normalized.wav"

        if manifest_path.exists() and final_wav.exists() and final_wav.stat().st_size > 10_000:
            cached = json.loads(manifest_path.read_text(encoding="utf-8"))
            return (
                VoiceoverResult.model_validate(cached["voiceover"]),
                [float(x) for x in cached["scene_durations"]],
            )

        scene_results: list[SceneAudioResult] = []
        for scene in script.scenes:
            scene_wav = output_dir / f"voice_scene_{scene.scene_number:02d}.wav"
            last_err: Exception | None = None
            for provider in self.providers:
                try:
                    res = provider.synthesize_scene(
                        scene_number=scene.scene_number,
                        text=scene.narration_hindi,
                        output_wav_path=scene_wav,
                    )
                    scene_results.append(res)
                    break
                except Exception as exc:
                    last_err = exc
                    logger.warning(
                        "TTS provider %s failed for scene %d: %s",
                        provider.name,
                        scene.scene_number,
                        exc,
                    )
            else:
                raise RuntimeError(
                    f"All TTS providers failed for scene {scene.scene_number}: {last_err}"
                )

        # Generate short silence pad between scenes for documentary breathing room
        silence_wav = output_dir / "_pause.wav"
        subprocess.run(
            [
                self.ffmpeg_bin,
                "-y",
                "-f",
                "lavfi",
                "-i",
                "anullsrc=r=48000:cl=stereo",
                "-t",
                f"{self.inter_scene_pause_sec:.3f}",
                "-c:a",
                "pcm_s16le",
                str(silence_wav),
            ],
            capture_output=True,
            text=True,
            check=True,
        )

        concat_txt = output_dir / "_concat_audio.txt"
        lines: list[str] = []
        all_timings: list[WordTiming] = []
        scene_durations: list[float] = []
        cursor = 0.0

        for idx, res in enumerate(scene_results):
            lines.append(f"file '{res.audio_path.resolve().as_posix()}'")
            for wt in res.word_timings:
                all_timings.append(
                    WordTiming(
                        text=wt.text,
                        start_sec=round(cursor + wt.start_sec, 3),
                        end_sec=round(cursor + wt.end_sec, 3),
                    )
                )
            scene_dur = res.duration_seconds
            if idx < len(scene_results) - 1:
                lines.append(f"file '{silence_wav.resolve().as_posix()}'")
                scene_dur += self.inter_scene_pause_sec
            scene_durations.append(round(scene_dur, 3))
            cursor += scene_dur

        concat_txt.write_text("\n".join(lines) + "\n", encoding="utf-8")
        raw_merged = output_dir / "_narration_merged.wav"
        subprocess.run(
            [
                self.ffmpeg_bin,
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concat_txt),
                "-c:a",
                "pcm_s16le",
                str(raw_merged),
            ],
            capture_output=True,
            text=True,
            check=True,
        )

        # Normalize to broadcast loudness (-14 LUFS)
        subprocess.run(
            [
                self.ffmpeg_bin,
                "-y",
                "-i",
                str(raw_merged),
                "-af",
                "loudnorm=I=-14:TP=-1.5:LRA=11",
                "-ar",
                "48000",
                "-ac",
                "2",
                "-c:a",
                "pcm_s16le",
                str(final_wav),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        total_dur = measure_audio_duration(final_wav, self.ffprobe_bin)

        vo_result = VoiceoverResult(
            audio_path=str(final_wav),
            provider=scene_results[0].provider if scene_results else "unknown",
            voice_id=scene_results[0].voice_id if scene_results else "unknown",
            duration_seconds=round(total_dur, 3),
            word_timings=all_timings,
        )
        manifest_path.write_text(
            json.dumps(
                {
                    "voiceover": vo_result.model_dump(mode="json"),
                    "scene_durations": scene_durations,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        return vo_result, scene_durations


def build_default_voice_router(
    *,
    preferred_provider: str,
    edge_voice: str,
    edge_rate: str,
    edge_pitch: str,
    gemini_api_key: str,
    ffmpeg_bin: str = "ffmpeg",
    ffprobe_bin: str = "ffprobe",
) -> VoiceoverRouter:
    edge = EdgeTTSProvider(
        voice=edge_voice,
        rate=edge_rate,
        pitch=edge_pitch,
        ffmpeg_bin=ffmpeg_bin,
        ffprobe_bin=ffprobe_bin,
    )
    gem = GeminiTTSProvider(
        api_key=gemini_api_key,
        ffmpeg_bin=ffmpeg_bin,
        ffprobe_bin=ffprobe_bin,
    )
    piper = PiperTTSProvider(ffmpeg_bin=ffmpeg_bin, ffprobe_bin=ffprobe_bin)

    mapping: dict[str, list[TTSProvider]] = {
        "edge_tts": [edge, gem, piper],
        "gemini_tts": [gem, edge, piper],
        "piper_tts": [piper, edge, gem],
    }
    return VoiceoverRouter(
        mapping.get(preferred_provider.lower().strip(), [edge, gem, piper]),
        ffmpeg_bin=ffmpeg_bin,
        ffprobe_bin=ffprobe_bin,
    )
